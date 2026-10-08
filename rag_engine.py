import json
import os

DB_FILE = "fraud_knowledge_base.json"

def load_knowledge_base():
    """載入本地 JSON 資料庫"""
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def search_local_knowledge_base(user_query, top_k=2):
    """
    根據使用者的查詢（user_query），從本地知識庫中比對並找出最相關的 top_k 筆真實案例。
    回傳格式化後的字串，作為 RAG 的 Context（參考依據）。
    """
    database = load_knowledge_base()
    if not database:
        return ""

    # 將使用者查詢拆解成單字或關鍵字進行簡單的文字重疊計分 (Keyword Overlap Scoring)
    # 也可以擴充使用更高級的語意嵌入(Embedding)，但這裡用輕量級的關鍵字比對在專案 demo 時最穩定快速
    query_terms = set(user_query.strip())
    
    scored_results = []
    for item in database:
        score = 0
        title = item.get("title", "")
        content = item.get("content", "")
        keyword = item.get("keyword", "")
        category = item.get("category", "")
        
        # 計算標題與內文跟使用者查詢的關聯分
        text_to_match = f"{title} {content} {keyword} {category}"
        
        # 如果使用者輸入的關鍵字剛好命中資料庫內容，給予高分
        for term in user_query.split():
            if term in text_to_match:
                score += 3  # 詞彙完全命中加分
                
        # 同時給予時間上的權重或預設基礎分，確保沒完全命中也能帶出相關防詐宣導
        if score > 0 or len(database) <= top_k:
            scored_results.append((score, item))

    # 依照分數由高到低排序
    scored_results.sort(key=lambda x: x[0], reverse=True)
    
    # 取前 top_k 筆
    top_items = [item for score, item in scored_results[:top_k]]
    
    # 如果完全沒對到任何關鍵字，但資料庫有資料，預設帶回最近的一筆防詐案例作為常態防範參考
    if not top_items and database:
        top_items = [database[-1]]

    # 組合並格式化為 RAG 參考文本
    context_lines = []
    for idx, item in enumerate(top_items, 1):
        t = item.get("title", "無標題")
        c = item.get("content", "無內文")
        src = item.get("source_url", "內部建檔")
        
        context_lines.append(f"[參考案例 {idx}]\n標題：{t}\n詳細手法與內容：\n{c}\n資料來源/網址：{src}\n")

    return "\n".join(context_lines)