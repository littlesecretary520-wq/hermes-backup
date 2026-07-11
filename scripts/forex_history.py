#!/usr/bin/env python3
"""
forex_history.py — 補足 EUR/JPY/NZD 對 USD 歷史資料並存到本地端。

使用 Frankfurter API（https://api.frankfurter.app）取得 EUR/USD、JPY/USD、NZD/USD 歷史匯率，
再搭配 open.er-api.com 的現貨 USD/TWD 轉換為台幣報價。

資料來源：
  - Frankfurter API（EUR/USD、JPY/USD、NZD/USD 歷史）
  - open.er-api.com（即時 USD/TWD，用於轉換）

輸出：~/Documents/Forex/history/{EUR,JPY,NZD}.json
功能：
  - 分月抓取近 30 天歷史（單次上限約 2 個月）
  - 合併新資料進本地歷史檔（不覆寫已有日期）
  - 自動清理 365 天前過期檔案
"""

import os
import json
import urllib.request
import glob
from datetime import date, timedelta
from calendar import monthrange

# ── 設定 ──
FOREX_DIR = os.path.expanduser("~/Documents/Forex")
HISTORY_DIR = os.path.join(FOREX_DIR, "history")
CUTOFF_DAYS = 365
HISTORY_DAYS = 30  # 抓近30天歷史
TARGET_CURRENCIES = ["EUR", "JPY", "NZD"]


def fetch_usd_twd() -> float:
    """從 open.er-api.com 抓取現貨 USD/TWD"""
    url = "https://open.er-api.com/v6/latest/USD"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode())
    return data["rates"]["TWD"]


def fetch_history_usd_rates(start: str, end: str, currencies: list) -> dict:
    """從 Frankfurter API 抓取 USD對各幣別的歷史匯率（單次上限約2個月）"""
    currencies_str = ",".join(currencies)
    url = f"https://api.frankfurter.app/{start}..{end}?from=USD&to={currencies_str}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode())
    return data["rates"]  # {date: {currency: rate}}


def fetch_month_chunk(year: int, month: int, currencies: list) -> dict:
    """抓取指定月份的歷史匯率"""
    last_day = monthrange(year, month)[1]
    start = f"{year}-{month:02d}-01"
    end = f"{year}-{month:02d}-{last_day}"
    return fetch_history_usd_rates(start, end, currencies)


def save_history(currency: str, records: dict):
    """將歷史資料寫入 currency.json"""
    os.makedirs(HISTORY_DIR, exist_ok=True)
    path = os.path.join(HISTORY_DIR, f"{currency}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def load_history(currency: str) -> dict:
    """讀取現有的歷史資料"""
    path = os.path.join(HISTORY_DIR, f"{currency}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def cleanup_old():
    """刪除 365 天前的過期檔案"""
    cutoff = (date.today() - timedelta(days=CUTOFF_DAYS)).isoformat()
    removed = []
    for filepath in glob.glob(os.path.join(HISTORY_DIR, "*.json")):
        filename = os.path.basename(filepath)
        date_str = filename.replace(".json", "")
        if date_str < cutoff:
            os.remove(filepath)
            removed.append(filename)
    return removed


def main():
    today = date.today()
    start_date = today - timedelta(days=HISTORY_DAYS - 1)

    print(f"[INFO] 抓取近 {HISTORY_DAYS} 天歷史資料：{start_date} ~ {today}")

    # 1. 抓取 USD/TWD 現貨（用於轉換）
    try:
        usd_twd = fetch_usd_twd()
        print(f"[INFO] 現貨 USD/TWD = {usd_twd}")
    except Exception as e:
        print(f"[WARN] 無法抓取 USD/TWD：{e}，使用 32.5 替代")
        usd_twd = 32.5

    # 2. 收集所有需要抓取的月份區間
    months_to_fetch = []
    cur = start_date
    while cur <= today:
        ym = (cur.year, cur.month)
        if ym not in months_to_fetch:
            months_to_fetch.append(ym)
        # 移到下個月的第一天
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)

    print(f"[INFO] 需要抓取 {len(months_to_fetch)} 個月份：{months_to_fetch}")

    # 3. 分月抓取
    all_rates = {}
    for y, m in months_to_fetch:
        print(f"  抓取 {y}-{m:02d}...", end=" ", flush=True)
        try:
            chunk = fetch_month_chunk(y, m, TARGET_CURRENCIES)
            all_rates.update(chunk)
            print(f"OK ({len(chunk)} 筆)")
        except Exception as e:
            print(f"ERROR: {e}")

    print(f"[INFO] 總共取得 {len(all_rates)} 個日期的資料")

    # 4. 整理並寫入各幣別檔案
    for currency in TARGET_CURRENCIES:
        history = load_history(currency)
        new_count = 0

        for d, rates in all_rates.items():
            if d in history:
                continue
            if currency not in rates:
                continue
            usd_rate = rates[currency]
            history[d] = {
                f"USD/{currency}": round(usd_rate, 6),
                f"{currency}/TWD": round(usd_twd / usd_rate, 4),
            }
            new_count += 1

        save_history(currency, history)
        print(f"[OK] {currency}.json：{len(history)} 筆（新增 {new_count} 筆）")

    # 5. 清理過期
    removed = cleanup_old()
    if removed:
        print(f"\n[CLEANUP] 刪除 {len(removed)} 個過期檔案：{', '.join(removed)}")
    else:
        print(f"\n[CLEANUP] 無過期檔案")

    print("\n[ALL DONE]")


if __name__ == "__main__":
    main()
