#!/usr/bin/env python3
"""
forex_report.py — 主要外匯（USD/EUR/JPY/NZD）下午報。

每週一至五 14:30 輸出主要貨幣對台幣匯率下午報，格式化為 Markdown blockquote。

使用情境：
  - job_id: 3950efb62407（no_agent 模式）
  - 直接輸出完整報告，採用 > Markdown blockquote（Telegram 原生支援）

資料來源：open.er-api.com（免費無 key，USD base）
    - USD/TWD：rates["TWD"]
    - EUR/TWD：rates["TWD"] / rates["EUR"]
    - JPY/TWD：rates["TWD"] / rates["JPY"]
    - NZD/TWD：rates["TWD"] / rates["NZD"]

功能：
  - 抓取即時匯率
  - 計算 MA5、MA20 均線與趨勢方向
  - 給出進場 / 觀望建議
  - 台灣國定假日守衛（行政院人事行政總處 JSON）

輸出格式：stdout，Markdown blockquote（> 開頭），Telegram 友好
注意：不自己 call send_telegram，用 cron job deliver: telegram 自動送
"""

import os
import sys
import json
import glob
import urllib.request
from datetime import date, timedelta

# ── 設定 ──
FOREX_DIR  = os.path.expanduser("~/Documents/Forex")
API_URL    = "https://open.er-api.com/v6/latest/USD"
MA_SHORT   = 5
MA_LONG    = 20


def is_holiday() -> tuple[bool, str]:
    """檢查今日是否為台灣國定假日。回傳 (是否假日, 假日名稱)。"""
    today = date.today()
    year  = today.year
    path  = os.path.expanduser(f"~/Documents/Holidays/{year}-holidays.json")

    try:
        if not os.path.exists(path):
            return False, ""
        with open(path, encoding="utf-8") as f:
            holidays = json.load(f)
        for item in holidays:
            if item.get("date") == today.isoformat():
                return True, item.get("nameChinese", item.get("name", ""))
    except Exception:
        pass
    return False, ""


def fetch_forex():
    """從 open.er-api.com 抓取 USD base 的匯率資料。"""
    with urllib.request.urlopen(API_URL, timeout=10) as resp:
        data = json.loads(resp.read().decode())
    rates = data["rates"]
    usd_twd = rates["TWD"]
    return {
        "date": date.today().isoformat(),
        "rates": {
            "USD/TWD": round(usd_twd, 3),
            "EUR/TWD": round(usd_twd / rates["EUR"], 3),
            "JPY/TWD": round(usd_twd / rates["JPY"], 4),
            "NZD/TWD": round(usd_twd / rates["NZD"], 3),
        }
    }


def save_forex(record: dict):
    os.makedirs(FOREX_DIR, exist_ok=True)
    path = os.path.join(FOREX_DIR, f"{record['date']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)


def load_forex(d: str):
    path = os.path.join(FOREX_DIR, f"{d}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def load_history(currency: str, days=90):
    """讀取指定幣別近 N 天歷史匯率。USD 從主目錄，EUR/JPY/NZD 從 history/。"""
    result = []
    if currency == "USD":
        for i in range(days):
            d = (date.today() - timedelta(days=i)).isoformat()
            rec = load_forex(d)
            if rec and "USD/TWD" in rec.get("rates", {}):
                result.append({"date": d, "rate": rec["rates"]["USD/TWD"]})
    else:
        history_dir = os.path.join(FOREX_DIR, "history")
        hist_path = os.path.join(history_dir, f"{currency}.json")
        if os.path.exists(hist_path):
            cutoff = (date.today() - timedelta(days=days)).isoformat()
            with open(hist_path, encoding="utf-8") as f:
                hist_data = json.load(f)
            for d, v in hist_data.items():
                if d >= cutoff:
                    key = f"{currency}/TWD"
                    if key in v:
                        result.append({"date": d, "rate": v[key]})
    result.sort(key=lambda x: x["date"])
    return result


def calc_ma(records, period):
    if len(records) < period:
        return None
    return sum(r["rate"] for r in records[-period:]) / period


def ma_direction(records, period):
    if len(records) < period + 2:
        return "—"
    vals = [r["rate"] for r in records[-(period + 2):]]
    older = sum(vals[:period]) / period
    newer = sum(vals[2:]) / period
    diff = newer - older
    if diff > 0.05:
        return "↗ 上升"
    elif diff < -0.05:
        return "↘ 下降"
    return "→ 平穩"


def forex_suggestion(rate, ma5, ma_long, ma5_dir, currency="USD"):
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


def cleanup_old():
    """刪除 365 天前過期檔案。"""
    cutoff = (date.today() - timedelta(days=365)).isoformat()
    for filepath in glob.glob(os.path.join(FOREX_DIR, "*.json")):
        filename = os.path.basename(filepath)
        date_str = filename.replace(".json", "")
        if date_str < cutoff:
            os.remove(filepath)


def main():
    # ── 1. 假日守衛 ──
    holiday, holiday_name = is_holiday()
    if holiday:
        print(f"⏸️ 今日為國定假日「{holiday_name}」，略過本任務。")
        return

    # ── 2. 抓取匯率 ──
    record = fetch_forex()
    save_forex(record)

    # ── 3. 清理過期 ──
    cleanup_old()

    # ── 4. 格式化報告 ──
    today_str = date.today().strftime("%Y/%m/%d")

    lines = []
    lines.append(f"🌍 主要外匯下午報｜{today_str}")
    lines.append("")

    currency_meta = [
        ("USD", "USD/TWD", "💵", "美元"),
        ("EUR", "EUR/TWD", "💶", "歐元"),
        ("JPY", "JPY/TWD", "💴", "日圓"),
        ("NZD", "NZD/TWD", "💵", "紐元"),
    ]

    for cur, key, emoji, name in currency_meta:
        rate = record["rates"][key]
        recs = load_history(cur, 90)
        ma5     = calc_ma(recs, MA_SHORT) if len(recs) >= MA_SHORT else None
        ma_long = calc_ma(recs, MA_LONG) if len(recs) >= MA_LONG else None
        ma5_dir = ma_direction(recs, MA_SHORT) if len(recs) >= MA_SHORT + 2 else "—"
        suggestion = forex_suggestion(rate, ma5, ma_long, ma5_dir, cur)
        comp = ">" if rate > ma_long else "<" if rate < ma_long else "="
        strength = f"{name}偏{'強' if comp == '>' else '弱' if comp == '<' else '中性'}"

        lines.append(f"{emoji} {key}：{rate}")
        lines.append(f"> MA5：{round(ma5, 4) if ma5 else '—'}")
        lines.append(f"> MA20：{round(ma_long, 4) if ma_long else '—'}")
        lines.append(f"> MA5趨勢：{ma5_dir}")
        lines.append(f"> 建議：{suggestion}")
        lines.append(f"> 強弱：{key}（{rate}）{comp} MA20（{round(ma_long, 4) if ma_long else '—'}）→ {strength}")
        lines.append("")

    lines.append("⚠️ 僅供參考，不構成投資建議")

    print("\n".join(lines))


if __name__ == "__main__":
    main()
