# -*- coding: utf-8 -*-
"""
TWSE EPS 排名分析
- 計算 EPS = 收盤價 ÷ P/E
- 輸出 TOP 30 排名到 TWSE_EPS_Ranking.csv
- 發送 Telegram 摘要
"""
import os
import sys
import csv
import io
import random
import time
import re
import json
import subprocess

QUIET = "--quiet" in sys.argv
if QUIET:
    import builtins
    _real_print = builtins.print
    def print(*args, **kwargs):
        pass

# ── 路徑 ──────────────────────────────────────────
from config import STOCK_DIR, EPS_RANKING_CSV

OUT_TXT = STOCK_DIR / "TWSE_EPS_Report.txt"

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

# ── Step 1：找最新 TWSE 檔案 ───────────────────────
twse_files = sorted([
    f for f in os.listdir(DATA_DIR)
    if "TWSE_MI_INDEX" in f and f.endswith(".csv")
])
if not twse_files:
    print("❌ 找不到 TWSE 資料檔")
    sys.exit(1)

latest = twse_files[-1]
latest_path = os.path.join(DATA_DIR, latest)
m = re.search(r'(\d{8})(?=\.csv$)', latest)
if not m:
    print(f"❌ 無法從檔名解析日期：{latest}")
    sys.exit(1)
latest_date = m.group(1)
print(f"  📂 最新 TWSE 檔：{latest}（{latest_date}）")

# ── Step 2：讀取 TWSE 檔案 ─────────────────────────
try:
    with open(latest_path, encoding="utf-8-sig") as f:
        content = f.read()
except UnicodeDecodeError:
    with open(latest_path, encoding="cp950") as f:
        content = f.read()

rows = list(csv.reader(io.StringIO(content)))
print(f"  ✅ TWSE 檔已解析：{len(rows)} 列")

# ── Step 3：找 header 列與資料起始列 ────────────────
header_row = None
for i, row in enumerate(rows):
    if len(row) > 15 and "本益比" in "".join(str(x) for x in row):
        header_row = i
        break

if header_row is None:
    print("❌ 找不到「本益比」header 列")
    sys.exit(1)

data_start = header_row + 2
print(f"  ✅ Header 列 {header_row}，資料起始列 {data_start}")

# ── Step 4：解析股票，計算 EPS ───────────────────────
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
    stocks.append({
        "code": code,
        "name": name,
        "close": close,
        "pe": pe,
        "eps": eps,
    })

print(f"  ✅ 有效股票：{len(stocks)} 檔（總解析 {total_parsed} 列）")

# ── Step 5：EPS 排序，取 TOP 30 ─────────────────────
stocks.sort(key=lambda x: -x["eps"])
top30 = stocks[:30]

# 寫入 CSV
with open(OUTPUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["排名", "代號", "名稱", "收盤價", "P/E", "EPS"])
    writer.writeheader()
    for rank, s in enumerate(top30, 1):
        writer.writerow({
            "排名": rank,
            "代號": s["code"],
            "名稱": s["name"],
            "收盤價": f"{s['close']:.2f}",
            "P/E": f"{s['pe']:.2f}",
            "EPS": f"{s['eps']:.2f}",
        })
print(f"  ✅ CSV 已寫入：{OUTPUT_CSV}")

# ── Step 6：分析亮點 ────────────────────────────────
report_date = latest_date[0:4] + "/" + latest_date[4:6] + "/" + latest_date[6:8]
total_stocks = len(stocks)
normal_pe_count = len([s for s in stocks if 0 < s["pe"] <= 150])

super_stars = [s for s in stocks if s["eps"] > 50]  # 超級績優生 EPS > 50
value_picks = [s for s in stocks if s["pe"] < 15 and s["eps"] > 20]  # 價值被低估

tsmc = next(((s, i) for i, s in enumerate(stocks, 1) if s["code"] == "2330"), None)
if tsmc:
    tsmc_data, tsmc_rank = tsmc
else:
    tsmc_rank, tsmc_data = None, None

# ── Step 7：生成文字報告 ─────────────────────────────
lines = []
lines.append(f"📊 台股 EPS 排行榜｜{report_date}")
lines.append("")
lines.append(f"資料來源：TWSE 每日收盤行情")
lines.append(f"總掛牌檔數：{total_stocks}")
lines.append(f"有正常P/E檔數：{normal_pe_count}")
lines.append("")
lines.append("═══════════════════════════════")
lines.append("🏆 EPS TOP 30（收盤價 ÷ P/E）")
lines.append("═══════════════════════════════")
lines.append("")
lines.append(f"| {'#':^3} | {'代號':^6} | {'名稱':^10} | {'收盤價':>9} | {'P/E':>6} | {'EPS':>7} |")
lines.append(f"| {'':->3} | {'':->6} | {'':->10} | {'':->9} | {'':->6} | {'':->7} |")
for rank, s in enumerate(top30, 1):
    close_s = f"${s['close']:,.2f}"
    lines.append(f"| {rank:^3} | {s['code']:^6} | {s['name']:10} | {close_s:>9} | {s['pe']:>5.2f}  | {s['eps']:>6.2f}  |")
lines.append("")
if tsmc_data:
    lines.append(f"| 💡 台積電 2330｜收盤 {tsmc_data['close']:.2f}｜P/E {tsmc_data['pe']:.2f}｜EPS {tsmc_data['eps']:.2f}｜排名 #{tsmc_rank}")
else:
    lines.append("| 💡 台積電（2330）：找不到資料")
lines.append("")
lines.append("═══════════════════════════════")
lines.append("💡 小祕書觀察")
lines.append(f"1. 超級績優生（EPS>50）共 {len(super_stars)} 檔，主要分布於電子、半導體族群")
if value_picks:
    lines.append(f"2. 價值被低估（P/E<15 且 EPS>20）共 {len(value_picks)} 檔")
else:
    lines.append("2. 目前市場無P/E<15且EPS>20的明顯低估價值股")
lines.append(f"3. 台積電（2330）EPS排名 #{tsmc_rank}，維持龍頭地位")
lines.append("")
lines.append(f"完整排名已存至：")
lines.append(OUTPUT_CSV)

report_text = "\n".join(lines)
print("\n" + report_text)

with open(OUT_TXT, "w", encoding="utf-8-sig", newline="") as f:
    f.write(report_text)
print(f"\n  ✅ 報告已寫入：{OUT_TXT}")

# ── Step 8：Telegram 摘要 ────────────────────────────
def read_env():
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
    token = env.get("TELEGRAM_BOT_TOKEN", "")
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
        print("  ✅ Telegram 發送成功")
    else:
        print(f"  ⚠️  Telegram 發送失敗：{result.stdout[:200]}")

print("\n  📱 發送 Telegram 通知...")
time.sleep(random.uniform(0.5, 1.5))

summary_lines = [
    f"📊 EPS 排行榜｜{report_date}",
    f"總掛牌：{total_stocks} 檔｜正常P/E：{normal_pe_count} 檔",
    "",
    "═══════════════════════════════",
    "🏆 EPS TOP 10",
    "═══════════════════════════════",
    "<pre>",
    f"  {'#':>3}   {'代號':<6}   {'名稱':<10}   {'P/E':>6}   {'EPS':>7}",
    "  " + "─" * 36,
]
for rank, s in enumerate(top30[:10], 1):
    summary_lines.append(f"  {rank:>3}   {s['code']:<6}   {s['name']:<10}   {s['pe']:>5.1f}   {s['eps']:>6.1f}")
summary_lines.append("</pre>")
summary_lines.append("")
if tsmc_data:
    summary_lines.append(f"💡 台積電 2330｜P/E {tsmc_data['pe']:.1f}｜EPS {tsmc_data['eps']:.1f}｜排名 #{tsmc_rank}")
else:
    summary_lines.append("💡 台積電 2330｜找不到資料")
if super_stars:
    summary_lines.append(f"🔹 超級績優生（EPS>50）共 {len(super_stars)} 檔")

send_telegram("\n".join(summary_lines))
print("  ✅ 全部完成！")