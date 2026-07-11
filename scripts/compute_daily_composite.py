"""
Phase 3 每日增量：計算今日 composite 分數並 append 到 indicators_history.csv

使用場景：
  - 每週一至五 08:30 盤前管線（run_0830_premarket_pipeline.py）執行
  - 依賴 step 1（下載 TDCC + TWSE 三大法人）+ step 2（TWSE 寫入 history JSON）
  - 讀取 inst_full_history.json，取今日及最新 TDCC，計算十維度指標 + composite
  - 結果 append 到 indicators_history.csv

限制/注意事項：
  - TDCC 每週五更新，非週五時 tdcc_data 繼承上週五的資料
  - inst_full_history.json 只含 35 檔（STOCK_LIST_CSV），其餘股票無法人歷史
  - indicators_history.csv 不重新計算歷史，只追加今日
  - director_chg_pct 不在 inst_history 中，該維度以 None 填入

相關檔案：
  - 輸入：inst_full_history.json、TDCC CSV、history/*.json、StockIndustry.json
  - 輸出：indicators_history.csv（append 一列）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    inst_full_history.json        → BACKTEST_DIR（法人歷史，download_institutional.py 產出）
    TDCC_OD_1-5.*.csv            → STOCK_DIR（持股分級，download_twse_tdcc.py 產出）
    backtest/history/{code}.json → HISTORY_DIR（個股日線）
    StockIndustry.json            → STOCK_DIR（產業分類）
  輸出：
    indicators_history.csv → INDICATORS_CSV
     消費者：stock_picker.py（G5 composite 評分）、analyze_recommended_stocks.py（回測）
"""

import csv
import json
import os
import glob
import re
import sys
from datetime import datetime, timedelta
from collections import defaultdict

# ── 路徑 ──────────────────────────────────────────────────────────
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR, INST_HISTORY, SI_JSON

OUTPUT_CSV = BACKTEST_DIR / "indicators_history.csv"


def load_universe_codes():
    """TWSE + TPEx 全體代碼（禁用 STOCK_LIST_CSV 35 檔限制）"""
    from stock_picker import load_universe
    universe = load_universe()
    return {str(s["code"]).lstrip("0") for s in universe if s.get("code")}
# ── Helpers ──────────────────────────────────────────────────────

def load_stocklist():
    codes = set()
    for csv_path in [STOCK_LIST_CSV, WATCH_LIST_CSV]:
        if not os.path.exists(csv_path):
            continue
        with open(csv_path, encoding='utf-8-sig') as f:
            for r in csv.reader(f):
                if r and r[0].strip() and r[0].strip().isdigit():
                    codes.add(r[0].strip())
    return codes


def load_stock_industry():
    if not os.path.exists(SI_JSON):
        return {}
    with open(SI_JSON, encoding='utf-8') as f:
        return json.load(f)


def find_tdcc_files():
    """找所有 TDCC CSV 檔，回傳 sorted list"""
    files = glob.glob(os.path.join(STOCK_DIR, "TDCC_OD_1-5.*.csv"))
    files.sort(key=lambda f: re.search(r'(\d{8})', os.path.basename(f)).group(1))
    return files


def load_tdcc_one(path):
    """與 build_indicator_history.py 完全一致的解析邏輯"""
    data = defaultdict(lambda: defaultdict(int))
    with open(path, encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)  # skip header
        for r in reader:
            if not r or not r[0].strip():
                continue
            code   = r[1].strip()
            tier   = r[2].strip()
            shares = int(r[4]) if r[4].strip() else 0
            data[code][tier] += shares
    return data


def get_latest_tdcc():
    """
    取得最近一個 TDCC 檔。
    回傳: (tdcc_date_str, {code: ratio})   ratio = tier1/tier17*100
    與 build_indicator_history.py 的 tdcc_ratio_map 建立方式一致。
    """
    files = find_tdcc_files()
    if not files:
        return None, None
    latest_path = files[-1]
    tdcc_ds = re.search(r'(\d{8})', os.path.basename(latest_path)).group(1)
    raw = load_tdcc_one(latest_path)
    ratio_map = {}
    for code, tiers in raw.items():
        t1  = tiers.get('1', 0)
        t17 = tiers.get('17', 0)
        ratio_map[code] = (t1 / t17 * 100) if t17 > 0 else 0
    return tdcc_ds, ratio_map


def load_history(code):
    path = os.path.join(HISTORY_DIR, f"{code}.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    data.sort(key=lambda x: x['date'])
    return data


def get_price_on_or_before(hist, date_str):
    """在 hist 中找 ≤ date_str 的最近一筆收盤價"""
    for row in reversed(hist):
        if row['date'] <= date_str:
            return row['close']
    return None


def load_inst_history():
    if not os.path.exists(INST_HISTORY):
        return {}
    with open(INST_HISTORY, encoding='utf-8') as f:
        return json.load(f)


def calc_inst_metrics(inst_raw, code, target_date):
    """
    計算單檔單日的法人滾動指標。
    與 build_indicator_history.py inst_metrics 計算邏輯一致。
    回傳: {foreign_5d, inv_5d, dealer_5d, inst_streak, inst_agree}
    """
    if code not in inst_raw:
        return None
    dates_s = sorted(inst_raw[code].keys())
    if target_date not in dates_s:
        # 找最近的前一日
        idx = None
        for i, d in enumerate(dates_s):
            if d <= target_date:
                idx = i
        if idx is None:
            return None
        target_date = dates_s[idx]

    idx = dates_s.index(target_date)
    window = dates_s[max(0, idx - 4):idx + 1]

    f5 = sum(inst_raw[code][wd].get('foreign_net', 0) for wd in window) / 1000
    i5 = sum(inst_raw[code][wd].get('inv_net', 0) for wd in window) / 1000
    de = sum(inst_raw[code][wd].get('dealer_net', 0) for wd in window) / 1000

    latest_dir = 'buy' if inst_raw[code][target_date].get('total_net', 0) > 0 else 'sell'
    streak = 0
    for wd in reversed(dates_s[:idx + 1]):
        wd_dir = 'buy' if inst_raw[code][wd].get('total_net', 0) > 0 else 'sell'
        if wd_dir == latest_dir:
            streak += 1
        else:
            break

    fdir = 'buy' if f5 > 0 else 'sell'
    idir = 'buy' if i5 > 0 else 'sell'

    return {
        'foreign_5d': round(f5, 1),
        'inv_5d':     round(i5, 1),
        'dealer_5d':  round(de, 1),
        'inst_streak': streak,
        'inst_agree':  1 if fdir == idir else 0,
    }


def calc_composite(dims, inst_agree_reverse=True):
    """
    計算 composite 分數（與 build_indicator_history.py compute_composite 一致）。
    - inst_streak, foreign_5d, inv_5d, dealer_5d → 越高越好（正值因子）
    - inst_agree → 擁擠效應指標，方向反向（IC 為負）
    """
    def fv(key):
        v = dims.get(key)
        if v is None or v == '':
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return None

    foreign_5d       = fv('foreign_5d')
    inst_agree_raw   = fv('inst_agree')
    director_chg_pct = fv('director_chg_pct')
    ret_vs_ind       = fv('ret_vs_ind')
    ratio            = fv('ratio')

    # inst_agree：擁擠效應 → 反向
    inst_agree = -inst_agree_raw if inst_agree_reverse and inst_agree_raw is not None else inst_agree_raw

    score = 50
    if foreign_5d is not None:
        score += max(-25, min(25, foreign_5d / 1000 * 5))
    score += 10 if inst_agree == 1 else -5
    if director_chg_pct is not None:
        score += max(-15, min(15, director_chg_pct * 2))
    if ret_vs_ind is not None:
        score += max(-20, min(20, ret_vs_ind * 4))
    if ratio is not None:
        score += max(0, min(15, ratio * 20))

    return max(0, min(100, round(score, 1)))


# ── 主程式 ──────────────────────────────────────────────────────

def main():
    today_str = datetime.now().strftime("%Y%m%d")
    today_iso  = datetime.now().strftime("%Y-%m-%d")
    weekday    = datetime.now().weekday()
    weekdays   = ['週一', '週二', '週三', '週四', '週五']
    day_label  = weekdays[weekday] if weekday < 5 else '週末'

    print(f"📊 Phase 3 每日 composite 計算 — {today_iso}（{day_label}）")

    # ── 檢查依賴 ──
    deps_ok = True
    if not os.path.exists(INST_HISTORY):
        print(f"⚠️  inst_full_history.json 不存在（需先執行 step 1 inst下載）")
        deps_ok = False
    if not os.path.exists(HISTORY_DIR):
        print(f"⚠️  history/ 目錄不存在（需先執行 step 2 TWSE寫入）")
        deps_ok = False
    if not deps_ok:
        print("⚠️  依賴不满足，跳過 indicators_history.csv 追加")
        return

    # ── 載入靜態資料 ──
    stocklist     = load_universe_codes()
    inst_raw     = load_inst_history()
    industry_map = load_stock_industry()
    tdcc_ds, ratio_map = get_latest_tdcc()

    print(f"  股票池：{len(stocklist)} 檔")
    print(f"  TDCC：{'已載入 ' + tdcc_ds + ' (' + str(len(ratio_map)) + '檔)' if ratio_map else '未找到'}")

    # ── 預載 history 快取（全部載入記憶體）──
    hist_cache = {}
    for code in stocklist:
        h = load_history(code)
        if h:
            hist_cache[code] = h

    # ── 檢查今日是否已有資料 ──
    existing_dates = set()
    if os.path.exists(OUTPUT_CSV):
        with open(OUTPUT_CSV, encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                if row['date']:
                    existing_dates.add(row['date'])

    if today_str in existing_dates:
        print(f"  ⏭️  indicators_history.csv 已有 {today_str} 的資料，跳過")
        return

    # ── 計算 TDCC ratio 維度 ──
    # 同一個 TDCC 檔 ratio_map 在同一日內不變（每週五更新一次）
    # 找出 tdcc_ds <= today_str 的最近 TDCC
    tdcc_files = find_tdcc_files()
    nearest_tdcc = None
    for f in reversed(tdcc_files):
        ds = re.search(r'(\d{8})', os.path.basename(f)).group(1)
        if ds <= today_str:
            nearest_tdcc = f
            break

    tdcc_ratio_map = {}
    if nearest_tdcc:
        raw = load_tdcc_one(nearest_tdcc)
        for code, tiers in raw.items():
            t1  = tiers.get('1', 0)
            t17 = tiers.get('17', 0)
            tdcc_ratio_map[code] = (t1 / t17 * 100) if t17 > 0 else 0

    # ── 計算並 append ──
    fieldnames = [
        'date', 'code', 'industry', 'close',
        'foreign_5d', 'inv_5d', 'dealer_5d',
        'inst_streak', 'inst_agree', 'ratio', 'director_chg_pct',
        'ret_20d', 'ind_ret_20d', 'ret_vs_ind', 'composite',
    ]

    rows_to_write = []
    for code in sorted(stocklist):
        # inst_metrics
        im = calc_inst_metrics(inst_raw, code, today_str)
        if im is None:
            continue

        # history 價格
        hist = hist_cache.get(code, [])
        date_iso = f"{today_str[:4]}-{today_str[4:6]}-{today_str[6:8]}"

        # ret_20d
        p0 = get_price_on_or_before(hist, date_iso)
        # 找第20個交易日後的價格
        dates_sorted = [r['date'] for r in hist]
        try:
            i0 = dates_sorted.index(date_iso)
        except ValueError:
            i0 = None
            for ii, dd in enumerate(dates_sorted):
                if dd <= date_iso:
                    i0 = ii
            if i0 is None:
                i0 = -1

        ret_20d = None
        if i0 is not None and i0 + 20 < len(dates_sorted):
            p20 = hist[i0 + 20]['close']
            if p0 and p0 != 0:
                ret_20d = round((p20 - p0) / p0 * 100, 2)

        # TDCC ratio
        ratio = tdcc_ratio_map.get(code)

        # director_chg_pct：inst_history 中無此欄位
        director_chg_pct = None

        dims = {
            'date':              today_str,
            'code':              code,
            'industry':          industry_map.get(code, ''),
            'close':             p0,
            'foreign_5d':        im['foreign_5d'],
            'inv_5d':           im['inv_5d'],
            'dealer_5d':        im['dealer_5d'],
            'inst_streak':       im['inst_streak'],
            'inst_agree':        im['inst_agree'],
            'ratio':             round(ratio, 4) if ratio is not None else None,
            'director_chg_pct':  director_chg_pct,
            'ret_20d':           ret_20d,
            'ind_ret_20d':       None,
            'ret_vs_ind':        None,
        }

        comp = calc_composite(dims)
        dims['composite'] = comp if comp is not None else ''

        row = {k: dims.get(k, '') if dims.get(k) is not None else '' for k in fieldnames}
        rows_to_write.append(row)

    if not rows_to_write:
        print(f"  ⚠️  今日（{today_str}）無有效資料，未寫入")
        return

    # Append 模式寫入 CSV
    file_exists = os.path.exists(OUTPUT_CSV)
    with open(OUTPUT_CSV, 'a', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows_to_write)

    # 顯示 top 5 composite
    top5 = sorted(rows_to_write, key=lambda r: float(r['composite']) if r['composite'] else 0, reverse=True)[:5]
    print(f"  ✅ 寫入 {len(rows_to_write)} 檔到 indicators_history.csv")
    print(f"  Top5 composite:")
    for r in top5:
        print(f"    {r['code']} {r['industry']:<12} composite={r['composite']} "
              f"streak={r['inst_streak']} f5d={r['foreign_5d']} ratio={r['ratio']}")


if __name__ == "__main__":
    main()
