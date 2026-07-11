#!/usr/bin/env python3
"""
量增價穩 cron（no_agent）：每周1-5 晚上7點
沒有符合條件時 → 安靜結束不做任何輸出

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_MI_INDEX.*.csv  → STOCK_DIR（個股日線）
    TWSE_EPS_Ranking.csv → STOCK_DIR（EPS 排名）
  輸出：
    vol_stable_alert.csv        → SYNC_DIR（VOL_STABLE_CSV，主要產出，compose_final_report.py 讀取）
    vol_stable_alert_report.txt → SYNC_DIR（人類可讀摘要，備援用，primary 是 CSV）
"""
import csv, io
from pathlib import Path
from config import SYNC_DIR, STOCK_DIR

OUT_REPORT = SYNC_DIR / "vol_stable_alert_report.txt"
LOOKBACK  = 30          # 最多處理最近 N 個日曆日
VOL_MIN, VOL_MAX = 5, 50
RANGE_MAX = 0.6
PCT_MAX   = 3

# ─────────────────────────────────────────────────────────────────────────────

def load_all(path):
    """用 csv module 直接解析 TWSE 檔案，回傳 list of dict"""
    with open(path, encoding="utf-8-sig") as f:
        content = f.read()
    rows = []
    for i, row in enumerate(csv.reader(io.StringIO(content))):
        if i == 0: continue          # skip possible BOM
        if "證券代號" in str(row): continue
        if len(row) < 9: continue
        code = row[0].strip().replace("=", "").replace('"', "")
        if len(code) < 4 or not code.isalnum(): continue
        try:
            rows.append({
                "代號":     code,
                "成交股數": float(row[2].replace(",", "")),
                "最高價":  float(row[6].replace(",", "")),
                "最低價":  float(row[7].replace(",", "")),
                "收盤價":  float(row[8].replace(",", "")),
                "_date":   path.stem.split(".")[-1],
            })
        except Exception:
            pass
    return rows

# ─────────────────────────────────────────────────────────────────────────────

def main():
    files = sorted(Path(STOCK_DIR).glob("TWSE_MI_INDEX.*.csv"),
                   key=lambda p: p.stat().st_mtime)
    if len(files) < 5:
        exit(0)
    files = files[-LOOKBACK:]

    print(f"處理 {len(files)} 個檔 ...")

    # data = {代號: {date: (vol, high, low, close)}}
    data = {}
    for f in files:
        rows = load_all(f)
        for r in rows:
            code = r["代號"]
            date = r["_date"]
            if code not in data:
                data[code] = {}
            data[code][date] = (r["成交股數"], r["最高價"], r["最低價"], r["收盤價"])

    print(f"共 {len(data)} 檔股票")

    results = []
    for code, days in data.items():
        if len(days) < 25:
            continue
        dates = sorted(days.keys())
        r5   = dates[-5:]
        p20  = dates[-25:-5] if len(dates) >= 25 else dates[:-5]
        if len(p20) < 15:
            continue

        vol5_list  = [days[d][0] for d in r5  if days[d][0]]
        vol20_list = [days[d][0] for d in p20 if days[d][0]]
        if not vol5_list or not vol20_list:
            continue

        vol5  = sum(vol5_list)  / len(vol5_list)
        vol20 = sum(vol20_list) / len(vol20_list)
        if vol20 <= 0:
            continue

        hi5  = max(days[d][1] for d in r5  if days[d][1]) or 0
        lo5  = min(days[d][2] for d in r5  if days[d][2]) or 0
        hi20 = max(days[d][1] for d in p20 if days[d][1]) or 0
        lo20 = min(days[d][2] for d in p20 if days[d][2]) or 0
        range5  = hi5  - lo5
        range20 = hi20 - lo20
        if range20 <= 0:
            continue

        c0 = days[r5[0]][3]
        c1 = days[r5[-1]][3]
        pct = (c1 / c0 - 1) * 100 if (c0 and c1) else 0

        vr = (vol5 / vol20 - 1) * 100
        rr = range5 / range20

        if (VOL_MIN <= vr <= VOL_MAX and rr < RANGE_MAX and abs(pct) < PCT_MAX and c1 < 50):
            results.append({
                "股票代號":    code,
                "收盤價":     f"{c1:.2f}",
                "MA20均量":   f"{int(vol20):,}",
                "MA5均量":    f"{int(vol5):,}",
                "量增幅%":    f"{vr:.1f}%",
                "近5日區間":  f"{range5:.2f}",
                "前20日區間": f"{range20:.2f}",
                "波幅比":     f"{rr:.2f}",
                "漲跌%":      f"{pct:+.2f}%",
            })

    # ── 載入 EPS 排名資料，P/E = 收盤價 / EPS ────────────────────────────────
    pe_map = {}   # code -> pe_ratio (float)
    eps_path = EPS_RANKING_CSV
    if eps_path.exists():
        with open(eps_path, encoding="utf-8-sig") as f:
            for i, line in enumerate(f):
                if i == 0 or not line.strip(): continue
                parts = line.strip().replace("\r","").replace("\n","").split(",")
                if len(parts) < 5: continue
                try:
                    code     = parts[1].strip()
                    pe_ratio = float(parts[4].strip())   # P/E
                    if pe_ratio > 0:
                        pe_map[code] = pe_ratio
                except: pass

    # 附加 P/E 欄位，並過濾 P/E>0（= EPS>0），依 P/E 排小→大，取前10
    scored = []
    for r in results:
        pe = pe_map.get(r["股票代號"])
        if pe is None or pe <= 0:
            continue
        scored.append({**r, "P/E": pe})

    scored.sort(key=lambda x: x["P/E"])
    top10 = scored[:10]

    if not top10:
        exit(0)   # 無 EPS>0 的符合股，安靜

    # 有結果 → 存檔並輸出（少量輸出，避免 stdout 爆量）
    out = SYNC_DIR / "vol_stable_alert.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        if scored:
            writer = csv.DictWriter(f, fieldnames=scored[0].keys())
            writer.writeheader()
            writer.writerows(scored)
    total = len(scored)

    # 組合報告文字
    report_lines = []
    report_lines.append(f"📊 低價潛力股｜{date.today().isoformat()}")
    report_lines.append(f"條件：MA5量增{VOL_MIN}~{VOL_MAX}% + 波幅比<{RANGE_MAX} + 價格<50元 + EPS>0")
    report_lines.append(f"股票    P/E    收盤價       MA5均量      增幅    波幅  漲跌%")
    for r in top10:
        report_lines.append(f"  {r['股票代號']}  {r['P/E']:>5.1f}  {r['收盤價']:>6}  {r['MA5均量']:>12}  {r['量增幅%']:>6}  {r['波幅比']:>5}  {r['漲跌%']:>7}")
    if total > 10:
        report_lines.append(f"  ...還有 {total-10} 檔（完整列表已存 CSV）")
    report_lines.append(f"共 {total} 檔（已依P/E排序）")

    report_text = "\n".join(report_lines)

    # stdout
    print(f"FOUND:{total}")
    print(report_text)

    # 寫報告檔
    with open(OUT_REPORT, "w", encoding="utf-8-sig") as f:
        f.write(report_text)

if __name__ == "__main__":
    main()
