# -*- coding: utf-8 -*-
"""
漲停埋伏策略掃描
條件：
- 今天(T)漲停
- 昨天(T-1)也漲停
- 再之前5個交易日(T-2~T-6)，每日漲跌幅絕對值皆 ≤ 1%

目的：找出在窄幅整理後連續兩天漲停的強勢股票

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_MI_INDEX.*.csv → STOCK_DIR（個股日線）
  輸出：
    TWSE_LimitUp_Pattern.csv       → SYNC_DIR（LU_LIMITUP_CSV，compose_final_report.py 讀取）
    TWSE_LimitUp_Pattern_Report.txt → SYNC_DIR（人類可讀摘要，compose_final_report.py 整合進晨報）
"""
import os
import sys
import csv
import io
import re
from collections import defaultdict

# ── 路徑 ──────────────────────────────────────────
from config import STOCK_DIR, LU_LIMITUP_CSV, LU_LIMITUP_TXT

# ── 工具函式 ───────────────────────────────────────
def pv(val):
    """解析 CSV 欄位值（處理 ="值" Excel 防呆格式）"""
    s = str(val).strip().strip('"')
    if s.startswith("="):
        s = s[1:]
    return s

def pf(val):
    """轉 float，失敗回 None"""
    try:
        return float(pv(val).replace(",", ""))
    except:
        return None

def is_excluded(name):
    """排除清單"""
    return any(k in name for k in [
        "ETF", "權證", "牛熊證", "特別股", "KY", "增強", "型", "-DR",
        "認購", "認售", "樂氏", "富邦", "元大", "群益", "凱基", "永豐",
        "中信", "兆豐", "第一", "合庫", "華南", "彰銀", "臺銀",
        "土銀", "輸出", "入選", "注意", "警示"
    ])

# ── Step 1：找最新 TWSE 檔案與歷史 ─────────────────
twse_files = sorted([
    f for f in os.listdir(DATA_DIR)
    if "TWSE_MI_INDEX" in f and f.endswith(".csv")
])
if not twse_files:
    print("❌ 找不到 TWSE 資料檔")
    sys.exit(1)

# 解析日期
def extract_date(filename):
    m = re.search(r'(\d{8})(?=\.csv$)', filename)
    return m.group(1) if m else None

# 取最近7個交易日的檔案
date_files = [(extract_date(f), f) for f in twse_files if extract_date(f)]
date_files = [(d, f) for d, f in date_files if d is not None]
date_files.sort(key=lambda x: x[0], reverse=True)  # 新到舊

# 取最近7個交易日
recent = date_files[:7]
print(f"  📂 最近7個交易日：{[d for d, _ in recent]}")

# ── Step 2：讀取並解析 TWSE 檔案 ───────────────────
def read_twse_file(filepath):
    """讀取 TWSE 檔案，回傳 {股票代號: {收盤價, 漲跌價差, 漲跌符號}}"""
    try:
        with open(filepath, encoding="utf-8-sig") as f:
            content = f.read()
    except UnicodeDecodeError:
        with open(filepath, encoding="cp950") as f:
            content = f.read()

    rows = list(csv.reader(io.StringIO(content)))
    
    # 找「證券代號」那一列當 header（不只找「本益比」，避免找到錯誤位置）
    header_row = None
    for i, row in enumerate(rows):
        if len(row) > 15 and "證券代號" in "".join(str(x) for x in row):
            header_row = i
            break
    
    if header_row is None:
        return {}
    
    data_start = header_row + 2  # header後隔一行空白才是資料
    stocks = {}
    
    for row in rows[data_start:]:
        if len(row) < 11: continue
        code  = pv(row[0])
        name  = pv(row[1])
        close = pf(row[8])    # 收盤價（index 8）
        chg_sign = pv(row[9])  # 漲跌 "+" 或 "-"
        chg_val  = pf(row[10]) # 漲跌價差
        
        if not code or not name:
            continue
        if close is None or close <= 0:
            continue
        
        # 計算前日收盤價與漲跌幅%
        if chg_val is not None:
            if chg_sign == "+":
                prev_close = close - chg_val
            elif chg_sign == "-":
                prev_close = close + chg_val
            else:
                prev_close = close
            pct = chg_val / prev_close * 100 if prev_close > 0 else 0
        else:
            prev_close = close
            pct = 0
        
        stocks[code] = {
            "name":       name,
            "close":      close,
            "chg_sign":   chg_sign,
            "chg_val":    chg_val if chg_val is not None else 0,
            "prev_close": prev_close,
            "pct":        pct,
        }
    
    return stocks

# 依日期順序讀取（舊到新）
day_data = []
for date, fname in reversed(recent):  # 舊→新
    path = os.path.join(DATA_DIR, fname)
    data = read_twse_file(path)
    day_data.append((date, data))
    print(f"  ✅ {date} 已讀取：{len(data)} 檔")

# day_data[0] = T-6（最舊）, day_data[-1] = T（今天）
# 需要：T-6 ~ T-2 平穩，T-1 和 T 漲停

# ── Step 3：計算漲停門檻 ────────────────────────────
def limit_up_threshold(price):
    """根據股價計算漲停幅度"""
    if price is None or price <= 0:
        return None
    if price < 10:
        return 0.5  # 0.5元
    elif price < 50:
        return price * 0.05  # 5%
    elif price < 100:
        return price * 0.03  # 3%
    elif price < 150:
        return price * 0.02  # 2%
    else:
        return price * 0.01  # 1%

# ── Step 4：漲停判斷與漲跌幅取得 ─────────────────────
# day_data 結構：[(date_str, {code: {name, close, chg_sign, chg_val, prev_close, pct}}), ...]
# 日期索引：0=T-6（最舊）, ..., 6=T（今天）
# day_data[i][1][code]["pct"] = 該天相較前一天(i-1)的漲跌幅%
# 因此：
#   day_data[5].pct = T-1 的漲跌幅（相較 T-2）
#   day_data[6].pct = T  的漲跌幅（相較 T-1）
#   day_data[4].pct = T-2 的漲跌幅（相較 T-3）
#   ...

def is_limit_up(code, date_idx):
    """判斷某股票在 date_idx 當天是否漲停（漲幅 >= 9.5%）"""
    if date_idx == 0:
        return False
    day_dict = day_data[date_idx][1]
    if code not in day_dict:
        return False
    pct = day_dict[code]["pct"]
    return pct >= 9.5

def get_pct(code, date_idx):
    """取得某股票在 date_idx 當天的漲跌幅%"""
    if date_idx < 0 or date_idx >= len(day_data):
        return None
    day_dict = day_data[date_idx][1]
    if code not in day_dict:
        return None
    return day_dict[code]["pct"]

def get_prev5_pcts(code):
    """取得 T-2 ~ T-6 的5天漲跌幅（index 0~4）"""
    # T-2 = index 4, T-3 = index 3, T-4 = index 2, T-5 = index 1, T-6 = index 0
    pcts = []
    for i in range(5):  # i=0→T-6(idx0), i=1→T-5(idx1), ..., i=4→T-2(idx4)
        p = get_pct(code, i)
        pcts.append(p)
    return pcts  # [T-6, T-5, T-4, T-3, T-2]

# ── Step 5：找出所有股票的歷史漲跌幅 ─────────────────
# 建立股票代號清單（以最新一天為準）
latest_day = day_data[-1][1]
all_codes = set(latest_day.keys())

# 過濾排除
candidates = []
for code in all_codes:
    name = latest_day[code]["name"]
    if is_excluded(name):
        continue
    if latest_day[code]["close"] is None or latest_day[code]["close"] <= 0:
        continue
    candidates.append(code)

print(f"\n  📊 候選股票：{len(candidates)} 檔")

# ── Step 6：套用篩選條件 ───────────────────────────
# 日期索引：0=T-6, 1=T-5, 2=T-4, 3=T-3, 4=T-2, 5=T-1, 6=T
# 條件：
#   - day[5](T-1) 漲停 AND day[6](T) 漲停
#   - day[0~4](T-6~T-2) 每日漲跌幅絕對值 ≤ 1%

results = []

for code in candidates:
    # 檢查 T-1 (idx=5) 和 T (idx=6) 是否漲停
    is_t1_lu = is_limit_up(code, 5)
    is_t_lu  = is_limit_up(code, 6)
    
    if not (is_t1_lu and is_t_lu):
        continue
    
    # 取得 T-2~T-6 的漲跌幅（idx 0~4）
    prev5_pcts = get_prev5_pcts(code)  # [T-6, T-5, T-4, T-3, T-2]
    
    # 確認前5天每一天都有資料，且都在 ±1% 以內
    prev5_all_small = True
    for p in prev5_pcts:
        if p is None:
            prev5_all_small = False
            break
        if abs(p) > 1.0:
            prev5_all_small = False
            break
    
    if not prev5_all_small:
        continue
    
    # 符合條件！取今日收盤價與漲跌幅
    t_pct  = get_pct(code, 6)   # T
    t1_pct = get_pct(code, 5)   # T-1
    
    name  = latest_day[code]["name"]
    close = latest_day[code]["close"]
    prev5_max = round(max(abs(p) for p in prev5_pcts), 3)
    
    results.append({
        "code":     code,
        "name":     name,
        "close":    close,
        "t_pct":    round(t_pct, 2),
        "t1_pct":   round(t1_pct, 2),
        "prev5_max": prev5_max,
        "prev5_pcts": [round(p, 2) for p in prev5_pcts],
    })

print(f"  ✅ 符合條件：{len(results)} 檔")

# ── Step 7：輸出 CSV ───────────────────────────────
if results:
    results_sorted = sorted(results, key=lambda x: -x["t_pct"])
    
    with open(OUTPUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "code", "name", "close", "t_pct", "t1_pct", "prev5_max"
        ], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results_sorted)
    print(f"  ✅ CSV 已寫入：{OUTPUT_CSV}")

    # ── Step 8：生成文字報告 ─────────────────────────
    latest_date_str = day_data[-1][0]
    report_date = f"{latest_date_str[:4]}/{latest_date_str[4:6]}/{latest_date_str[6:8]}"
    
    W = 60
    div = "═" * W
    lines = []
    
    lines.append(div)
    lines.append(f"  🚀 漲停埋伏策略｜{report_date}")
    lines.append(f"  條件：連續兩天(T-1,T)漲停 且 前5日每日漲跌幅 ≤ ±1%")
    lines.append(div)
    lines.append("")
    
    for i, s in enumerate(results_sorted, 1):
        close_s = f"${s['close']:,.2f}"
        prev5_str = " / ".join([f"{p:+.1f}%" if p is not None else "N/A" for p in s["prev5_pcts"]])
        
        lines.append(f"  #{i} {s['code']} {s['name']}")
        lines.append(f"     收盤 {close_s}｜今天 {s['t_pct']:+.1f}%｜昨天 {s['t1_pct']:+.1f}%")
        lines.append(f"     前5日：{prev5_str}（最大 {s['prev5_max']:.1f}%）")
        lines.append("")
    
    lines.append(div)
    lines.append(f"  📅 掃描日期：{report_date}")
    lines.append(f"  📁 完整資料：TWSE_LimitUp_Pattern.csv（{len(results)} 檔）")
    lines.append(div)
    
    report_text = "\n".join(lines)
    print("\n" + report_text)

    with open(OUT_TXT, "w", encoding="utf-8-sig", newline="") as f:
        f.write(report_text)
    print(f"\n  ✅ 報告已寫入：{OUT_TXT}")

else:
    print("\n  🤏 無符合條件的股票（需至少7天歷史資料）")
    latest_date_str = day_data[-1][0] if day_data else "N/A"
    report_date = f"{latest_date_str[:4]}/{latest_date_str[4:6]}/{latest_date_str[6:8]}" if len(latest_date_str) == 8 else latest_date_str
    with open(OUT_TXT, "w", encoding="utf-8-sig", newline="") as f:
        f.write(f"🚀 漲停埋伏策略｜{report_date}\n條件：連2天(T-1,T)漲停 且 前5日每日波幅 ≤±1%\n符合：0 檔\n（今日無符合條件之股票）")
    print(f"  ✅ 空報告已寫入：{OUT_TXT}")