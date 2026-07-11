#!/usr/bin/env python3
"""
surge_pick_full.py — 全市場七維度起漲點掃描（本地資料版）

對 C:/Users/Claw/Documents/StockInfos/backtest/history/ 下的所有股票
用本地歷史 JSON 計算七維度，輸出到 surge_pick_latest.json

七維度：
  ① 量能異變：週成交量 > 5×20週均量  → 20/12/5/0
  ② 價格突破：週漲幅 > 8% + 股價站上 MA20 → 20/12/5/0
  ③ 法人連續買超：三大法人近3日合計 → 15/8/5/0/-3/-5
  ④ 型態壓縮：8週高低 < 20% + 價格在MA20上 → 15/8/3/0
  ⑤ 新聞催化劑：（本地無資料 → 0）
  ⑥ RSI 打底：RSI(14) 從 <45 穿越 50 → 10/5/3/0
  ⑦ MACD 零軸上：MACD histogram > 0 → 10/0

用法：
  python surge_pick_full.py
"""
import json
import math
import ssl
import time
import urllib.request
import datetime
from pathlib import Path

# ── 路徑 ──────────────────────────────────────────────────────────────────
HIST_DIR = Path(r"C:\Users\Claw\Documents\StockInfos\backtest\history")
INST_DIR = Path(r"C:\Users\Claw\Documents\StockInfos\Institutional")

def load_institutional():
    """載入近 3 筆 TWSE 三大法人資料（過濾掉 FinMind 小檔案）"""
    files = sorted(INST_DIR.glob("*.json"), reverse=True)  # 新→舊
    data = {}
    twse_count = 0
    for f in files:
        if twse_count >= 3:
            break
        try:
            with open(f, encoding="utf-8") as fp:
                d = json.load(fp)
            # 只取 TWSE 來源的大檔案（>500 檔），過濾 FinMind 小檔案
            if d.get("summary", {}).get("source") != "TWSE_T86":
                continue
            if len(d.get("stocks", {})) < 500:
                continue
            twse_count += 1
            for code, vals in d.get("stocks", {}).items():
                if code not in data:
                    data[code] = []
                data[code].append(vals)
        except Exception:
            pass
    return data  # {code: [day1, day2, day3]}

INST_DATA = load_institutional()
OUT_FILE = Path(r"C:\Users\Claw\Documents\StockInfos\surge_pick_latest.json")

# ── 工具函式 ───────────────────────────────────────────────────────────────

def load_daily(code):
    """載入本地日線 JSON，回傳 [(date, open, high, low, close, volume), ...]"""
    path = HIST_DIR / f"{code}.json"
    if not path.exists():
        return []
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    rows = []
    for r in raw:
        if not all(k in r for k in ("date", "open", "high", "low", "close", "volume")):
            continue
        try:
            rows.append((
                r["date"],
                float(r["open"]), float(r["high"]),
                float(r["low"]),  float(r["close"]),
                float(r["volume"])
            ))
        except Exception:
            continue
    return rows


def to_weekly(rows):
    """日線轉週線（按 ISO week 聚合）"""
    if not rows:
        return []
    # group by (year, week)
    weeks = {}
    for date, o, h, l, c, v in rows:
        try:
            dt = datetime.datetime.strptime(date, "%Y-%m-%d")
        except Exception:
            continue
        key = (dt.isocalendar()[0], dt.isocalendar()[1])  # (year, week)
        if key not in weeks:
            weeks[key] = [o, h, l, c, v, date]
        else:
            w = weeks[key]
            weeks[key] = [w[0], max(w[1], h), min(w[2], l), c, w[4] + v, w[5]]
    # 轉成排序好的列表
    result = []
    for (yr, wk), vals in sorted(weeks.items()):
        result.append((vals[5], vals[0], vals[1], vals[2], vals[3], int(vals[4])))
    return result


def ema(data, period):
    if len(data) < period:
        return None
    k = 2 / (period + 1)
    ema_val = data[0]
    for v in data[1:]:
        ema_val = v * k + ema_val * (1 - k)
    return ema_val


def calc_rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        if diff > 0:
            gains.append(diff)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(diff))
    if not gains:
        return None
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


# ── 七維度評分函式 ─────────────────────────────────────────────────────────

def score_stock(code, name):
    """
    對單一股票計算七維度分數，回傳 dict。
    若資料不足，回傳 None。
    """
    daily = load_daily(code)
    if len(daily) < 60:
        return None

    dates  = [r[0] for r in daily]
    opens  = [r[1] for r in daily]
    highs  = [r[2] for r in daily]
    lows   = [r[3] for r in daily]
    closes = [r[4] for r in daily]
    vols   = [r[5] for r in daily]

    price = closes[-1]

    # ── 週線 ──────────────────────────────────────────────────────────────
    weekly = to_weekly(daily)
    if len(weekly) < 26:
        return None

    w_dates  = [r[0] for r in weekly]
    w_closes = [r[4] for r in weekly]
    w_vols   = [r[5] for r in weekly]

    # MA20 / MA60（週線）
    ma20_w = ema(w_closes[-26:-1], 20) if len(w_closes) >= 26 else None
    ma60_w = ema(w_closes[-60:-1], 60) if len(w_closes) >= 60 else None

    # ── ① 量能異變 ────────────────────────────────────────────────────────
    vol_ratio = 0.0
    if len(w_vols) >= 21:
        avg_vol_20 = sum(w_vols[-21:-1]) / 20
        vol_ratio = w_vols[-1] / avg_vol_20 if avg_vol_20 > 0 else 0.0

    if vol_ratio >= 8:
        sig1_score = 20; sig1_detail = f"🔥🔥🔥極強({vol_ratio:.1f}x)"
    elif vol_ratio > 5:
        sig1_score = 12; sig1_detail = f"🔥🔥強({vol_ratio:.1f}x)"
    elif vol_ratio > 3:
        sig1_score = 5;  sig1_detail = f"⚠️注意({vol_ratio:.1f}x)"
    else:
        sig1_score = 0;  sig1_detail = f"普通({vol_ratio:.1f}x)"

    # ── ② 價格突破 ────────────────────────────────────────────────────────
    chg_w = 0.0
    if len(w_closes) >= 2 and w_closes[-2] != 0:
        chg_w = (w_closes[-1] - w_closes[-2]) / w_closes[-2] * 100

    breakout     = (ma20_w is not None and price > ma20_w) and (chg_w > 8)
    breakout_strong = chg_w > 15

    if breakout_strong:
        sig2_score = 20; sig2_detail = f"🔥🔥🔥很強(+{chg_w:.1f}%)"
    elif breakout:
        sig2_score = 12; sig2_detail = f"🔥🔥強(+{chg_w:.1f}%)"
    elif chg_w > 0:
        sig2_score = 5;  sig2_detail = f"普通(+{chg_w:.1f}%)"
    else:
        sig2_score = 0;  sig2_detail = f"普通({chg_w:.1f}%)"

    # ── ③ 法人連續買超 ──────────────────────────────────────────────────
    inst_days = INST_DATA.get(code, [])
    if len(inst_days) >= 3:
        totals = [d.get("total", 0) for d in inst_days[:3]]
        all_pos = all(t > 0 for t in totals)
        sum_net = sum(totals)
        if all_pos and sum_net > 5_000_000:
            sig3_score = 15; sig3_detail = f"🔥🔥🔥全數買超({sum_net/10000:.0f}萬)"
        elif sum_net > 1_000_000:
            sig3_score = 8; sig3_detail = f"🔥淨買超({sum_net/10000:.0f}萬)"
        elif sum_net < -1_000_000:
            sig3_score = -5; sig3_detail = f"🔴偏賣({sum_net/10000:.0f}萬)"
        else:
            sig3_score = 0; sig3_detail = f"中性({sum_net/10000:.0f}萬)"
    elif len(inst_days) >= 1:
        total_net = inst_days[0].get("total", 0)
        if total_net > 2_000_000:
            sig3_score = 5; sig3_detail = f"🔥單日買超({total_net/10000:.0f}萬)"
        elif total_net < -1_000_000:
            sig3_score = -3; sig3_detail = f"🔴單日偏賣({total_net/10000:.0f}萬)"
        else:
            sig3_score = 0; sig3_detail = f"中性({total_net/10000:.0f}萬)"
    else:
        sig3_score = 0; sig3_detail = "⚠️無法人資料"

    # ── ④ 型態壓縮 ────────────────────────────────────────────────────────
    lookback = min(8, len(weekly) - 1)
    if lookback >= 4:
        recent_w = weekly[-lookback:]
        h_list = [r[2] for r in recent_w]
        l_list = [r[3] for r in recent_w]
        c_list = [r[4] for r in recent_w]
        rng = max(h_list) - min(l_list)
        avg_p = sum(c_list) / len(c_list)
        range_pct = (rng / avg_p * 100) if avg_p > 0 else 100
        above_ma = (ma20_w is not None) and all(c > ma20_w for c in c_list)
    else:
        range_pct = 100; above_ma = False

    if range_pct < 12 and above_ma:
        sig4_score = 15; sig4_detail = f"🔥🔥🔥很強(範圍{range_pct:.1f}%)"
    elif range_pct < 20 and above_ma:
        sig4_score = 8;  sig4_detail = f"🔥收斂中(範圍{range_pct:.1f}%)"
    elif range_pct < 20:
        sig4_score = 3;  sig4_detail = f"普通(範圍{range_pct:.1f}%)"
    else:
        sig4_score = 0;  sig4_detail = f"普通(範圍{range_pct:.1f}%)"

    # ── ⑤ 新聞催化劑（本地無資料 → 0）───────────────────────────────────
    sig5_score = 0; sig5_detail = "⚠️無本地資料"

    # ── ⑥ RSI 打底 ────────────────────────────────────────────────────────
    if len(closes) >= 20:
        rsi_now  = calc_rsi(closes, 14)
        rsi_prev = calc_rsi(closes[:-1], 14) if len(closes) > 15 else None
        if rsi_now is not None and rsi_prev is not None:
            crossed = rsi_prev < 50 <= rsi_now
            oversold = rsi_prev < 45
            if crossed:
                sig6_score = 10; sig6_detail = f"🔥多頭確認 RSI={rsi_now:.0f}"
            elif oversold and rsi_now > 40:
                sig6_score = 5;  sig6_detail = f"⚠️脫離超賣 RSI={rsi_now:.0f}"
            elif 40 <= rsi_now <= 65:
                sig6_score = 3; sig6_detail = f"中性 RSI={rsi_now:.0f}"
            else:
                sig6_score = 0; sig6_detail = f"RSI={rsi_now:.0f}"
        else:
            sig6_score = 0; sig6_detail = "N/A"
    else:
        sig6_score = 0; sig6_detail = "N/A"

    # ── ⑦ MACD 零軸上 ────────────────────────────────────────────────────
    if len(closes) >= 35:
        ef = ema(closes, 12)
        es = ema(closes, 26)
        if ef is not None and es is not None:
            ml = ef - es
            sl_val = ema(closes[-33:-1], 9) if len(closes) >= 44 else ml
            if sl_val is not None:
                mh = ml - sl_val
                if mh > 0:
                    sig7_score = 10; sig7_detail = f"🔥多方 MACD hist={mh:.3f}"
                else:
                    sig7_score = 0; sig7_detail = f"中性 MACD hist={mh:.3f}"
            else:
                sig7_score = 0; sig7_detail = "N/A"
        else:
            sig7_score = 0; sig7_detail = "N/A"
    else:
        sig7_score = 0; sig7_detail = "N/A"

    # ── 總分 ──────────────────────────────────────────────────────────────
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
        "price": round(price, 2),
        "ma20": round(ma20_w, 2) if ma20_w else None,
        "ma60": round(ma60_w, 2) if ma60_w else None,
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
        "news": "",
    }


# ── 全市場掃描 ─────────────────────────────────────────────────────────────

def build_name_map():
    """從 TWSE CSV + TPEX JSON 建立股票代碼→名稱對照表"""
    import csv, json, glob

    names = {}

    # TWSE（上市）
    latest_twse = sorted(glob.glob(
        r"C:\Users\Claw\Documents\StockInfos\TWSE_MI_INDEX.*.csv"))
    if latest_twse:
        with open(latest_twse[-1], encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) > 9 and row[0].isdigit() and len(row[0]) == 4:
                    names[row[0]] = row[1].strip()

    # TPEX（上櫃）
    tpex_path = r"C:\Users\Claw\Documents\StockInfos\TPEX_quotes.20260615.json"
    try:
        with open(tpex_path, encoding="utf-8") as f:
            for item in json.load(f):
                code = item.get("SecuritiesCompanyCode", "").strip()
                name = item.get("CompanyName", "").strip()
                if code.isdigit() and len(code) == 4:
                    names[code] = name
    except Exception:
        pass

    return names

STOCK_NAMES = build_name_map()


def scan_universe():
    """對全市場所有股票執行七維度掃描"""
    # 取得所有股票代碼（排除指數）
    all_files = list(HIST_DIR.glob("*.json"))
    codes = sorted({f.stem for f in all_files if not f.stem.startswith("^")})
    print(f"全市場股票數：{len(codes)} 檔")

    results = []
    done = 0
    for code in codes:
        name = STOCK_NAMES.get(code, code)
        r = score_stock(code, name)
        if r is not None:
            results.append(r)
        done += 1
        if done % 200 == 0:
            print(f"  已處理 {done}/{len(codes)} 檔，已找到 {len(results)} 檔有效資料")

    # 依總分排序
    results.sort(key=lambda x: x["total_score"], reverse=True)
    return results


# ── 主程式 ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("七維度全市場掃描開始...")
    t0 = time.time()
    results = scan_universe()
    elapsed = time.time() - t0

    # 寫入輸出檔
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\n掃描完成！{len(results)} 檔有完整資料，耗時 {elapsed:.1f} 秒")
    print(f"結果寫入：{OUT_FILE}")

    # 統計各等級
    a_cnt = sum(1 for r in results if r["grade"].startswith("A"))
    b_cnt = sum(1 for r in results if r["grade"].startswith("B"))
    c_cnt = sum(1 for r in results if r["grade"].startswith("C"))
    d_cnt = sum(1 for r in results if r["grade"].startswith("D"))

    print(f"\n等級分佈：")
    print(f"  A 🟢 強進場（≥70分）：{a_cnt} 檔")
    print(f"  B 🟡 關注（≥50分）：  {b_cnt} 檔")
    print(f"  C ⚠️ 觀望（≥30分）：  {c_cnt} 檔")
    print(f"  D 🔴 不考慮（<30分）：{d_cnt} 檔")

    # Top 20 一覽
    print(f"\nTop 20（總分排序）：")
    print(f"{'代碼':<6} {'名稱':<10} {'總分':>4}  {'等級':<12}  ①{'':>3} ②{'':>3} ③{'':>3} ④{'':>3} ⑥{'':>3} ⑦{'':>3}")
    print("-" * 75)
    for r in results[:20]:
        s = r["signals"]
        print(f"{r['code']:<6} {r['name']:<10} {r['total_score']:>4}  {r['grade']:<12}  "
              f"{s['vol_explosion']['score']:>3} {s['price_breakout']['score']:>3} "
              f"{s['inst_buying']['score']:>3} {s['compression']['score']:>3} "
              f"{s['rsi_reversal']['score']:>3} {s['macd_positive']['score']:>3}")
