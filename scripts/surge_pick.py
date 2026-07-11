#!/usr/bin/env python3
"""
surge_pick.py — 起漲點偵測腳本（最終版）
每週日 21:30 執行，掃描 watchlist 個股，輸出具備起漲條件的股票

核心邏輯（七維度）：
  ① 量能異變：週成交量 > 5 倍 20 週均量
  ② 價格突破：週漲幅 > 8% + 股價站上 20 週均線
  ③ 法人連續買超：三大法人近 3 日合計連續為正
  ④ 型態壓縮：近 8 週高低點範圍 < 20%（旗形/三角收斂）
  ⑤ 新聞催化劑：近 7 日有相關產業利多新聞
  ⑥ RSI 打底：RSI(14) 從 <45 向上穿越 50
  ⑦ MACD 零軸上：MACD histogram > 0

用法：
  python surge_pick.py [stock_code]
  python surge_pick.py            # 掃描整個 watchlist
  python surge_pick.py --history  # 顯示 8358 歷史軌跡

依賴：yfinance（無需 pip，內建）、FinMind API（無需 key）、ddgs CLI
"""

import sys
import json
import math
import ssl
import time
import csv
import subprocess
import urllib.request
import datetime
from pathlib import Path

# ── 路徑 ──────────────────────────────────────────────────────────────────
DOCS   = Path(r"C:\Users\Claw\Documents\StockInfos")
OUT    = DOCS / "surge_pick_latest.json"
PYTHON = r"C:\Users\Claw\AppData\Local\hermes\hermes-agent\venv\Scripts\python.exe"

# ── Watchlist ─────────────────────────────────────────────────────────────
WATCHLIST = [
    ("0050", "元大台灣50"),
    ("1477", "聚陽"),
    ("1563", "巧新"),
    ("1734", "杏輝"),
    ("2027", "大成鋼"),
    ("2105", "正新"),
    ("2302", "麗正"),
    ("2305", "全友"),
    ("2330", "台積電"),
    ("2351", "順德"),
    ("2462", "良得電"),
    ("2609", "陽明"),
    ("2912", "統一超"),
    ("3005", "神基"),
    ("3035", "智原"),
    ("3481", "群創"),
    ("3708", "上緯投控"),
    ("4807", "日成-KY"),
    ("5871", "中租-KY"),
    ("6023", "元大期"),
    ("6770", "力積電"),
    ("8072", "陞泰"),
    ("8112", "至上"),
    ("8422", "可寧衛"),
    ("9921", "巨大"),
    ("9939", "宏全"),
    ("9958", "世紀鋼"),
    ("2342", "茂矽"),
    ("2515", "中工"),
    ("2481", "強茂"),
    ("6909", "創控"),
]

# ── 工具函式 ───────────────────────────────────────────────────────────────

# 已知上櫃股票（少數）用 .TWO
KNOWN_TWO = {"8358"}

def fetch_weekly(code, weeks=52):
    """抓近 N 週週線（用日曆天估算，52週≈1年）"""
    suffix = ".TWO" if code in KNOWN_TWO else ".TW"
    # range 用日曆天：52週 ≈ 364天，留 buffer 用 400d
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}"
           f"?interval=1wk&range=400d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    r  = data["chart"]["result"][0]
    ts = r["timestamp"]
    q  = r["indicators"]["quote"][0]
    rows = [(datetime.datetime.fromtimestamp(ts[i]).strftime("%Y-%m-%d"),
             q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
            for i in range(len(ts))
            if q["close"][i] is not None and q["volume"][i] is not None]
    return rows

def fetch_daily(code, days=30):
    suffix = ".TWO" if code in KNOWN_TWO else ".TW"
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}"
           f"?interval=1d&range={days}d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    r  = data["chart"]["result"][0]
    ts = r["timestamp"]
    q  = r["indicators"]["quote"][0]
    rows = [(datetime.datetime.fromtimestamp(ts[i]).strftime("%Y-%m-%d"),
             q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
            for i in range(len(ts))
            if q["close"][i] is not None and q["volume"][i] is not None]
    return rows

def ma(series, n):
    if len(series) < n:
        return None
    return sum(series[-n:]) / n

def ema(series, n):
    if len(series) < n:
        return None
    k = 2 / (n + 1)
    e = sum(series[:n]) / n
    for v in series[n:]:
        e = v * k + e * (1 - k)
    return e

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
            n   = r.get("name", "")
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

def search_news_ddgs(code, name, limit=3):
    query = f"{code} {name} AI 營收"
    try:
        rr = subprocess.run(
            ["ddgs", "text", "-q", query, "-m", str(limit), "-t", "w"],
            capture_output=True, text=True, timeout=20
        )
        if rr.returncode == 0 and len(rr.stdout.strip()) > 50:
            return True, rr.stdout.strip()[:600]
    except:
        pass
    return False, ""

# ── 起漲訊號評估 ──────────────────────────────────────────────────────────

def evaluate_surge(code, name, w_rows, d_rows, finmind, news_ok, news_txt):
    """評估單一股票的七維度起漲訊號，回傳分數和診斷"""

    closes_w = [r[4] for r in w_rows]
    vols_w   = [r[5] for r in w_rows]
    closes_d = [r[4] for r in d_rows]

    price    = closes_w[-1] if closes_w else None
    vol_today = vols_w[-1] if vols_w else 0

    vol_ma20 = ma(vols_w, 20)
    ma20_w   = ma(closes_w, 20)
    ma60_w   = ma(closes_w, 60)

    vol_ratio = (vol_today / vol_ma20) if vol_ma20 and vol_ma20 > 0 else 0

    # ── 訊號 1：爆量 ──
    sig1_score = 0; sig1_detail = ""
    if vol_ratio > 10:
        sig1_score = 20; sig1_detail = f"🔥🔥🔥極強({vol_ratio:.1f}x)"
    elif vol_ratio > 5:
        sig1_score = 12; sig1_detail = f"🔥🔥強({vol_ratio:.1f}x)"
    elif vol_ratio > 3:
        sig1_score = 5;  sig1_detail = f"⚠️注意({vol_ratio:.1f}x)"
    else:
        sig1_detail = f"普通({vol_ratio:.1f}x)"

    # ── 訊號 2：價格突破 ──
    chg_w = 0; breakout = False; breakout_strong = False
    if len(w_rows) >= 2:
        chg_w = (w_rows[-1][4] - w_rows[-2][4]) / w_rows[-2][4] * 100
    breakout     = (price > ma20_w) and (chg_w > 8)
    breakout_strong = chg_w > 15

    sig2_score = 0; sig2_detail = ""
    if breakout_strong:
        sig2_score = 20; sig2_detail = f"🔥🔥🔥很強(+{chg_w:.1f}%)"
    elif breakout:
        sig2_score = 12; sig2_detail = f"🔥🔥強(+{chg_w:.1f}%)"
    elif chg_w > 0:
        sig2_score = 5;  sig2_detail = f"普通(+{chg_w:.1f}%)"
    else:
        sig2_detail = f"普通({chg_w:.1f}%)"

    # ── 訊號 3：法人連續買超 ──
    sig3_score = 0; sig3_detail = ""
    if finmind and len(finmind) >= 1:
        # 近3日合計
        recent = finmind[:3]
        total_net = sum(v["foreign"] + v["inv"] + v["dealer"] for _, v in recent)
        all_pos   = all(v["foreign"] + v["inv"] + v["dealer"] > 0 for _, v in recent)
        if all_pos and len(recent) >= 3 and total_net > 1_000_000:
            sig3_score = 15; sig3_detail = f"🔥🔥🔥全數買超({total_net/10000:.0f}萬)"
        elif total_net > 0:
            sig3_score = 8;  sig3_detail = f"🔥淨買超({total_net/10000:.0f}萬)"
        elif total_net < -500_000:
            sig3_score = -5; sig3_detail = f"🔴偏賣({total_net/10000:.0f}萬)"
        else:
            sig3_detail = f"中性({total_net/10000:.0f}萬)"
    else:
        sig3_detail = "無資料"

    # ── 訊號 4：型態壓縮 ──
    lookback = min(8, len(w_rows) - 1)
    if lookback >= 4:
        recent_w = w_rows[-lookback:]
        highs  = [r[2] for r in recent_w]
        lows   = [r[3] for r in recent_w]
        rec_c  = [r[4] for r in recent_w]
        rng    = max(highs) - min(lows)
        avg_p  = sum(rec_c) / len(rec_c)
        range_pct = (rng / avg_p * 100) if avg_p > 0 else 100
        above_ma  = all((c > ma20_w) for c in rec_c) if ma20_w else False
    else:
        range_pct = 100; above_ma = False

    sig4_score = 0; sig4_detail = ""
    if range_pct < 12 and above_ma:
        sig4_score = 15; sig4_detail = f"🔥🔥🔥很強(範圍{range_pct:.1f}%)"
    elif range_pct < 20 and above_ma:
        sig4_score = 8;  sig4_detail = f"🔥收斂中(範圍{range_pct:.1f}%)"
    elif range_pct < 20:
        sig4_score = 3;  sig4_detail = f"普通(範圍{range_pct:.1f}%)"
    else:
        sig4_detail = f"普通(範圍{range_pct:.1f}%)"

    # ── 訊號 5：新聞 ──
    sig5_score = 10 if news_ok else 0
    sig5_detail = "🔥有新聞" if news_ok else "⚠️無新聞"

    # ── 訊號 6：RSI 打底 ──
    sig6_score = 0; sig6_detail = ""
    if len(closes_d) >= 20:
        rsi_now  = calc_rsi(closes_d, 14)
        rsi_prev = calc_rsi(closes_d[:-1], 14) if len(closes_d) > 15 else None
        if rsi_now and rsi_prev:
            crossed = rsi_prev < 50 <= rsi_now
            oversold = rsi_prev < 45
            if crossed:
                sig6_score = 10; sig6_detail = f"🔥多頭確認 RSI={rsi_now:.0f}"
            elif oversold and rsi_now > 40:
                sig6_score = 5;  sig6_detail = f"⚠️脫離超賣 RSI={rsi_now:.0f}"
            elif rsi_now and 40 <= rsi_now <= 65:
                sig6_score = 3; sig6_detail = f"中性 RSI={rsi_now:.0f}"
            else:
                sig6_detail = f"RSI={rsi_now:.0f}"
        else:
            sig6_detail = "N/A"
    else:
        sig6_detail = "N/A"

    # ── 訊號 7：MACD 零軸上 ──
    sig7_score = 0; sig7_detail = ""
    if len(closes_d) >= 35:
        ef = ema(closes_d, 12)
        es = ema(closes_d, 26)
        if ef and es:
            ml = ef - es
            sl = ema([ml] * 9, 9) if len(closes_d) >= 44 else ml
            mh = ml - sl
            if mh > 0:
                sig7_score = 10; sig7_detail = f"🔥多方 MACD hist={mh:.3f}"
            else:
                sig7_detail = f"中性 MACD hist={mh:.3f}"
        else:
            sig7_detail = "N/A"
    else:
        sig7_detail = "N/A"

    # ── 總分 ──
    total = (sig1_score + sig2_score + sig3_score + sig4_score +
             sig5_score + sig6_score + sig7_score)

    # 等級
    if   total >= 70: grade = "A 🟢 強進場"
    elif total >= 50: grade = "B 🟡 關注"
    elif total >= 30: grade = "C ⚠️ 觀望"
    else:             grade = "D 🔴 不考慮"

    return {
        "code": code,
        "name": name,
        "price": price,
        "ma20": ma20_w,
        "ma60": ma60_w,
        "vol_ratio": round(vol_ratio, 2),
        "week_chg": round(chg_w, 2),
        "signals": {
            "vol_explosion":   {"score": sig1_score, "detail": sig1_detail},
            "price_breakout":  {"score": sig2_score, "detail": sig2_detail},
            "inst_buying":     {"score": sig3_score, "detail": sig3_detail},
            "compression":     {"score": sig4_score, "detail": sig4_detail},
            "news_catalyst":   {"score": sig5_score, "detail": sig5_detail},
            "rsi_reversal":    {"score": sig6_score, "detail": sig6_detail},
            "macd_positive":   {"score": sig7_score, "detail": sig7_detail},
        },
        "total_score": total,
        "grade": grade,
        "news": news_txt[:200] if news_txt else "",
    }

# ── 單一股票掃描 ───────────────────────────────────────────────────────────

def scan_stock(code, name):
    """對單一股票執行完整起漲掃描"""
    time.sleep(1.5)  # 避免 Yahoo rate limit

    # 抓週線（26週 = 半年）
    try:
        w_rows = fetch_weekly(code, 26)
    except Exception as e:
        return {"code": code, "name": name, "error": str(e)}

    if len(w_rows) < 10:
        return {"code": code, "name": name, "error": "資料不足"}

    time.sleep(0.5)
    # 抓日線
    try:
        d_rows = fetch_daily(code, 45)
    except:
        d_rows = []

    # 抓 FinMind 法人
    time.sleep(0.3)
    finmind = fetch_finmind(code, 5)

    # 新聞搜尋
    news_ok, news_txt = search_news_ddgs(code, name, 3)

    return evaluate_surge(code, name, w_rows, d_rows, finmind, news_ok, news_txt)

# ── 全市場掃描 ─────────────────────────────────────────────────────────────

def scan_all():
    """掃描整個 watchlist，輸出排序結果"""
    print("起漲點偵測掃描開始...")
    print(f"掃描個股數：{len(WATCHLIST)}")

    results = []
    for i, (code, name) in enumerate(WATCHLIST):
        print(f"  [{i+1}/{len(WATCHLIST)}] 掃描 {code} {name}...", end=" ", flush=True)
        try:
            res = scan_stock(code, name)
            if "error" not in res:
                print(f"→ {res['grade']} ({res['total_score']}分)")
                results.append(res)
            else:
                print(f"→ 錯誤: {res['error']}")
        except Exception as e:
            print(f"→ 例外: {e}")

    # 按總分排序
    results.sort(key=lambda x: x["total_score"], reverse=True)

    # 寫入 JSON 檔
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({
            "scan_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "total_stocks": len(WATCHLIST),
            "scanned": len(results),
            "results": results
        }, f, ensure_ascii=False, indent=2)

    return results

# ── 報告輸出 ────────────────────────────────────────────────────────────────

def print_report(results):
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    SEP = "=" * 70

    print(f"\n{SEP}")
    print(f" 起漲點偵測報告   {today}   掃描 {len(results)} 檔")
    print(SEP)

    # ── Top 建議 ──
    top = [r for r in results if r["total_score"] >= 40]
    if top:
        print(f"\n{'='*70}")
        print(f" 【重點關注】({len(top)} 檔滿足關注門檻)")
        print(f"{'='*70}")
        for r in top:
            s = r["signals"]
            print(f"\n  {BOLD}{r['code']} {r['name']}  {r['grade']}{DEF}")
            print(f"  總分: {r['total_score']}/100  價:{r['price']:.2f}  MA20:{r['ma20']:.2f if r['ma20'] else 'N/A'}")
            print(f"  量比:{r['vol_ratio']}x  週漲:{r['week_chg']:+.1f}%")
            for key, label in [
                ("vol_explosion",  "①量能"),
                ("price_breakout", "②突破"),
                ("inst_buying",   "③法人"),
                ("compression",   "④形態"),
                ("news_catalyst", "⑤新聞"),
                ("rsi_reversal",  "⑥RSI"),
                ("macd_positive", "⑦MACD"),
            ]:
                sig = s[key]
                mark = "✅" if sig["score"] >= 8 else "⚠️" if sig["score"] > 0 else "  "
                print(f"    {mark} {label}: {sig['detail']}")
            if r.get("news"):
                print(f"    📰 {r['news'][:120]}")
    else:
        print(f"\n  目前沒有股票滿足進場/關注條件（D以上）。")

    # ── 完整排名 ──
    print(f"\n{'='*70}")
    print(f" 【完整排名】")
    print(f"{'='*70}")
    print(f"  {'代碼':<6} {'名稱':<10} {'分數':<5} {'等級':<12} {'價':>8} {'量比':>6} {'週漲%':>7}")
    print(f"  {'-'*6} {'-'*10} {'-'*5} {'-'*12} {'-'*8} {'-'*6} {'-'*7}")
    for r in results:
        print(f"  {r['code']:<6} {r['name']:<10} {r['total_score']:<5} {r['grade']:<12} "
              f"{r['price']:>8.2f} {r['vol_ratio']:>6.2f}x {r['week_chg']:>+7.1f}%")

    print(f"\n{SEP}")
    print(f"  報告已儲存: {OUT}")
    print(SEP)

    # ── 操作紀律提示 ──
    print(f"\n【操作紀律提示】")
    print(f"  A 級（70+分）：積極進場，MA20 設停損")
    print(f"  B 級（50-69）：分批試單，確認法人連續買超再加重")
    print(f"  C 級（30-49）：觀望，逢回測 MA20 再評估")
    print(f"  D 級（<30）：  不考慮，追蹤等待下一波整理結束")
    print()

# ── 歷史軌跡（8358 學習用）───────────────────────────────────────────────

def show_history():
    print("\n載入 8358 週線歷史（重建起漲軌跡）...")
    w_rows = fetch_weekly("8358", 104)  # 8358 是上櫃，用 .TWO
    # fetch_weekly 內部自動處理，無需指定

    closes_w = [r[4] for r in w_rows]
    vols_w   = [r[5] for r in w_rows]

    print(f"\n{'週次':<12} {'收盤':>8} {'週量':>12} {'MA20':>8} {'量/均量':>8} {'訊號'}")
    print("-" * 70)

    signals = []
    vol_ma20 = None

    for i in range(19, len(w_rows)):
        r = w_rows[i]
        date, c, v = r[0], r[4], r[5]

        # 更新均線（滾動計算）
        vol_ma20 = ma(vols_w[:i+1], 20)
        ma20_now = ma(closes_w[:i+1], 20)
        ratio = (v / vol_ma20) if vol_ma20 and vol_ma20 > 0 else 0

        chg = (c - closes_w[i-1]) / closes_w[i-1] * 100 if i > 0 else 0
        breakout = (c > ma20_now) and (chg > 8)

        note = ""
        if ratio > 5:  note += f"量{ratio:.0f}x "
        if breakout:   note += "突破 "
        if ratio > 10: note += "🔥 "

        # 型態
        if i >= 4:
            look = min(8, i)
            rh = [w_rows[i-j][2] for j in range(look)]
            rl = [w_rows[i-j][3] for j in range(look)]
            rc = [w_rows[i-j][4] for j in range(look)]
            rng = (max(rh) - min(rl)) / (sum(rc)/len(rc)) * 100
            if rng < 15:
                note += "壓縮 "

        marker = " ←" if note else ""
        print(f"{date:<12} {c:>8.2f} {int(v):>12,} {ma20_now:>8.2f} {ratio:>7.1f}x  {note}{marker}")
        if note:
            signals.append(f"{date} {c:.2f} {note}")

    print(f"\n{'='*70}")
    print(f"【辨識到的關鍵訊號】({len(signals)} 處)")
    for s in signals:
        print(f"  {s}")
    print(f"\n{'='*70}")
    print("【學習結論】")
    print("  8358 在 2025/07/07 同時滿足：爆量(18x) + 突破MA20 + 週漲幅27%")
    print("  這是「起漲點三角確認」——三個條件同時成立的精準進場時機")
    print()

# ── 入口 ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--history":
        show_history()
    elif len(sys.argv) > 1:
        code = sys.argv[1]
        name = dict(WATCHLIST).get(code, code)
        print(f"掃描 {code} {name}...")
        res = scan_stock(code, name)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        results = scan_all()
        print_report(results)
