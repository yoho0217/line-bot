from dotenv import load_dotenv
import os

load_dotenv()  # 自動讀取 .env 檔案中的環境變數
import json
import threading  # 多線程處理，防止 LINE Reply Token 超時過期
from fastapi import FastAPI, Request, HTTPException
from google import genai
from google.genai import types
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (
    MessageEvent, TextMessage, TextSendMessage, ImageMessage, 
    AudioMessage, VideoMessage, FileMessage, FlexSendMessage
)
import cv2  # OpenCV，專門用於影片拆幀截圖
import random  # 用來隨機產生 4 位數綁定碼
import sqlite3  # Python 內建輕量級資料庫

# 引入我們獨立出來的 RAG 檢索模組
from rag_engine import search_local_knowledge_base

app = FastAPI()

# ================= 🔬 教授要求的「雙模式切換開關」 =================
# "local"      = 模式一：純本地比對與檢索（不呼叫雲端 Google API）
# "rag_gemini" = 模式二：RAG 本地知識庫背景 + Google Gemini 智慧生成
import os

# 1. 讀取模式（預設可以用 rag_gemini）
AI_MODE = os.getenv("AI_MODE", "rag_gemini")

# 2. 透過判斷式，讓程式同時「看得懂」這兩種模式
if AI_MODE == "local":
    print("目前執行：Local 模式")
    # 執行本地端判斷的程式碼...

elif AI_MODE == "rag_gemini":
    print("目前執行：RAG + Gemini 模式")
    # 執行雲端 RAG 檢索與 Gemini 的程式碼...

DB_FILE = "anti_fraud.db"

def init_db():
    """【自動初始化資料庫】：建立長輩與兒女的綁定資料表"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            elder_id TEXT PRIMARY KEY,
            bind_code TEXT,
            child_id TEXT
        )
    ''')
    conn.commit()
    conn.close()

# 程式啟動時自動執行初始化
init_db()

# ================= 從環境變數讀取三大金鑰 =================
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

line_bot_api = LineBotApi(LINE_CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(LINE_CHANNEL_SECRET)

# 僅在 rag_gemini 模式下初始化 Gemini Client
ai_client = genai.Client(api_key=GEMINI_API_KEY) if AI_MODE == "rag_gemini" else None

# ================= 統一的 165 反詐騙 AI 角色設定 =================
FRAUD_PROMPT = """
你是一位台灣內政部警政署 165 反詐騙的高級偵查專家。
請分析接下來輸入的這段內容（可能為文字、語音轉譯、或圖片視覺特徵），判斷是否為針對高齡長者的詐騙話術。
你必須依據指定的 JSON Schema 輸出標準 JSON 格式，絕對不要包含任何 Markdown 標籤(如 ```json)或任何額外贅字。

格式要求如下 : 
{
    "is_fraud": true/false,
    "reason": "原因簡述，例如：假冒檢警、名人群組假投資",
    "risk_level": "high/medium/low"
}

以下是你要分析的內容：
"""

@app.get("/keep-alive")
@app.head("/keep-alive")
async def keep_alive():
    return {"status": "alive"}

@app.post("/callback")
async def callback(request: Request):
    signature = request.headers.get('X-Line-Signature')
    body = await request.body()
    try:
        handler.handle(body.decode('utf-8'), signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    return 'OK'

def handle_co_defense(user_id):
    """【跨世代聯防核心邏輯】：長輩端查詢或生成綁定碼"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT bind_code, child_id FROM users WHERE elder_id = ?", (user_id,))
    row = cursor.fetchone()
    
    if row:
        bind_code, child_id = row
        if child_id:
            msg = "👨‍👩‍👧‍👦 【跨世代聯防狀態】\n\n您的帳號已經成功與您的家人（兒女）完成安全綁定囉！目前防詐防護網正 24 小時全面守護您，請長輩完全放心！"
        else:
            msg = f"👨‍👩‍👧‍👦 【跨世代聯防設定】\n\n您的專屬安全綁定碼為：【 {bind_code} 】\n\n請將這組 4 位數字告訴您的兒子或女兒，讓他們在他們的手機上加這個機器人好友，並直接打字：『 綁定 {bind_code} 』，就可以完成聯防設定囉！"
    else:
        new_code = str(random.randint(1000, 9999))
        cursor.execute("INSERT INTO users (elder_id, bind_code) VALUES (?, ?)", (user_id, new_code))
        conn.commit()
        msg = f"👨‍👩‍👧‍👦 【跨世代聯防設定】\n\n已為您成功開啟安全防護網！\n\n您的專屬安全綁定碼為：【 {new_code} 】\n\n請將這組 4 位數字告訴您的兒子或女兒，讓他們在他們的手機上加這個機器人好友，並直接打字：『 綁定 {new_code} 』，就可以完成聯防對接囉！"
        
    conn.close()
    return msg

def handle_child_binding(child_id, text_command):
    """【兒女綁定邏輯】：處理兒女輸入的『綁定 1234』"""
    try:
        code = text_command.replace("綁定", "").strip()
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT elder_id FROM users WHERE bind_code = ?", (code,))
        row = cursor.fetchone()
        
        if row:
            elder_id = row[0]
            cursor.execute("UPDATE users SET child_id = ? WHERE bind_code = ?", (child_id, code))
            conn.commit()
            conn.close()
            return "🎉 【綁定成功！】\n您已成功開啟『跨世代聯防』防護網！未來只要您的長輩傳送高度可疑的詐騙訊息給機器人，系統將會第一時間主動通知您，讓您能即時關心家中的長輩！"
        else:
            conn.close()
            return "❌ 【綁定失敗】\n找不到這組綁定碼，請跟長輩重新確認一下那 4 位數字是否輸入正確喔！"
    except Exception as e:
        return f"🚨 綁定過程發生系統異常，請稍後再試。({e})"

# ================= 🧠 終極 AI 風控大腦：支援雙模式切換 (Local vs RAG+Gemini) =================
def process_ai_core(gemini_contents, user_id, channel_type="text", file_name=""):
    try:
        # 1. 萃取文字內容以供 RAG 檢索使用
        user_text_for_search = ""
        if isinstance(gemini_contents, str):
            user_text_for_search = gemini_contents
        elif isinstance(gemini_contents, list):
            for part in gemini_contents:
                if isinstance(part, str):
                    user_text_for_search += part

        # 2. 透過獨立模組取得本地知識庫的真實案例參考
        local_reference = search_local_knowledge_base(user_text_for_search)
        
        # 3. 根據 AI_MODE 決定執行哪一種模式
        if AI_MODE == "local":
            # ---------------- 模式一：純本地檢索比對 ----------------
            if local_reference:
                is_fraud = True
                risk_level = "high"
                reason = "比對本地知識庫，吻合已知詐騙特徵與真實新聞案例。"
            else:
                is_fraud = False
                risk_level = "low"
                reason = "本地資料庫查無直接相符的高風險案例。"

        elif AI_MODE == "rag_gemini":
            # ---------------- 模式二：RAG 本地背景 + Google Gemini 智慧生成 ----------------
            if local_reference:
                enhanced_prompt = f"""
{FRAUD_PROMPT}

以下是從本地防詐與新聞資料庫中檢索到的「真實相似案例」，請在分析時參考這些真實背景與手法：
{local_reference}
"""
                if isinstance(gemini_contents, str):
                    gemini_contents = f"{enhanced_prompt}\n\"{user_text_for_search}\""
                elif isinstance(gemini_contents, list):
                    gemini_contents[1] = f"{enhanced_prompt}\n{gemini_contents[1]}"

            # 呼叫 Gemini 模型進行分析
            response = ai_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=gemini_contents,
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            
            # 解析 JSON 結果
            result_json = json.loads(response.text.strip())
            is_fraud = result_json.get("is_fraud", False)
            reason = result_json.get("reason", "無法辨識原因")
            risk_level = result_json.get("risk_level", "low")

        # 4. 頻道標頭客製化（加上模式辨識標籤）
        mode_tag = "【純本地檢索模式】" if AI_MODE == "local" else "【RAG + Gemini 模式】"

        if channel_type == "text":
            prefix = f"🚨{mode_tag} 系統警報：這訊息高度可能是詐騙！" if is_fraud else f"✅{mode_tag} 經初步分析，此訊息暫無明顯詐騙特徵。"
        elif channel_type == "file_text":
            prefix = f"🚨{mode_tag} 檔案警報：上傳的文字檔 ({file_name}) 高度可疑！" if is_fraud else f"✅{mode_tag} 上傳的文字檔 ({file_name}) 暫無明顯詐騙特徵。"
        elif channel_type == "image":
            prefix = f"🚨{mode_tag} 圖片警報：這張圖片內容高度可疑！" if is_fraud else f"✅{mode_tag} 經視覺初步分析，這張圖片暫無明顯詐騙特徵。"
        elif channel_type == "audio":
            prefix = f"🚨{mode_tag} 語音警報：這段語音內容高度可疑！" if is_fraud else f"✅{mode_tag} 經聽覺初步分析，這段語音暫無明顯詐騙特徵。"
        elif channel_type == "video":
            prefix = f"🚨{mode_tag} 影片警報：經視覺辨識，此影片畫面高度可疑！" if is_fraud else f"✅{mode_tag} 經視覺初步分析，該影片畫面暫無明顯詐騙特徵。"

        # 5. 若有 RAG 命中，附帶知識庫提示
        ref_note = f"\n\n📰 【本地真實新聞案例參考】\n{local_reference}" if local_reference else ""

        if is_fraud:
            reply_text = f"{prefix}\n⚠️ 風險評級：{risk_level.upper()}\n💡 詐騙手法分析：{reason}{ref_note}\n\n請千萬不要聽從指示操作，並可撥打 165 專線查證！"
        else:
            reply_text = f"{prefix}\n💡 提醒：若涉及金錢或個資，仍請保持高度警覺！{ref_note}"

        # 6. 推播給使用者
        line_bot_api.push_message(user_id, TextSendMessage(text=reply_text))
            
    except Exception as e:
        print(f"❌ Core AI Process Error ({channel_type}): {e}")
        line_bot_api.push_message(user_id, TextSendMessage(text="⚠️ 系統忙碌或解析失敗，請稍後再試。"))


# ================= 📝 通道 1：處理直接輸入或轉傳的「文字」 =================
@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    user_input = event.message.text
    user_id = event.source.user_id

    if user_input == "檢查文字是否有詐騙嫌疑":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="✍️ 請傳送或貼上您想檢查的「簡訊內容」或「對話文字」，AI 會立刻幫您分析！"))
        return
    elif user_input == "檢查圖片是否有詐騙嫌疑":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📸 請上傳您收到的「可疑截圖」或「轉帳畫面」，小幫手會幫您辨識裡面的詐騙陷阱！"))
        return
    elif user_input == "檢查語音是否有詐騙嫌疑":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎙️ 請上傳或錄製您聽到的「語音檔案」，小幫手會幫您偵測關鍵字喔！"))
        return
    elif user_input == "檢查影片是否有詐騙嫌疑":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎬 請上傳您收到的「可疑影片」或「投資宣傳短片」，小幫手會幫您揪出是否有詐騙嫌疑喔！"))
        return
    elif user_input == "家人安心連線":
        db_msg = handle_co_defense(user_id)
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=db_msg))
        return
    elif user_input.startswith("綁定"):
        bind_reply = handle_child_binding(user_id, user_input)
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=bind_reply))
        return
    elif user_input == "查看防詐宣導":
        flex_carousel_json = {
            "type": "carousel",
            "contents": [
                {
                    "type": "bubble",
                    "hero": {
                        "type": "image",
                        "url": "[https://attach.setn.com/newsimages/2024/11/03/4878138-PH.jpg](https://attach.setn.com/newsimages/2024/11/03/4878138-PH.jpg)",
                        "size": "full",
                        "aspectRatio": "20:13",
                        "aspectMode": "cover",
                        "action": {"type": "uri", "label": "點擊前往網頁", "uri": "[https://youtu.be/kgWO70qpotk?si=ywLG3hgrnvFhwRqR](https://youtu.be/kgWO70qpotk?si=ywLG3hgrnvFhwRqR)"}
                    },
                    "body": {"type": "box", "layout": "vertical", "contents": [{"type": "text", "text": "點擊上方圖片前往防詐宣傳影片", "align": "center"}]}
                }
            ]
        }
        line_bot_api.reply_message(event.reply_token, FlexSendMessage(alt_text="最新 165 防詐宣導卡片來囉！", contents=flex_carousel_json))
        return
    else:
        mode_tip = "【純本地模式】" if AI_MODE == "local" else "【RAG + Gemini 模式】"
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"✍️ 收到文字訊息！{mode_tip} 正在比對知識庫與分析內容..."))
        
        contents = f"{FRAUD_PROMPT}\n\"{user_input}\""
        threading.Thread(target=process_ai_core, args=(contents, user_id, "text")).start()


# ================= 📸 通道 2：處理圖片 =================
def async_image_process(user_id, message_id, mime_type='image/jpeg'):
    try:
        try:
            message_content = line_bot_api.get_message_content(message_id)
        except AttributeError:
            message_content = line_bot_api.get_message_content_blob(message_id)

        image_bytes = b"".join([chunk for chunk in message_content.iter_content()])

        contents = [
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            f"{FRAUD_PROMPT}\n請仔細辨識這張圖片中的所有文字、標誌、聯絡方式，並進行詐騙風險評估。"
        ]
        
        process_ai_core(contents, user_id, channel_type="image")
    except Exception as e:
        print(f"❌ Async Image Error: {e}")

@handler.add(MessageEvent, message=ImageMessage)
def handle_image_message(event):
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📸 收到圖片！小幫手已送往風控大腦，分析結果稍後公佈..."))
    threading.Thread(target=async_image_process, args=(event.source.user_id, event.message.id, 'image/jpeg')).start()


# ================= 🎙️ 通道 3：處理語音 =================
def async_audio_process(user_id, message_id, current_mime):
    try:
        try:
            message_content = line_bot_api.get_message_content(message_id)
        except AttributeError:
            message_content = line_bot_api.get_message_content_blob(message_id)

        audio_bytes = b"".join([chunk for chunk in message_content.iter_content()])

        contents = [
            types.Part.from_bytes(data=audio_bytes, mime_type=current_mime),
            f"{FRAUD_PROMPT}\n請先將這段語音轉換成繁體中文文字，然後仔細分析這段對話內容是否符合詐騙手法。"
        ]
        
        process_ai_core(contents, user_id, channel_type="audio")
    except Exception as e:
        print(f"❌ Async Audio Error: {e}")

@handler.add(MessageEvent, message=AudioMessage)
def handle_pure_audio(event):
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎙️ 收到語音！AI 正在進行聲紋與關鍵字辨識，分析結果稍後傳送..."))
    threading.Thread(target=async_audio_process, args=(event.source.user_id, event.message.id, 'audio/mp4')).start()


# ================= 🎬 通道 4：處理影片 =================
def async_video_process(user_id, message_id):
    video_path = f"temp_{message_id}.mp4"
    image_path = f"frame_{message_id}.jpg"
    try:
        try:
            message_content = line_bot_api.get_message_content(message_id)
        except AttributeError:
            message_content = line_bot_api.get_message_content_blob(message_id)

        with open(video_path, 'wb') as f:
            for chunk in message_content.iter_content():
                f.write(chunk)

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened(): raise Exception("無法打開影片檔案進行截圖")
        cap.set(cv2.CAP_PROP_POS_FRAMES, 30)
        success, frame = cap.read()
        if success: cv2.imwrite(image_path, frame)
        cap.release()

        if not success: raise Exception("影片截圖失敗")

        with open(image_path, "rb") as img_file:
            image_bytes = img_file.read()

        contents = [
            types.Part.from_bytes(data=image_bytes, mime_type='image/jpeg'),
            f"{FRAUD_PROMPT}\n這是一段可疑影片的畫面截圖。請仔細辨識畫面中的人臉、字幕、投資廣告等特徵進行評估。"
        ]
        
        process_ai_core(contents, user_id, channel_type="video")
    except Exception as e:
        print(f"❌ Async Video Error: {e}")
    finally:
        if os.path.exists(video_path): os.remove(video_path)
        if os.path.exists(image_path): os.remove(image_path)

@handler.add(MessageEvent, message=VideoMessage)
def handle_pure_video(event):
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎬 收到影片！AI 正在拆幀並分析影像畫面中的詐騙特徵，請稍候..."))
    threading.Thread(target=async_video_process, args=(event.source.user_id, event.message.id)).start()


# ================= ⚡ 處理 .txt 檔案下載與解碼的線程 =================
def async_file_text_download_process(user_id, message_id, file_name):
    try:
        try:
            message_content = line_bot_api.get_message_content(message_id)
        except AttributeError:
            message_content = line_bot_api.get_message_content_blob(message_id)

        file_bytes = b"".join([chunk for chunk in message_content.iter_content()])
        txt_content = file_bytes.decode('utf-8', errors='ignore')
        
        contents = f"{FRAUD_PROMPT}\n\"{txt_content}\""
        
        process_ai_core(contents, user_id, channel_type="file_text", file_name=file_name)
    except Exception as e:
        print(f"❌ Async File Text Error: {e}")


# ================= 📥 通道 5：處理檔案上傳 =================
@handler.add(MessageEvent, message=FileMessage)
def handle_file_message(event):
    file_name = event.message.file_name.lower()
    user_id = event.source.user_id
    message_id = event.message.id
    
    if file_name.endswith('.mp4'):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎬 收到影片檔案！AI 正在進行影像畫面偵測，請稍候..."))
        threading.Thread(target=async_video_process, args=(user_id, message_id)).start()
        return

    current_mime = None
    if file_name.endswith('.aac'): current_mime = 'audio/aac'
    elif file_name.endswith('.wav'): current_mime = 'audio/wav'
    elif file_name.endswith('.mp3'): current_mime = 'audio/mp3'
    elif file_name.endswith('.m4a'): current_mime = 'audio/mp4'
    
    if current_mime:
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🎙️ 收到錄音檔案！AI 正在辨識音訊內容，請稍候..."))
        threading.Thread(target=async_audio_process, args=(user_id, message_id, current_mime)).start()
        return

    if file_name.endswith(('.jpg', '.jpeg', '.png')):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📸 收到圖片檔案！AI 正在辨識影像中的詐騙線索，請稍候..."))
        img_mime = 'image/png' if file_name.endswith('.png') else 'image/jpeg'
        threading.Thread(target=async_image_process, args=(user_id, message_id, img_mime)).start()
        return

    if file_name.endswith('.txt'):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📝 收到文字檔案！AI 正在閱讀並分析文字內容，請稍候..."))
        threading.Thread(target=async_file_text_download_process, args=(user_id, message_id, file_name)).start()
        return

    return