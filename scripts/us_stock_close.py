#!/usr/bin/env python3
"""
us_stock_close.py — 美股重點個股前一交易日收盤報價。

每天 08:00 晨報前查詢前一日美股收盤，供帥哥盤前直接判斷美股對台股影響。

資料來源：FinMind USStockPrice API
輸出：stdout（Telegram / LINE 格式）

關注個股：AAPL、MSFT、NVDA、GOOGL、AMZN、META、TSLA、AMD、INTC、QQQ
"""

from __future__ import annotations
import ssl
import json
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path


WATCHED = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AMD", "INTC", "QQQ"]

NAMES = {
    "AAPL": "蘋果",   "MSFT": "微軟",   "NVDA": "輝達",
    "GOOGL": "谷歌",  "AMZN": "亞馬遜",  "META": "Meta",
    "TSLA": "特斯拉", "AMD": "超微",     "INTC": "英特爾",
    "QQQ": "Nasdaq100",
}


def _load_token() -> str:
    env = Path.home() / ".hermes" / ".env"
    with open(env) as f:
        for line in f:
            if "FINMIND" in line:
                return line.split("=", 1)[1].strip()
    raise RuntimeError("FINMIND_TOKEN not found")


def fetch_us_close(symbol: str, token: str) -> dict | None:
    """
    用 FinMind USStockPrice 取近 5 日收盤，回傳 {date: price} dict。
    失敗回 None。
    """
    start = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d")
    params = f"token={token}&dataset=USStockPrice&data_id={symbol}&start_date={start}"
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = json.loads(r.read())
        if raw.get("status") != 200:
            return None
        rows = raw.get("data", [])
        if not rows:
            return None
        result = {}
        for r in rows:
            result[r["date"]] = float(r["Close"])
        return result
    except Exception:
        return None


def main():
    token = _load_token()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    two_days_ago = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")

    lines = []
    lines.append("🇺🇸 美股前一交易日收盤")
    lines.append(f"查詢時間：{datetime.now().strftime('%Y/%m/%d %H:%M')}")
    lines.append("")

    success, fail = 0, 0

    for sym in WATCHED:
        name = NAMES.get(sym, sym)
        data = fetch_us_close(sym, token)
        time.sleep(0.4)  # 友善節流

        if not data:
            lines.append(f"  {sym} {name}：無法取得")
            fail += 1
            continue

        cur = data.get(yesterday) or data.get(two_days_ago)
        prev = data.get(two_days_ago)

        if cur is None:
            lines.append(f"  {sym} {name}：無近期報價")
            fail += 1
            continue

        if prev and prev > 0:
            chg_pct = (cur - prev) / prev * 100
            arrow = "▲" if chg_pct >= 0 else "▼"
            chg_str = f"{arrow}{abs(chg_pct):.2f}%"
        else:
            chg_pct = 0
            chg_str = "—"

        icon = "🟢" if chg_pct > 1 else "🔴" if chg_pct < -1 else "⚪"
        lines.append(f"  {icon} {sym} {name}: ${cur:,.2f}  {chg_str}")
        success += 1

    lines.append("")
    lines.append(f"取得 {success} 檔 / {len(WATCHED)} 檔")

    report = "\n".join(lines)
    print(report)


if __name__ == "__main__":
    main()
