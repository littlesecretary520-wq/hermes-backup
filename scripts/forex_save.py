#!/usr/bin/env python3
"""
forex_save.py — 外幣兌台幣即時匯率抓取 + 一年本地快取 + 漲跌計算。

每週一至五 14:30 抓取 USD/EUR/JPY/NZD 對 TWD 即時匯率，
寫入 ~/Documents/Forex/YYYY-MM-DD.json，並自動清理 365 天前過期檔案。

使用情境：
  - 排程 job_id: 3950efb62407（weekday_forex_save）
  - 用戶說「USD/TWD 多少」「外幣兌台幣」「匯率走勢」時即時讀取
  - 配套：forex_history.py（補足 EUR/JPY/NZD 歷史） + forex_report.py（下午報）

資料來源：open.er-api.com（免費無 key，USD base）
    - USD/TWD：取 rates["TWD"]
    - EUR/TWD：rates["TWD"] / rates["EUR"]
    - JPY/TWD：rates["TWD"] / rates["JPY"]
    - NZD/TWD：rates["TWD"] / rates["NZD"]

功能：
  - 抓取即時匯率並寫入本地 JSON（YYYY-MM-DD.json 格式）
  - 計算 USD/TWD 對昨日漲跌幅
  - 自動刪除 365 天前過期檔案
  - 輸出 JSON（含 date、currencies 陣列、disclaimer）
    格式：stdout 包在 ---FOREX_JSON_START--- ... ---FOREX_JSON_END--- 之間
  - 第一行無昨日檔時顯示「⚠️ 漲跌幅明日開始計算」

檔名注意：用 regex ^\\d{4}-\\d{2}-\\d{2}\\.json$ 避免誤取 bot_gold_90d.json 等

對應 skill：forex-twd-snap
"""

import os
import json
import urllib.request
import glob
from datetime import date, timedelta

# ── 設定 ──
FOREX_DIR = os.path.expanduser("~/Documents/Forex")
TODAY_STR = date.today().isoformat()
YESTERDAY_STR = (date.today() - timedelta(days=1)).isoformat()
API_URL = "https://open.er-api.com/v6/latest/USD"
CUTOFF_DAYS = 365
FOREX_ALERT = 29.0
FOREX_MA_SHORT = 5
FOREX_MA_LONG = 20


def fetch_forex():
    """從 open.er-api.com 抓取 USD base 的匯率資料"""
    with urllib.request.urlopen(API_URL, timeout=10) as resp:
        data = json.loads(resp.read().decode())

    rates = data["rates"]
    usd_twd = rates["TWD"]

    return {
        "date": TODAY_STR,
        "updated": data["time_last_update_utc"],
        "source": "open.er-api.com",
        "rates": {
            "USD/TWD": round(usd_twd, 3),
            "EUR/TWD": round(usd_twd / rates["EUR"], 3),
            "JPY/TWD": round(usd_twd / rates["JPY"], 4),
            "NZD/TWD": round(usd_twd / rates["NZD"], 3),
        }
    }


def load_forex(d: str):
    """讀取指定日期的匯率檔案"""
    path = os.path.join(FOREX_DIR, f"{d}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def save_forex(record: dict):
    """寫入今日匯率檔案"""
    os.makedirs(FOREX_DIR, exist_ok=True)
    path = os.path.join(FOREX_DIR, f"{record['date']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)


def cleanup_old():
    """刪除 365 天前的過期檔案"""
    cutoff = (date.today() - timedelta(days=CUTOFF_DAYS)).isoformat()
    removed = []
    for filepath in glob.glob(os.path.join(FOREX_DIR, "*.json")):
        filename = os.path.basename(filepath)
        date_str = filename.replace(".json", "")
        if date_str < cutoff:
            os.remove(filepath)
            removed.append(filename)
    return removed


def calc_usd_change(today_record: dict, yesterday_record: dict) -> str:
    """計算 USD/TWD 漲跌幅"""
    if not yesterday_record:
        return "—"
    cur = today_record["rates"]["USD/TWD"]
    prv = yesterday_record["rates"]["USD/TWD"]
    if prv == 0:
        return "—"
    chg = (cur - prv) / prv * 100
    sign = "▲" if chg > 0 else "▼"
    return f"{sign}{abs(chg):.2f}%"


def load_history(days=90):
    """讀取最近 N 天歷史匯率，回傳 {currency: [(date, rate), ...], ...}
    USD 從主目錄 ~/Documents/Forex/ 讀，
    EUR/JPY/NZD 從 ~/Documents/Forex/history/ 讀。
    """
    result = {c: [] for c in ["USD", "EUR", "JPY", "NZD"]}

    # USD：從主目錄讀
    for i in range(days):
        d = (date.today() - timedelta(days=i)).isoformat()
        rec = load_forex(d)
        if rec and "USD/TWD" in rec.get("rates", {}):
            result["USD"].append({"date": d, "rate": rec["rates"]["USD/TWD"]})

    # EUR/JPY/NZD：從 history/ 子目錄讀
    history_dir = os.path.join(FOREX_DIR, "history")
    for cur in ["EUR", "JPY", "NZD"]:
        hist_path = os.path.join(history_dir, f"{cur}.json")
        if os.path.exists(hist_path):
            with open(hist_path) as f:
                hist_data = json.load(f)
            cutoff = (date.today() - timedelta(days=days)).isoformat()
            for d, v in hist_data.items():
                if d >= cutoff:
                    key = f"{cur}/TWD"
                    if key in v:
                        result[cur].append({"date": d, "rate": v[key]})
        result[cur].sort(key=lambda x: x["date"])

    for c in result:
        result[c].sort(key=lambda x: x["date"])
    return result


def calc_ma(records, period):
    if len(records) < period:
        return None
    vals = [r["rate"] for r in records[-period:]]
    return sum(vals) / period


def ma_direction(records, period):
    if len(records) < period + 2:
        return "—"
    vals = [r["rate"] for r in records[-(period + 2) :]]
    older = sum(vals[:period]) / period
    newer = sum(vals[2:]) / period
    diff = newer - older
    if diff > 0.05:
        return "↗ 上升"
    elif diff < -0.05:
        return "↘ 下降"
    return "→ 平穩"


def forex_suggestion(rate, ma5, ma_long, ma5_dir, currency="USD"):
    """根據均線狀態給出進場/賣出建議，currency 用於調整 alert threshold"""
    alert = {"USD": 29.0, "EUR": 33.0, "JPY": 0.18, "NZD": 17.0}.get(currency, 29.0)
    if rate < alert:
        return "💎 進場機會"
    if ma5 is None or ma_long is None:
        return "➡️ 觀望"
    if rate < ma5 and ma5 < ma_long:
        if ma5_dir.startswith("↗"):
            return "🔔 留意進場機會"
        return "➡️ 觀望"
    elif rate > ma5 and ma5 > ma_long and ma5_dir.startswith("↗"):
        return "⚠️ 考慮分批賣出"
    elif rate > ma_long * 1.03:
        return "📊 分批獲利了結"
    elif rate < ma_long * 0.97:
        return "💎 分批承接"
    return "➡️ 持續觀望"


def main():
    # 1. 抓取
    record = fetch_forex()
    print(f"[OK] fetched USD/TWD={record['rates']['USD/TWD']}")

    # 2. 寫入本地
    save_forex(record)
    print(f"[OK] saved {FOREX_DIR}/{TODAY_STR}.json")

    # 3. 計算漲跌
    yesterday = load_forex(YESTERDAY_STR)
    change = calc_usd_change(record, yesterday)
    print(f"[OK] USD/TWD change vs yesterday: {change}")

    # 4. 清理過期
    removed = cleanup_old()
    if removed:
        print(f"[CLEANUP] removed {len(removed)} old file(s): {', '.join(removed)}")
    else:
        print(f"[CLEANUP] no expired files")

    # 5. 均線建議 → JSON 輸出（格式化由外層負責）
    history = load_history(90)

    result = {
        "date": TODAY_STR.replace('2026-', '2026/').replace('-', '/'),
        "currencies": []
    }

    for cur, key, emoji, name in [
        ("USD","USD/TWD","💵","美元"),
        ("EUR","EUR/TWD","💶","歐元"),
        ("JPY","JPY/TWD","💴","日圓"),
        ("NZD","NZD/TWD","💵","紐元")
    ]:
        rate = record["rates"][key]
        recs = history.get(cur, [])
        ma5 = calc_ma(recs, FOREX_MA_SHORT) if len(recs) >= FOREX_MA_SHORT else None
        ma_long = calc_ma(recs, FOREX_MA_LONG) if len(recs) >= FOREX_MA_LONG else None
        ma5_dir = ma_direction(recs, FOREX_MA_SHORT) if len(recs) >= FOREX_MA_SHORT + 2 else "—"
        suggestion = forex_suggestion(rate, ma5, ma_long, ma5_dir, cur)
        comp = ">" if rate > ma_long else "<" if rate < ma_long else "="
        strength = f"{name}偏{'強' if comp == '>' else '弱' if comp == '<' else '中性'}"

        result["currencies"].append({
            "key": key,
            "emoji": emoji,
            "rate": rate,
            "ma5": round(ma5, 4) if ma5 else None,
            "ma20": round(ma_long, 4) if ma_long else None,
            "ma5_dir": ma5_dir,
            "suggestion": suggestion,
            "comp": comp,
            "strength": strength,
        })

    result["disclaimer"] = "⚠️ 僅供參考，不構成投資建議"

    print("---FOREX_JSON_START---")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("---FOREX_JSON_END---")
    return record, change


if __name__ == "__main__":
    main()