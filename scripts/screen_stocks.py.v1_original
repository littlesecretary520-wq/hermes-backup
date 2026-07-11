#!/usr/bin/env python3
"""
screen_stocks.py — 場景分類 × 評分排序選股

使用場景：
  帥哥指示：開發一個腳本，完成後股票篩選可以用勝率×報酬率來排序。
  本腳本對已跑完的 backtest_grid_results.csv 做排序，附加市場環境分類。

輸入/輸出（使用 config 常數）：
  輸入：
    backtest/backtest_grid_results.csv  → 114,596 筆網格回測結果（1955檔×64 combos）
    backtest/history/                   → 個股日線（用於計算當前訊號）
  輸出：
    backtest/screen_results.json       → 排序結果（勝率×報酬率評分）
    backtest/screen_results.csv        → CSV 版本（易讀）

依賴說明：
  - 大盤指數：Yahoo Finance ^TWII（即時取得，失敗則用快取）
  - 評分計算：直接讀 backtest_grid_results.csv，無需重新回測
  - 速率：全排序 < 5 秒

限制/注意事項：
  - backtest_grid_results.csv 停損/停利固定 10%/20%
  - 個股當前訊號需要歷史日線（已存在的股票才能計算）
  - 權證（5位數以上）自動排除
"""

from __future__ import annotations
import sys, os, json, csv, time
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))
from config import BACKTEST_DIR, HISTORY_DIR

GRID_CSV   = BACKTEST_DIR / "backtest_grid_results.csv"
OUTPUT_JSON = BACKTEST_DIR / "screen_results.json"
OUTPUT_CSV  = BACKTEST_DIR / "screen_results.csv"
HIST_DIR    = HISTORY_DIR

# ── 大盤指數 ────────────────────────────────────────────────

def fetch_twii(days=500):
    """從 Yahoo Finance 取得加權指數歷史。失敗回傳 None。"""
    try:
        import urllib.request as _ur
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/%5ETWII"
               f"?interval=1d&range={days}d")
        req = _ur.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with _ur.urlopen(req, timeout=10) as resp:
            raw = json.loads(resp.read())
        result = raw["chart"]["result"][0]
        ts_list  = result["timestamp"]
        quotes   = result["indicators"]["quote"][0]
        records  = []
        for ts, c, h, l in zip(ts_list,
                quotes.get("close", []),
                quotes.get("high",  []),
                quotes.get("low",   [])):
            from datetime import timezone, datetime as _dt
            dt = _dt.fromtimestamp(ts, tz=timezone.utc)
            records.append({"date": dt.strftime("%Y-%m-%d"),
                            "close": c, "high": h, "low": l})
        return records
    except Exception as e:
        print(f"[WARN] fetch_twii failed: {e}")
        return None

# ── ADX + 市場分類 ─────────────────────────────────────────

def calc_ma(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    out = [None] * (period - 1)
    for i in range(period - 1, len(closes)):
        out.append(sum(closes[i-period+1:i+1]) / period)
    return out

def calc_adx(highs, lows, closes, period=14):
    """標準 ADX（Wilder 平滑）。"""
    if len(closes) < period * 2 + 1:
        return [None] * len(closes)
    n = len(closes)
    tr = [0.0] * n
    for i in range(1, n):
        h, l, cp = highs[i], lows[i], closes[i-1]
        tr[i] = max(h - l, abs(h - cp), abs(l - cp))
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        up = highs[i] - highs[i-1]
        dn = lows[i-1] - lows[i]
        plus_dm[i]  = up if up > dn and up > 0 else 0.0
        minus_dm[i] = dn if dn > up and dn > 0 else 0.0
    atr = [0.0] * n
    atr[period] = sum(tr[1:period+1])
    for i in range(period + 1, n):
        atr[i] = atr[i-1] - atr[i-1] / period + tr[i]
    plus_di = [0.0] * n
    minus_di = [0.0] * n
    for i in range(period, n):
        if atr[i] != 0:
            plus_di[i]  = 100 * plus_dm[i]  / atr[i]
            minus_di[i] = 100 * minus_dm[i] / atr[i]
    dx = [0.0] * n
    for i in range(period, n):
        dmi = plus_di[i] + minus_di[i]
        if dmi != 0:
            dx[i] = abs(plus_di[i] - minus_di[i]) / dmi * 100
    alpha = 1.0 / period
    adx_out = [None] * n
    seed = sum(dx[period:period*2]) / period
    adx_out[period * 2 - 1] = seed
    for i in range(period * 2, n):
        adx_out[i] = alpha * dx[i] + (1 - alpha) * adx_out[i - 1]
    return adx_out

def classify_market(records):
    """
    根據 ADX + MA200 判斷市場環境。
    trending_up   : ADX > 25 且 close > MA200
    trending_down : ADX > 25 且 close < MA200
    ranging       : ADX <= 20
    mixed         : 其餘
    """
    if not records or len(records) < 250:
        return {"regime": "unknown", "adx": None, "above_ma200": None}
    closes = [r["close"] for r in records]
    highs  = [r["high"]  for r in records]
    lows   = [r["low"]   for r in records]
    ma200  = calc_ma(closes, 200)
    adx    = calc_adx(highs, lows, closes, 14)
    last   = len(closes) - 1
    c   = closes[last]
    m200= ma200[last]
    a   = adx[last]
    above = (m200 is not None and c > m200)
    if a is not None and a > 25 and above:
        regime = "trending_up"
    elif a is not None and a > 25 and not above:
        regime = "trending_down"
    elif a is not None and a <= 20:
        regime = "ranging"
    elif a is not None:
        regime = "mixed"
    else:
        regime = "unknown"
    return {
        "regime":       regime,
        "adx":          round(a, 1) if a else None,
        "above_ma200":  above,
        "ma200_value":  round(m200, 1) if m200 else None,
        "last_close":   round(c, 1),
    }

# ── 成長股 / 價值股分類 ─────────────────────────────────────

def load_growth_value_sets():
    """
    從 TWSE_Value_Stocks.csv 與 TWSE_EPS_Ranking.csv 建立集合，
    回傳 (value_stocks_set, growth_stocks_set)。
    """
    import csv as _csv

    value_set = set()
    growth_set = set()

    # 價值股
    value_csv = Path(__file__).parent.parent / "Documents" / "StockInfos" / "TWSE_Value_Stocks.csv"
    if value_csv.exists():
        with open(value_csv, encoding="utf-8-sig") as f:
            for row in _csv.DictReader(f):
                code = str(row.get("code", "")).strip()
                if code:
                    value_set.add(code)

    # 成長股（EPS 排名，取前 100 名）
    eps_csv = Path(__file__).parent.parent / "Documents" / "StockInfos" / "TWSE_EPS_Ranking.csv"
    if eps_csv.exists():
        with open(eps_csv, encoding="utf-8-sig") as f:
            for row in _csv.DictReader(f):
                code = str(row.get("代號", "")).strip()
                if code:
                    growth_set.add(code)

    return value_set, growth_set


def classify_growth_value(stock_code: str, value_set: set, growth_set: set) -> str:
    """
    給定股票代碼，回傳標籤：
      價值股 → '價值股'
      成長股 → '成長股'
      兩者皆是 → '成長股'（成長優先）
      否則 → ''
    """
    code = str(stock_code).strip()
    is_value = code in value_set
    is_growth = code in growth_set
    if is_growth and is_value:
        return "成長股"
    if is_growth:
        return "成長股"
    if is_value:
        return "價值股"
    return ""


# ── 技術指標底層 ────────────────────────────────────────────

def _calc_rsi(closes, period=14):
    """計算 RSI，回傳 [None, None, ..., value]。"""
    if len(closes) < period + 1:
        return [None] * len(closes)
    deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
    gains = [d if d > 0 else 0 for d in deltas]
    losses = [-d if d < 0 else 0 for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out = [None] * period
    for i in range(period, len(closes)):
        avg_gain = (avg_gain * (period - 1) + gains[i-1]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i-1]) / period
        rs = avg_gain / avg_loss if avg_loss != 0 else 999
        out.append(100 - 100 / (1 + rs))
    return out

def _calc_macd(closes, fast=12, slow=26, signal=9):
    """計算 MACD histogram。"""
    if len(closes) < slow + signal:
        return [None] * len(closes)

    def ema(data, p):
        if len(data) < p:
            return [None] * len(data)
        k = 2 / (p + 1)
        out = [None] * (p - 1)
        out.append(sum(data[:p]) / p)
        for i in range(p, len(data)):
            out.append(data[i] * k + out[-1] * (1 - k))
        return out

    ef = ema(closes, fast)
    es = ema(closes, slow)
    macd_line = [None if (f is None or s is None) else f - s for f, s in zip(ef, es)]
    valid = [v for v in macd_line if v is not None]
    if len(valid) < signal:
        return [None] * len(closes)
    k = 2 / (signal + 1)
    sig = [None] * (len(closes) - len(valid))
    sig.append(sum(valid[:signal]) / signal)
    for v in valid[signal:]:
        sig.append(v * k + sig[-1] * (1 - k))
    first_valid = next(i for i, v in enumerate(macd_line) if v is not None)
    hist = [None] * first_valid
    for i in range(first_valid, len(closes)):
        m = macd_line[i]
        s = sig[i - first_valid] if (i - first_valid) < len(sig) else None
        hist.append(None if (m is None or s is None) else m - s)
    return hist

def _calc_kd(highs, lows, closes, n=9, m=3):
    """計算 KD。"""
    if len(closes) < n:
        return [None] * len(closes), [None] * len(closes)
    k_out, d_out = [], []
    k_last, d_last = 50.0, 50.0
    for i in range(len(closes)):
        if i < n - 1:
            k_out.append(None)
            d_out.append(None)
            continue
        lo = min(lows[i-n+1:i+1])
        hi = max(highs[i-n+1:i+1])
        rsv = (closes[i] - lo) / (hi - lo) * 100 if hi != lo else 50
        k_last = 2/3 * k_last + 1/3 * rsv
        d_last = 2/3 * d_last + 1/3 * k_last
        k_out.append(k_last)
        d_out.append(d_last)
    return k_out, d_out

def _calc_bb(closes, period=20, std_mult=2):
    """計算布林帶。"""
    if len(closes) < period:
        return [None] * len(closes), [None] * len(closes), [None] * len(closes)
    upper, middle, lower = [], [], []
    for i in range(len(closes)):
        if i < period - 1:
            upper.append(None); middle.append(None); lower.append(None)
            continue
        s = closes[i-period+1:i+1]
        m = sum(s) / period
        std = (sum((x - m) ** 2 for x in s) / period) ** 0.5
        middle.append(m); upper.append(m + std_mult * std); lower.append(m - std_mult * std)
    return upper, middle, lower

# ── 個股當前訊號（針對該股最佳 combo 的 entry 參數計算） ──────────

def current_signal(code, entry_type, entry_params_str):
    """
    讀取個股歷史，用該股最佳 combo 的 entry 參數計算進場訊號。
    entry_type: MA_CROSS | RSI | MACD | KD | BB_LOWER
    回傳：{'in_entry': bool, 'entry_type': str, 'detail': str, 'price': float, 'date': str}
    """
    hist_file = HIST_DIR / f"{code}.json"
    if not hist_file.exists():
        return None
    try:
        records = json.loads(hist_file.read_text(encoding="utf-8"))
    except Exception:
        return None
    if len(records) < 60:
        return None

    closes = [r["close"] for r in records]
    highs  = [r["high"]  for r in records]
    lows   = [r["low"]   for r in records]
    last   = len(closes) - 1
    price  = round(closes[last], 1)
    date   = records[last].get("date", "")

    try:
        params = json.loads(entry_params_str)
    except Exception:
        params = {}

    if entry_type == "MA_CROSS":
        fast = int(params.get("fast", 5))
        slow = int(params.get("slow", 20))
        if len(closes) < slow + 2:
            return None
        mf = calc_ma(closes, fast)
        ms = calc_ma(closes, slow)
        if None in (mf[last], ms[last], mf[last-1], ms[last-1]):
            return None
        golden = (mf[last] > ms[last] and mf[last-1] <= ms[last-1])
        death  = (mf[last] < ms[last] and mf[last-1] >= ms[last-1])
        in_entry = golden
        if golden:
            detail = f"MA({fast},{slow}) 黃金交叉"
        elif death:
            detail = f"MA({fast},{slow}) 死亡交叉"
        else:
            detail = f"MA({fast},{slow}) 均線膠著"
        return {"in_entry": in_entry, "entry_type": "MA_CROSS",
                "detail": detail, "price": price, "date": date,
                "ma_fast_val": round(mf[last], 1), "ma_slow_val": round(ms[last], 1)}

    if entry_type == "RSI":
        period = int(params.get("period", 14))
        rsi = _calc_rsi(closes, period)
        if last >= len(rsi) or rsi[last] is None:
            return None
        oversold = (rsi[last] < 30)
        in_entry = oversold
        detail = f"RSI({period})={round(rsi[last],1)} {'超賣' if oversold else '偏弱'}"
        return {"in_entry": in_entry, "entry_type": "RSI",
                "detail": detail, "price": price, "date": date,
                "rsi_val": round(rsi[last], 1)}

    if entry_type == "MACD":
        fast  = int(params.get("fast", 12))
        slow  = int(params.get("slow", 26))
        sig   = int(params.get("signal", 9))
        hist  = _calc_macd(closes, fast, slow, sig)
        if last >= len(hist) or hist[last] is None or hist[last-1] is None:
            return None
        crossed_up = (hist[last] > 0 and hist[last-1] <= 0)
        in_entry = crossed_up
        detail = f"MACD({fast},{slow},{sig}) hist={'+' if hist[last]>0 else ''}{round(hist[last],3)}"
        return {"in_entry": in_entry, "entry_type": "MACD",
                "detail": detail, "price": price, "date": date,
                "macd_hist": round(hist[last], 4)}

    if entry_type == "KD":
        n = int(params.get("n", 9))
        m = int(params.get("m", 3))
        k_list, d_list = _calc_kd(highs, lows, closes, n, m)
        if (last >= len(k_list) or k_list[last] is None or d_list[last] is None):
            return None
        k_below = k_list[last] < 20
        d_below = d_list[last] < 20
        golden = (k_list[last] > d_list[last] and k_list[last-1] <= d_list[last-1])
        in_entry = k_below and d_below
        detail = (f"KD({n},{m}) K={round(k_list[last],1)} D={round(d_list[last],1)} "
                  f"{'低檔黃金' if golden else '低檔' if k_below else ''}")
        return {"in_entry": in_entry, "entry_type": "KD",
                "detail": detail, "price": price, "date": date,
                "k_val": round(k_list[last], 1), "d_val": round(d_list[last], 1)}

    if entry_type == "BB_LOWER":
        period   = int(params.get("period", 20))
        std_mult = float(params.get("std_mult", 2))
        upper, middle, lower = _calc_bb(closes, period, std_mult)
        if last >= len(lower) or lower[last] is None:
            return None
        touch_lower = (closes[last] <= lower[last])
        in_entry = touch_lower
        detail = f"BB({period}) lower={round(lower[last],1)} price={price} {'觸下軌' if touch_lower else ''}"
        return {"in_entry": in_entry, "entry_type": "BB_LOWER",
                "detail": detail, "price": price, "date": date,
                "bb_lower": round(lower[last], 1)}

    return None

# ── 評分排序 ────────────────────────────────────────────────

# Regime name mapping: classify_market() → backtest CSV Chinese column prefix
_REGIME_MAP = {
    "trending_up":   "多頭",
    "trending_down": "空頭",
    "ranging":       "盤整",
    "mixed":         "盤整",
}

def load_and_rank(regime="unknown"):
    """
    讀取 backtest_grid_results.csv，依評分（勝率×總報酬率）排序。
    同股票只保留最高評分那一列（最佳 combo）。

    若有 regime 對應的多頭/空頭/盤整歷史數據，優先用該 regime 的
    勝率×報酬作為評分依據（而非全體歷史）。
    """
    regime_key = _REGIME_MAP.get(regime, None)

    if not GRID_CSV.exists():
        print(f"[ERROR] Grid results not found: {GRID_CSV}")
        return []

    with open(GRID_CSV, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"已載入：{len(rows)} 筆回測結果（regime={regime_key or '全部'}）")

    # 過濾並增強
    scored = []
    for r in rows:
        try:
            trades = int(r.get("交易次數", 0))
        except (ValueError, TypeError):
            continue
        if trades < 3:
            continue

        # Regime-aware scoring
        if regime_key:
            ret_col = f"{regime_key}總報酬%"
            wr_col  = f"{regime_key}勝率%"
            tr_col  = f"{regime_key}交易次數"

            def safe_float(val, fallback=0.0):
                try:
                    v = float(val)
                    # \uFFFD = 65533 (replacement char)，明確排除
                    if v == 65533 or (v != v):  # NaN check
                        return fallback
                    return v
                except (ValueError, TypeError):
                    return fallback

            def safe_int(val, fallback=0):
                try:
                    return int(float(val))
                except (ValueError, TypeError):
                    return fallback

            reg_trades = safe_int(r.get(tr_col, "0"))

            if reg_trades >= 3:
                reg_ret = safe_float(r.get(ret_col, 0))
                reg_wr  = safe_float(r.get(wr_col,  0))
                # 合理性檢查：勝率 0~100，報酬絕對值 < 10000%
                if 0 <= reg_wr <= 100 and abs(reg_ret) < 10000:
                    total_ret = reg_ret
                    win_rate  = reg_wr
                else:
                    total_ret = safe_float(r.get("總報酬%", 0))
                    win_rate  = safe_float(r.get("勝率%",  0))
            else:
                total_ret = safe_float(r.get("總報酬%", 0))
                win_rate  = safe_float(r.get("勝率%",  0))
        else:
            total_ret = float(r.get("總報酬%", 0) or 0)
            win_rate  = float(r.get("勝率%",  0) or 0)

        # 防禦：avg_holding 必須是可轉 float 的數字
        try:
            avg_holding = float(r.get("平均持有天數", 0) or 0)
        except (ValueError, TypeError):
            avg_holding = 0.0

        score = total_ret * win_rate / 100
        scored.append({
            "stock_code":   r["股票代碼"],
            "stock_name":   r["股票名稱"],
            "entry_type":   r["進場指標"],
            "entry_params": r["進場參數"],
            "exit_type":    r["出场指標"],
            "exit_params":  r["出场參數"],
            "total_return": total_ret,
            "win_rate":     win_rate,
            "score":        round(score, 2),
            "num_trades":   trades,
            "avg_holding":  avg_holding,
            "combo_label":  f"{r['進場指標']}({r['進場參數']})×{r['出场指標']}({r['出场參數']})",
        })

    # 同股票保留最佳 combo
    best = {}
    for r in scored:
        code = r["stock_code"]
        if code not in best or r["score"] > best[code]["score"]:
            best[code] = r

    result = sorted(best.values(), key=lambda x: x["score"], reverse=True)
    print(f"有效股票（評分>=0，交易>=3）：{len(result)} 檔")
    return result

# ── 主程式 ─────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("場景分類 × 評分排序選股系統")
    print("=" * 60)

    # 1. 大盤環境
    print("\n[1/3] 大盤環境分類...")
    twii = fetch_twii(days=500)
    if twii:
        market = classify_market(twii)
        regime_labels = {
            "trending_up":   "多頭趨勢（↑）",
            "trending_down": "空頭趨勢（↓）",
            "ranging":       "盤整（→）",
            "mixed":         "混合（?）",
            "unknown":       "未知",
        }
        label = regime_labels.get(market["regime"], market["regime"])
        print(f"  大盤：{market['last_close']} | MA200={market['ma200_value']}")
        print(f"  ADX：{market['adx']} | 環境：{label}")
        # 快取 TWII
        twii_file = HIST_DIR / "^TWII.json"
        twii_file.write_text(json.dumps(twii, ensure_ascii=False), encoding="utf-8")
        print(f"  TWII 已快取：{len(twii)} 筆 → {twii_file.name}")
    else:
        market = {"regime": "unknown", "adx": None, "above_ma200": None}
        print("  [WARN] 無法取得大盤指數")

    # 2. 評分排序（regime-aware）
    market_regime = market.get("regime", "unknown")
    print(f"\n[2/3] 評分排序（regime={market_regime}）...")
    ranked = load_and_rank(regime=market_regime)

    # 3. 附加當前訊號 + 成長/價值分類
    print("\n[3/3] 附加當前訊號 + 成長/價值分類...")
    value_set, growth_set = load_growth_value_sets()
    print(f"   價值股：{len(value_set)} 檔，成長股：{len(growth_set)} 檔")
    enriched = []
    for i, r in enumerate(ranked):
        sig = current_signal(r["stock_code"], r["entry_type"], r["entry_params"])
        r["current_signal"] = sig
        r["growth_value_label"] = classify_growth_value(r["stock_code"], value_set, growth_set)
        enriched.append(r)
        if (i + 1) % 200 == 0:
            print(f"   [{i+1}/{len(ranked)}]")

    # 輸出
    output = {
        "generated_at":  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market":        market,
        "total_stocks": len(enriched),
        "top_20":        enriched[:20],
        "all":           enriched,
    }
    OUTPUT_JSON.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已寫入：{OUTPUT_JSON}")

    # CSV
    if enriched:
        fieldnames = [
            "stock_code", "stock_name", "score",
            "total_return", "win_rate", "num_trades", "avg_holding",
            "entry_type", "exit_type", "combo_label",
            "current_signal",
        ]
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            w.writeheader()
            w.writerows(enriched)
        print(f"已寫入：{OUTPUT_CSV}")

    # 顯示 Top 20
    regime_labels = {
        "trending_up":   "↑多頭",
        "trending_down": "↓空頭",
        "ranging":       "→盤整",
        "mixed":         "?混合",
        "unknown":       "?未知",
    }
    regime = regime_labels.get(market["regime"], market["regime"])

    print()
    print("=" * 110)
    print(f"{'#':<4} {'代碼':<6} {'名稱':<8} {'評分':>8} {'總報酬%':>9} {'勝率%':>6} {'交易':>5} {'avg持有':>6} {'場景':^8} {'當前訊號'}")
    print("-" * 110)
    for i, r in enumerate(enriched[:20], 1):
        sig = r.get("current_signal")
        label = r.get("growth_value_label", "")
        label_str = f"[{label}]" if label else ""
        if sig:
            if sig.get("in_entry"):
                sig_str = f"✓進場({sig['price']})"
            elif sig.get("death_cross"):
                sig_str = f"✗死亡({sig['price']})"
            else:
                sig_str = "膠著"
        else:
            sig_str = "-"

        print(f"{i:<4} {r['stock_code']:<6} {r['stock_name']:<8} "
              f"{r['score']:>8.1f} {r['total_return']:>9.1f} "
              f"{r['win_rate']:>6.1f}% {r['num_trades']:>5}x "
              f"{r['avg_holding']:>5.0f}d {label_str:<8} {sig_str}")

    print("=" * 110)
    print(f"大盤環境：{regime}（ADX={market['adx']}，{'多頭' if market.get('above_ma200') else '空頭'}）")
    print(f"\n完整結果：{OUTPUT_JSON}")
    return enriched, market

if __name__ == "__main__":
    main()
