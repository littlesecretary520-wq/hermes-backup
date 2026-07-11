#!/usr/bin/env python3
"""
surge_detect.py — 漲勢偵測腳本
用途：針對目標股票，整合技術指標、大盤產業、三大法人、內外資動向、
      股權分佈變化，輸出多維度漲勢健康度報告。

用法：
  python surge_detect.py <stock_code> [days_back]
  python surge_detect.py 8358 120

依賴：
  pip install yfinance pandas numpy
"""

import sys
import json
import math
import csv
import os
import subprocess
import urllib.request
import datetime
from pathlib import Path

# ── 路徑設定 ──────────────────────────────────────────────────────────────
DOCS      = Path(r"C:\Users\Claw\Documents\StockInfos")
SCRIPTS   = Path(r"C:\Users\Claw\AppData\Local\hermes\scripts")
DATA_ROOT  = Path(r"C:\Users\Claw\AppData\Local\hermes\scripts")
PYTHON    = r"C:\Users\Claw\AppData\Local\hermes\hermes-agent\venv\Scripts\python.exe"

# ── 彩色終端輸出 ───────────────────────────────────────────────────────────
DEF   = "\033[0m"
RED   = "\033[91m"
GREEN = "\033[92m"
YEL   = "\033[93m"
BLUE  = "\033[94m"
CYN   = "\033[96m"
BOLD  = "\033[1m"

def col(n, c): return f"{c}{n}{DEF}"
def pct(v): return f"{v:+.2f}%" if v is not None else "N/A"
def num(n, d=0): return f"{n:,.{d}f}" if n is not None else "N/A"

# ── 1. 歷史價格（yfinance）─────────────────────────────────────────────────
def fetch_price_history(code, days=120):
    """下載近 N 個交易日日線"""
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.TWO?interval=1d&range={days}d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        r = data["chart"]["result"][0]
        ts  = r["timestamp"]
        q   = r["indicators"]["quote"][0]
        close  = q["close"]
        volume  = q["volume"]
        opens   = q["open"]
        high    = q["high"]
        low     = q["low"]
        dates   = [datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d") for t in ts]
        rows    = [(dates[i], opens[i], high[i], low[i], close[i], volume[i])
                   for i in range(len(dates)) if close[i] is not None]
        return rows
    except Exception as e:
        print(f"[WARN] fetch_price_history failed: {e}")
        return []

# ── 2. 技術指標計算 ───────────────────────────────────────────────────────
def calc_ma(closes, period):
    if len(closes) < period: return None
    return sum(closes[-period:]) / period

def calc_ema(closes, period):
    if len(closes) < period: return None
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for c in closes[period:]:
        ema = c * k + ema * (1 - k)
    return ema

def calc_rsi(closes, period=14):
    if len(closes) < period + 1: return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i-1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0: return 100
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def calc_macd(closes, fast=12, slow=26, signal=9):
    if len(closes) < slow + signal: return None, None, None
    ema_fast = calc_ema(closes, fast)
    ema_slow = calc_ema(closes, slow)
    macd_line = ema_fast - ema_slow
    # signal line 用快速 EMA 近似
    signal_line = calc_ema([macd_line] * signal, signal) or macd_line
    hist = macd_line - signal_line
    return macd_line, signal_line, hist

def calc_bollinger(closes, period=20, std_dev=2):
    if len(closes) < period: return None, None, None
    recent = closes[-period:]
    ma = sum(recent) / period
    variance = sum((x - ma)**2 for x in recent) / period
    std = math.sqrt(variance)
    upper = ma + std_dev * std
    lower = ma - std_dev * std
    return upper, ma, lower

def calc_kd(highs, lows, closes, period=9):
    if len(closes) < period + 1: return None, None
    k_vals = []
    rsv_vals = []
    for i in range(period, len(closes)):
        h_max = max(highs[i-period+1:i+1])
        l_min = min(lows[i-period+1:i+1])
        if h_max == l_min:
            rsv = 50
        else:
            rsv = (closes[i] - l_min) / (h_max - l_min) * 100
        rsv_vals.append(rsv)
    # K, D 用 3日 SMA 平滑
    k = sum(rsv_vals[-3:]) / 3 if len(rsv_vals) >= 3 else rsv_vals[-1]
    d = sum(k_vals[-3:]) / 3 if len(k_vals) >= 3 else k if k_vals else k
    return k, d

def volume_spike(volumes, threshold=2.0):
    """近期量 > 均量倍數"""
    if len(volumes) < 20: return False, 1.0
    avg_vol = sum(volumes[-20:]) / 20
    recent  = volumes[-1]
    ratio   = recent / avg_vol if avg_vol > 0 else 1
    return recent > avg_vol * threshold, ratio

# ── 3. 大盤/產業趨勢（TWSE 類股日成交資訊）──────────────────────────────
def get_twse_industry(code):
    """從 StockList.csv 取得股票所屬產業類別"""
    slist = DOCS / "StockList.csv"
    if not slist.exists(): return None
    try:
        with open(slist, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) > 3 and row[0].strip() == code:
                    return row[2].strip() if len(row) > 2 else None
    except: pass
    return None

def get_twse_sector_perf(date_str, sector_name):
    """從 TWSE MI_INDEX CSV 取得類股日成交資訊"""
    mi_file = DOCS / f"TWSE_MI_INDEX.{date_str.replace('-','')}.csv"
    if not mi_file.exists():
        # 嘗試找接近日期
        files = sorted(DOCS.glob("TWSE_MI_INDEX.*.csv"), reverse=True)
        for f in files:
            if f.stat().st_mtime < datetime.datetime.now().timestamp():
                mi_file = f
                break
    if not mi_file.exists(): return None
    try:
        with open(mi_file, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) > 5 and row[1].strip() == sector_name:
                    return {
                        "close": float(row[8]) if row[8].strip() else 0,
                        "change": float(row[9]) if row[9].strip() else 0,
                        "volume": int(row[2]) if row[2].strip() else 0,
                    }
    except: pass
    return None

# ── 4. 三大法人日買賣超（FinMind API）────────────────────────────────────
def get_institutional(code, date_str):
    """用 FinMind API 取三大法人日買賣超"""
    try:
        url = (f"https://api.finmindtrade.com/api/v4/data"
               f"?dataset=TaiwanStockInstitutionalInvestorsBuySell"
               f"&data_id={code}"
               f"&start_date={date_str}"
               f"&end_date={date_str}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rows = data.get("data", [])
        result = {"foreign": 0, "inv": 0, "dealer": 0}
        for r in rows:
            name = r.get("name", "")
            buy  = int(r.get("buy", 0) or 0)
            sell = int(r.get("sell", 0) or 0)
            net  = buy - sell
            if "Foreign" in name or "外資" in name:   result["foreign"] += net
            elif "Investment" in name or "投信" in name: result["inv"]    += net
            elif "Dealer" in name or "自營商" in name:   result["dealer"] += net
        return result
    except Exception as e:
        return {"foreign": 0, "inv": 0, "dealer": 0, "error": str(e)}

# ── 5. 內資/主力（Institutional JSON）───────────────────────────────────
def get_institutional_json(code):
    """讀取本地 Institutional JSON（來自 daily_scan）"""
    inst_dir = DOCS / "Institutional"
    if not inst_dir.exists(): return None
    files = sorted(inst_dir.glob("*.json"), reverse=True)
    for f in files:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            stocks = d.get("stocks", {})
            if code in stocks:
                return stocks[code]
        except: continue
    return None

# ── 6. 融資融券（Margin JSON）───────────────────────────────────────────
def get_margin_json(code):
    """讀取本地 Margin JSON"""
    margin_dir = DOCS / "Margin"
    if not margin_dir.exists(): return None
    files = sorted(margin_dir.glob("*.json"), reverse=True)
    for f in files:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            stocks = d.get("stocks", {})
            if code in stocks:
                return stocks[code]
        except: continue
    return None

# ── 7. 股權分佈（TDCC CSV）──────────────────────────────────────────────
def get_tdcc_distribution(code, date_str=None):
    """讀取 TDCC CSV，計算各級別持股比率"""
    if date_str is None:
        files = sorted(DOCS.glob("TDCC_OD_1-5.*.csv"), reverse=True)
        if not files: return None
        csv_file = files[0]
    else:
        csv_file = DOCS / f"TDCC_OD_1-5.{date_str.replace('-','')}.csv"
        if not csv_file.exists():
            files = sorted(DOCS.glob("TDCC_OD_1-5.*.csv"), reverse=True)
            csv_file = files[0] if files else None
        if not csv_file: return None

    dist = {}  # level -> (count, shares, pct)
    code = code.strip().lstrip("0")
    try:
        with open(csv_file, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) < 6: continue
                sid = row[1].strip().lstrip("0")
                if sid == code:
                    level = int(row[2].strip())
                    count = int(row[3].strip())
                    shares= int(row[4].strip())
                    pct   = float(row[5].strip()) if row[5].strip() else 0
                    dist[level] = (count, shares, pct)
        return dist if dist else None
    except Exception as e:
        return None

def tdcc_concentration(dist):
    """計算持股集中度指標"""
    if not dist: return None
    # Level 1-4: < 1張（散戶）
    retail = sum(dist.get(l, (0,0,0))[2] for l in [1,2,3,4])
    # Level 5-7: 1-5張（小鱼）
    small  = sum(dist.get(l, (0,0,0))[2] for l in [5,6,7])
    # Level 8-10: 5-15張
    medium = sum(dist.get(l, (0,0,0))[2] for l in [8,9,10])
    # Level 10+: >15張（大戶）
    large  = 100 - retail - small - medium
    return {"retail": retail, "small": small, "medium": medium, "large": large}

# ── 8. ddgs 新聞搜尋 ─────────────────────────────────────────────────────
def search_news(code, keywords="", limit=5):
    """用 ddgs 搜近3日新聞"""
    try:
        result = subprocess.run(
            ["ddgs", "text", "-q", f"{code} {keywords}", "-m", str(limit), "-t", "d"],
            capture_output=True, text=True, timeout=20
        )
        if result.returncode == 0:
            return result.stdout
    except: pass
    return ""

# ── 9. 綜合評分 ──────────────────────────────────────────────────────────
def surge_score(tech, inst, margin, dist):
    """
    漲勢健康度評分（0-100）
    子維度：
      A. 技術面（40分）
      B. 法人資金面（30分）
      C. 槓桿/散戶面（15分）
      D. 股權結構面（15分）
    """
    score = {"A_tech": 0, "B_inst": 0, "C_margin": 0, "D_dist": 0}
    detail = {}

    # A. 技術面
    a = 0
    if tech["rsi"] and 40 <= tech["rsi"] <= 70:   a += 15  # 健康 RSI
    elif tech["rsi"] and tech["rsi"] < 70:         a += 10
    if tech["macd_hist"] and tech["macd_hist"] > 0: a += 15  # MACD 在零軸上
    elif tech["macd_hist"]:                          a += 8
    if tech["ma10"] and tech["ma20"] and tech["price"] > tech["ma10"]: a += 10
    score["A_tech"] = min(a, 40)
    detail["tech"] = f"RSI={tech['rsi']:.1f} MACD hist={tech['macd_hist']:.2f} MA10={tech['ma10']:.0f} MA20={tech['ma20']:.0f}"

    # B. 法人資金面
    b = 0
    total_net = inst["foreign"] + inst["inv"] + inst["dealer"]
    if total_net > 0:    b += 15
    elif total_net > -500: b += 8
    if inst["foreign"] > 0: b += 15
    score["B_inst"] = min(b, 30)
    detail["inst"] = f"外資{num(inst['foreign'],0)} 投信{num(inst['inv'],0)} 自營{num(inst['dealer'],0)}"

    # C. 融資融券
    c = 0
    if margin:
        # 券增 = 法人買 or 散戶空頭
        short_inc = margin.get("short_balance_inc", 0)
        long_inc  = margin.get("margin_balance_inc", 0)
        if short_inc > 0:  c += 10  # 券增代表被放空（潛在回補動能）
        if long_inc < 0:    c += 5   # 融資減少＝持有者鎖碼
    score["C_margin"] = min(c, 15)
    detail["margin"] = f"margin={margin}" if margin else "N/A"

    # D. 股權結構
    d = 0
    if dist:
        conc = tdcc_concentration(dist)
        if conc:
            # Level 1-4 散戶佔比下降（大戶鎖碼）= 利多
            if conc["retail"] < 20: d += 8
            if conc["large"]  > 50: d += 7
    score["D_dist"] = min(d, 15)
    detail["dist"] = f"dist={dist}"

    total = sum(score.values())
    grade = "A+" if total>=90 else "A" if total>=80 else "B+" if total>=70 else "B" if total>=60 else "C" if total>=40 else "D"
    return total, grade, score, detail

# ── 主報告生成 ─────────────────────────────────────────────────────────────
def generate_report(code, days=120):
    today = datetime.date.today().strftime("%Y%m%d")
    today_str = datetime.date.today().strftime("%Y-%m-%d")

    print(f"\n{'='*60}")
    print(f"{BOLD}{BLUE} 漲勢偵測報告  {code}   {today_str}{DEF}")
    print(f"{'='*60}")

    # ── 1. 價格歷史 ──
    rows = fetch_price_history(code, days)
    if not rows:
        print(f"{RED}[ERROR] 無法取得價格資料{DEF}")
        return
    closes  = [r[4] for r in rows]
    volumes = [r[5] for r in rows]
    highs   = [r[2] for r in rows]
    lows    = [r[3] for r in rows]
    price   = closes[-1]
    price0  = closes[0]
    max_p   = max(closes)
    min_p   = min(closes)
    total_ret = (price - price0) / price0 * 100

    print(f"\n{BOLD}【價格概況】{DEF}")
    print(f"  起始價（{days}d前） : {num(price0,2)}")
    print(f"  目前價             : {num(price,2)}  {pct(total_ret)}")
    print(f"  區間高價           : {num(max_p,2)}  ({pct((max_p-price0)/price0*100)})")
    print(f"  區間低價           : {num(min_p,2)}")
    print(f"  距高價回檔         : {pct((price-max_p)/max_p*100)}")

    # ── 2. 技術指標 ──
    ma10  = calc_ma(closes, 10)
    ma20  = calc_ma(closes, 20)
    ma60  = calc_ma(closes, 60) if len(closes) >= 60 else None
    ma120 = calc_ma(closes, 120) if len(closes) >= 120 else None
    ema12 = calc_ema(closes, 12)
    ema26 = calc_ema(closes, 26)
    rsi14 = calc_rsi(closes, 14)
    macd_l, macd_s, macd_h = calc_macd(closes)
    bb_u, bb_m, bb_l = calc_bollinger(closes)
    kd_k, kd_d = calc_kd(highs, lows, closes)
    spike, vol_ratio = volume_spike(volumes)

    print(f"\n{BOLD}【技術指標】{DEF}")
    print(f"  MA10 / MA20       : {num(ma10,2)} / {num(ma20,2)}")
    if ma60:  print(f"  MA60              : {num(ma60,2)}")
    if ma120: print(f"  MA120             : {num(ma120,2)}")
    print(f"  EMA12 / EMA26     : {num(ema12,2)} / {num(ema26,2)}")
    print(f"  RSI(14)           : {num(rsi14,1)}  {'🔥過熱' if rsi14 and rsi14>75 else '⚠️超賣' if rsi14 and rsi14<30 else ''}")
    print(f"  MACD              : {num(macd_l,2)} (signal={num(macd_s,2)}, hist={num(macd_h,2)})  {'✅多方' if macd_h and macd_h>0 else '🔴空方'}")
    print(f"  KD(9,3)           : K={num(kd_k,1)} D={num(kd_d,1)}")
    if bb_u:
        print(f"  布林通道          : {num(bb_l,2)} / {num(bb_m,2)} / {num(bb_u,2)}")
    print(f"  量能              : {'⚠️爆量 ' if spike else ''}{num(vol_ratio,1)}x 均量")

    # ── 3. 產業趨勢 ──
    sector = get_twse_industry(code)
    if sector:
        sec_data = get_twse_sector_perf(today_str, sector)
        if sec_data:
            print(f"\n{BOLD}【產業趨勢 — {sector}】{DEF}")
            print(f"  類股指數收盤     : {sec_data['close']}")
            print(f"  類股漲跌         : {pct(sec_data['change'])}")

    # ── 4. 三大法人 ──
    inst = get_institutional(code, today_str.replace("-",""))
    if inst and "error" not in inst:
        print(f"\n{BOLD}【三大法人】（{today_str}）{DEF}")
        print(f"  外資             : {num(inst['foreign'],0)}  {'🟢買超' if inst['foreign']>0 else '🔴賣超' if inst['foreign']<0 else '—'}")
        print(f"  投信             : {num(inst['inv'],0)}  {'🟢買超' if inst['inv']>0 else '🔴賣超' if inst['inv']<0 else '—'}")
        print(f"  自營商           : {num(inst['dealer'],0)}  {'🟢買超' if inst['dealer']>0 else '🔴賣超' if inst['dealer']<0 else '—'}")
        total_net = inst['foreign'] + inst['inv'] + inst['dealer']
        print(f"  法人合計         : {num(total_net,0)}  {'🟢淨買' if total_net>0 else '🔴淨賣' if total_net<0 else '—'}")

    # ── 5. 內資/主力（JSON） ──
    inst_json = get_institutional_json(code)
    if inst_json:
        print(f"\n{BOLD}【內資主力】（最近更新日）{DEF}")
        print(f"  內資             : {num(inst_json.get('inv',0),0)}")
        print(f"  外資（不揭露）    : {num(inst_json.get('foreign',0),0)}")
        print(f"  自營商           : {num(inst_json.get('dealer',0),0)}")

    # ── 6. 融資融券 ──
    margin = get_margin_json(code)
    if margin:
        print(f"\n{BOLD}【融資融券】{DEF}")
        for k, v in margin.items():
            print(f"  {k:20s}: {v}")

    # ── 7. 股權分佈 ──
    dist = get_tdcc_distribution(code)
    if dist:
        conc = tdcc_concentration(dist)
        print(f"\n{BOLD}【股權分佈】（集保資料）{DEF}")
        if conc:
            print(f"  散戶（<1張）     : {conc['retail']:.1f}%")
            print(f"  小戶（1-5張）     : {conc['small']:.1f}%")
            print(f"  中戶（5-15張）   : {conc['medium']:.1f}%")
            print(f"  大戶（>15張）    : {conc['large']:.1f}%  {'🔒大戶鎖碼' if conc['large']>50 else ''}")

    # ── 8. 新聞搜尋 ──
    news = search_news(code, "利多 營收 AI")
    if news:
        print(f"\n{BOLD}【近3日新聞】{DEF}")
        for line in news.splitlines()[:6]:
            if line.strip():
                print(f"  {line.strip()[:100]}")

    # ── 9. 綜合評分 ──
    tech_dict = {"rsi": rsi14, "macd_hist": macd_h, "ma10": ma10, "ma20": ma20, "price": price}
    inst_dict = inst if inst and "error" not in inst else {"foreign":0,"inv":0,"dealer":0}
    score_total, grade, score_breakdown, detail = surge_score(tech_dict, inst_dict, margin, dist)

    print(f"\n{'='*60}")
    print(f"{BOLD}【漲勢健康度評分】{DEF}")
    print(f"  技術面（40）      : {score_breakdown['A_tech']}/40  {detail['tech']}")
    print(f"  法人面（30）      : {score_breakdown['B_inst']}/30  {detail['inst']}")
    print(f"  槓桿面（15）      : {score_breakdown['C_margin']}/15  {detail['margin']}")
    print(f"  股權面（15）      : {score_breakdown['D_dist']}/15  {detail['dist']}")
    total_pct = score_total
    color = GREEN if total_pct >= 70 else YEL if total_pct >= 50 else RED
    print(f"\n  {BOLD}總分：{col(f'{total_pct}/100', color)}  等級：{col(grade, color)}{DEF}")
    print(f"{'='*60}\n")
    return score_total, grade

# ── 入口 ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    code  = sys.argv[1] if len(sys.argv) > 1 else "8358"
    days  = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    generate_report(code, days)
