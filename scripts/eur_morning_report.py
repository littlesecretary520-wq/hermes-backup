#!/usr/bin/env python3
"""
eur_morning_report.py — 歐元兌台幣早報（給 Fay Yu）。

每週一至五 07:30 執行，補足歐元早上時段缺口，
搭配 morning_report.py（黃金+美元 07:00）和 forex_save.py（外匯下午報 14:30）。

資料來源：
  - open.er-api.com（免費無 key，USD base）
      EUR/TWD = rates["TWD"] / rates["EUR"]
  - Frankfurter API（https://api.frankfurter.app，EUR/USD 歷史，補足 90 天）
      EUR/TWD = EUR/USD × USD/TWD

功能：
  - 抓取即時 EUR/TWD
  - 從 Frankfurter API 補足 90 天歷史（搭配本地 USD/TWD）
  - 計算 MA5、MA90 均線與趨勢方向
  - 判斷 MA5/MA90 交叉信號
  - 給出進場 / 觀望建議

均線：MA5（5日均價）+ MA90（90日均價）
注意：不自己 call send_telegram，用 cron job deliver: telegram 自動送
"""

import os
import sys
import json
import urllib.request
import datetime
from datetime import date, timedelta

# ── 設定 ──
FOREX_DIR = os.path.expanduser("~/Documents/Forex")
HISTORY_DIR = os.path.join(FOREX_DIR, "history")
EUR_HISTORY_FILE = os.path.join(HISTORY_DIR, "EUR.json")
LIVE_API   = "https://open.er-api.com/v6/latest/USD"
FRANKFURTER_API = "https://api.frankfurter.app"
TODAY = date.today()
TODAY_STR = TODAY.isoformat()
EUR_MA_SHORT = 5
EUR_MA_LONG = 90
EUR_ALERT_LOW = 32.5
EUR_ALERT_HIGH = 35.0


# ──────────────────────────────────────────────
# 資料抓取
# ──────────────────────────────────────────────
def fetch_eur_twd():
    """從 open.er-api.com 抓取即時 EUR/TWD"""
    with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
        data = json.loads(resp.read().decode())
    rates = data["rates"]
    return {
        "date":   TODAY_STR,
        "rate":   round(rates["TWD"] / rates["EUR"], 4),
        "updated": data["time_last_update_utc"],
    }


def fetch_usd_twd_for_date(d: date):
    """從本地歷史找 USD/TWD，找不到就回 None"""
    path = os.path.join(FOREX_DIR, f"{d.isoformat()}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
            return rec.get("rates", {}).get("USD/TWD")
    return None


def bootstrap_eur_history(days=90):
    """
    從 Frankfurter API 補足 EUR/USD 歷史，搭配本地 USD/TWD 算出 EUR/TWD，
    回傳 {date_str: {"EUR/TWD": rate}} 字典（只含尚未存在的日期）。

    抓取 130 個日曆日（確保涵蓋 90 個交易日，扣除週末）。
    """
    end_date = TODAY - timedelta(days=1)   # 昨天截止（今天還在跑）
    # 抓 130 個日曆日，確保覆蓋 90 個交易日（平均 1.44 日/交易日）
    fetch_days = max(days * 2 + 20, 150)  # 150日曆天 ≈ 90交易日
    start_date = end_date - timedelta(days=fetch_days - 1)

    # 分段抓（Frankfurter 單次最多 90 天）
    all_rates = {}  # {date_str: eur_twd}

    # 抓 USD/TWD 即時價作為 today proxy
    try:
        with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
            usd_twd_live = json.loads(resp.read().decode())["rates"]["TWD"]
    except Exception:
        usd_twd_live = None

    # 動態分段：確保覆蓋完整 fetch_days 範圍
    total_span = (end_date - start_date).days
    split_offset = min(89, total_span)
    periods = [
        (start_date, start_date + timedelta(days=split_offset)),
        (start_date + timedelta(days=split_offset) + timedelta(days=1), end_date),
    ]

    for sp_start, sp_end in periods:
        if sp_start > end_date:
            break
        if sp_end > end_date:
            sp_end = end_date

        url = (f"{FRANKFURTER_API}/{sp_start.isoformat()}..{sp_end.isoformat()}"
               f"?from=EUR&to=USD")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            print(f"[WARN] Frankfurter fetch failed for {sp_start}..{sp_end}: {e}", file=sys.stderr)
            continue

        for d_str, rate_dict in data.get("rates", {}).items():
            eur_usd = rate_dict.get("USD")
            if eur_usd is None:
                continue
            d = datetime.date.fromisoformat(d_str)
            # 湊 USD/TWD：優先用本地，否則用 live（即時價），否則跳過
            usd_twd = fetch_usd_twd_for_date(d)
            if usd_twd is None:
                if d == TODAY and usd_twd_live is not None:
                    usd_twd = usd_twd_live
                else:
                    continue
            all_rates[d_str] = {"EUR/TWD": round(eur_usd * usd_twd, 4)}

    return all_rates


def merge_eur_history(bootstrap):
    """將補足的歷史合併進本地 EUR.json，不回傳覆寫過已有日期"""
    if not bootstrap:
        return 0

    if os.path.exists(EUR_HISTORY_FILE):
        with open(EUR_HISTORY_FILE, encoding="utf-8") as f:
            hist = json.load(f)
    else:
        hist = {}
        os.makedirs(HISTORY_DIR, exist_ok=True)

    added = 0
    for d, v in bootstrap.items():
        if d not in hist:
            hist[d] = v
            added += 1

    if added > 0:
        with open(EUR_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=2)
        print(f"[OK] bootstrapped {added} new EUR history entries", file=sys.stderr)

    return added


def load_eur_history(days=90):
    """
    讀取 EUR 歷史：~/Documents/Forex/history/EUR.json
    格式：{"YYYY-MM-DD": {"EUR/TWD": value}, ...}
    """
    if not os.path.exists(EUR_HISTORY_FILE):
        return []

    with open(EUR_HISTORY_FILE, encoding="utf-8") as f:
        raw = json.load(f)

    # 用 150 個日曆日覆蓋窗口（90 交易日 ≈ 150 日曆日）
    cutoff = (TODAY - timedelta(days=150)).isoformat()
    result = []
    for d, v in raw.items():
        if d >= cutoff and isinstance(v, dict) and "EUR/TWD" in v:
            result.append((d, v["EUR/TWD"]))

    result.sort(key=lambda x: x[0])
    return result


def append_eur_history(rate_record):
    """將今日 EUR 寫入本地歷史檔"""
    d = rate_record["date"]
    v = rate_record["rate"]

    if os.path.exists(EUR_HISTORY_FILE):
        with open(EUR_HISTORY_FILE, encoding="utf-8") as f:
            hist = json.load(f)
    else:
        hist = {}

    if d not in hist or "EUR/TWD" not in hist.get(d, {}):
        hist[d] = {"EUR/TWD": v}
        os.makedirs(HISTORY_DIR, exist_ok=True)
        with open(EUR_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=2)


# ──────────────────────────────────────────────
# 均線計算
# ──────────────────────────────────────────────
def calc_ma(records, period):
    if len(records) < period:
        return None
    vals = [r[1] for r in records[-period:]]
    return sum(vals) / period


def ma_direction(records, period):
    if len(records) < period + 2:
        return "—"
    older_vals = [r[1] for r in records[-(period + 2): -(period)]]
    newer_vals = [r[1] for r in records[-period:]]
    older_ma = sum(older_vals) / period
    newer_ma = sum(newer_vals) / period
    diff = newer_ma - older_ma
    if diff > 0.05:
        return "↗ 上升"
    elif diff < -0.05:
        return "↘ 下降"
    return "→ 平穩"


def range_position(rate, records, days=90):
    if len(records) < 10:
        return None, None, None
    recent = [r[1] for r in records[-days:]]
    low = min(recent)
    high = max(recent)
    if high == low:
        return None, low, high
    pos = (rate - low) / (high - low) * 100
    return pos, low, high


def detect_cross(records, ma_short, ma_long):
    if len(records) < ma_long + 5:
        return None
    ma5_vals = []
    ma90_vals = []
    for i in range(ma_long, len(records) + 1):
        ma5 = calc_ma(records[:i], ma_short)
        ma90 = calc_ma(records[:i], ma_long)
        if ma5 is not None and ma90 is not None:
            ma5_vals.append(ma5)
            ma90_vals.append(ma90)
    if len(ma5_vals) < 2 or len(ma90_vals) < 2:
        return None
    if ma5_vals[-1] > ma90_vals[-1] and ma5_vals[-2] <= ma90_vals[-2]:
        return "MA5 上穿 MA90 → 偏多信号"
    if ma5_vals[-1] < ma90_vals[-1] and ma5_vals[-2] >= ma90_vals[-2]:
        return "MA5 下穿 MA90 → 偏空信号"
    return None


def get_suggestion(rate, ma5, ma90, ma5_dir, position):
    if rate < EUR_ALERT_LOW and ma5_dir.startswith("↗"):
        return "🔔 考慮分批進場（低點＋MA5拐頭向上）"
    if rate > EUR_ALERT_HIGH and ma5_dir.startswith("↘"):
        return "⚠️ 考慮分批賣出（高點＋MA5拐頭向下）"
    if ma5 is None or ma90 is None:
        return "➡️ 觀望（均線資料不足）"
    if rate < ma5 and ma5 < ma90:
        if ma5_dir.startswith("↗"):
            return "🔔 留意進場機會（MA5拐頭向上）"
        return "➡️ 觀望（等待MA5方向確認）"
    elif rate > ma5 and ma5 > ma90 and ma5_dir.startswith("↗"):
        return "⚠️ 考慮分批賣出（偏離均線過遠）"
    elif rate > ma90 * 1.03:
        return "📊 分批獲利了結（EUR偏貴）"
    elif rate < ma90 * 0.97:
        return "💎 分批承接（EUR偏低）"
    elif ma5_dir.startswith("↗"):
        return "➡️ MA5上升中，持續觀望"
    elif ma5_dir.startswith("↘"):
        return "➡️ MA5下降中，耐心等待"
    return "➡️ 觀望（MA5走平）"


# ──────────────────────────────────────────────
# 主程式
# ──────────────────────────────────────────────
def main():
    # 1. 抓取今日 EUR/TWD
    try:
        eur_now = fetch_eur_twd()
        print(f"[OK] fetched EUR/TWD = {eur_now['rate']}", file=sys.stderr)
    except Exception as e:
        print(f"[ERROR] 無法抓取 EUR/TWD: {e}", file=sys.stderr)
        sys.exit(1)

    # 2. 寫入本地歷史
    append_eur_history(eur_now)

    # 3. 補足 90 天歷史（從 Frankfurter + 本地 USD/TWD）
    existing = load_eur_history(90)
    if len(existing) < 90:
        print(f"[INFO] EUR history only {len(existing)} days, bootstrapping 90 days...", file=sys.stderr)
        bootstrap = bootstrap_eur_history(90)
        added = merge_eur_history(bootstrap)
        print(f"[OK] bootstrapped {added} new EUR entries", file=sys.stderr)

    # 4. 重新讀取歷史
    history = load_eur_history(90)
    if history:
        print(f"[OK] loaded {len(history)} days EUR history", file=sys.stderr)
    else:
        print("[WARN] no EUR history found", file=sys.stderr)

    rate = eur_now["rate"]
    ma5  = calc_ma(history, EUR_MA_SHORT) if len(history) >= EUR_MA_SHORT else None
    ma90 = calc_ma(history, EUR_MA_LONG)  if len(history) >= EUR_MA_LONG  else None
    ma5_dir = ma_direction(history, EUR_MA_SHORT) if len(history) >= EUR_MA_SHORT + 2 else "—"
    position, range_low, range_high = range_position(rate, history, 90)
    cross = detect_cross(history, EUR_MA_SHORT, EUR_MA_LONG)
    suggestion = get_suggestion(rate, ma5, ma90, ma5_dir, position)

    # 5. 組裝訊息
    lines = []
    lines.append(f"💶 歐元早報｜{TODAY.strftime('%Y/%m/%d')}")
    lines.append("")
    lines.append(f"🏦 即時匯率（open.er-api.com）")
    lines.append(f"  EUR/TWD：{rate}")
    lines.append("")

    if len(history) < EUR_MA_LONG:
        days_needed = EUR_MA_LONG - len(history)
        lines.append(f"> 📊 均線狀態")
        lines.append(f"> ⚠️ 歷史資料不足（僅 {len(history)} 天），MA90 需再 {days_needed} 天")
        lines.append(f"> 暫以 MA5（{EUR_MA_SHORT}日）參考")
        if ma5:
            lines.append(f"> MA5：{ma5:.4f}")
        lines.append(f"> MA5趨勢：{ma5_dir}")
        lines.append("")
        lines.append(f"> 🎯 建議：{suggestion}")
    else:
        lines.append(f"> 📊 均線狀態")
        lines.append(f"> MA{EUR_MA_SHORT}：{ma5:.4f}" if ma5 else f"> MA{EUR_MA_SHORT}：—")
        lines.append(f"> MA{EUR_MA_LONG}：{ma90:.4f}" if ma90 else f"> MA{EUR_MA_LONG}：—")
        lines.append(f"> MA{EUR_MA_SHORT}趨勢：{ma5_dir}")
        if range_low and range_high:
            lines.append(f"> 90日區間：{range_low:.4f} ~ {range_high:.4f}")
            lines.append(f"> 目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
        if cross:
            lines.append(f"> ⚡ {cross}")
        if position is not None:
            if position < 30:
                strength = "🔴 偏弱（低點區）"
            elif position > 70:
                strength = "🟢 偏強（高點區）"
            else:
                strength = "🟡 中性"
            lines.append(f"> 💡 強弱：{strength}")
        lines.append("")
        lines.append(f"> 🎯 進場建議：{suggestion}")

    lines.append("")
    lines.append("⚠️ 僅供參考，不構成投資建議")

    quoted = "\n".join(f"> {line}" if line.strip() else ">" for line in lines)
    print(quoted)


if __name__ == "__main__":
    main()