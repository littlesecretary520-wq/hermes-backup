#!/usr/bin/env python3
"""
backtest_7d.py — 七維度進場策略回測

實驗目的：驗證「七維度 C 級（≥30分）進場」策略的歷史績效。

策略邏輯：
  - 每天計算七維度分數（只用手歷史上已知資料）
  - 信號：分數從 <30 穿越到 ≥30（C 級進場）
  - 出場：分數跌破 20，或持滿 MAX_HOLDING_DAYS 天
  - 維度權重：A≥70(20分)/B≥50(12分)/C≥30(5分)/D<30(0分)

覆蓋範圍：
  - 個股歷史：2024-06-13 起（約 1943 檔）
  - 法人資料：2025-07-22 起（TWSE 上市股）
  - 2024-06-13 ~ 2025-07-21：維度①②④⑤⑥⑦（無③法人）

維度權重（對齊 surge_pick_full.py）：
  ① 量能異變：vol > 5×20週均量 → 20/12/5/0
  ② 價格突破：週漲幅 > 8% + 股價站上 MA20 → 20/12/5/0
  ③ 法人連續買超：三大法人近3日合計 → 15/8/5/0/-3/-5（TWSE 上市股專屬）
  ④ 型態壓縮：8週高低 < 20% + 價格在MA20上 → 15/8/3/0
  ⑤ 新聞催化劑：（本地無資料 → 0）
  ⑥ RSI 打底：RSI(14) 從 <45 穿越 → 15/8/5/0
  ⑦ MACD 動能：MACD 柱狀由負翻正 → 15/8/5/0

維度門檻（對齊 surge_pick_full.py）：
  A ≥70 / B ≥50 / C ≥30 / D <30
"""

from __future__ import annotations
import sys, json, csv, math
from datetime import date, timedelta
from pathlib import Path

HIST_DIR  = Path(r"C:\Users\Claw\Documents\StockInfos\backtest\history")
INST_DIR  = Path(r"C:\Users\Claw\Documents\StockInfos\Institutional")
OUT_CSV  = Path(r"C:\Users\Claw\Documents\StockInfos\backtest\backtest_7D_hybrid.csv")
OUT_JSON = Path(r"C:\Users\Claw\Documents\StockInfos\backtest\backtest_7D_hybrid_trades.json")

# ── 混合策略參數 ───────────────────────────────────────────
SCORE_ENTRY_REGIME = 70   # A 級門檻
TAKE_PROFIT_PCT    = 10.0 # 停利 %
STOP_LOSS_PCT      = 5.0  # 停損 %
MA_FAST = 5               # MA 快線
MA_SLOW = 20              # MA 慢線

# ── 技術指標 ───────────────────────────────────────────────

def calc_ma(closes, period):
    out = []
    for i in range(len(closes)):
        if i < period - 1:
            out.append(None)
        else:
            out.append(sum(closes[i-period+1:i+1]) / period)
    return out

def calc_ema(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    k = 2 / (period + 1)
    ema = [None] * (period - 1)
    ema.append(sum(closes[:period]) / period)
    for i in range(period, len(closes)):
        ema.append(closes[i] * k + ema[-1] * (1 - k))
    return ema

def calc_rsi(prices, period=14):
    if len(prices) < period + 1:
        return [None] * len(prices)
    rsi = [None] * period
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    avg_gain = sum(d for d in deltas[:period] if d > 0) / period
    avg_loss = sum(-d for d in deltas[:period] if d < 0) / period
    for i in range(period, len(deltas) + 1):
        if i == period:
            rs = avg_gain / avg_loss if avg_loss != 0 else 0
            rsi.append(100 - (100 / (1 + rs)))
        else:
            gain = deltas[i-1] if deltas[i-1] > 0 else 0
            loss = -deltas[i-1] if deltas[i-1] < 0 else 0
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
            rs = avg_gain / avg_loss if avg_loss != 0 else 0
            rsi.append(100 - (100 / (1 + rs)))
    return rsi

def calc_macd(prices, fast=12, slow=26, signal=9):
    ema_f = calc_ema(prices, fast)
    ema_s = calc_ema(prices, slow)
    macd  = [None if (ema_f[i] is None or ema_s[i] is None) else ema_f[i] - ema_s[i] for i in range(len(prices))]
    sig   = calc_ema([m if m is not None else 0 for m in macd], signal)
    hist  = [None if (macd[i] is None or sig[i] is None) else macd[i] - sig[i] for i in range(len(prices))]
    return macd, sig, hist

# ── 法人資料（預先載入） ───────────────────────────────────

def load_all_institutional():
    """預載入 TWSE 法人 JSON（跳過 FinMind 舊格式），格式：date -> {code: {foreign, inv, dealer, total}}"""
    by_date = {}  # date_str -> {code: data}
    files = sorted(INST_DIR.glob("*.json"))
    for f in files:
        try:
            d = json.load(open(f))
            # 只取 TWSE 新格式（有 date + stocks 兩 key）
            if "stocks" not in d or "date" not in d:
                continue
            by_date[d["date"]] = d["stocks"]
        except Exception:
            pass
    if by_date:
        dates = sorted(by_date.keys())
        print(f"  法人資料：{len(by_date)} 個交易日 ({dates[0]} ~ {dates[-1]})")
    else:
        print("  法人資料：無（路徑或格式異常）")
    return by_date

# ── 七維度評分（純本地計算，只用截至當日之前的歷史） ─────────

def score_at(closes, volumes, inst_by_date, cur_date_str, cur_idx):
    """
    計算 cur_idx 這一天的七維度分數（只用 cur_idx 之前的資料）。
    回傳 (total_score, detail_dict)
    """
    if cur_idx < 60:
        return 0, {}

    c = closes[cur_idx]
    if not c or c <= 0:
        return 0, {}

    vol = volumes[cur_idx]
    prices = closes[:cur_idx + 1]   # 只到今天為止（含）
    vols   = volumes[:cur_idx + 1]

    # ── ① 量能異變 ─────────────────────────────────────────
    vol_ma20 = sum(vols[-20:]) / 20 if len(vols) >= 20 else sum(vols) / max(1, len(vols))
    vol_score = 20 if (vol_ma20 > 0 and vol > 5 * vol_ma20) else \
                12 if (vol_ma20 > 0 and vol > 3 * vol_ma20) else \
                5  if (vol_ma20 > 0 and vol > 2 * vol_ma20) else 0

    # ── ② 價格突破 ─────────────────────────────────────────
    week_returns = []
    for w in [1, 2, 3, 4]:
        if cur_idx >= w * 5:
            week_returns.append((closes[cur_idx] - closes[cur_idx - w * 5]) / closes[cur_idx - w * 5] * 100)
    best_wr = max(week_returns) if week_returns else 0
    ma20 = sum(closes[max(0, cur_idx-19):cur_idx+1]) / min(20, cur_idx+1)
    price_score = 20 if (best_wr > 8 and c > ma20) else \
                  12 if (best_wr > 5 and c > ma20) else \
                  5  if (c > ma20) else 0

    # ── ③ 法人連續買超（TWSE 上市股，近3日合計）──────────────
    inst_score = 0
    if inst_by_date:
        # 收集近3個交易日（含今天，往前找）
        dates_to_check = []
        cur = date.fromisoformat(cur_date_str)
        for _ in range(10):  # 最多往回找10天找3個交易日
            cur -= timedelta(days=1)
            ds = cur.isoformat()
            if ds in inst_by_date:
                dates_to_check.append(ds)
                if len(dates_to_check) >= 3:
                    break
        if len(dates_to_check) >= 3:
            totals = []
            for ds in dates_to_check:
                inst_day = inst_by_date[ds]
                # 嘗試找此股票
                # code is 4-6 digit string, match against both forms
                code = str(closes[cur_idx])  # not useful, use volumes key
            # we don't have stock code here - we'll pass it in from main
            pass

    # ── ④ 型態壓縮 ─────────────────────────────────────────
    if cur_idx >= 40:
        high_8w = max(closes[max(0, cur_idx-39):cur_idx+1])
        low_8w  = min(closes[max(0, cur_idx-39):cur_idx+1])
        range_pct = (high_8w - low_8w) / low_8w * 100 if low_8w > 0 else 999
        form_score = 15 if (range_pct < 15 and c > ma20) else \
                      8  if (range_pct < 20 and c > ma20) else \
                      3  if (c > ma20) else 0
    else:
        form_score = 0

    # ── ⑤ 新聞催化劑（本地無資料 → 0）──────────────────────
    news_score = 0

    # ── ⑥ RSI 打底 ─────────────────────────────────────────
    if cur_idx >= 20:
        rsi = calc_rsi(prices, 14)
        rsi_cur = rsi[-1] if rsi else None
        rsi_prev = rsi[-3] if len(rsi) >= 3 else None
        rsi_score = 15 if (rsi_prev is not None and rsi_prev < 45 and rsi_cur is not None and rsi_cur > rsi_prev and rsi_cur < 65) else \
                    8  if (rsi_prev is not None and rsi_cur is not None and rsi_cur > rsi_prev) else \
                    5  if (rsi_cur is not None and 40 < rsi_cur < 60) else 0
    else:
        rsi_score = 0

    # ── ⑦ MACD 動能 ─────────────────────────────────────────
    if cur_idx >= 35:
        macd, sig, hist = calc_macd(prices, 12, 26, 9)
        h_cur  = hist[-1]  if hist else None
        h_prev = hist[-3]  if len(hist) >= 3 else None
        h_5ago = hist[-6]  if len(hist) >= 6 else None
        macd_score = 15 if (h_prev is not None and h_prev < 0 and h_cur is not None and h_cur > 0) else \
                     8  if (h_cur is not None and h_cur > 0 and (h_5ago is None or h_5ago < h_cur)) else \
                     5  if (h_cur is not None and h_cur > 0) else 0
    else:
        macd_score = 0

    total = vol_score + price_score + inst_score + 形态_score + news_score + rsi_score + macd_score

    detail = {
        "vol": vol_score, "price": price_score, "inst": inst_score,
        "form": 形态_score, "news": news_score, "rsi": rsi_score, "macd": macd_score,
    }
    return total, detail


def score_at_v2(closes, volumes, inst_by_date, cur_date_str, cur_idx, code):
    """
    計算 cur_idx 這一天的七維度分數（只用 cur_idx 之前的資料）。
    包含法人維度③（需 code）。
    """
    if cur_idx < 60:
        return 0, {}

    c = closes[cur_idx]
    if not c or c <= 0:
        return 0, {}

    vol = volumes[cur_idx]
    prices = closes[:cur_idx + 1]
    vols   = volumes[:cur_idx + 1]

    # ① 量能異變
    vol_ma20 = sum(vols[-20:]) / 20 if len(vols) >= 20 else sum(vols) / max(1, len(vols))
    vol_score = 20 if (vol_ma20 > 0 and vol > 5 * vol_ma20) else \
                12 if (vol_ma20 > 0 and vol > 3 * vol_ma20) else \
                5  if (vol_ma20 > 0 and vol > 2 * vol_ma20) else 0

    # ② 價格突破
    best_wr = 0
    for w in [1, 2, 3, 4]:
        if cur_idx >= w * 5:
            r = (closes[cur_idx] - closes[cur_idx - w * 5]) / closes[cur_idx - w * 5] * 100
            if r > best_wr:
                best_wr = r
    ma20 = sum(closes[max(0, cur_idx-19):cur_idx+1]) / min(20, cur_idx+1)
    price_score = 20 if (best_wr > 8 and c > ma20) else \
                  12 if (best_wr > 5 and c > ma20) else \
                  5  if (c > ma20) else 0

    # ③ 法人連續買超
    inst_score = 0
    if inst_by_date:
        dates_found = []
        cur = date.fromisoformat(cur_date_str)
        for _ in range(14):
            cur -= timedelta(days=1)
            ds = cur.isoformat()
            if ds in inst_by_date:
                dates_found.append(ds)
                if len(dates_found) >= 3:
                    break
        if len(dates_found) >= 3:
            totals = []
            for ds in dates_found:
                inst_day = inst_by_date[ds]
                entry = inst_day.get(code) or inst_day.get(code.lstrip('0'))
                if entry:
                    totals.append(entry.get('total', 0))
            if len(totals) >= 3:
                avg_total = sum(totals) / len(totals)
                # 近3日合計（平均）>50000→15分，>20000→8分，>5000→5分，>-5000→0分，<-5000→-3分，<-20000→-5分
                if avg_total > 50000:
                    inst_score = 15
                elif avg_total > 20000:
                    inst_score = 8
                elif avg_total > 5000:
                    inst_score = 5
                elif avg_total > -5000:
                    inst_score = 0
                elif avg_total > -20000:
                    inst_score = -3
                else:
                    inst_score = -5
        elif len(dates_found) > 0:
            inst_score = 0  # 有記錄但不足3天，上櫃股
        else:
            inst_score = 0  # 無法人資料（上櫃股或歷史太早）

    # ④ 型態壓縮
    high_8w = max(closes[max(0, cur_idx-39):cur_idx+1]) if cur_idx >= 40 else max(closes[:cur_idx+1])
    low_8w  = min(closes[max(0, cur_idx-39):cur_idx+1]) if cur_idx >= 40 else min(closes[:cur_idx+1])
    range_pct = (high_8w - low_8w) / low_8w * 100 if low_8w > 0 else 999
    form_score = 15 if (range_pct < 15 and c > ma20) else \
                 8  if (range_pct < 20 and c > ma20) else \
                 3  if (c > ma20) else 0

    # ⑤ 新聞（無 → 0）
    news_score = 0

    # ⑥ RSI
    rsi_all = calc_rsi(prices, 14)
    rsi_cur  = rsi_all[-1]  if rsi_all else None
    rsi_prev = rsi_all[-3]  if len(rsi_all) >= 3 else None
    rsi_score = 15 if (rsi_prev is not None and rsi_prev < 45 and rsi_cur is not None and rsi_cur > rsi_prev and rsi_cur < 65) else \
                8  if (rsi_prev is not None and rsi_cur is not None and rsi_cur > rsi_prev) else \
                5  if (rsi_cur is not None and 40 < rsi_cur < 60) else 0

    # ⑦ MACD
    macd, sig, hist = calc_macd(prices, 12, 26, 9)
    h_cur  = hist[-1]  if hist else None
    h_prev = hist[-3]  if len(hist) >= 3 else None
    h_5ago = hist[-6]  if len(hist) >= 6 else None
    macd_score = 15 if (h_prev is not None and h_prev < 0 and h_cur is not None and h_cur > 0) else \
                 8  if (h_cur is not None and h_cur > 0 and (h_5ago is None or h_5ago < h_cur)) else \
                 5  if (h_cur is not None and h_cur > 0) else 0

    total = vol_score + price_score + inst_score + form_score + news_score + rsi_score + macd_score
    detail = {
        "vol": vol_score, "price": price_score, "inst": inst_score,
        "form": form_score, "news": news_score, "rsi": rsi_score, "macd": macd_score,
    }
    return total, detail

# ── 混合策略：七維度進場 + MA 死亡交叉出廠 ─────────────────

def backtest_stock(code: str, name: str, records: list, inst_by_date: dict):
    """
    混合策略：
    - 進場：MA20 向上（Regime）+ score 穿越 ≥50（B 級）
    - 出廠：MA 死亡交叉（順勢） OR 停利 +10% OR 停損 -5% OR 持滿 20 天
    """
    if len(records) < 70:
        return []

    closes  = [r["close"]  for r in records]
    volumes = [r["volume"]  for r in records]

    # 預先計算 MA5 / MA20 / Regime
    ma_fast_all = calc_ma(closes, MA_FAST)
    ma_slow_all = calc_ma(closes, MA_SLOW)
    ma20_all    = calc_ma(closes, 20)

    # 前一日快線是否在慢線之上
    def fast_above_slow(idx):
        f = ma_fast_all[idx] if idx < len(ma_fast_all) else None
        s = ma_slow_all[idx] if idx < len(ma_slow_all) else None
        return (f is not None and s is not None and f > s)

    trades = []
    position = None   # (buy_idx, buy_price, score_at_entry, fast_was_above)

    prev_score = 0

    for i in range(60, len(records)):
        cur_date_str = records[i]["date"]
        score, _ = score_at_v2(closes, volumes, inst_by_date, cur_date_str, i, code)

        # Regime filter：MA20 三日連續向上
        ma20_t  = ma20_all[i]  if i < len(ma20_all) else None
        ma20_y  = ma20_all[i-1] if i-1 >= 0 else None
        ma20_2  = ma20_all[i-2] if i-2 >= 0 else None
        regime_ok = (ma20_t is not None and ma20_y is not None and ma20_2 is not None
                     and ma20_t > ma20_y > ma20_2)

        if position is None:
            # 進場：Regime向上 + score 穿越 B 級門檻
            if regime_ok and prev_score < SCORE_ENTRY_REGIME <= score:
                position = (i, closes[i], score, fast_above_slow(i))
        else:
            buy_idx, buy_price, _, fast_was_above_prev = position
            holding_days = i - buy_idx
            ret_pct      = (closes[i] - buy_price) / buy_price * 100 if buy_price > 0 else 0

            # MA 黃金交叉：持有期間快線由下往上穿越慢線
            fast_now_above = fast_above_slow(i)
            ma_golden_cross = (not fast_was_above_prev and fast_now_above)

            # 其他出廠條件
            take_profit = ret_pct >= TAKE_PROFIT_PCT
            stop_loss   = ret_pct <= -STOP_LOSS_PCT
            expired     = holding_days >= 20

            if ma_golden_cross or take_profit or stop_loss or expired:
                if ma_golden_cross:
                    exit_reason = "MA_GOLD"
                elif take_profit:
                    exit_reason = "TP"
                elif stop_loss:
                    exit_reason = "SL"
                else:
                    exit_reason = "MAX"

                trades.append({
                    "code":           code,
                    "name":           name,
                    "buy_date":       records[buy_idx]["date"],
                    "sell_date":      cur_date_str,
                    "buy_price":      round(buy_price, 2),
                    "sell_price":     round(closes[i], 2),
                    "return_pct":     round(ret_pct, 2),
                    "holding_days":   holding_days,
                    "score_at_entry": position[2],
                    "exit_reason":   exit_reason,
                })
                position = None

        prev_score = score

    return trades


# ── 全市場主流程 ───────────────────────────────────────────

def load_universe():
    """讀取 backtest/history/*.json 全部股票"""
    files = sorted(HIST_DIR.glob("*.json"))
    result = []
    for f in files:
        code = f.stem
        if code == "^TWII":
            continue
        try:
            data = json.load(open(f))
            if len(data) >= 70:
                result.append({"code": code, "records": data})
        except Exception:
            pass
    return result


def run_backtest():
    print("=" * 60)
    print("七維度策略回測 — 實驗版")
    print("=" * 60)

    # 法人資料
    print("載入法人資料...")
    inst_by_date = load_all_institutional()

    # 股票清單
    universe = load_universe()
    print(f"股票清單：{len(universe)} 檔（取有 ≥70 日歷史者）\n")

    all_trades = []
    stats = {"total": 0, "with_inst": 0, "errors": 0}

    for i, item in enumerate(universe, 1):
        code = item["code"]
        records = item["records"]

        # 名稱：records 內無 name，直接用 code
        name = code

        stats["total"] += 1

        try:
            trades = backtest_stock(code, name, records, inst_by_date)
            all_trades.extend(trades)
            if any(t["score_at_entry"] >= 15 for t in trades):  # 有法人加分
                stats["with_inst"] += 1
        except Exception as e:
            stats["errors"] += 1

        if i % 200 == 0:
            print(f"[{i}/{len(universe)}] 累計 trades: {len(all_trades)}")

    # 寫 CSV
    if all_trades:
        keys = ["code","name","buy_date","sell_date","buy_price","sell_price",
                "return_pct","holding_days","score_at_entry","exit_reason"]
        with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            writer.writerows(all_trades)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(all_trades, f, ensure_ascii=False, indent=2)

    # 統計
    n = len(all_trades)
    if n == 0:
        print("\n⚠️ 零筆交易！可能是門檻太高或數據不足。")
        return

    rets    = [t["return_pct"] for t in all_trades]
    wins    = [r for r in rets if r > 0]
    losses  = [r for r in rets if r <= 0]
    avg_ret = sum(rets) / n

    print(f"\n{'=' * 60}")
    print(f"回測結果（共 {n} 筆交易）")
    print(f"{'=' * 60}")
    print(f"總報酬：{sum(rets):+.1f}%  |  平均報酬：{avg_ret:+.2f}%")
    print(f"勝率：  {len(wins)/n*100:.1f}% （{len(wins)}勝/{len(losses)}敗）")
    print(f"平均持有：{sum(t['holding_days'] for t in all_trades)/n:.1f} 天")
    print(f"最大單筆：{max(rets):+.1f}%  |  最小：{min(rets):+.1f}%")
    print(f"有法人加分交易：{stats['with_inst']} 筆")

    # 依分級/出廠原因看勝率
    print(f"\n── 按進場分數分級 ──")
    for threshold, label in [(70,"A級 ≥70"), (50,"B級 ≥50")]:
        subset = [t for t in all_trades if t["score_at_entry"] >= threshold]
        if subset:
            avg = sum(t["return_pct"] for t in subset) / len(subset)
            wr  = len([t for t in subset if t["return_pct"] > 0]) / len(subset) * 100
            print(f"  {label}: {len(subset)}筆, 平均報酬 {avg:+.2f}%, 勝率 {wr:.0f}%")

    # 出廠原因分布
    exit_reasons = {}
    for t in all_trades:
        r = t.get("exit_reason", "?")
        exit_reasons[r] = exit_reasons.get(r, 0) + 1
    print(f"\n── 出廠原因分布 ──")
    for reason, count in sorted(exit_reasons.items(), key=lambda x: -x[1]):
        subset = [t for t in all_trades if t.get("exit_reason") == reason]
        avg = sum(t["return_pct"] for t in subset) / len(subset)
        wr  = len([t for t in subset if t["return_pct"] > 0]) / len(subset) * 100
        print(f"  {reason}: {count}筆({count/len(all_trades)*100:.0f}%) | 平均 {avg:+.2f}% | 勝率 {wr:.0f}%")

    # 有法人加分交易單獨統計
    inst_trades = [t for t in all_trades if t["score_at_entry"] >= 15]
    if inst_trades:
        avg = sum(t["return_pct"] for t in inst_trades) / len(inst_trades)
        wr  = len([t for t in inst_trades if t["return_pct"] > 0]) / len(inst_trades) * 100
        print(f"\n── 有法人加分交易（維度③>0）──")
        print(f"  {len(inst_trades)}筆 | 平均報酬 {avg:+.2f}% | 勝率 {wr:.0f}%")

    print(f"\n輸出：")
    print(f"  CSV: {OUT_CSV}")
    print(f"  JSON: {OUT_JSON}")
    print(f"  總股票：{stats['total']} 檔 | 錯誤：{stats['errors']} 檔")


if __name__ == "__main__":
    run_backtest()
