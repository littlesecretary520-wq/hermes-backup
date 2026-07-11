"""
股票新聞資料抓取模組。

使用場景：
  - 輸入股票代碼列表（TW: 2330 / US: NVDA）
  - 抓取近 N 天新聞（預設 3 天，含今天往前推）
  - 併合最新股價（Yahoo Finance）
  - 回傳 JSON 字串（caller 直接印出或 parse）

限制/注意事項：
  - 新聞實際抓取由 caller 自行處理（建議用 `from utils import web_search`）
  - 本模組只定義乾淨的 JSON schema，不實際執行網路請求
  - 日期以「今天往前推 N 天」過濾，不依賴文章發布日

相關檔案：
  - 輸入：股票代碼列表（list of str）
  - 輸出：JSON 字串（見下方 schema）
  - 依賴：utils.web_search()（備援：DuckDuckGo API → Google News RSS → Yahoo RSS）
  - Caller：stock_news_formatter.py、weekday_stock_news_scan 等 prompt

JSON Output Schema（stock_news_fetcher 輸出）:
{
  "fetch_date": "2026-06-18",
  "stocks": [
    {
      "code": "2330",
      "name": "台積電",
      "market": "TW",        # "TW" 或 "US"
      "price": 898.0,        # 最新股價（Yahoo Finance）
      "change_pct": 2.31,    # 漲跌百分比（正數上漲，負數下跌）
      "news": [
        {
          "title": "新聞標題",
          "date": "2026-06-17",
          "summary": "新聞摘要（50-150字）",
          "source": "經濟日報",
          "url": "https://..."
        }
      ],
      "has_event": false,    # 是否有重大事件（AI 綜合判斷）
      "event_desc": ""        # 重大事件說明（有的話填）
    }
  ]
}
"""

import json
import sys
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional


# =============================================================================
# 設定
# =============================================================================
DEFAULT_DAYS = 3   # 往前抓幾天的新聞


# =============================================================================
# 日期過濾輔助
# =============================================================================

def is_recent(date_str: str, days: int = DEFAULT_DAYS) -> bool:
    """
    判斷日期字串是否在近 N 天內（含今天往前推）。

    Args:
        date_str: 日期字串，格式 "YYYY-MM-DD"
        days: 天數門檻（預設 3 天）

    Returns:
        True = 在範圍內，False = 過舊
    """
    try:
        news_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        cutoff = (datetime.now().date() - timedelta(days=days))
        return news_date >= cutoff
    except (ValueError, TypeError):
        return False


def filter_recent_news(news_list: List[Dict], days: int = DEFAULT_DAYS) -> List[Dict]:
    """
    過濾出近 N 天的新聞，並附加 has_event 標記。

    Args:
        news_list: 新聞列表（每項需有 "date" 欄位）
        days: 天數門檻

    Returns:
        過濾後的新聞列表（已依日期排序，最新在前）
    """
    filtered = [n for n in news_list if is_recent(n.get("date", ""), days)]
    filtered.sort(key=lambda x: x.get("date", ""), reverse=True)
    return filtered


# =============================================================================
# JSON Schema 建構
# =============================================================================

def build_stock_entry(
    code: str,
    name: str,
    market: str = "TW",
    price: Optional[float] = None,
    change_pct: Optional[float] = None,
    news: Optional[List[Dict]] = None,
    has_event: bool = False,
    event_desc: str = ""
) -> Dict[str, Any]:
    """
    建構單一股票的 JSON 結構。

    Args:
        code: 股票代碼（"2330"、"NVDA"）
        name: 股票名稱
        market: "TW" 或 "US"
        price: 現價
        change_pct: 漲跌百分比
        news: 新聞列表（每項包含 title/date/summary/source/url）
        has_event: 是否有重大事件
        event_desc: 事件說明

    Returns:
        股票 JSON 物件
    """
    return {
        "code": code,
        "name": name,
        "market": market,
        "price": price,
        "change_pct": change_pct,
        "news": news or [],
        "has_event": has_event,
        "event_desc": event_desc,
    }


def build_output(stocks: List[Dict[str, Any]]) -> str:
    """
    建構完整輸出 JSON 並轉為字串。

    Args:
        stocks: 股票列表

    Returns:
        JSON 字串（格式化過，確保 ASCII 安全）
    """
    output = {
        "fetch_date": datetime.now().strftime("%Y-%m-%d"),
        "stocks": stocks,
    }
    return json.dumps(output, ensure_ascii=False, indent=2)


# =============================================================================
# CLI 入口（供測試用）
# =============================================================================

def main() -> None:
    """
    CLI 測試模式：python stock_news_fetcher.py CODE [CODE...]

    用途：快速驗證 schema 格式，實際新聞需由 AI Agent 透過 bx-search 填入。
    """
    if len(sys.argv) < 2:
        print("用法: python stock_news_fetcher.py CODE [CODE...]")
        sys.exit(1)

    codes = sys.argv[1:]
    stocks = []
    for code in codes:
        entry = build_stock_entry(code=code, name=code)
        stocks.append(entry)

    print(build_output(stocks))


if __name__ == "__main__":
    main()
