#!/usr/bin/env python3
"""
surge_scan_all.py — 全市場起漲點掃描（多線程版）
一次掃描台股全部上市股票（~1088檔），找出具備起漲條件的標的

策略：兩階段篩選
  Stage 1（快速）：每檔只抓 1 筆週線，快速計算 MA20 + 價格位置
                   → 候選清單（價格在 MA20 上方 + 量比 > 2x）
  Stage 2（精確）：對 Stage 1 候選執行完整七維度評估

用法：
  python surge_scan_all.py              # 全市場掃描
  python surge_scan_all.py --stage2     # 只跑 Stage 2（上次的 Stage 1 結果）
"""

import sys
import json
import math
import ssl
import time
import csv
import os
import re
import subprocess
import threading
import urllib.request
import urllib.parse
import datetime
from pathlib import Path
from collections import defaultdict

# ── 路徑 ────────────────────────────────────────────────────────────────────
DOCS       = Path(r"C:\Users\Claw\Documents\StockInfos")
OUT_DIR    = DOCS / "surge_scan"
OUT_DIR.mkdir(exist_ok=True)
STAGE1_OUT = OUT_DIR / "stage1_candidates.json"
STAGE2_OUT = OUT_DIR / "stage2_results.json"
FINAL_OUT  = DOCS / "surge_pick_latest.json"

# ── 讀取 TWSE 清單（最新 CSV）──────────────────────────────────────────────
def get_twse_stocks():
    """從最新 TWSE_MI_INDEX CSV 讀取所有上市股票代碼"""
    import glob
    files = sorted(glob.glob(str(DOCS / "TWSE_MI_INDEX.*.csv")))
    latest = files[-1]
    stocks = []
    with open(latest, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        rows = list(reader)
    for r in rows[9:]:  # 前9列是指數說明
        if len(r) > 8:
            code = r[0].strip()
            name = r[1].strip() if len(r) > 1 else ""
            if code.isdigit() and 3 <= len(code) <= 6:
                stocks.append((code, name))
    return stocks

# ── Yahoo Finance ──────────────────────────────────────────────────────────
def fetch_fast_weekly(code, retries=2):
    """只抓少量資料快速評估（Stage 1 用）"""
    suffix = ".TWO" if code in {"8358"} else ".TW"
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}"
           f"?interval=1wk&range=120d")  # 120天 ≈ 24週
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            r = data["chart"]["result"][0]
            ts = r["timestamp"]
            q = r["indicators"]["quote"][0]
            rows = [(datetime.datetime.fromtimestamp(ts[i]).strftime("%Y-%m-%d"),
                     q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
                    for i in range(len(ts))
                    if q["close"][i] is not None and q["volume"][i] is not None]
            return rows
        except Exception:
            time.sleep(1)
    return []

def fetch_full_weekly(code, retries=2):
    """抓完整週線（Stage 2 用）"""
    suffix = ".TWO" if code in {"8358"} else ".TW"
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}"
           f"?interval=1wk&range=400d")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            r = data["chart"]["result"][0]
            ts = r["timestamp"]
            q = r["indicators"]["quote"][0]
            rows = [(datetime.datetime.fromtimestamp(ts[i]).strftime("%Y-%m-%d"),
                     q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
                    for i in range(len(ts))
                    if q["close"][i] is not None and q["volume"][i] is not None]
            return rows
        except Exception:
            time.sleep(1.5)
    return []

def fetch_daily(code, days=30, retries=2):
    suffix = ".TWO" if code in {"8358"} else ".TW"
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}"
           f"?interval=1d&range={days}d")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            r = data["chart"]["result"][0]
            ts = r["timestamp"]
            q = r["indicators"]["quote"][0]
            rows = [(datetime.datetime.fromtimestamp(ts[i]).strftime("%Y-%m-%d"),
                     q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
                    for i in range(len(ts))
                    if q["close"][i] is not None and q["volume"][i] is not None]
            return rows
        except Exception:
            time.sleep(1)
    return []

# ── 技術指標 ────────────────────────────────────────────────────────────────
def ma(series, n):
    if len(series) < n:
        return None
    return sum(series[-n:]) / n

def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        gains.append(max(d, 0)); losses.append(max(-d, 0))
    ag = sum(gains[-period:]) / period
    al = sum(losses[-period:]) / period
    if al == 0:
        return 100
    return 100 - 100 / (1 + ag / al)

def calc_macd_hist(closes):
    if len(closes) < 35:
        return None
    def ema(s, n):
        k = 2/(n+1); e = sum(s[:n])/n
        for v in s[n:]: e = v*k + e*(1-k)
        return e
    ef = ema(closes, 12)
    es = ema(closes, 26)
    if ef is None or es is None:
        return None
    ml = ef - es
    sl = ema([ml] * 9, 9)
    if sl is None:
        return None
    return ml - sl

# ── FinMind ────────────────────────────────────────────────────────────────
def fetch_finmind(code, days=5):
    today_s = datetime.date.today().strftime("%Y-%m-%d")
    start_s = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
    url = (f"https://api.finmindtrade.com/api/v4/data"
           f"?dataset=TaiwanStockInstitutionalInvestorsBuySell"
           f"&data_id={code}&start_date={start_s}&end_date={today_s}")
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            fdata = json.loads(resp.read().decode("utf-8"))
        by_date = {}
        for r in fdata["data"]:
            d = r.get("date", "")
            net = int(r.get("buy", 0) or 0) - int(r.get("sell", 0) or 0)
            n = r.get("name", "")
            if d not in by_date:
                by_date[d] = {"foreign": 0, "inv": 0, "dealer": 0}
            if "Foreign" in n and "Dealer" not in n:
                by_date[d]["foreign"] += net
            elif "Investment" in n:
                by_date[d]["inv"] += net
            elif n == "Dealer_self":
                by_date[d]["dealer"] += net
        return sorted(by_date.items(), reverse=True)
    except:
        return []

def search_news_ddgs(code, name, limit=2):
    query = f"{code} {name} 營收 擴產 AI"
    try:
        rr = subprocess.run(
            ["ddgs", "text", "-q", query, "-m", str(limit), "-t", "w"],
            capture_output=True, text=True, timeout=15
        )
        if rr.returncode == 0 and len(rr.stdout.strip()) > 50:
            return True, rr.stdout.strip()[:400]
    except:
        pass
    return False, ""

# ── Stage 1：快速初篩 ──────────────────────────────────────────────────────
def stage1_worker(code, name, results_dict, lock):
    """只抓少量資料，快速過濾"""
    time.sleep(0.3)  # 避免 rate limit
    try:
        w_rows = fetch_fast_weekly(code)
        if len(w_rows) < 8:
            return
        closes = [r[4] for r in w_rows]
        vols   = [r[5] for r in w_rows]

        price     = closes[-1]
        ma20      = ma(closes, 20)
        ma60      = ma(closes, 60)
        vol_today = vols[-1]
        vol_ma20  = ma(vols, 20)

        if ma20 is None or vol_ma20 is None or vol_ma20 == 0:
            return

        vol_ratio = vol_today / vol_ma20
        chg_w = (w_rows[-1][4] - w_rows[-2][4]) / w_rows[-2][4] * 100 if len(w_rows) >= 2 else 0

        above_ma20 = price > ma20
        look = min(8, len(w_rows)-1)
        if look >= 4:
            rh = [w_rows[-look:][j][2] for j in range(look)]
            rl = [w_rows[-look:][j][3] for j in range(look)]
            rc = [w_rows[-look:][j][4] for j in range(look)]
            rng = (max(rh) - min(rl)) / (sum(rc)/len(rc)) * 100
        else:
            rng = 100

        # 寬鬆初篩條件（任一條件達成就進入 Stage 2）
        cond_vol   = vol_ratio > 3       # 量比 > 3x
        cond_break = (chg_w > 5) and above_ma20  # 漲幅 > 5% + 在 MA20 上
        cond_comp  = (rng < 18) and above_ma20   # 型態收斂 + 在 MA20 上

        if cond_vol or cond_break or cond_comp:
            with lock:
                results_dict[code] = {
                    "code": code, "name": name,
                    "price": round(price, 2),
                    "ma20": round(ma20, 2),
                    "ma60": round(ma60, 2) if ma60 else None,
                    "vol_ratio": round(vol_ratio, 2),
                    "week_chg": round(chg_w, 2),
                    "range_pct": round(rng, 1),
                    "above_ma20": above_ma20,
                    "cond_vol": cond_vol,
                    "cond_break": cond_break,
                    "cond_comp": cond_comp,
                }
    except Exception as e:
        pass

def run_stage1(stocks):
    """多線程 Stage 1 掃描"""
    print(f"\n{'='*70}")
    print(f" Stage 1：快速初篩 {len(stocks)} 檔")
    print(f"{'='*70}")
    results = {}
    lock = threading.Lock()
    threads = []

    # 分批執行，每批 20 執行緒
    BATCH = 20
    for i in range(0, len(stocks), BATCH):
        batch = stocks[i:i+BATCH]
        for code, name in batch:
            t = threading.Thread(target=stage1_worker, args=(code, name, results, lock))
            t.start()
            threads.append(t)

        # 等待這批完成
        for t in threads[-(len(batch)):]:
            t.join()

        done = len(results)
        print(f"  進度 {min(i+BATCH, len(stocks))}/{len(stocks)}  候選: {done} 檔", flush=True)

    candidates = list(results.values())
    candidates.sort(key=lambda x: (
        x["cond_vol"] * 3 + x["cond_break"] * 2 + x["cond_comp"],
        -(x["price"] / x["ma20"] - 1) if x["ma20"] else 0
    ), reverse=True)

    print(f"\n  Stage 1 完成：{len(candidates)} 檔進入 Stage 2")
    with open(STAGE1_OUT, "w", encoding="utf-8") as f:
        json.dump(candidates, f, ensure_ascii=False, indent=2)

    return candidates

# ── Stage 2：完整七維度評估 ──────────────────────────────────────────────
def stage2_worker(item, results_list, lock):
    """對 Stage 1 候選執行完整評估"""
    code, name = item["code"], item["name"]
    time.sleep(0.5)

    try:
        w_rows = fetch_full_weekly(code)
        if len(w_rows) < 10:
            return
        d_rows = fetch_daily(code, 45)
        finmind = fetch_finmind(code, 5)
        news_ok, news_txt = search_news_ddgs(code, name, 2)

        closes_w = [r[4] for r in w_rows]
        vols_w   = [r[5] for r in w_rows]
        closes_d = [r[4] for r in d_rows] if d_rows else []

        price    = closes_w[-1]
        vol_today = vols_w[-1]
        vol_ma20  = ma(vols_w, 20)
        ma20_w    = ma(closes_w, 20)
        ma60_w    = ma(closes_w, 60)
        vol_ratio = vol_today / vol_ma20 if vol_ma20 and vol_ma20 > 0 else 0

        chg_w = (w_rows[-1][4] - w_rows[-2][4]) / w_rows[-2][4] * 100 if len(w_rows) >= 2 else 0
        breakout     = (price > ma20_w) and (chg_w > 8)
        breakout_strong = chg_w > 15

        # Signal 1
        if vol_ratio > 10:   s1 = 20; d1 = f"🔥🔥🔥極強({vol_ratio:.1f}x)"
        elif vol_ratio > 5:  s1 = 12; d1 = f"🔥🔥強({vol_ratio:.1f}x)"
        elif vol_ratio > 3:   s1 = 5;  d1 = f"⚠️注意({vol_ratio:.1f}x)"
        else:                 s1 = 0;  d1 = f"普通({vol_ratio:.1f}x)"

        # Signal 2
        if breakout_strong:   s2 = 20; d2 = f"🔥🔥🔥(+{chg_w:.1f}%)"
        elif breakout:        s2 = 12; d2 = f"🔥🔥(+{chg_w:.1f}%)"
        elif chg_w > 0:      s2 = 5;  d2 = f"普通(+{chg_w:.1f}%)"
        else:                 s2 = 0;  d2 = f"普通({chg_w:.1f}%)"

        # Signal 3
        s3 = 0; d3 = "無資料"
        if finmind:
            recent = finmind[:3]
            total_net = sum(v["foreign"]+v["inv"]+v["dealer"] for _, v in recent)
            all_pos   = all(v["foreign"]+v["inv"]+v["dealer"] > 0 for _, v in recent)
            if all_pos and len(recent) >= 3 and total_net > 1_000_000:
                s3 = 15; d3 = f"🔥🔥🔥全數買超({total_net/10000:.0f}萬)"
            elif total_net > 0:
                s3 = 8;  d3 = f"🔥淨買超({total_net/10000:.0f}萬)"
            elif total_net < -500_000:
                s3 = -5; d3 = f"🔴偏賣({total_net/10000:.0f}萬)"
            else:
                s3 = 0;  d3 = f"中性({total_net/10000:.0f}萬)"

        # Signal 4
        look = min(8, len(w_rows)-1)
        if look >= 4:
            rh = [w_rows[-look:][j][2] for j in range(look)]
            rl = [w_rows[-look:][j][3] for j in range(look)]
            rc = [w_rows[-look:][j][4] for j in range(look)]
            rng = (max(rh)-min(rl))/(sum(rc)/len(rc))*100 if rc else 100
            above_ma = all((c > ma20_w) for c in rc) if ma20_w else False
        else:
            rng = 100; above_ma = False
        if rng < 12 and above_ma:  s4 = 15; d4 = f"🔥🔥🔥({rng:.1f}%)"
        elif rng < 20 and above_ma: s4 = 8; d4 = f"🔥收斂中({rng:.1f}%)"
        elif rng < 20:             s4 = 3; d4 = f"普通({rng:.1f}%)"
        else:                      s4 = 0; d4 = f"普通({rng:.1f}%)"

        # Signal 5
        s5 = 10 if news_ok else 0
        d5 = "🔥有新聞" if news_ok else "⚠️無新聞"

        # Signal 6
        rsi_now = calc_rsi(closes_d, 14) if len(closes_d) >= 20 else None
        rsi_prev = calc_rsi(closes_d[:-1], 14) if len(closes_d) > 15 else None
        if rsi_now and rsi_prev:
            if rsi_prev < 50 <= rsi_now: s6 = 10; d6 = f"🔥多頭確認 RSI={rsi_now:.0f}"
            elif rsi_prev < 45 and rsi_now > 40: s6 = 5; d6 = f"⚠️脫離超賣 RSI={rsi_now:.0f}"
            elif rsi_now and 40 <= rsi_now <= 65: s6 = 3; d6 = f"中性 RSI={rsi_now:.0f}"
            else: s6 = 0; d6 = f"RSI={rsi_now:.0f}"
        else:
            s6 = 0; d6 = "N/A"

        # Signal 7
        macd_h = calc_macd_hist(closes_d) if len(closes_d) >= 35 else None
        if macd_h is not None:
            if macd_h > 0:  s7 = 10; d7 = f"🔥多方 MACD hist={macd_h:.3f}"
            else:            s7 = 0;  d7 = f"中性 MACD hist={macd_h:.3f}"
        else:
            s7 = 0; d7 = "N/A"

        total = s1+s2+s3+s4+s5+s6+s7

        if   total >= 70: grade = "A 🟢 強進場"
        elif total >= 50: grade = "B 🟡 關注"
        elif total >= 30: grade = "C ⚠️ 觀望"
        else:             grade = "D 🔴 不考慮"

        with lock:
            results_list.append({
                "code": code, "name": name,
                "price": round(price, 2),
                "ma20": round(ma20_w, 2) if ma20_w else None,
                "ma60": round(ma60_w, 2) if ma60_w else None,
                "vol_ratio": round(vol_ratio, 2),
                "week_chg": round(chg_w, 2),
                "signals": {
                    "vol_explosion":  {"score": s1, "detail": d1},
                    "price_breakout": {"score": s2, "detail": d2},
                    "inst_buying":    {"score": s3, "detail": d3},
                    "compression":    {"score": s4, "detail": d4},
                    "news_catalyst":  {"score": s5, "detail": d5},
                    "rsi_reversal":   {"score": s6, "detail": d6},
                    "macd_positive":   {"score": s7, "detail": d7},
                },
                "total_score": total,
                "grade": grade,
                "news": news_txt[:200] if news_txt else "",
            })
    except Exception as e:
        pass

def run_stage2(candidates):
    """多線程 Stage 2 評估"""
    print(f"\n{'='*70}")
    print(f" Stage 2：完整評估 {len(candidates)} 檔候選")
    print(f"{'='*70}")
    results = []
    lock = threading.Lock()
    threads = []

    BATCH = 15
    for i in range(0, len(candidates), BATCH):
        batch = candidates[i:i+BATCH]
        for item in batch:
            t = threading.Thread(target=stage2_worker, args=(item, results, lock))
            t.start()
            threads.append(t)

        for t in threads[-(len(batch)):]:
            t.join()

        done = len(results)
        print(f"  進度 {min(i+BATCH, len(candidates))}/{len(candidates)}  已評估: {done} 檔", flush=True)

    results.sort(key=lambda x: x["total_score"], reverse=True)

    print(f"\n  Stage 2 完成：{len(results)} 檔完成評估")
    with open(STAGE2_OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    return results

# ── 合併寫入 final output ─────────────────────────────────────────────────
def write_final_results(all_results, total_scanned, scan_time):
    """寫入 surge_pick_latest.json 供發送報告用"""
    with open(FINAL_OUT, "w", encoding="utf-8") as f:
        json.dump({
            "scan_time": scan_time,
            "total_stocks": total_scanned,
            "scanned": len(all_results),
            "results": all_results,
        }, f, ensure_ascii=False, indent=2)

# ── 入口 ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    stage2_only = "--stage2" in sys.argv

    scan_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    t0 = time.time()

    if stage2_only:
        # 讀 Stage 1 結果，只跑 Stage 2
        with open(STAGE1_OUT, encoding="utf-8") as f:
            candidates = json.load(f)
        print(f"Stage 2 only mode: {len(candidates)} candidates from Stage 1")
        results = run_stage2(candidates)
        total_scanned = len(candidates)
    else:
        # 全量：Stage 1 → Stage 2
        stocks = get_twse_stocks()
        print(f"全市場股票數：{len(stocks)}")

        candidates = run_stage1(stocks)
        results = run_stage2(candidates)
        total_scanned = len(stocks)

    write_final_results(results, total_scanned, scan_time)

    elapsed = time.time() - t0
    print(f"\n{'='*70}")
    print(f" 掃描完成！耗時 {elapsed/60:.1f} 分鐘")
    print(f" 總掃描：{total_scanned} 檔")
    print(f" 評估結果：{len(results)} 檔")
    print(f" 結果檔：{FINAL_OUT}")
    print(f"{'='*70}")

    # 快速摘要
    top = [r for r in results if r["total_score"] >= 40]
    print(f"\n【重點關注】({len(top)} 檔）")
    for r in top:
        print(f"  {r['code']} {r['name']}  {r['total_score']}分 {r['grade']}")
    print(f"\n【完整排名 Top 20】")
    for r in results[:20]:
        print(f"  {r['code']} {r['name']:<10} {r['total_score']:>3}分  {r['grade']}  "
              f"價:{r['price']:.2f}  量:{r['vol_ratio']}x  週:{r['week_chg']:+.1f}%")
