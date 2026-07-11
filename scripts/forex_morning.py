#!/usr/bin/env python3
"""
forex_morning.py — 美元兌台幣早報。

使用場景：
  每週一至五 07:00 cron 執行，輸出 USD/TWD 早報（含均線狀態與進場建議）。

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    ~/Documents/Forex/YYYY-MM-DD.json → 本地快取（forex_save.py 寫入）
    Yahoo Finance（USDTWD=X，本地檔案空白時 Bootstrap）
  輸出：
    stdout（乾淨早報文字），除錯訊息到 sys.stderr

功能：
  - 台幣匯率低於 29.0 時特別提示
  - MA5 / MA90 均線狀態與趨勢方向
  - 進場 / 離場建議
  - 從 Yahoo Finance 補足本地歷史（本地優先，Yahoo 只補空白）
"""

import os
import sys
import json
import glob
import re
import subprocess
import datetime
from datetime import date, timedelta

# ── 設定 ──
FOREX_DIR = os.path.expanduser("~/Documents/Forex")
MA_SHORT = 5
MA_LONG = 90
ALERT_THRESHOLD = 29.0  # USD/TWD 低於此值特別提示
VOLATILE_THRESHOLD = 0.015  # 1.5% 日波動


def fetch_yahoo_history(days=90):
    """從 Yahoo Finance 抓 USD/TWD 歷史，補足本地檔案"""
    import urllib.request
    end = date.today()
    start = end - timedelta(days=days + 30)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/USDTWD=X"
           f"?interval=1d&range={days + 30}d")

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]

        saved = 0
        for ts, close in zip(timestamps, closes):
            if close is None:
                continue
            d = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).date()
            d_str = d.isoformat()
            path = os.path.join(FOREX_DIR, f"{d_str}.json")
            if os.path.exists(path):
                continue  # 本地已有，保留
            record = {
                "date": d_str,
                "updated": d.strftime("%a, %d %b %Y 00:00:00 +0000"),
                "source": "yahoo-finance (bootstrap)",
                "rates": {"USD/TWD": round(close, 4)}
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            saved += 1

        if saved > 0:
            print(f"[forex] 從Yahoo補足 {saved} 筆歷史", file=sys.stderr)
        return saved
    except Exception as e:
        print(f"[forex] Yahoo歷史下載失敗: {e}", file=sys.stderr)
        return 0


def latest_forex_file():
    """取得最新的匯率檔案（YYYY-MM-DD.json 格式）"""
    files = []
    for f in glob.glob(os.path.join(FOREX_DIR, "*.json")):
        basename = os.path.basename(f)
        if re.match(r'^\d{4}-\d{2}-\d{2}\.json$', basename):
            files.append(f)
    if not files:
        return None
    files.sort()
    with open(files[-1]) as f:
        return json.load(f)


def load_history(days=90):
    """讀取最近 N 天歷史匯率"""
    records = []
    for i in range(days * 2):
        d = (date.today() - timedelta(days=i)).isoformat()
        path = os.path.join(FOREX_DIR, f"{d}.json")
        if os.path.exists(path):
            with open(path) as f:
                rec = json.load(f)
                rate = rec.get("rates", {}).get("USD/TWD")
                if rate:
                    records.append({"date": d, "rate": rate})
        if len(records) >= days:
            break
    records.reverse()
    return records


def calc_ma(records, period):
    """計算指定期 MA"""
    if len(records) < period:
        return None
    vals = [r["rate"] for r in records[-period:]]
    return sum(vals) / period


def ma_direction(records, period):
    """判斷 MA 方向：'up' / 'down' / 'flat'"""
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
    else:
        return "→ 平穩"


def calc_volatility(records):
    """計算日波動率（近5日）"""
    if len(records) < 6:
        return 0
    rates = [r["rate"] for r in records[-5:]]
    changes = [(rates[i] - rates[i - 1]) / rates[i - 1] for i in range(1, len(rates))]
    return max(abs(c) for c in changes) if changes else 0


def range_position(rate, records, days=90):
    """目前在 N 日區間中的位置（%）"""
    if len(records) < days:
        days = len(records)
    if days < 10:
        return None, None, None
    recent = [r["rate"] for r in records[-days:]]
    low = min(recent)
    high = max(recent)
    if high == low:
        return None, low, high
    pos = (rate - low) / (high - low) * 100
    return pos, low, high


def entry_suggestion(rate, ma5, ma_long, ma5_dir, position, alert_triggered):
    """進場建議"""
    if alert_triggered:
        return "💎 進場機會（台幣強勢，低於29）"

    if ma5 is None or ma_long is None:
        return "➡️ 觀望"

    # 判斷邏輯
    if rate < ma5 and ma5 < ma_long:
        # 價格低於MA5，且MA5低於MA90：偏離均線，可能過度悲觀
        if ma5_dir.startswith("↗"):
            return "🔔 留意進場機會（MA5拐頭向上）"
        else:
            return "➡️ 觀望（等待MA5方向確認）"
    elif rate > ma5 and ma5 > ma_long and ma5_dir.startswith("↗"):
        return "⚠️ 考慮分批賣出（偏離均線過遠）"
    elif rate > ma_long * 1.03:
        return "📊 分批獲利了結（USD偏貴）"
    elif rate < ma_long * 0.97:
        return "💎 分批承接（USD偏低）"
    else:
        return "➡️ 持續觀望"


def build_message(record, records):
    """產出早報文字"""
    today = date.today().isoformat()
    rate = record["rates"]["USD/TWD"]
    updated = record.get("updated", "")[:16]

    ma5 = calc_ma(records, MA_SHORT)
    ma_long = calc_ma(records, MA_LONG)
    ma5_dir = ma_direction(records, MA_SHORT)
    volatility = calc_volatility(records)
    position, low, high = range_position(rate, records, 90)

    alert_triggered = rate < ALERT_THRESHOLD
    suggestion = entry_suggestion(rate, ma5, ma_long, ma5_dir, position, alert_triggered)

    # 組訊息
    lines = []
    lines.append(f"💵 美元匯率早報 {today}")
    lines.append("")
    lines.append(f"🏦 台灣銀行（USD/TWD）")
    lines.append(f"   1 USD = {rate:.3f} TWD")
    lines.append("")
    lines.append(f"📊 均線狀態（{MA_SHORT}/{MA_LONG}日）")
    lines.append(f"   MA{MA_SHORT}  {ma5:.3f}" if ma5 else "   MA5   —")
    lines.append(f"   MA{MA_LONG}  {ma_long:.3f}" if ma_long else "   MA90  —")
    lines.append(f"   MA{MA_SHORT} 趨勢：{ma5_dir}")
    if low and high:
        lines.append(f"   90日區間 {low:.3f} ~ {high:.3f}")
        lines.append(f"   目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
    if volatility > VOLATILE_THRESHOLD:
        lines.append(f"   ⚡ 波動加劇（{volatility * 100:.1f}%）")

    lines.append("")
    if alert_triggered:
        lines.append(f"🚨 【特別提示】USD/TWD = {rate:.3f}，低於 {ALERT_THRESHOLD} 關卡！")
        lines.append("   台幣強勢，美元相對便宜，留意分批承接機會")
        lines.append("")
    lines.append(f"🎯 進場建議：{suggestion}")

    return "\n".join(lines)


def main():
    # 1. 補足歷史（本地優先，Yahoo只補空白）
    fetch_yahoo_history(90)

    # 2. 讀取最新資料
    record = latest_forex_file()
    if not record:
        print("⚠️ 找不到匯率資料，請先執行 forex_save.py", file=sys.stderr)
        sys.exit(1)

    # 3. 讀取歷史（90天）
    records = load_history(90)

    # 4. 產出早報
    msg = build_message(record, records)
    print(msg)


if __name__ == "__main__":
    main()