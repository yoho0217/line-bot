import json
import os
from datetime import datetime
from crawler import search_and_scrape  # 匯入我們剛剛寫好的爬蟲模組

DB_FILE = "fraud_knowledge_base.json"

def load_database():
    """載入本地 JSON 資料庫"""
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_database(data):
    """儲存資料庫到 JSON 檔"""
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

def run_auto_ingest():
    """執行自動搜尋並存入資料庫"""
    # 這裡可以自由擴充你們想要的防詐關鍵字
    target_keywords = ["假投資詐騙", "解除分期付款 詐騙", "AI 換臉 詐騙", "假交友投資", "假檢警"]
    
    print("\n[*] 正在啟動自動爬蟲入庫程序...")
    new_items = search_and_scrape(target_keywords, max_items_per_keyword=2)
    database = load_database()
    
    added_count = 0
    for item in new_items:
        # 檢查是否重複（依據網址 source_url 判斷）
        if any(d.get('source_url') == item['source_url'] for d in database):
            continue
            
        record = {
            "id": f"auto_{int(datetime.now().timestamp())}_{added_count}",
            "source_type": "auto_search",
            "keyword": item["keyword"],
            "title": item["title"],
            "content": item["content"],
            "source_url": item["source_url"],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        database.append(record)
        added_count += 1

    save_database(database)
    print(f"\n[+] 自動入庫完成！本次新增 {added_count} 筆新資料，資料庫總計 {len(database)} 筆。\n")

def run_manual_add():
    """手動主動新增一筆案例（適用於長輩遇到但新聞還沒報的案例）"""
    print("\n--- 【主動新增防詐案例】 ---")
    title = input("請輸入案例標題/摘要: ").strip()
    content = input("請輸入詳細詐騙手法/內文: ").strip()
    category = input("請輸入詐騙類型（例如：假投資、假網拍）: ").strip()
    source = input("來源說明（例如：親友轉傳、165反詐騙宣導）: ").strip()

    if not title or not content:
        print("[-] 標題與內文不能為空，新增失敗！\n")
        return

    database = load_database()
    record = {
        "id": f"manual_{int(datetime.now().timestamp())}",
        "source_type": "manual_add",
        "category": category,
        "title": title,
        "content": content,
        "source_url": source,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    database.append(record)
    save_database(database)
    print(f"[+] 成功主動新增！資料庫目前總計 {len(database)} 筆資料。\n")

def show_stats():
    """顯示資料庫目前狀態與統計"""
    database = load_database()
    print(f"\n--- 【資料庫狀態統計】 ---")
    print(f"檔案路徑: {os.path.abspath(DB_FILE)}")
    print(f"總資料筆數: {len(database)} 筆")
    auto_count = sum(1 for d in database if d.get("source_type") == "auto_search")
    manual_count = sum(1 for d in database if d.get("source_type") == "manual_add")
    print(f" - 自動搜尋搜集: {auto_count} 筆")
    print(f" - 主動人工添加: {manual_count} 筆\n")

if __name__ == "__main__":
    while True:
        print("=== 🛡️ 本地防詐知識庫管理系統 ===")
        print("1. 執行自動搜尋入庫（透過 Selenium 抓取最新新聞）")
        print("2. 主動手動新增案例（自訂或轉傳內容）")
        print("3. 檢視資料庫統計與狀態")
        print("4. 離開系統")
        
        choice = input("請選擇功能代號 (1-4): ").strip()
        
        if choice == "1":
            run_auto_ingest()
        elif choice == "2":
            run_manual_add()
        elif choice == "3":
            show_stats()
        elif choice == "4":
            print("再見！")
            break
        else:
            print("[-] 輸入錯誤，請重新選擇。\n")