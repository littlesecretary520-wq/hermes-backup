"""
發送 08:35 選股推薦報告（改為 stdout 輸出，由 Hermes deliver 統一發送）。

使用場景：
  - 08:35 weekday_stock_picker_recommend job 執行 stock_picker.py 產生推薦後，
    由本腳本將報告輸出到 stdout，由 Hermes deliver 統一發送。
  - 讀取 RECOMMENDED_TELEGRAM_TXT，輸出內容到 stdout。

輸入/輸出：
  輸入：RECOMMENDED_TELEGRAM_TXT（由 stock_picker.py 產生）
  輸出：報告內容到 stdout（供 Hermes deliver 發送）
"""
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))

from config import RECOMMENDED_TELEGRAM_TXT


def main():
    if not RECOMMENDED_TELEGRAM_TXT.exists():
        print(f"⏸️  找不到 {RECOMMENDED_TELEGRAM_TXT}，跳過")
        return

    content = RECOMMENDED_TELEGRAM_TXT.read_text(encoding="utf-8")
    print(content)  # 輸出到 stdout，供 Hermes deliver 發送


if __name__ == "__main__":
    main()
