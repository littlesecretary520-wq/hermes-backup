"""
台股晨報轉發者（no_agent 模式）。

使用場景：
  - 每週一至五 08:00 晨報管線（run_0800_pipeline.py）Phase 3 Step 14 執行
  - 讀取 format_report_for_telegram.py 產出的格式化報告，輸出到 stdout
  - 由 Hermes deliver 統一發送（不走內建 Telegram）

輸入/輸出：
  輸入：telegram_formatted_report.txt → TELEGRAM_FORMATTED_REPORT
  輸出：報告內容到 stdout（供 Hermes deliver 發送）
"""

import sys
from pathlib import Path

from config import TELEGRAM_FORMATTED_REPORT


def main():
    formatted_path = TELEGRAM_FORMATTED_REPORT

    if not formatted_path.exists():
        print("⚠️ 格式化報告不存在，略過")
        return

    content = formatted_path.read_text(encoding="utf-8")
    print(content)  # 輸出到 stdout，供 Hermes deliver 發送


if __name__ == "__main__":
    main()
