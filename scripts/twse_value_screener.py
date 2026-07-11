# -*- coding: utf-8 -*-
"""
TWSE 低本益比價值股掃描
- 條件：P/E ≤ 15 且 EPS ≥ 15
- 按產業分組，各取 EPS 前3名
- 輸出美化文字報告 + CSV + Telegram

--quiet 模式：pipeline 執行時抑制 console 輸出（仍發 Telegram）
"""
import os
import sys
import csv
import io
import time
import random
import json
import subprocess

QUIET = "--quiet" in sys.argv

# Override print：在 --quiet 模式下抑制所有一般輸出（Telegram 相關仍走 stderr）
if QUIET:
    import builtins
    _real_print = builtins.print
    def print(*args, **kwargs):
        pass  # 完全抑制

# ── 路徑 ──────────────────────────────────────────
from config import STOCK_DIR, VALUE_STOCKS_CSV, SI_JSON

INDUSTRY_FILE = SI_JSON
OUTPUT_CSV    = VALUE_STOCKS_CSV
OUT_TXT        = STOCK_DIR / "TWSE_Value_Stocks_Report.txt"

# ── 工具函式 ───────────────────────────────────────
def pv(val):
    """解析 CSV 欄位值（處理 =\"值\" Excel 防呆格式）"""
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
        "ETF", "權證", "牛熊證", "特別股", "KY", "增強", "型", "-DR"
    ])

# ── Step 1：載入產業對照表 ─────────────────────────
industry_map = {}  # stock_id(str) → industry(str)
try:
    with open(INDUSTRY_FILE, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader, None)  # skip header
        for row in reader:
            if len(row) >= 4:
                industry_map[row[0].strip()] = row[3].strip()
    print(f"  ✅ 產業對照表載入：{len(industry_map)} 檔")
except Exception as e:
    print(f"  ⚠️  產業對照表載入失敗：{e}")

# ── Step 2：找最新 TWSE 檔案 ───────────────────────
twse_files = sorted([
    f for f in os.listdir(DATA_DIR)
    if "TWSE_MI_INDEX" in f and f.endswith(".csv")
])
if not twse_files:
    print("❌ 找不到 TWSE 資料檔")
    sys.exit(1)

latest      = twse_files[-1]
latest_path = os.path.join(DATA_DIR, latest)
# 從 "TWSE_MI_INDEX.20260529.csv" 取出 "20260529"
import re
m = re.search(r'(\d{8})(?=\.csv$)', latest)
if not m:
    print(f"❌ 無法從檔名解析日期：{latest}")
    sys.exit(1)
latest_date = m.group(1)   # "20260529"
print(f"  📂 最新 TWSE 檔：{latest}（{latest_date}）")

# ── Step 3：讀取 TWSE 檔案 ─────────────────────────
# 嘗試 UTF-8-BOM → cp950
try:
    with open(latest_path, encoding="utf-8-sig") as f:
        content = f.read()
except UnicodeDecodeError:
    with open(latest_path, encoding="cp950") as f:
        content = f.read()

rows = list(csv.reader(io.StringIO(content)))
print(f"  ✅ TWSE 檔已解析：{len(rows)} 列")

# ── Step 4：找 header 列與資料起始列 ────────────────
header_row = None
for i, row in enumerate(rows):
    if len(row) > 15 and "本益比" in "".join(str(x) for x in row):
        header_row = i
        break

if header_row is None:
    print("❌ 找不到「本益比」header 列")
    sys.exit(1)

data_start = header_row + 2   # header 後隔一行空白
print(f"  ✅ Header 列 {header_row}，資料起始列 {data_start}")

# ── Step 5：解析股票 ───────────────────────────────
# col 0=代號, col 1=名稱, col 8=收盤價, col 15=本益比
stocks = []
total_parsed = 0

for row in rows[data_start:]:
    if len(row) < 16:
        continue
    total_parsed += 1
    code  = pv(row[0])
    name  = pv(row[1])
    close = pf(row[8])
    pe    = pf(row[15])

    if not code or not name or is_excluded(name):
        continue
    if pe is None or close is None:
        continue
    if pe <= 0 or pe > 150 or close <= 0:
        continue
    eps = round(close / pe, 2)

    industry = industry_map.get(code, "其他")
    stocks.append({
        "code":     code,
        "name":     name,
        "close":    close,
        "pe":       pe,
        "eps":      eps,
        "industry": industry,
    })

print(f"  ✅ 有效股票：{len(stocks)} 檔（總解析 {total_parsed} 列）")

# ── Step 6：篩選 P/E ≤ 15 且 EPS ≥ 15 ─────────────
filtered = [s for s in stocks if s["pe"] <= 15 and s["eps"] >= 15]
print(f"  ✅ 符合條件（P/E≤15 且 EPS≥15）：{len(filtered)} 檔")

# ── Step 7：按產業分組，取 EPS 前3 ─────────────────
from collections import defaultdict
industry_groups = defaultdict(list)
for s in filtered:
    industry_groups[s["industry"]].append(s)

for ind in industry_groups:
    industry_groups[ind].sort(key=lambda x: -x["eps"])

all_top3 = []
for ind in sorted(industry_groups.keys()):
    grp = industry_groups[ind]
    for rank, s in enumerate(grp[:3], 1):
        all_top3.append({
            "industry":  ind,
            "rank_in_grp": rank,
            **s
        })

print(f"  ✅ 產業分組：{len(industry_groups)} 個產業，共 {len(all_top3)} 檔入選")

# ── Step 8：寫入 CSV ────────────────────────────────
with open(OUTPUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "industry", "rank_in_grp", "code", "name", "close", "pe", "eps"
    ])
    writer.writeheader()
    writer.writerows(all_top3)
print(f"  ✅ CSV 已寫入：{OUTPUT_CSV}")

# ── Step 9：生成美化文字報告 ────────────────────────
lines = []

W = 50
div = "═" * W
ind_w = 16
num_w = 5
code_w = 6
name_w = 9
pe_w = 7
eps_w = 8
close_w = 10

def fmt_row(rank, code, name, close, pe, eps):
    close_s = f"{close:>9,.2f}"
    pe_s    = f"{pe:>6.2f}"
    eps_s   = f"{eps:>7.2f}"
    return f"  #{rank:<2} {code:<5} {name:<8} {close_s}   {pe_s}   {eps_s}"

# 依 EPS 總排名排序
all_top3_sorted = sorted(all_top3, key=lambda x: -x["eps"])

report_date = latest_date[0:4] + "/" + latest_date[4:6] + "/" + latest_date[6:8]

lines.append(div)
lines.append(f"  📊 低本益比價值股｜{report_date}")
lines.append(f"  條件：P/E ≤ 15 且 EPS ≥ 15 元")
lines.append(div)
lines.append("")

# Markdown 表格（依產業分組，每組一個表格）
prev_industry = None
for s in all_top3_sorted:
    if s["industry"] != prev_industry:
        if prev_industry is not None:
            lines.append("")
        lines.append(f"**{s['industry']}**")
        lines.append(f"| {'代號':^6} | {'名稱':^10} | {'收盤價':>9} | {'P/E':>6} | {'EPS':>7} |")
        lines.append(f"| {'':->6} | {'':->10} | {'':->9} | {'':->6} | {'':->7} |")
        prev_industry = s["industry"]
    close_s = f"${s['close']:,.2f}"
    lines.append(
        f"| {s['code']:^6} | {s['name']:10} | {close_s:>9} | {s['pe']:>5.2f}  | {s['eps']:>6.2f}  |"
    )

lines.append("")
lines.append(f"| **符合條件** | {len(filtered)} 檔（P/E≤15 且 EPS≥15）")
lines.append(f"| **涵蓋產業** | {len(industry_groups)} 個")
lines.append("")
lines.append(div)
lines.append(f"📁 完整排名：TWSE_Value_Stocks.csv（{len(all_top3)} 檔）")
lines.append(div)

report_text = "\n".join(lines)
print("\n" + report_text)

# 寫入本地文字檔
with open(OUT_TXT, "w", encoding="utf-8-sig", newline="") as f:
    f.write(report_text)
print(f"\n  ✅ 報告已寫入：{OUT_TXT}")

# ── Step 10：Telegram 摘要 ──────────────────────────
# 分段發送（避免單則訊息過長）
# Telegram 單則上限約 4096 字元，分2~3段發送

# 找出「最值得關注」的亮點（前5名）
top5 = all_top3_sorted[:5]
highlight_lines = ["🔔 低本益比價值股｜精選 TOP 5"]
for s in top5:
    close_s = f"${s['close']:,.2f}"
    highlight_lines.append(
        f"  #{s['rank_in_grp']} {s['code']} {s['name']} "
        f"📈EPS {s['eps']:.1f}｜P/E {s['pe']:.1f}｜收 {close_s}"
    )
highlight_lines.append(f"📊 {report_date}｜{len(filtered)} 檔通過篩選")
highlight1 = "\n".join(highlight_lines)

# 主報告（分產業）— Telegram 用 <pre> 等寬對齊
def tele_line(code, name, close, pe, eps):
    return f"  {code:<6} {name:<10} {close:>9}  {pe:>5.1f}  {eps:>6.1f}"

body_lines = [
    "═══════════════════════════════════",
    f"  📊 低本益比價值股篩選｜{report_date}",
    f"  條件：P/E ≤ 15 且 EPS ≥ 15 元",
    f"  符合：{len(filtered)} 檔 / {len(industry_groups)} 個產業",
    "═══════════════════════════════════",
    "",
    "  代號       名稱          收盤價     P/E     EPS",
    "  " + "─" * 50,
]

prev_ind = None
table_lines = []
for s in all_top3_sorted:
    if s["industry"] != prev_ind:
        if prev_ind is not None:
            table_lines.append("")
        table_lines.append(f"● {s['industry']}")
        prev_ind = s["industry"]
    close_s = f"${s['close']:,.2f}"
    table_lines.append(tele_line(s['code'], s['name'], close_s, s['pe'], s['eps']))

table_text = "\n".join(table_lines)

# Telegram body：header + <pre>表格 + footer
header_lines = [
    "═══════════════════════════════════",
    f"  📊 低本益比價值股篩選｜{report_date}",
    f"  條件：P/E ≤ 15 且 EPS ≥ 15 元",
    f"  符合：{len(filtered)} 檔 / {len(industry_groups)} 個產業",
    "═══════════════════════════════════",
    "",
    "<pre>  代號       名稱          收盤價     P/E     EPS",
    "  " + "─" * 50,
]
footer_lines = [
    "</pre>",
    "",
    "📁 完整排名已存至 TWSE_Value_Stocks.csv",
]
body_text = "\n".join(header_lines + table_lines + footer_lines)
import json, subprocess

def read_env():
    """從 HERMES_HOME/.env 讀取環境變數"""
    hermes_home = os.environ.get("HERMES_HOME", os.path.join(os.environ.get("APPDATA", ""), "Local", "hermes"))
    env_path = os.path.join(hermes_home, ".env")
    env = {}
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    return env

def send_telegram(text):
    env = read_env()
    token  = env.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = env.get("TELEGRAM_HOME_CHANNEL", "")
    if not token or not chat_id:
        print("  ⚠️  無法讀取 Telegram 設定，跳過發送")
        return

    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    })
    cmd = [
        "curl", "-s", "-X", "POST",
        f"https://api.telegram.org/bot{token}/sendMessage",
        "-H", "Content-Type: application/json",
        "-d", payload
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0 and "ok" in result.stdout:
        print(f"  ✅ Telegram 發送成功")
    else:
        print(f"  ⚠️  Telegram 發送失敗：{result.stdout[:200]}")

print("\n  📱 發送 Telegram 通知...")
time.sleep(random.uniform(0.5, 1.5))
send_telegram(highlight1)
time.sleep(1.5)
send_telegram(body_text)
print("  ✅ 全部完成！")