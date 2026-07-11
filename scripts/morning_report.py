#!/usr/bin/env python3
"""
morning_report.py — 黃金＋美元＋歐元＋紐元 四合一早報（給 Fay Yu）。

使用場景：
- 排程 07:00 weekday（fayprofile，job_id: e319b0e57898）
- 配套：forex_save.py（14:30 外匯下午報）

資料源：
- 黃金：Yahoo Finance GC=F（國際現貨金價，USD/oz）
- 美元：open.er-api.com + Yahoo Finance 補足歷史
- 歐元：open.er-api.com 即時 + Frankfurter API 補足歷史
- 紐元：open.er-api.com 即時 + Frankfurter API 補足歷史

均線：MA5 + MA90
⚠️ 不自己 call send_telegram → 用 cron job deliver: telegram 自動送
"""

import os
import sys
import json
import glob
import re
import subprocess
import urllib.request
import datetime
from datetime import date, timedelta

# ── 日期 ──
def get_today():
    return date.today()

def get_prev_business_day():
    d = date.today()
    for _ in range(7):
        d -= timedelta(days=1)
        if d.weekday() < 5:
            return d
    return d

TODAY = get_today()
PREV_BD = get_prev_business_day()
TODAY_STR = TODAY.isoformat()

# ── 目錄 ──
GOLD_DIR    = os.path.expanduser("~/Documents/Forex")
GOLD_CACHE_DIR  = os.path.join(GOLD_DIR, "gold_cache")
GOLD_HIST_FILE  = os.path.join(GOLD_CACHE_DIR, "gold_halfyear.json")
FOREX_DIR   = os.path.expanduser("~/Documents/Forex")
HISTORY_DIR = os.path.join(FOREX_DIR, "history")
EUR_HIST    = os.path.join(HISTORY_DIR, "EUR.json")
NZD_HIST    = os.path.join(HISTORY_DIR, "NZD.json")

LIVE_API      = "https://open.er-api.com/v6/latest/USD"
FRANKFURTER   = "https://api.frankfurter.app"

# ── 均線週期 ──
MA_SHORT = 5
MA_LONG  = 90

# ── 黃金參數 ──
GOLD_VOL_THRESH = 0.03

# ── 外幣 alert threshold ──
USD_ALERT = 29.0
EUR_ALERT_LOW  = 32.5
EUR_ALERT_HIGH = 35.0
NZD_ALERT_LOW  = 17.5
NZD_ALERT_HIGH = 19.0


# ══════════════════════════════════════════════
#  黃金分析
# ══════════════════════════════════════════════
def load_gold_history():
    if not os.path.exists(GOLD_HIST_FILE):
        return []
    with open(GOLD_HIST_FILE) as f:
        data = json.load(f)
    data.sort(key=lambda x: x["date"])
    return data

def is_cache_stale(history, max_age_days=2):
    if not history:
        return True
    last_dt = datetime.datetime.strptime(history[-1]["date"], "%Y-%m-%d").date()
    return (TODAY - last_dt).days >= max_age_days

def refresh_gold_cache():
    now = datetime.datetime.now()
    year, month = now.year, now.month

    def fetch_month(y, m):
        cmd = [
            "curl", "-s", "-X", "POST",
            "https://rate.bot.com.tw/gold/chart",
            "-H", "Content-Type: application/x-www-form-urlencoded",
            "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "-H", "Referer: https://rate.bot.com.tw/gold/passbook",
            "-d", f"year={y}&month={m:02d}&currency=USD&search_range=half"
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        html = result.stdout
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL | re.IGNORECASE)
        data = []
        for row in rows[1:]:
            cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.DOTALL | re.IGNORECASE)
            if cells and len(cells) >= 5:
                date_str = re.sub(r"<[^>]+>", "", cells[0]).strip()
                buy  = re.sub(r"<[^>]+>", "", cells[3]).strip()
                sell = re.sub(r"<[^>]+>", "", cells[4]).strip()
                if "找不到" in date_str or not buy:
                    continue
                try:
                    data.append({
                        "date": date_str.replace("/", "-"),
                        "buy":  float(buy),
                        "sell": float(sell),
                        "mid":  (float(buy) + float(sell)) / 2
                    })
                except:
                    continue
        return data

    data = fetch_month(year, month)
    pm = 12 if month == 1 else month - 1
    py = year - 1 if month == 1 else year
    data.extend(fetch_month(py, pm))
    if data:
        data.sort(key=lambda x: x["date"])
        os.makedirs(GOLD_CACHE_DIR, exist_ok=True)
        with open(GOLD_HIST_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    return data

def calc_ma(vals, period):
    if len(vals) < period:
        return None
    return sum(vals[-period:]) / period

def gold_ma_trend(history, period):
    if len(history) < period + 3:
        return "→"
    older = calc_ma([h["mid"] for h in history[:-(period + 3)]], period)
    newer = calc_ma([h["mid"] for h in history[-period:]], period)
    if older is None or newer is None:
        return "→"
    diff = newer - older
    if diff > 10:
        return "↗"
    elif diff < -10:
        return "↘"
    return "→"

def gold_vol(history):
    if len(history) < 6:
        return False
    mids = [h["mid"] for h in history[-5:]]
    changes = [(mids[i] - mids[i-1]) / mids[i-1] for i in range(1, len(mids))]
    return any(abs(c) > GOLD_VOL_THRESH for c in changes)

def gold_cross(history):
    if len(history) < MA_LONG + 5:
        return None
    mids = [h["mid"] for h in history]
    ma5_vals, ma90_vals = [], []
    for i in range(MA_LONG, len(mids) + 1):
        ma5  = calc_ma(mids[:i], MA_SHORT)
        ma90 = calc_ma(mids[:i], MA_LONG)
        if ma5 is not None and ma90 is not None:
            ma5_vals.append(ma5)
            ma90_vals.append(ma90)
    if len(ma5_vals) < 2 or len(ma90_vals) < 2:
        return None
    if ma5_vals[-1] > ma90_vals[-1] and ma5_vals[-2] <= ma90_vals[-2]:
        return "MA5上穿MA90 → 偏多"
    if ma5_vals[-1] < ma90_vals[-1] and ma5_vals[-2] >= ma90_vals[-2]:
        return "MA5下穿MA90 → 偏空"
    return None

def gold_suggestion(price, ma5, ma5_trend, half_low, half_high):
    if price < half_low * 1.02 and ma5_trend == "↗":
        return "🔔 考慮分批進場（接近底部＋MA5拐頭）"
    if price > half_high * 0.98 and ma5_trend == "↘":
        return "⚠️ 考慮分批賣出（接近高點＋MA5拐頭）"
    if ma5 and price < ma5 * 0.97:
        return "💎 低於MA5 5%，留意進場機會"
    if ma5 and price > ma5 * 1.03:
        return "⚠️ 高於MA5 3%，留意獲利了結"
    if ma5_trend == "↗":
        return "➡️ MA5上升中，持續觀望"
    if ma5_trend == "↘":
        return "➡️ MA5下降中，耐心等待"
    return "➡️ 觀望（MA5走平）"

def fetch_gold_live():
    """從 Yahoo Finance 取 GC=F 現貨金價（USD/oz）+ 6個月薪族自治史"""
    import time

    # 即時報價：取 GC=F 最新收盤
    url_live = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1d&range=2d"
    try:
        req = urllib.request.Request(url_live, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            d = json.loads(resp.read().decode())
        result = d["chart"]["result"][0]
        ts_list = result["timestamp"]
        closes  = result["indicators"]["quote"][0]["close"]
        # 找到最新一筆有效收盤
        live_price = None
        live_ts    = None
        for i in range(len(ts_list)-1, -1, -1):
            if closes[i] is not None:
                live_price = closes[i]
                live_ts    = ts_list[i]
                break
        # 若最新收盤是今天以前的（市場已收盤），視為今日參考價
        market_close_dt = datetime.datetime.fromtimestamp(live_ts, tz=datetime.timezone.utc) if live_ts else None
    except Exception as e:
        print(f"[WARN] GC=F live fetch failed: {e}", file=sys.stderr)
        live_price = None
        market_close_dt = None

    # 6個月歷史（用於均線計算）
    url_hist = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1d&range=6mo"
    hist = []
    try:
        req = urllib.request.Request(url_hist, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            d = json.loads(resp.read().decode())
        result = d["chart"]["result"][0]
        for ts, close in zip(result["timestamp"], result["indicators"]["quote"][0]["close"]):
            if close is None:
                continue
            dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
            # 只取工作日資料（GC=F 交易日 = 美股交易日）
            if dt.weekday() < 5:
                hist.append({"date": dt.strftime("%Y-%m-%d"), "usd_oz": round(close, 2)})
    except Exception as e:
        print(f"[WARN] GC=F history fetch failed: {e}", file=sys.stderr)

    return live_price, live_ts, hist, market_close_dt

def gold_block():
    """國際現貨金價（Yahoo Finance GC=F），USD/oz + TWD/台兩 雙價顯示"""
    live_price, live_ts, hist, market_close_dt = fetch_gold_live()

    if not hist:
        return "⚠️ 無法取得黃金歷史資料"

    # 歷史排序（通常已排序，但確保一下）
    hist.sort(key=lambda x: x["date"])

    # 最新參考價：優先用 live，若 fetch 失敗則用歷史最後筆
    if live_price:
        # live price 是最近一筆收盤，可能屬於今天或昨天
        ref_usd = live_price
        if market_close_dt:
            ref_date = market_close_dt.strftime("%Y-%m-%d")
        else:
            ref_date = TODAY_STR
    else:
        ref_usd = hist[-1]["usd_oz"]
        ref_date = hist[-1]["date"]

    # MA 計算（USD/oz）
    mids = [h["usd_oz"] for h in hist]
    ma5  = calc_ma(mids, MA_SHORT) if len(mids) >= MA_SHORT else None
    ma90 = calc_ma(mids, MA_LONG)  if len(mids) >= MA_LONG  else None
    ma5_trend  = gold_ma_trend_usd(hist, MA_SHORT)
    cross      = gold_cross_usd(hist)
    half_high  = max(mids)
    half_low   = min(mids)
    position   = (ref_usd - half_low) / (half_high - half_low) * 100 if half_high > half_low else 50
    suggestion  = gold_suggestion(ref_usd, ma5, ma5_trend, half_low, half_high)

    trend_text = {"↗": "↗ 上升", "→": "→持平", "↘": "↘ 下降"}.get(ma5_trend, "")
    strength   = "🔴 偏弱（低點區）" if position < 30 else "🟢 偏強（高點區）" if position > 70 else "🟡 中性"
    vol        = gold_vol_usd(hist)

    lines = []
    lines.append(f"🌟 黃金早報 {TODAY_STR}（資料日期：{TODAY_STR}）")
    lines.append("")
    lines.append(f"🌐 Yahoo Finance GC=F（國際現貨金價）")
    lines.append(f"   USD/oz（即時報價）：${ref_usd:,.2f}")
    lines.append("")
    lines.append("> 📊 均線狀態")
    ma5_disp  = f"${ma5:,.2f}" if ma5  else "N/A"
    ma90_disp = f"${ma90:,.2f}" if ma90 else "N/A"
    lines.append(f"> MA{MA_SHORT} {ma5_disp} / MA{MA_LONG} {ma90_disp}  (USD/oz)")
    lines.append(f"> MA{MA_SHORT}趨勢：{trend_text}")
    lines.append(f"> 半年區間 ${half_low:,.2f} ~ ${half_high:,.2f}  (USD/oz)")
    lines.append(f"> 目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
    if vol:
        lines.append("> ⚡ 大幅波動（>3%）")
    if cross:
        lines.append(f"> ⚡ {cross}")
    lines.append(f"> 💡 強弱：{strength}")
    lines.append("")
    lines.append(f"> 🎯 進場建議：{suggestion}")
    return "\n".join(lines)

# ── 黃金 helper（針對 USD/oz 歷史）──
def gold_ma_trend_usd(hist, period):
    if len(hist) < period + 3:
        return "→"
    older_vals = [h["usd_oz"] for h in hist[:-(period + 3)]]
    newer_vals = [h["usd_oz"] for h in hist[-period:]]
    older = calc_ma(older_vals, period) if len(older_vals) >= period else None
    newer = calc_ma(newer_vals, period) if len(newer_vals) >= period else None
    if older is None or newer is None:
        return "→"
    diff = newer - older
    if diff > 10:
        return "↗"
    elif diff < -10:
        return "↘"
    return "→"

def gold_vol_usd(hist):
    if len(hist) < 6:
        return False
    prices = [h["usd_oz"] for h in hist[-5:]]
    changes = [(prices[i] - prices[i-1]) / prices[i-1] for i in range(1, len(prices))]
    return any(abs(c) > GOLD_VOL_THRESH for c in changes)

def gold_cross_usd(hist):
    if len(hist) < MA_LONG + 5:
        return None
    mids = [h["usd_oz"] for h in hist]
    ma5_vals, ma90_vals = [], []
    for i in range(MA_LONG, len(mids) + 1):
        ma5  = calc_ma(mids[:i], MA_SHORT)
        ma90 = calc_ma(mids[:i], MA_LONG)
        if ma5 is not None and ma90 is not None:
            ma5_vals.append(ma5)
            ma90_vals.append(ma90)
    if len(ma5_vals) < 2 or len(ma90_vals) < 2:
        return None
    if ma5_vals[-1] > ma90_vals[-1] and ma5_vals[-2] <= ma90_vals[-2]:
        return "MA5上穿MA90 → 偏多"
    if ma5_vals[-1] < ma90_vals[-1] and ma5_vals[-2] >= ma90_vals[-2]:
        return "MA5下穿MA90 → 偏空"
    return None

def gold_suggestion(ref_usd, ma5, ma5_trend, half_low, half_high):
    if ref_usd < half_low * 1.02 and ma5_trend == "↗":
        return "🔔 考慮分批進場（接近底部＋MA5拐頭）"
    if ref_usd > half_high * 0.98 and ma5_trend == "↘":
        return "⚠️ 考慮分批賣出（接近高點＋MA5拐頭）"
    if ma5 and ref_usd < ma5 * 0.97:
        return "💎 低於MA5 5%，留意進場機會"
    if ma5 and ref_usd > ma5 * 1.03:
        return "⚠️ 高於MA5 3%，留意獲利了結"
    if ma5_trend == "↗":
        return "➡️ MA5上升中，持續觀望"
    if ma5_trend == "↘":
        return "➡️ MA5下降中，耐心等待"
    return "➡️ 觀望（MA5走平）"



# ══════════════════════════════════════════════
#  美元分析（援用現有邏輯）
# ══════════════════════════════════════════════
def load_usd_twd_file(d):
    path = os.path.join(FOREX_DIR, f"{d.isoformat()}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
            return rec.get("rates", {}).get("USD/TWD")
    return None

def fetch_yahoo_history(days=90):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/USDTWD=X"
           f"?interval=1d&range={days + 30}d")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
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
                continue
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
            print(f"[forex] Yahoo補足 {saved} 筆USD歷史", file=sys.stderr)
    except Exception as e:
        print(f"[forex] Yahoo歷史下載失敗: {e}", file=sys.stderr)

def latest_usd_file():
    """直接取前一工作日（PREV_BD）的匯率檔案。

    若 forex_save.py 當日未執行（台灣假日），則往前找最後有效交易日，
    確保只使用台灣銀行14:30的牌告價。
    """
    # 直接開前一工作日檔案
    prev_path = os.path.join(FOREX_DIR, f"{PREV_BD.isoformat()}.json")
    if os.path.exists(prev_path):
        with open(prev_path, encoding="utf-8") as fp:
            rec = json.load(fp)
        if rec.get("source") != "yahoo-finance (bootstrap)":
            return rec

    # 若前一工作日是 Yahoo bootstrap 填補的，往前找最後一個有效交易日
    files = []
    for f in glob.glob(os.path.join(FOREX_DIR, "*.json")):
        if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", os.path.basename(f)):
            files.append(f)
    files.sort()
    for f in reversed(files):
        with open(f, encoding="utf-8") as fp:
            rec = json.load(fp)
        if rec.get("date") == TODAY_STR:
            continue
        if rec.get("source") == "yahoo-finance (bootstrap)":
            continue
        return rec
    return None

def load_usd_history(days=150):
    records = []
    for i in range(days * 2):
        d = (TODAY - timedelta(days=i)).isoformat()
        rate = load_usd_twd_file(datetime.date.fromisoformat(d))
        if rate:
            records.append({"date": d, "rate": rate})
        if len(records) >= days:
            break
    records.reverse()
    return records

def forex_ma_dir(records, period):
    if len(records) < period + 2:
        return "—"
    older_vals = [r["rate"] for r in records[-(period + 2): -(period)]]
    newer_vals = [r["rate"] for r in records[-period:]]
    older = sum(older_vals) / period
    newer = sum(newer_vals) / period
    diff = newer - older
    if diff > 0.05:
        return "↗ 上升"
    elif diff < -0.05:
        return "↘ 下降"
    return "→ 平穩"

def range_pos(rate, records, days=150):
    if len(records) < 10:
        return None, None, None
    recent = [r["rate"] for r in records[-days:]] if len(records) >= days else [r["rate"] for r in records]
    low, high = min(recent), max(recent)
    if high == low:
        return None, low, high
    return (rate - low) / (high - low) * 100, low, high

def usd_suggestion(rate, ma5, ma90, ma5_dir, position):
    if rate < USD_ALERT:
        return "💎 進場機會（台幣強勢，低於29）"
    if ma5 is None or ma90 is None:
        return "➡️ 觀望"
    if rate < ma5 and ma5 < ma90:
        if ma5_dir.startswith("↗"):
            return "🔔 留意進場機會（MA5拐頭向上）"
        return "➡️ 觀望（等待MA5方向確認）"
    elif rate > ma5 and ma5 > ma90 and ma5_dir.startswith("↗"):
        return "⚠️ 考慮分批賣出（偏離均線過遠）"
    elif rate > ma90 * 1.03:
        return "📊 分批獲利了結（USD偏貴）"
    elif rate < ma90 * 0.97:
        return "💎 分批承接（USD偏低）"
    return "➡️ 持續觀望"

def usd_block():
    fetch_yahoo_history(150)
    record = latest_usd_file()
    if not record:
        return "⚠️ 找不到美元匯率資料"

    record_date = record.get("date", "")
    records = load_usd_history(150)
    rate = record["rates"]["USD/TWD"]
    ma5  = calc_ma([r["rate"] for r in records], MA_SHORT) if len(records) >= MA_SHORT else None
    ma90 = calc_ma([r["rate"] for r in records], MA_LONG)  if len(records) >= MA_LONG  else None
    ma5_dir  = forex_ma_dir(records, MA_SHORT)
    position, low, high = range_pos(rate, records, 150)
    suggestion = usd_suggestion(rate, ma5, ma90, ma5_dir, position)
    strength = "🔴 偏弱（低點區）" if position and position < 30 else "🟢 偏強（高點區）" if position and position > 70 else "🟡 中性"

    lines = []
    # 即時 fetch USD/TWD
    try:
        with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        rate = round(data["rates"]["TWD"], 3)
        updated_utc = data["time_last_update_utc"]
    except Exception:
        rate = None

    lines.append(f"💵 美元匯率早報 {TODAY_STR}（資料日期：{TODAY_STR}）")
    lines.append("")
    lines.append(f"📡 牌告匯率（open.er-api.com） USD/TWD：{rate}")
    lines.append("> 📊 均線狀態")
    lines.append(f"> MA{MA_SHORT} {ma5:.3f} / MA{MA_LONG} {ma90:.3f}" if ma5 and ma90 else "> 均線資料不足")
    lines.append(f"> MA{MA_SHORT}趨勢：{ma5_dir}")
    if low and high:
        lines.append(f"> 90日區間 {low:.3f} ~ {high:.3f}")
        lines.append(f"> 目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
    if rate < USD_ALERT:
        lines.append("")
        lines.append(f"> 🚨 【特別提示】USD/TWD = {rate:.3f}，低於 {USD_ALERT} 關卡！")
        lines.append("> 台幣強勢，美元相對便宜，留意分批承接機會")
    lines.append(f"> 💡 強弱：{strength}")
    lines.append("")
    lines.append(f"> 🎯 進場建議：{suggestion}")
    return "\n".join(lines)


# ══════════════════════════════════════════════
#  歐元分析（Frankfurter bootstrap + 統一格式）
# ══════════════════════════════════════════════
def fetch_eur_twd():
    with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
        data = json.loads(resp.read().decode())
    rates = data["rates"]
    return {"rate": round(rates["TWD"] / rates["EUR"], 4)}

def live_fetch_eur():
    """直接從 open.er-api.com 取即時 EUR/TWD（最新交易報價）"""
    with urllib.request.urlopen(f"https://open.er-api.com/v6/latest/EUR", timeout=10) as resp:
        data = json.loads(resp.read().decode())
    return {
        "rate": round(data["rates"]["TWD"], 4),
        "updated": data["time_last_update_utc"]
    }

def live_fetch_nzd():
    """直接從 open.er-api.com 取即時 NZD/TWD（最新交易報價）"""
    with urllib.request.urlopen(f"https://open.er-api.com/v6/latest/NZD", timeout=10) as resp:
        data = json.loads(resp.read().decode())
    return {
        "rate": round(data["rates"]["TWD"], 4),
        "updated": data["time_last_update_utc"]
    }

def bootstrap_eur(days=90):
    """從 Frankfurter 補足 EUR/USD，搭配本地 USD/TWD 算出 EUR/TWD"""
    end_date = TODAY - timedelta(days=1)
    fetch_days = max(days * 2 + 20, 150)
    start_date = end_date - timedelta(days=fetch_days - 1)

    try:
        with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
            usd_twd_live = json.loads(resp.read().decode())["rates"]["TWD"]
    except Exception:
        usd_twd_live = None

    total_span = (end_date - start_date).days
    split = min(89, total_span)
    all_rates = {}

    for sp_start, sp_end in [
        (start_date, start_date + timedelta(days=split)),
        (start_date + timedelta(days=split) + timedelta(days=1), end_date),
    ]:
        if sp_start > end_date:
            break
        url = f"{FRANKFURTER}/{sp_start.isoformat()}..{sp_end.isoformat()}?from=EUR&to=USD"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            print(f"[WARN] Frankfurter EUR fetch failed: {e}", file=sys.stderr)
            continue
        for d_str, rate_dict in data.get("rates", {}).items():
            eur_usd = rate_dict.get("USD")
            if eur_usd is None:
                continue
            d = datetime.date.fromisoformat(d_str)
            usd_twd = load_usd_twd_file(d)
            if usd_twd is None:
                if d == TODAY and usd_twd_live is not None:
                    usd_twd = usd_twd_live
                else:
                    continue
            all_rates[d_str] = {"EUR/TWD": round(eur_usd * usd_twd, 4)}

    if not all_rates:
        return 0

    if os.path.exists(EUR_HIST):
        with open(EUR_HIST, encoding="utf-8") as f:
            hist = json.load(f)
    else:
        hist = {}
        os.makedirs(HISTORY_DIR, exist_ok=True)

    added = sum(1 for d in all_rates if d not in hist)
    hist.update(all_rates)
    with open(EUR_HIST, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=2)
    print(f"[EUR] bootstrapped {added} new entries", file=sys.stderr)
    return added

def load_eur_history(days=150):
    if not os.path.exists(EUR_HIST):
        return []
    with open(EUR_HIST, encoding="utf-8") as f:
        raw = json.load(f)
    cutoff = (TODAY - timedelta(days=150)).isoformat()
    result = [(d, v["EUR/TWD"]) for d, v in raw.items()
               if d >= cutoff and isinstance(v, dict) and "EUR/TWD" in v]
    result.sort(key=lambda x: x[0])
    return result

def detect_forex_cross(records, ma_short, ma_long):
    if len(records) < ma_long + 5:
        return None
    ma5_vals, ma90_vals = [], []
    for i in range(ma_long, len(records) + 1):
        ma5  = calc_ma([r[1] for r in records[:i]], ma_short)
        ma90 = calc_ma([r[1] for r in records[:i]], ma_long)
        if ma5 is not None and ma90 is not None:
            ma5_vals.append(ma5)
            ma90_vals.append(ma90)
    if len(ma5_vals) < 2 or len(ma90_vals) < 2:
        return None
    if ma5_vals[-1] > ma90_vals[-1] and ma5_vals[-2] <= ma90_vals[-2]:
        return "MA5上穿MA90 → 偏多"
    if ma5_vals[-1] < ma90_vals[-1] and ma5_vals[-2] >= ma90_vals[-2]:
        return "MA5下穿MA90 → 偏空"
    return None

def eur_suggestion(rate, ma5, ma90, ma5_dir, position):
    if rate < EUR_ALERT_LOW and ma5_dir.startswith("↗"):
        return "🔔 考慮分批進場（低點＋MA5拐頭向上）"
    if rate > EUR_ALERT_HIGH and ma5_dir.startswith("↘"):
        return "⚠️ 考慮分批賣出（高點＋MA5拐頭向下）"
    if ma5 is None or ma90 is None:
        return "➡️ 觀望"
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


def _ensure_eur_history():
    """檢查 FOREX_DIR 裡有多少 EUR/TWD 筆數，不足90筆時從 Frankfurter 補足。
    補足的資料寫入獨立的 history/EUR.json（與 forex_save 的每日 JSON 分開存放）。"""
    hist_path = EUR_HIST
    os.makedirs(HISTORY_DIR, exist_ok=True)
    existing = {}
    if os.path.exists(hist_path):
        with open(hist_path, encoding="utf-8") as f:
            existing = json.load(f)

    needed = 90 - len(existing)
    if needed <= 0:
        return

    end_date = TODAY - timedelta(days=1)
    fetch_days = max(needed * 2 + 20, 150)
    start_date = end_date - timedelta(days=fetch_days - 1)

    try:
        with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
            usd_twd_live = json.loads(resp.read().decode())["rates"]["TWD"]
    except Exception:
        usd_twd_live = None

    total_span = (end_date - start_date).days
    split = min(89, total_span)
    new_entries = 0

    for sp_start, sp_end in [
        (start_date, start_date + timedelta(days=split)),
        (start_date + timedelta(days=split) + timedelta(days=1), end_date),
    ]:
        if sp_start > end_date:
            break
        url = f"{FRANKFURTER}/{sp_start.isoformat()}..{sp_end.isoformat()}?from=EUR&to=USD"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            print(f"[WARN] Frankfurter EUR fetch failed: {e}", file=sys.stderr)
            continue
        for d_str, rate_dict in data.get("rates", {}).items():
            if d_str in existing:
                continue
            eur_usd = rate_dict.get("USD")
            if not eur_usd:
                continue
            d = datetime.date.fromisoformat(d_str)
            usd_twd = load_usd_twd_file(d)
            if usd_twd is None:
                if d == TODAY and usd_twd_live is not None:
                    usd_twd = usd_twd_live
                else:
                    continue
            existing[d_str] = {"EUR/TWD": round(eur_usd * usd_twd, 4), "source": "frankfurter-bootstrap"}
            new_entries += 1

    if new_entries > 0:
        with open(hist_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
        print(f"[EUR] bootstrapped {new_entries} entries (total {len(existing)})", file=sys.stderr)


def _ensure_nzd_history():
    """檢查 FOREX_DIR 裡有多少 NZD/TWD 筆數，不足90筆時從 Frankfurter 補足。"""
    hist_path = NZD_HIST
    os.makedirs(HISTORY_DIR, exist_ok=True)
    existing = {}
    if os.path.exists(hist_path):
        with open(hist_path, encoding="utf-8") as f:
            existing = json.load(f)

    needed = 90 - len(existing)
    if needed <= 0:
        return

    end_date = TODAY - timedelta(days=1)
    fetch_days = max(needed * 2 + 20, 150)
    start_date = end_date - timedelta(days=fetch_days - 1)

    try:
        with urllib.request.urlopen(LIVE_API, timeout=10) as resp:
            usd_twd_live = json.loads(resp.read().decode())["rates"]["TWD"]
    except Exception:
        usd_twd_live = None

    total_span = (end_date - start_date).days
    split = min(89, total_span)
    new_entries = 0

    for sp_start, sp_end in [
        (start_date, start_date + timedelta(days=split)),
        (start_date + timedelta(days=split) + timedelta(days=1), end_date),
    ]:
        if sp_start > end_date:
            break
        url = f"{FRANKFURTER}/{sp_start.isoformat()}..{sp_end.isoformat()}?from=NZD&to=USD"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            print(f"[WARN] Frankfurter NZD fetch failed: {e}", file=sys.stderr)
            continue
        for d_str, rate_dict in data.get("rates", {}).items():
            if d_str in existing:
                continue
            nzd_usd = rate_dict.get("USD")
            if not nzd_usd:
                continue
            d = datetime.date.fromisoformat(d_str)
            usd_twd = load_usd_twd_file(d)
            if usd_twd is None:
                if d == TODAY and usd_twd_live is not None:
                    usd_twd = usd_twd_live
                else:
                    continue
            existing[d_str] = {"NZD/TWD": round(nzd_usd * usd_twd, 4), "source": "frankfurter-bootstrap"}
            new_entries += 1

    if new_entries > 0:
        with open(hist_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)
        print(f"[NZD] bootstrapped {new_entries} entries (total {len(existing)})", file=sys.stderr)


def eur_block():
    """從 forex_save.py 每日 JSON（open.er-api.com）讀取 EUR/TWD，
    歷史不足時從 Frankfurter 補足（寫入同一 JSON 目錄）。"""
    today_str = TODAY_STR

    # 若 FOREX_DIR 裡 EUR 歷史不足，先用 Frankfurter 補足
    # 取前一工作日的 forex 檔（跳過 Yahoo bootstrap）
    prev_path = os.path.join(FOREX_DIR, f"{PREV_BD.isoformat()}.json")
    record = None
    if os.path.exists(prev_path):
        with open(prev_path, encoding="utf-8") as fp:
            rec = json.load(fp)
        if rec.get("source") != "yahoo-finance (bootstrap)":
            record = rec

    if not record:
        files = sorted(glob.glob(os.path.join(FOREX_DIR, "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")))
        for f in reversed(files):
            with open(f, encoding="utf-8") as fp:
                rec = json.load(fp)
            if rec.get("date") == today_str:
                continue
            if rec.get("source") == "yahoo-finance (bootstrap)":
                continue
            record = rec
            break

    if not record:
        return "⚠️ 找不到 EUR 歷史資料"

    # 即時 fetch
    live = live_fetch_eur()
    rate = live["rate"]
    updated_utc = live["updated"]  # e.g. "Sat, 20 Jun 2026 00:02:31 +0000"

    # 取150天歷史（從 EUR_HIST bootstrap 資料庫讀）
    hist = []
    cutoff = (TODAY - timedelta(days=150)).isoformat()
    if os.path.exists(EUR_HIST):
        with open(EUR_HIST, encoding="utf-8") as f:
            raw = json.load(f)
        for d, v in raw.items():
            if isinstance(v, dict) and "EUR/TWD" in v and d >= cutoff:
                hist.append((d, v["EUR/TWD"]))
    hist.sort(key=lambda x: x[0])

    ma5  = calc_ma([h[1] for h in hist], MA_SHORT) if len(hist) >= MA_SHORT else None
    ma90 = calc_ma([h[1] for h in hist], MA_LONG)  if len(hist) >= MA_LONG  else None
    hist_for_dir = [{"date": h[0], "rate": h[1]} for h in hist]
    ma5_dir   = forex_ma_dir(hist_for_dir, MA_SHORT)
    position, low, high = range_pos(rate, hist_for_dir, 150)
    cross      = detect_forex_cross(hist, MA_SHORT, MA_LONG)
    suggestion  = eur_suggestion(rate, ma5, ma90, ma5_dir, position)
    strength    = "🔴 偏弱（低點區）" if position and position < 30 else "🟢 偏強（高點區）" if position and position > 70 else "🟡 中性"

    lines = []
    lines.append(f"💶 歐元匯率早報 {TODAY_STR}（資料日期：{TODAY_STR}）")
    lines.append("")
    lines.append(f"📡 牌告匯率（open.er-api.com）")
    lines.append(f"   EUR/TWD（即時報價）：{rate}")
    lines.append("")
    lines.append("> 📊 均線狀態")
    lines.append(f"> MA{MA_SHORT} {ma5:.4f} / MA{MA_LONG} {ma90:.4f}" if ma5 and ma90 else "> 均線資料不足（需90個交易日）")
    lines.append(f"> MA{MA_SHORT}趨勢：{ma5_dir}")
    if low and high:
        lines.append(f"> 90日區間 {low:.4f} ~ {high:.4f}")
        lines.append(f"> 目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
    if cross:
        lines.append(f"> ⚡ {cross}")
    lines.append(f"> 💡 強弱：{strength}")
    lines.append("")
    lines.append(f"> 🎯 進場建議：{suggestion}")
    return "\n".join(lines)

def nzd_suggestion(rate, ma5, ma90, ma5_dir, position):
    if rate < NZD_ALERT_LOW and ma5_dir.startswith("↗"):
        return "🔔 考慮分批進場（低點＋MA5拐頭向上）"
    if rate > NZD_ALERT_HIGH and ma5_dir.startswith("↘"):
        return "⚠️ 考慮分批賣出（高點＋MA5拐頭向下）"
    if ma5 is None or ma90 is None:
        return "➡️ 觀望"
    if rate < ma5 and ma5 < ma90:
        if ma5_dir.startswith("↗"):
            return "🔔 留意進場機會（MA5拐頭向上）"
        return "➡️ 觀望（等待MA5方向確認）"
    elif rate > ma5 and ma5 > ma90 and ma5_dir.startswith("↗"):
        return "⚠️ 考慮分批賣出（偏離均線過遠）"
    elif rate > ma90 * 1.03:
        return "📊 分批獲利了結（NZD偏貴）"
    elif rate < ma90 * 0.97:
        return "💎 分批承接（NZD偏低）"
    elif ma5_dir.startswith("↗"):
        return "➡️ MA5上升中，持續觀望"
    elif ma5_dir.startswith("↘"):
        return "➡️ MA5下降中，耐心等待"
    return "➡️ 觀望（MA5走平）"

def nzd_block():
    """從 forex_save.py 每日 JSON（open.er-api.com）讀取 NZD/TWD，
    歷史不足時從 Frankfurter 補足（寫入同一 JSON 目錄）。"""
    today_str = TODAY_STR

    prev_path = os.path.join(FOREX_DIR, f"{PREV_BD.isoformat()}.json")
    record = None
    if os.path.exists(prev_path):
        with open(prev_path, encoding="utf-8") as fp:
            rec = json.load(fp)
        if rec.get("source") != "yahoo-finance (bootstrap)":
            record = rec

    if not record:
        files = sorted(glob.glob(os.path.join(FOREX_DIR, "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")))
        for f in reversed(files):
            with open(f, encoding="utf-8") as fp:
                rec = json.load(fp)
            if rec.get("date") == today_str:
                continue
            if rec.get("source") == "yahoo-finance (bootstrap)":
                continue
            record = rec
            break

    if not record:
        return "⚠️ 找不到 NZD 歷史資料"

    live = live_fetch_nzd()
    rate = live["rate"]
    updated_utc = live.get("updated", "")

    hist = []
    cutoff = (TODAY - timedelta(days=150)).isoformat()
    if os.path.exists(NZD_HIST):
        with open(NZD_HIST, encoding="utf-8") as f:
            raw = json.load(f)
        for d, v in raw.items():
            if isinstance(v, dict) and "NZD/TWD" in v and d >= cutoff:
                hist.append((d, v["NZD/TWD"]))
    hist.sort(key=lambda x: x[0])

    ma5  = calc_ma([h[1] for h in hist], MA_SHORT) if len(hist) >= MA_SHORT else None
    ma90 = calc_ma([h[1] for h in hist], MA_LONG)  if len(hist) >= MA_LONG  else None
    hist_for_dir = [{"date": h[0], "rate": h[1]} for h in hist]
    ma5_dir   = forex_ma_dir(hist_for_dir, MA_SHORT)
    position, low, high = range_pos(rate, hist_for_dir, 150)
    cross      = detect_forex_cross(hist, MA_SHORT, MA_LONG)
    suggestion  = nzd_suggestion(rate, ma5, ma90, ma5_dir, position)
    strength    = "🔴 偏弱（低點區）" if position and position < 30 else "🟢 偏強（高點區）" if position and position > 70 else "🟡 中性"

    lines = []
    lines.append(f"🇳🇿 紐元匯率早報 {TODAY_STR}（資料日期：{TODAY_STR}）")
    lines.append("")
    lines.append(f"📡 牌告匯率（open.er-api.com）")
    lines.append(f"   NZD/TWD（即時報價）：{rate}")
    lines.append("> 📊 均線狀態")
    lines.append(f"> MA{MA_SHORT} {ma5:.4f} / MA{MA_LONG} {ma90:.4f}" if ma5 and ma90 else "> 均線資料不足（需90個交易日）")
    lines.append(f"> MA{MA_SHORT}趨勢：{ma5_dir}")
    if low and high:
        lines.append(f"> 90日區間 {low:.4f} ~ {high:.4f}")
        lines.append(f"> 目前位置：{position:.1f}%（{'低' if position < 50 else '高'}）")
    if cross:
        lines.append(f"> ⚡ {cross}")
    lines.append(f"> 💡 強弱：{strength}")
    lines.append("")
    lines.append(f"> 🎯 進場建議：{suggestion}")
    return "\n".join(lines)


def main():
    sep = "━━━━━━━━━━━"
    print(gold_block())
    print()
    print(sep)
    print()
    print(usd_block())
    print()
    print(sep)
    print()
    print(eur_block())
    print()
    print(sep)
    print()
    print(nzd_block())

if __name__ == "__main__":
    main()
