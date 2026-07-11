"""
發送 08:30 盤前報告到 Telegram 與 LINE。

使用場景：
  - 每週一至五 08:30 cron job（job_id: 75e912e2e59b）自動執行：
      Step 1：run_0830_premarket_pipeline.py（Python 直接查資料寫檔）
      Step 2：本腳本讀取已產出的報告檔並發送
  - 也可手動：python send_0830_report.py

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    premarket_telegram.txt → PREMARKET_TELEGRAM_TXT（由 run_0830_premarket_pipeline.py 產出）
    premarket_line.txt     → LINE_FORMATTED_REPORT（由 run_0830_premarket_pipeline.py 產出）
  輸出：
    （無檔案產出，直接發送到 Telegram + LINE）
"""

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))

from config import PREMARKET_TELEGRAM_TXT, LINE_FORMATTED_REPORT
from tg_utils.telegram_sender import send_markdown_report
import send_line_report


def main():
    ok_tg = send_markdown_report(PREMARKET_TELEGRAM_TXT)
    print(f"{'✅ Telegram 發送成功' if ok_tg else '❌ Telegram 發送失敗'}")

    send_line_report.main()


if __name__ == "__main__":
    main()
