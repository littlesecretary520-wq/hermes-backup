"""
build_indicator_history.py

建立歷史指標資料庫（CSV 版）。

用途：
    - 將個股股價、TDCC 持股分布、法人買賣超等資料整合成單一 CSV。
    - 產出用於回測的歷史指標，包含 10 個維度 + 複合分數。

輸出：
    ~/Documents/StockInfos/backtest/indicators_history.csv

資料維度：
    date, code, industry,
    foreign_5d, inv_5d, dealer_5d,
    inst_streak, inst_agree,
    ratio, director_chg_pct,
    ret_20d, ind_ret_20d, ret_vs_ind,
    composite

限制：
    - TDCC 每週五更新，非週五日期繼承上週資料。
    - history JSON 股價最早從 2025-02-03 開始，2024 年的 ret_20d 為 None。
    - inst_history 日期：20240701 ~ 20260612（共 160 天）。

依賴：
    - Python 標準 library：csv, json, os, glob, re, collections, datetime
"""

import csv
import json
import os
import glob
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

# ── 路徑 ──────────────────────────────────────────────────────────
SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR, INST_HISTORY, STOCK_LIST_CSV, WATCH_LIST_CSV, SI_JSON

OUTPUT_CSV = BACKTEST_DIR / "indicators_history.csv"

FIELDS = [
    'date', 'code', 'industry',
    'foreign_5d', 'inv_5d', 'dealer_5d',
    'inst_streak', 'inst_agree',
    'ratio', 'director_chg_pct',
    'ret_20d', 'ind_ret_20d', 'ret_vs_ind',
    'composite',
]

# ── 讀取 helpers ─────────────────────────────────────────────────

def load_stocklist():
    """合併 StockList + WatchList 的股票代碼（去重）"""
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
    with open(SI_JSON, encoding='utf-8') as f:
        return json.load(f)


def find_tdcc_files():
    files = glob.glob(os.path.join(STOCK_DIR, "TDCC_OD_1-5.*.csv"))
    files.sort(key=lambda f: re.search(r'(\d{8})', os.path.basename(f)).group(1))
    return files


def load_tdcc_one(path):
    data = defaultdict(lambda: defaultdict(int))
    with open(path, encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)
        for r in reader:
            if not r or not r[0].strip():
                continue
            code   = r[1].strip()
            tier   = r[2].strip()
            shares = int(r[4]) if r[4].strip() else 0
            data[code][tier] += shares
    return data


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


# ── 指標計算 ─────────────────────────────────────────────────────

def compute_composite(foreign_5d, inst_agree, director_chg_pct, ret_vs_ind, ratio):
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


# ── 主建構 ───────────────────────────────────────────────────────

def build():
    print("📦 建立歷史指標資料庫...")

    # 1. 載入
    print("  讀取 inst_history...")
    with open(INST_HISTORY, encoding='utf-8') as f:
        inst_raw = json.load(f)

    stocklist = load_stocklist()
    print(f"  StockList: {len(stocklist)} 檔")

    print("  讀取 StockIndustry...")
    industry_map = load_stock_industry()

    print("  讀取 TDCC 檔...")
    tdcc_files = find_tdcc_files()
    print(f"  TDCC: {len(tdcc_files)} 個 ({os.path.basename(tdcc_files[0])} ~ {os.path.basename(tdcc_files[-1])})")

    # 2. 日期範圍
    all_inst_dates = sorted(set(d for cd in inst_raw.values() for d in cd.keys()))
    print(f"  總日期: {len(all_inst_dates)} 天 ({all_inst_dates[0]} ~ {all_inst_dates[-1]})")

    # 3. 預載 history
    print("  預載 history...")
    hist_cache = {}
    for code in stocklist:
        h = load_history(code)
        if h:
            hist_cache[code] = h
    print(f"  history 快取: {len(hist_cache)} 檔")

    # 4. 建立 TDCC cache
    #    tdcc_data[date_str] = {code: {tier: shares}}
    print("  建立 TDCC cache...")
    tdcc_data = {}
    for f in tdcc_files:
        ds = re.search(r'(\d{8})', os.path.basename(f)).group(1)
        tdcc_data[ds] = load_tdcc_one(f)

    # 建立 tdcc_date → ratio / t15 map
    tdcc_ratio_map  = {}  # {tdcc_date: {code: ratio}}
    tdcc_t15_map    = {}  # {tdcc_date: {code: t15}}
    tdcc_t15_prev   = {}  # {tdcc_date: {code: t15}}（前一週）
    tdcc_dates_sorted = sorted(tdcc_data.keys())

    for i, ds in enumerate(tdcc_dates_sorted):
        td = tdcc_data[ds]
        ratio_map = {}
        t15_map = {}
        for code, tiers in td.items():
            t1  = tiers.get('1', 0)
            t17 = tiers.get('17', 0)
            t15 = tiers.get('15', 0)
            ratio_map[code] = (t1 / t17 * 100) if t17 > 0 else 0
            t15_map[code] = t15
        tdcc_ratio_map[ds] = ratio_map
        tdcc_t15_map[ds] = t15_map
        if i > 0:
            prev_ds = tdcc_dates_sorted[i - 1]
            tdcc_t15_prev[ds] = {code: tdcc_data[prev_ds][code].get('15', 0) for code in tdcc_data[prev_ds]}

    # 5. 建立 inst_metrics cache
    #    inst_metrics[code][date] = {foreign_5d, inv_5d, dealer_5d, inst_streak, inst_agree}
    print("  計算滾動法人指標...")
    inst_metrics = {}
    for code in inst_raw:
        dates_s = sorted(inst_raw[code].keys())
        cm = {}
        for i, d in enumerate(dates_s):
            window = dates_s[max(0, i-4):i+1]
            f5 = sum(inst_raw[code][wd].get('foreign_net', 0) for wd in window) / 1000
            i5 = sum(inst_raw[code][wd].get('inv_net', 0) for wd in window) / 1000
            de = sum(inst_raw[code][wd].get('dealer_net', 0) for wd in window) / 1000
            latest_dir = 'buy' if inst_raw[code][d].get('total_net', 0) > 0 else 'sell'
            streak = 0
            for wd in dates_s[:i+1]:
                wd_dir = 'buy' if inst_raw[code][wd].get('total_net', 0) > 0 else 'sell'
                if wd_dir == latest_dir:
                    streak += 1
                else:
                    break
            fdir = 'buy' if f5 > 0 else 'sell'
            idir = 'buy' if i5 > 0 else 'sell'
            cm[d] = {
                'foreign_5d': round(f5, 1),
                'inv_5d':     round(i5, 1),
                'dealer_5d':  round(de, 1),
                'inst_streak': streak,
                'inst_agree': 1 if fdir == idir else 0,
            }
        inst_metrics[code] = cm

    # 6. 產業分組（用於計算 ind_ret_20d）
    groups = defaultdict(list)
    for code, ind in industry_map.items():
        groups[ind].append(code)

    # 8. 找出每個 inst_date 適用的最近 TDCC date
    def nearest_tdcc(target_ds):
        best = None
        for ds in tdcc_dates_sorted:
            if ds <= target_ds:
                best = ds
        return best

    # 9. 主迴圈
    print("  逐日計算指標...")
    rows = []
    for date_str in all_inst_dates:
        # TDCC 維度（可能無資料，此日留空）
        tdcc_ds  = nearest_tdcc(date_str)
        ratios   = tdcc_ratio_map.get(tdcc_ds, {}) if tdcc_ds else {}
        t15_now  = tdcc_t15_map.get(tdcc_ds, {})   if tdcc_ds else {}
        t15_prev = tdcc_t15_prev.get(tdcc_ds, {})   if tdcc_ds else {}

        # date_str 格式是 YYYYMMDD，但 history 是 YYYY-MM-DD
        # 先轉成 YYYY-MM-DD 再比
        date_dt = datetime.strptime(date_str, "%Y%m%d")
        date_iso = date_dt.strftime("%Y-%m-%d")          # YYYY-MM-DD，給 history 用
        cutoff_iso = (date_dt - timedelta(days=30)).strftime("%Y-%m-%d")  # YYYY-MM-DD
        cutoff_20d = cutoff_iso.replace('-', '')         # YYYYMMDD，給 get_price_on_or_before 用（但會比較失敗，故用 iso 版本）

        for code in stocklist:
            if code not in inst_metrics:
                continue
            if code not in hist_cache:
                continue

            hist = hist_cache[code]

            # ret_20d
            price_now = get_price_on_or_before(hist, date_iso)
            price_20d = get_price_on_or_before(hist, cutoff_iso)
            ret_20d = None
            if price_now and price_20d and price_20d != 0:
                ret_20d = round((price_now - price_20d) / price_20d * 100, 2)

            # 產業平均
            industry = industry_map.get(code)
            ind_rets = []
            if industry:
                for ic in groups.get(industry, []):
                    if ic not in hist_cache:
                        continue
                    ih = hist_cache[ic]
                    p_now = get_price_on_or_before(ih, date_iso)
                    p_20  = get_price_on_or_before(ih, cutoff_iso)
                    if p_now and p_20 and p_20 != 0:
                        ind_rets.append((p_now - p_20) / p_20 * 100)
            ind_ret_20d = round(sum(ind_rets) / len(ind_rets), 2) if ind_rets else None

            ret_vs_ind = round(ret_20d - ind_ret_20d, 2) if (ret_20d is not None and ind_ret_20d is not None) else None

            # 法人維度
            im = inst_metrics[code].get(date_str, {})
            foreign_5d   = im.get('foreign_5d')
            inv_5d       = im.get('inv_5d')
            dealer_5d    = im.get('dealer_5d')
            inst_streak  = im.get('inst_streak')
            inst_agree   = im.get('inst_agree')

            # TDCC
            ratio = ratios.get(code)
            t15n = t15_now.get(code, 0)
            t15p = t15_prev.get(code, 0)
            director_chg_pct = round((t15n - t15p) / t15p * 100, 3) if t15p > 0 else None

            # 複合
            composite = compute_composite(foreign_5d, inst_agree, director_chg_pct, ret_vs_ind, ratio)

            rows.append([
                date_str, code, industry or '',
                foreign_5d if foreign_5d is not None else '',
                inv_5d if inv_5d is not None else '',
                dealer_5d if dealer_5d is not None else '',
                inst_streak if inst_streak is not None else '',
                inst_agree if inst_agree is not None else '',
                round(ratio, 4) if ratio is not None else '',
                director_chg_pct if director_chg_pct is not None else '',
                ret_20d if ret_20d is not None else '',
                ind_ret_20d if ind_ret_20d is not None else '',
                ret_vs_ind if ret_vs_ind is not None else '',
                composite if composite is not None else '',
            ])

        if len(rows) % 2000 == 0:
            print(f"    {date_str}: {len(rows)} 列...")

    # 9. 寫 CSV
    print(f"  總列數: {len(rows)}")
    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)
    with open(OUTPUT_CSV, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    print(f"✅ 已寫入: {OUTPUT_CSV}")

    # 摘要
    dates_found = sorted(set(r[0] for r in rows))
    codes_found = sorted(set(r[1] for r in rows))
    print(f"   日期: {dates_found[0]} ~ {dates_found[-1]}（{len(dates_found)} 天）")
    print(f"   股票: {len(codes_found)} 檔")


if __name__ == "__main__":
    build()
