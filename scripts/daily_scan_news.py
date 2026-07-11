#!/usr/bin/env python3
"""批次抓取每檔股票的近 3 日新聞摘要。"""
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import csv

sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_LIST_CSV

STOCKLIST = STOCK_LIST_CSV
OUT_JSON = Path(tempfile.gettempdir()) / "twse" / "news_results.json"
OUT_JSON.parent.mkdir(parents=True, exist_ok=True)

# 讀取股票清單
stocks = []
with open(STOCKLIST, encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        if not row.get("股票代號"):
            continue
        stocks.append({"code": row["股票代號"].strip(), "name": row["股票名稱"].strip()})

def fetch_rss(url, label="RSS", max_items=5):
    """通用 RSS 抓取，回傳 [(title, date, link, snippet), ...]"""
    try:
        r = subprocess.run(
            ["curl", "-s", "-L", "--max-time", "8",
             "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
             url],
            capture_output=True, text=True, timeout=12
        )
    except Exception:
        return []
    xml = r.stdout
    if not xml or "<item>" not in xml:
        return []
    items = re.findall(r"<item>(.*?)</item>", xml, re.DOTALL)
    out = []
    for it in items[:max_items * 2]:
        title_m = re.search(r"<title>(.*?)</title>", it, re.DOTALL)
        pub_m = re.search(r"<pubDate>(.*?)</pubDate>", it, re.DOTALL)
        link_m = re.search(r"<link>(.*?)</link>", it, re.DOTALL)
        desc_m = re.search(r"<description>(.*?)</description>", it, re.DOTALL)
        if not title_m:
            continue
        title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip()
        pub = pub_m.group(1).strip() if pub_m else ""
        link = link_m.group(1).strip() if link_m else ""
        # description 可能含 HTML，榨取純文字
        snippet = ""
        if desc_m:
            raw_desc = re.sub(r"<[^>]+>", "", desc_m.group(1)).strip()
            snippet = raw_desc[:300]  # 取前300字當 snippet
        if not title:
            continue
        out.append({"title": title, "date": pub, "link": link, "snippet": snippet,
                    "source": label})
    return out


def curl_google_news(query, max_items=3):
    """用 curl 抓 Google News RSS。"""
    import urllib.parse
    q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    items = fetch_rss(url, label="Google", max_items=max_items)
    return items


def fetch_msn_news(query, max_items=3):
    """用 Yahoo News RSS 充當 MSN 新聞來源（MSN 已無獨立 RSS）。"""
    import urllib.parse
    q = urllib.parse.quote(query)
    url = f"https://tw.news.yahoo.com/rss/search?q={q}"
    items = fetch_rss(url, label="Yahoo", max_items=max_items)
    return items

def parse_pubdate(pub):
    """解析 RFC 822 日期。回傳 YYYY-MM-DD 或原字串。"""
    if not pub:
        return ""
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(pub)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return pub

# 計算 3 天前日期
from datetime import datetime, timedelta, timezone
today = datetime.now(timezone.utc)
cutoff = today - timedelta(days=3)
cutoff_str = cutoff.strftime("%Y-%m-%d")

MIN_SNIPPET_LEN = 100  # 內文（含空白）不足 100 字者視為無意義留言，一律跳過


def merge_news(google_items, yahoo_items):
    """合併兩個來源並去重（依 title），同時過濾 snippet < 100 字"""
    seen_titles = set()
    merged = []
    for item in google_items + yahoo_items:
        title = item["title"]
        snippet = item.get("snippet", "")
        # 計算純文字長度（不含空白）
        raw_len = len(snippet.strip())
        # 跳過：標題重複 或是 snippet 太短（留言性質）
        if title in seen_titles:
            continue
        if raw_len < MIN_SNIPPET_LEN:
            continue
        seen_titles.add(title)
        merged.append(item)
    return merged


results = {}
for i, st in enumerate(stocks):
    code = st["code"]
    name = st["name"]
    print(f"[{i+1}/{len(stocks)}] {code} {name} ...", flush=True)

    # 同時抓 Google + Yahoo（MSN）
    google_raw = curl_google_news(f"{code} {name}", max_items=5)
    yahoo_raw  = fetch_msn_news(f"{code} {name}", max_items=5)

    # 合併、去重、過短濾掉
    all_news = merge_news(google_raw, yahoo_raw)

    # 日期過濾
    filtered = []
    for n in all_news:
        d = parse_pubdate(n["date"])
        if not d or not re.match(r"\d{4}-\d{2}-\d{2}", d):
            continue
        try:
            d_dt = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            if d_dt < cutoff:
                continue
        except Exception:
            continue
        filtered.append({
            "title":   n["title"],
            "date":    d,
            "link":    n["link"],
            "source":  n.get("source", ""),
            "snippet": n.get("snippet", ""),
        })
        if len(filtered) >= 3:
            break
    results[code] = {"name": name, "news": filtered}
    if i < len(stocks) - 1:
        delay = 1.5 + (i % 3) * 0.5
        time.sleep(delay)

with open(OUT_JSON, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)

# 摘要列印
for code, info in results.items():
    n = info["name"]
    news = info["news"]
    if not news:
        print(f"  {code} {n}: 無近三日新聞")
    else:
        for x in news:
            print(f"  {code} {n} ({x['date']}): {x['title'][:60]}")
print(f"\n寫入: {OUT_JSON}")
