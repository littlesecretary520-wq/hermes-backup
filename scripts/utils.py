"""
utils.py — 通用工具函式庫

提供所有 scripts 共用的工具函式，設計原則：
  - 外部介面簡單（取答案），內部複雜（備援邏輯封裝在這裡）
  - 失敗自動切換後備，不讓呼叫方感知
  - 無 API key 也能用（以免費方案為主）

使用場景：
  from utils import web_search, fetch_rss, http_get, get_today_str

相關檔案：
  - config.py  — 路徑、Token 集中處（本檔依賴於此）
"""

import re
import json
import time
import subprocess
import urllib.request
import urllib.error
import urllib.parse
from datetime import date, datetime
from pathlib import Path
from typing import Optional

# ── 依賴 config（路徑 + load_dotenv）──────────────────────────────────────
from config import SYNC_DIR, DOTENV_MAIN, DOTENV_PROFILE, load_dotenv

# ════════════════════════════════════════════════════════════════════════════
# 日期
# ════════════════════════════════════════════════════════════════════════════

def get_today_str(fmt: str = "%Y%m%d") -> str:
    """回傳今日日期字串。FALLBACK: 20260622"""
    from config import mock_date
    d = mock_date if mock_date else date.today()
    return d.strftime(fmt)


def get_today_date() -> date:
    """回傳今日 date 物件。"""
    from config import mock_date
    return mock_date if mock_date else date.today()


# ════════════════════════════════════════════════════════════════════════════
# HTTP 基礎工具
# ════════════════════════════════════════════════════════════════════════════

def http_get(
    url: str,
    headers: Optional[dict] = None,
    timeout: int = 15,
    verify_ssl: bool = True,
) -> bytes:
    """
    萬用 HTTP GET，回傳 bytes。失敗拋例。
    curl 等效，但使用 Python 標準程式庫，無外部依賴。
    """
    default_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "*/*",
    }
    if headers:
        default_headers.update(headers)

    req = urllib.request.Request(url, headers=default_headers)
    ctx = None if verify_ssl else urllib.request.ssl_contexts and urllib.request.ssl_contexts(False)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (402, 403, 404, 429):
            return b""   # 預期中的「無資料」，不要炸掉
        raise


# ════════════════════════════════════════════════════════════════════════════
# RSS 抓取（免費新聞 / 公告）
# ════════════════════════════════════════════════════════════════════════════

def fetch_rss(
    url: str,
    label: str = "RSS",
    max_items: int = 5,
    timeout: int = 12,
) -> list[dict]:
    """
    通用 RSS 抓取，回傳乾淨的新聞清單。

    回傳格式：
      [{"title": str, "date": str, "link": str, "snippet": str}, ...]

    失敗回傳空串列，不拋例外。
    """
    try:
        result = subprocess.run(
            ["curl", "-s", "-L", "--max-time", str(timeout),
             "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
             url],
            capture_output=True, text=True, timeout=timeout + 2,
        )
        xml = result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []

    if not xml or "<item>" not in xml:
        return []

    items = re.findall(r"<item>(.*?)</item>", xml, re.DOTALL)
    out = []
    for it in items[:max_items * 2]:
        title_m = re.search(r"<title>(.*?)</title>", it, re.DOTALL)
        pub_m   = re.search(r"<pubDate>(.*?)</pubDate>", it, re.DOTALL)
        link_m  = re.search(r"<link>(.*?)</link>", it, re.DOTALL)
        desc_m  = re.search(r"<description>(.*?)</description>", it, re.DOTALL)

        if not title_m:
            continue

        title   = re.sub(r"<[^>]+>", "", title_m.group(1)).strip()
        pub     = pub_m.group(1).strip() if pub_m else ""
        link    = link_m.group(1).strip() if link_m else ""
        snippet = re.sub(r"<[^>]+>", "", desc_m.group(1)).strip() if desc_m else ""

        # 日期清理：RFC 2822 → 友善格式
        date_clean = ""
        if pub:
            try:
                from email.utils import parsedate_to_datetime
                dt = parsedate_to_datetime(pub)
                date_clean = dt.strftime("%m/%d")
            except Exception:
                date_clean = pub[-16:-6] if len(pub) > 16 else pub

        out.append({
            "title":   title,
            "date":    date_clean,
            "link":    link,
            "snippet": snippet[:120],
        })
        if len(out) >= max_items:
            break

    return out


# ════════════════════════════════════════════════════════════════════════════
# 網路搜尋（多後端自動備援）
#
# 設計：外部只管呼叫 web_search(query) → 回傳乾淨文字答案
#       內部依序嘗試各後端，失敗就換下一個，呼叫方完全不需要知道
#
# 後端優先順序：
#   1. ddg（DuckDuckGo instant answer，free，無 key）
#   2. news_rss（Google News RSS + Yahoo Finance RSS）
#   3. fallback（若都失敗，回傳「目前無法取得搜尋結果」）
# ════════════════════════════════════════════════════════════════════════════

def web_search(query: str, max_results: int = 5) -> list[dict]:
    """
    網路搜尋，自動備援，回傳格式同 fetch_rss。

    適用：新聞、公告、基本面關鍵字
    不適用：需要精確即時股價（用 FinMind）
    """
    results = []

    # ── 嘗試 1：DuckDuckGo Instant Answer API（免費，無 key）──────────────
    try:
        ddg_url = f"https://api.duckduckgo.com/?q={urllib.parse.quote(query)}&format=json&no_html=1"
        raw = http_get(ddg_url, timeout=8)
        if raw:
            d = json.loads(raw)
            related = d.get("RelatedTopics", [])
            if related:
                for item in related[:max_results]:
                    text = item.get("Text", "")
                    if text:
                        results.append({
                            "title":   item.get("Text", ""),
                            "date":    "",
                            "link":    item.get("URL", ""),
                            "snippet": item.get("Text", "")[:120],
                        })
                if results:
                    return results
    except Exception:
        pass

    # ── 嘗試 2：Google News RSS ──────────────────────────────────────────
    rss_results = fetch_rss(
        f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
        label="Google News",
        max_items=max_results,
    )
    if rss_results:
        return rss_results

    # ── 嘗試 3：Yahoo Finance RSS ─────────────────────────────────────────
    rss_results = fetch_rss(
        f"https://tw.news.yahoo.com/rss/search?q={urllib.parse.quote(query)}",
        label="Yahoo News",
        max_items=max_results,
    )
    if rss_results:
        return rss_results

    # ── 完全失敗：回傳空，不炸掉 ─────────────────────────────────────────
    return []


def news_search(query: str, max_results: int = 5) -> list[dict]:
    """
    新聞專用搜尋（使用 Google News + Yahoo Finance RSS，無 key 需求）。
    回傳格式同 fetch_rss。
    """
    # 依序試，失敗就下一個
    for url in [
        f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
        f"https://tw.news.yahoo.com/rss/search?q={urllib.parse.quote(query)}",
    ]:
        label = "Google News" if "google" in url else "Yahoo News"
        r = fetch_rss(url, label=label, max_items=max_results)
        if r:
            return r
    return []


# ════════════════════════════════════════════════════════════════════════════
# FinMind API 工具（使用 config.FINMIND_TOKEN）
# ════════════════════════════════════════════════════════════════════════════

def finmind_get(
    dataset: str,
    data_id: str,
    start_date: str,
    token: Optional[str] = None,
) -> list[dict]:
    """
    包過 FinMind API，回傳 data list。
    4xx 錯誤 → 回傳 []（不重試，不炸掉）
    """
    from config import FINMIND_TOKEN

    t = token or FINMIND_TOKEN
    if not t:
        return []

    params = f"token={t}&dataset={dataset}&data_id={data_id}&start_date={start_date}"
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"

    try:
        raw = http_get(url, timeout=20)
        if not raw:
            return []
        d = json.loads(raw)
        status = d.get("status", 200)
        if status in (402, 403, 404):
            return []
        return d.get("data", [])
    except (json.JSONDecodeError, Exception):
        return []


# ════════════════════════════════════════════════════════════════════════════
# 嘗試載入額外後端（可選）
# ════════════════════════════════════════════════════════════════════════════

# ddg（HTTpx / requests）為可選安裝，若無則略過
try:
    import urllib.parse   # 已在頂層
    _ddg_available = True
except ImportError:
    _ddg_available = False
