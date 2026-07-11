# -*- coding: utf-8 -*-
"""
手動發送 WhaleReport 到 Telegram（手動工具，不是 cron job）。

使用方式：python send_whale_telegram.py [YYYYMMDD]
  - 無引數：自動抓 WhaleReport 目錄下最新檔案
  - 有引數：指定日期（如 python send_whale_telegram.py 20260622）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    WhaleReport_YYYYMMDD.txt → WHALE_DIR（由 twse_whale_analysis.py 產出）
  輸出：
    直接發送至 Telegram，不寫入檔案
"""
import sys
import json
import subprocess
import glob as _glob
from pathlib import Path

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_HOME_CHANNEL, WHALE_DIR

TOKEN    = TELEGRAM_BOT_TOKEN
CHAT_ID  = TELEGRAM_HOME_CHANNEL
REPORT_DIR = WHALE_DIR   # 來自 config：~/Documents/StockInfos/WhaleReport/

if not TOKEN or not CHAT_ID:
    print("⚠️  無法讀取 Telegram 設定（TELEGRAM_BOT_TOKEN / TELEGRAM_HOME_CHANNEL）")
    sys.exit(1)

# ── 解析日期引數，找出報告檔案 ──────────────────────────────────────────────
if len(sys.argv) >= 2:
    date_arg = sys.argv[1].strip()
    report_path = REPORT_DIR / f"WhaleReport_{date_arg}.txt"
else:
    # 抓最新一份
    files = sorted(Path(REPORT_DIR).glob("WhaleReport_*.txt"), reverse=True)
    if not files:
        print(f"⚠️  目錄中找不到 WhaleReport_*.txt：{REPORT_DIR}")
        sys.exit(1)
    report_path = files[0]

if not report_path.exists():
    print(f"⚠️  報告不存在：{report_path}")
    sys.exit(1)

# ── 讀取內容 ────────────────────────────────────────────────────────────────
text = report_path.read_text(encoding="utf-8")

# ── 發送 Telegram ────────────────────────────────────────────────────────────
payload = json.dumps({
    "chat_id":    CHAT_ID,
    "text":       text,
    "parse_mode": "HTML",
})

cmd = [
    "curl", "-s", "-X", "POST",
    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
    "-H", "Content-Type: application/json",
    "-d", payload,
]
result = subprocess.run(cmd, capture_output=True, text=True)
if result.returncode == 0 and "ok" in result.stdout:
    print(f"✅ 發送成功：{report_path.name}")
else:
    print(f"⚠️  發送失敗：{result.stdout[:200]}")
