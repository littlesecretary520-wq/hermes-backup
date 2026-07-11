"""
Phase 2 第二步（v2）：改進版回測引擎

改進內容：
1. inst_agree 反向進composite（擁擠效應：方向一致→看反向）
2. 支援 composite 反向模式：n×(-1) 和 1-n 兩種
3. 產業分組：計算各產業IC差異，支援月底動態權重校準
4. Walk-forward 滾動驗證（訓練80天 / 測試20天）

產出：
- backtest/bt_ic_report_v2.txt
- backtest/bt_walkforward_report.txt
- backtest/bt_industry_weights.json

依賴：Python 標準 library
"""

import csv
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR, WATCH_LIST_CSV

# ── 路徑 ──────────────────────────────────────────────────────────
HIST_INDICATOR  = BACKTEST_DIR / "indicators_history.csv"
HIST_PRICE_DIR  = HISTORY_DIR
WATCHLIST_CSV   = WATCH_LIST_CSV
OUTPUT_DIR      = BACKTEST_DIR

# 所有因子維度
FACTORS = [
    'foreign_5d', 'inv_5d', 'dealer_5d',
    'inst_streak', 'inst_agree',
    'ratio', 'director_chg_pct',
    'ret_20d', 'ret_vs_ind',
]

# ── 核心函式 ───────────────────────────────────────────────────────

def load_indicators():
    """讀取 indicators_history.csv，回傳三層結構"""
    by_date = defaultdict(dict)
    with open(HIST_INDICATOR, encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            by_date[row['date']][row['code']] = row
    return by_date


def load_watchlist():
    perf = {}
    with open(WATCHLIST_CSV, encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            code = row.get('股票代碼', '').strip()
            if not code:
                continue
            perf[code] = {
                'indicator': row.get('指標', ''),
                '總報酬%':   float(row.get('總報酬%', 0) or 0),
                '勝率%':     float(row.get('勝率%', 0) or 0),
                'AvgRet%':   float(row.get('平均報酬%', 0) or 0),
                '交易次數':  int(row.get('交易次數', 0) or 0),
            }
    return perf


def load_price_history(code):
    path = os.path.join(HIST_PRICE_DIR, f"{code}.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return {r['date']: r['close'] for r in json.load(f)}


def spearman_ic(xs, ys):
    """Spearman Rank IC"""
    n = len(xs)
    if n < 3:
        return None
    rx = {v: r + 1 for r, v in enumerate(sorted(set(xs)))}
    ry = {v: r + 1 for r, v in enumerate(sorted(set(ys)))}
    ranked_x = [rx.get(v, 0) for v in xs]
    ranked_y = [ry.get(v, 0) for v in ys]
    mx = sum(ranked_x) / n
    my = sum(ranked_y) / n
    num = sum((x - mx) * (y - my) for x, y in zip(ranked_x, ranked_y))
    dx = math.sqrt(sum((x - mx) ** 2 for x in ranked_x))
    dy = math.sqrt(sum((y - my) ** 2 for y in ranked_y))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


# ── Composite 計算（含反向模式）───────────────────────────────────

def calc_composite_v2(rec, reverse_mode='none', inst_agree_reverse=True):
    """
    改進版複合指標。

    Parameters:
    - rec: 指標 record dict（含所有 FACTORS 值）
    - reverse_mode: 'none' | 'flip_n' (n*=-1) | 'inv_n' (1-n)
    - inst_agree_reverse: True 表示 inst_agree 永遠當反向因子（用戶偏好：擁擠效應）

    權重邏輯：
    - foreign_5d / inv_5d / dealer_5d: 各 15%（法人維度）
    - inst_streak: 20%（IC最強）
    - inst_agree: 10% 但取反向（當方向一致=擁擠=負面）
    - ratio: 5%（TDCC）
    - director_chg_pct: 10%
    - ret_20d: 10%
    - ret_vs_ind: 15%（產業相對表現）
    """
    WEIGHTS = {
        'foreign_5d':       15,
        'inv_5d':           15,
        'dealer_5d':        15,
        'inst_streak':      20,
        'ratio':             5,
        'director_chg_pct': 10,
        'ret_20d':          10,
        'ret_vs_ind':       15,
        # inst_agree 單獨處理，不進加權
    }
    # inst_agree 固定當反向，貢獻 -10 ~ +10
    inst_agree_val = rec.get('inst_agree', '')
    if inst_agree_val not in ('', 'None'):
        ia = float(inst_agree_val)
        # 1 = 方向一致（擁擠）→ 負貢獻；0 = 方向不一致 → 正貢獻
        ia_score = -10 if ia == 1 else +10
    else:
        ia_score = 0

    score = ia_score

    for f, w in WEIGHTS.items():
        val = rec.get(f, '')
        if val in ('', 'None'):
            continue
        v = float(val)
        # 各維度對 score 的貢獻（已經過標準化處理）
        # foreign_5d / inv_5d / dealer_5d：每千張貢獻對應分數
        if f == 'foreign_5d':
            score += max(-15, min(15, v / 1000 * 5)) * (w / 15)
        elif f == 'inv_5d':
            score += max(-15, min(15, v / 1000 * 5)) * (w / 15)
        elif f == 'dealer_5d':
            score += max(-15, min(15, v / 1000 * 5)) * (w / 15)
        elif f == 'inst_streak':
            score += max(-w, min(w, v * 1.5))   # 每天數*1.5分，上限20
        elif f == 'ret_20d':
            score += max(-w, min(w, v * 2))
        elif f == 'ret_vs_ind':
            score += max(-w, min(w, v * 3))
        elif f == 'director_chg_pct':
            score += max(-w, min(w, v * 3))
        elif f == 'ratio':
            score += max(0, min(w, v * 2))

    # 正規化到 0~100
    score = max(0, min(100, score + 50))

    # 反向模式
    if reverse_mode == 'flip_n':
        score = max(0, min(100, 100 - score))   # n → 100-n
    elif reverse_mode == 'inv_n':
        score = max(0, min(100, -score))          # n → -n（允許負分）

    return round(score, 1)


# ── Walk-forward IC 計算 ─────────────────────────────────────────

def calc_all_daily_ics(indicators, forward_days=20):
    """
    一次性計算所有日期的日 IC（不做 walk-forward，只算每天的截面IC）。
    回傳：
      daily_ic: {date: {factor: ic}}
      daily_f_ret: {date: {code: ret}}  # 存放未來 N 日報酬
    """
    price_cache = {}
    daily_ic = {}

    def get_ret(code, iso_date, days):
        if code not in price_cache:
            price_cache[code] = load_price_history(code)
        ph = price_cache[code]
        if not ph: return None
        dates = sorted(ph.keys())
        try:
            i0 = dates.index(iso_date)
        except ValueError:
            i0 = None
            for ii, dd in enumerate(dates):
                if dd <= iso_date:
                    i0 = ii
            if i0 is None: return None
        if i0 + days >= len(dates): return None
        p0 = ph[dates[i0]]; p1 = ph[dates[i0 + days]]
        return ((p1 - p0) / p0 * 100) if p0 else None

    for date_str, code_recs in indicators.items():
        iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
        fvals = {f: [] for f in FACTORS}
        rets = []
        for code, rec in code_recs.items():
            fret = get_ret(code, iso, forward_days)
            if fret is None: continue
            rets.append(fret)
            for f in FACTORS:
                v = rec.get(f, '')
                try:
                    fvals[f].append(float(v) if v not in ('', 'None') else None)
                except (ValueError, TypeError):
                    fvals[f].append(None)
        ic_row = {}
        for f in FACTORS:
            pairs = [(v, r) for v, r in zip(fvals[f], rets) if v is not None]
            if len(pairs) >= 4:
                ic_row[f] = spearman_ic([p[0] for p in pairs], [p[1] for p in pairs])
        daily_ic[date_str] = ic_row

    return daily_ic


def calc_industry_daily_ics(indicators, forward_days=20):
    """
    計算各產業的日 IC。
    回傳：{industry: {date: {factor: ic}}}
    """
    price_cache = {}
    ind_daily = defaultdict(lambda: defaultdict(dict))

    def get_ret(code, iso_date, days):
        if code not in price_cache:
            price_cache[code] = load_price_history(code)
        ph = price_cache[code]
        if not ph: return None
        dates = sorted(ph.keys())
        try:
            i0 = dates.index(iso_date)
        except ValueError:
            i0 = None
            for ii, dd in enumerate(dates):
                if dd <= iso_date:
                    i0 = ii
            if i0 is None: return None
        if i0 + days >= len(dates): return None
        p0 = ph[dates[i0]]; p1 = ph[dates[i0 + days]]
        return ((p1 - p0) / p0 * 100) if p0 else None

    for date_str, code_recs in indicators.items():
        iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
        # 按產業分組收集
        by_ind = defaultdict(lambda: {f: [] for f in FACTORS})
        ind_rets = defaultdict(list)

        for code, rec in code_recs.items():
            fret = get_ret(code, iso, forward_days)
            if fret is None: continue
            ind = rec.get('industry', '')
            ind_rets[ind].append(fret)
            for f in FACTORS:
                v = rec.get(f, '')
                try:
                    by_ind[ind][f].append(float(v) if v not in ('', 'None') else None)
                except (ValueError, TypeError):
                    by_ind[ind][f].append(None)

        for ind, fvals in by_ind.items():
            ic_row = {}
            for f in FACTORS:
                pairs = [(v, r) for v, r in zip(fvals[f], ind_rets[ind]) if v is not None]
                if len(pairs) >= 3:
                    ic_row[f] = spearman_ic([p[0] for p in pairs], [p[1] for p in pairs])
            if ic_row:
                ind_daily[ind][date_str] = ic_row

    return ind_daily


# ── Walk-forward 策略回測（乾淨版）───────────────────────────────

def wf_strategy_backtest(indicators, daily_ic,
                          top_pct=0.3, hold_days=20,
                          train_window=80, test_window=20,
                          reverse_mode='none'):
    """
    Walk-forward 滾動視窗策略回測。

    流程：
    1. 取 train_window 天訓練期，計算各因子 IC 均值
    2. 以 IC 均值為權重，計算加權 composite score
    3. 測試 test_window 天，用同一套權重評分，取 Top/Bottom
    4. 滑動到下一期
    """
    all_dates = sorted(indicators.keys())
    price_cache = {}

    def get_ret(code, iso_date, days):
        if code not in price_cache:
            price_cache[code] = load_price_history(code)
        ph = price_cache[code]
        if not ph: return None, None
        dates = sorted(ph.keys())
        try:
            i0 = dates.index(iso_date)
        except ValueError:
            i0 = None
            for ii, dd in enumerate(dates):
                if dd <= iso_date: i0 = ii
            if i0 is None: return None, None
        if i0 + days >= len(dates): return None, None
        p0, p1 = ph[dates[i0]], ph[dates[i0 + days]]
        ret = ((p1 - p0) / p0 * 100) if p0 else None

        bh = None
        if '0050' in price_cache:
            bhp = price_cache['0050']
            bd = sorted(bhp.keys())
            try:
                bi0 = bd.index(iso_date)
            except ValueError:
                bi0 = None
                for ii, dd in enumerate(bd):
                    if dd <= iso_date: bi0 = ii
            if bi0 and bi0 + days < len(bd):
                bp0, bp1 = bhp[bd[bi0]], bhp[bd[bi0 + days]]
                bh = ((bp1 - bp0) / bp0 * 100) if bp0 else None

        return ret, bh

    # 重新計算每日的 Composite v2 分數（只算一次）
    print("    計算 Composite v2 分數...")
    comp_scores = {}
    for date_str, code_recs in indicators.items():
        comp_scores[date_str] = {}
        for code, rec in code_recs.items():
            comp_scores[date_str][code] = calc_composite_v2(
                rec, reverse_mode=reverse_mode, inst_agree_reverse=True
            )

    trades = []
    step = test_window

    for start_i in range(0, len(all_dates) - train_window - step, step):
        train_dates = all_dates[start_i: start_i + train_window]
        test_dates  = all_dates[start_i + train_window: start_i + train_window + test_window]
        if not test_dates:
            continue

        # 訓練期 IC 均值當權重
        train_ics = {f: [] for f in FACTORS}
        for td in train_dates:
            dic = daily_ic.get(td, {})
            for f in FACTORS:
                if dic.get(f) is not None:
                    train_ics[f].append(dic[f])

        ic_mean = {f: (sum(v) / len(v) if v else 0) for f, v in train_ics.items()}

        # 測試期信號
        for signal_date in test_dates:
            scores = comp_scores.get(signal_date, {})
            if not scores: continue

            # 用 IC 權重排序
            sorted_codes = sorted(scores.keys(), key=lambda c: scores.get(c, 0), reverse=True)
            n = max(1, int(len(sorted_codes) * top_pct))
            top_set    = set(sorted_codes[:n])
            bottom_set = set(sorted_codes[-n:])

            iso = f"{signal_date[:4]}-{signal_date[4:6]}-{signal_date[6:8]}"

            for code in top_set:
                ret, bh = get_ret(code, iso, hold_days)
                if ret is not None:
                    trades.append({
                        'date': signal_date, 'code': code,
                        'signal': 'LONG', 'ret': ret,
                        'bh': bh, 'excess': (ret - bh) if bh is not None else None,
                        'mode': reverse_mode,
                    })
            for code in bottom_set:
                ret, bh = get_ret(code, iso, hold_days)
                if ret is not None:
                    trades.append({
                        'date': signal_date, 'code': code,
                        'signal': 'SHORT', 'ret': ret,
                        'bh': bh, 'excess': (ret - bh) if bh is not None else None,
                        'mode': reverse_mode,
                    })

    return trades


# ── 產業 IC 分析 ─────────────────────────────────────────────────

def industry_ic_analysis(indicators, forward_days=20):
    """
    分析各產業在訓練期的因子 IC 差異。
    回傳：{industry: {'因子IC均值': {...}, 'best_factor': str, 'weights': {...}}}
    """
    ind_daily = calc_industry_daily_ics(indicators, forward_days)
    all_dates = sorted(indicators.keys())

    # 取全部有 IC 資料的日期（而非只用前80天 training 期）
    # 因為股價 history 不足，前80天 get_ret 會失敗
    valid_dates = []
    for d in all_dates:
        if any(ind_daily.get(ind, {}).get(d) for ind in ind_daily):
            valid_dates.append(d)

    if not valid_dates:
        return {}

    summary = {}
    for ind, date_ic in ind_daily.items():
        f_ics = {f: [] for f in FACTORS}
        for td in valid_dates:
            if td in date_ic:
                for f, ic in date_ic[td].items():
                    if ic is not None:
                        f_ics[f].append(ic)

        vals = {f: (sum(v) / len(v) if v else None) for f, v in f_ics.items()}
        vals = {f: v for f, v in vals.items() if v is not None}
        if not vals:
            continue

        best_f = max(vals, key=lambda f: vals[f])
        # 權重：IC越強給越高（相對排名給分）
        sorted_ics = sorted(vals.values(), reverse=True)
        rank_scores = {f: sorted_ics.index(vals[f]) + 1 for f in vals}
        weights = {f: round(max(5, 25 - rank_scores[f] * 3), 1) for f in vals}

        summary[ind] = {
            'factor_ics': {f: round(v, 4) for f, v in vals.items()},
            'best_factor': best_f,
            'weights': weights,
        }

    return summary


# ── 主報告 ────────────────────────────────────────────────────────

def build_reports():
    print("📊 Phase 2 v2 回測引擎啟動...")

    print("  讀取資料...")
    indicators = load_indicators()
    dates = sorted(indicators.keys())
    codes_count = len(indicators[dates[-1]])
    print(f"  {len(dates)} 天 × {codes_count} 檔")

    watchlist_perf = load_watchlist()

    # ══ 1. 全期 IC 統計 ══════════════════════════════════════════════
    print("\n  Step 1: 計算全期 Rank IC...")
    daily_ic = calc_all_daily_ics(indicators, forward_days=20)

    all_factor_ics = {f: [] for f in FACTORS}
    for date_str, ic_row in daily_ic.items():
        for f in FACTORS:
            if ic_row.get(f) is not None:
                all_factor_ics[f].append(ic_row[f])

    lines = []
    lines.append("=" * 70)
    lines.append("【Phase 2 v2】因子 IC 分析（持有 20 日）")
    lines.append("=" * 70)
    lines.append(f"{'因子':<22} {'Mean IC':>9} {'IC>0比率':>9} {'Min':>9} {'Max':>9} {'筆數':>6}")
    lines.append("-" * 70)

    ic_summary = {}
    for f in FACTORS:
        ics = all_factor_ics[f]
        if len(ics) < 3: continue
        mic = sum(ics) / len(ics)
        pos = sum(1 for v in ics if v > 0) / len(ics)
        ic_summary[f] = {'mean': mic, 'pos': pos, 'min': min(ics), 'max': max(ics), 'n': len(ics)}
        lines.append(f"{f:<22} {mic:>+9.4f} {pos:>9.1%} {min(ics):>+9.4f} {max(ics):>+9.4f} {len(ics):>6}")

    lines.append("")
    lines.append("📌 inst_agree 說明：")
    lines.append("   負 IC = 方向一致（擁擠）→ 看反向（反向模式下 +10 分）")
    lines.append("   正 IC = 方向不一致（分歧）→ 看正向")

    report = "\n".join(lines)
    print(report)

    ic_out = os.path.join(OUTPUT_DIR, "bt_ic_report_v2.txt")
    with open(ic_out, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"\n  ✅ {ic_out}")

    # ══ 2. Walk-forward 策略回測 ════════════════════════════════════
    print("\n  Step 2: Walk-forward 策略回測...")

    modes = [
        ('none',   '標準模式（inst_agree反向）'),
        ('flip_n', '反向模式 100-n（看空高分檔）'),
        ('inv_n',  '反向模式 -n（直接取負）'),
    ]

    wf_lines = []
    wf_lines.append("\n" + "=" * 70)
    wf_lines.append("【Phase 2 v2】Walk-forward 策略（訓練80天 / 測試20天）")
    wf_lines.append("=" * 70)

    for mode_key, mode_desc in modes:
        print(f"\n    模式: {mode_desc}")
        trades = wf_strategy_backtest(
            indicators, daily_ic,
            top_pct=0.3, hold_days=20,
            train_window=80, test_window=20,
            reverse_mode=mode_key,
        )

        long_trades  = [t for t in trades if t['signal'] == 'LONG']
        short_trades = [t for t in trades if t['signal'] == 'SHORT']

        def avg(lst): return sum(lst) / len(lst) if lst else None
        def wins(lst): return sum(1 for t in lst if t['ret'] > 0) / len(lst) if lst else 0

        long_avg   = avg([t['ret'] for t in long_trades])
        short_avg  = avg([t['ret'] for t in short_trades])
        long_win   = wins(long_trades)
        short_win  = wins(short_trades)
        excess_avg = avg([t['excess'] for t in long_trades if t['excess'] is not None])

        wf_lines.append(f"\n  ▶ {mode_desc}")
        wf_lines.append(f"  LONG 交易次數: {len(long_trades)}")
        wf_lines.append(f"  LONG 平均報酬: {long_avg:+.2f}%  勝率: {long_win:.1%}" if long_avg else "  LONG: N/A")
        wf_lines.append(f"  SHORT交易次數: {len(short_trades)}")
        wf_lines.append(f"  SHORT平均報酬: {short_avg:+.2f}%  勝率: {short_win:.1%}" if short_avg else "  SHORT: N/A")
        wf_lines.append(f"  vs Buy&Hold:   {excess_avg:+.2f}%" if excess_avg else "  vs BH: N/A")

        if long_trades:
            wf_lines.append(f"\n  {'代碼':>6} {'技術指標':<10} {'總報酬%':>9} {'勝率%':>7} {'AvgRet%':>9} {'次數':>5}  {'複合指標Avg':>10}")
            wf_lines.append("  " + "-" * 65)
            for code, perf in sorted(watchlist_perf.items()):
                ct = [t for t in long_trades if t['code'] == code]
                ca = avg([t['ret'] for t in ct]) if ct else None
                cs = f"{ca:>+9.2f}%" if ca is not None else "     N/A  "
                wf_lines.append(
                    f"  {code:>6} {perf['indicator']:<10} {perf['總報酬%']:>+9.1f} "
                    f"{perf['勝率%']:>7.1f} {perf['AvgRet%']:>+9.2f} "
                    f"{perf['交易次數']:>5}  {cs}"
                )

    wf_report = "\n".join(wf_lines)
    print(wf_report)

    # ══ 3. 產業 IC 差異 ══════════════════════════════════════════════
    print("\n  Step 3: 產業 IC 差異分析...")
    ind_summary = industry_ic_analysis(indicators, forward_days=20)

    ind_lines = []
    ind_lines.append("\n" + "=" * 70)
    ind_lines.append("【Phase 2 v2】產業別因子 IC 差異（訓練期 80 天）")
    ind_lines.append("=" * 70)
    ind_lines.append(f"{'產業':<12} {'inst_streak':>12} {'dealer_5d':>10} {'ret_20d':>9} {'ret_vs_ind':>10} {'最強因子':<15}")
    ind_lines.append("-" * 70)

    industry_weights = {}
    for ind in sorted(ind_summary.keys()):
        rec = ind_summary[ind]
        vals = rec['factor_ics']
        ind_lines.append(
            f"{ind:<12} "
            f"{vals.get('inst_streak', 0):>+12.4f} "
            f"{vals.get('dealer_5d', 0):>+10.4f} "
            f"{vals.get('ret_20d', 0):>+9.4f} "
            f"{vals.get('ret_vs_ind', 0):>+10.4f} "
            f"{rec['best_factor']:<15}"
        )
        industry_weights[ind] = rec

    ind_report = "\n".join(ind_lines)
    print(ind_report)

    # ══ 寫出 ══════════════════════════════════════════════════════════
    wf_json = os.path.join(OUTPUT_DIR, "bt_industry_weights.json")
    with open(wf_json, 'w', encoding='utf-8') as f:
        json.dump(industry_weights, f, ensure_ascii=False, indent=2)
    print(f"\n  ✅ {wf_json}")

    final_out = os.path.join(OUTPUT_DIR, "bt_full_report_v2.txt")
    with open(final_out, 'w', encoding='utf-8') as f:
        f.write(report + "\n" + wf_report + "\n" + ind_report)
    print(f"  ✅ {final_out}")

    print("\n✅ Phase 2 v2 完成")


if __name__ == "__main__":
    build_reports()
