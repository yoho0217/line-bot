import urllib.parse
import xml.etree.ElementTree as ET
import re
import requests
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

def clean_html(raw_text):
    """清除 HTML 標籤與特殊字元"""
    if not raw_text:
        return ""
    clean = re.compile('<.*?>')
    text = re.sub(clean, '', raw_text)
    return text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").strip()

def search_and_scrape(keywords, max_items_per_keyword=3):
    """
    接收關鍵字清單，自動透過 Google News RSS 與 Selenium 深度爬取新聞內文
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    }
    
    scraped_results = []
    print("\n[*] 正在啟動 Selenium『完整內文深度挖掘』爬蟲引擎...")

    # 設定 Selenium Chrome 無頭瀏覽器參數
    chrome_options = Options()
    chrome_options.add_argument("--headless")  # 背景執行，不跳出瀏覽器視窗
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

    # 自動下載並安裝對應版本的 ChromeDriver
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_options)

    try:
        for keyword in keywords:
            print(f"[*] 正在搜尋關鍵字: {keyword}")
            
            # 組合 Google RSS 搜尋網址
            encoded_kw = urllib.parse.quote(f"{keyword} 詐騙 案例 警方")
            rss_url = f"https://news.google.com/rss/search?q={encoded_kw}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
            
            try:
                response = requests.get(rss_url, headers=headers, timeout=10)
                if response.status_code != 200:
                    print(f"[-] 抓取 RSS 失敗，狀態碼: {response.status_code}")
                    continue
                    
                root = ET.fromstring(response.content)
                items = root.findall('.//item')
                
                count = 0
                for item in items:
                    if count >= max_items_per_keyword:
                        break
                        
                    title = item.find('title').text if item.find('title') is not None else "無標題"
                    rss_link = item.find('link').text if item.find('link') is not None else ""
                    
                    # 過濾無關的垃圾網頁或遊戲/軟體干擾
                    junk_words = ["Wordscapes", "VS Code", "崩壞", "登入問題", "ChatGPT", "Gemini", "OpenAI"]
                    if any(junk in title for junk in junk_words):
                        continue  

                    if not rss_link:
                        continue

                    full_content = ""
                    real_url = rss_link
                    
                    try:
                        # 1. 解析 Google 的重新導向網址，取得真實新聞網址
                        resp = requests.get(rss_link, headers=headers, allow_redirects=True, timeout=5)
                        real_url = resp.url
                        
                        print(f"    [-] 正在用 Selenium 讀取新聞內文: {real_url[:50]}...")
                        driver.get(real_url)
                        
                        # 等待網頁載入 <p> 元素
                        WebDriverWait(driver, 10).until(
                            EC.presence_of_element_located((By.TAG_NAME, "p"))
                        )
                        
                        # 2. 抓取所有 <p> 標籤文字
                        paragraph_elements = driver.find_elements(By.TAG_NAME, "p")
                        paragraphs = [p.text.strip() for p in paragraph_elements]
                        
                        # 過濾掉太短的文字（如導覽列、日期、聲明），只留長度大於 30 字的內文
                        valid_paras = [p for p in paragraphs if len(p) > 30]
                        
                        if valid_paras:
                            full_content = "\n\n".join(valid_paras)
                            
                    except Exception as e:
                        print(f"    [-] Selenium 讀取內文發生錯誤: {e}")
                    
                    # 3. 萬一抓不到內文或被防火牆擋住，改用 RSS 摘要當作保底
                    if not full_content or len(full_content) < 100:
                        desc_elem = item.find('description')
                        rss_summary = clean_html(desc_elem.text if desc_elem is not None else "")
                        full_content = f"【新聞報導主旨】{title}\n\n{rss_summary}\n\n(註：此篇因媒體網站防火牆，收錄核心摘要)"

                    scraped_results.append({
                        "keyword": keyword,
                        "title": title,
                        "content": full_content,
                        "source_url": real_url
                    })
                    print(f"    [+] 成功完整抓取內文: {title[:25]}... (字數: {len(full_content)})")
                    count += 1

            except Exception as e:
                print(f"[-] 搜尋發生錯誤: {e}")

    finally:
        driver.quit() # 確保結束時關閉瀏覽器行程

    return scraped_results