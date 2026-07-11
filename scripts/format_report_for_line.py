r"""
台股晨報 LINE 格式化器（LLM 版）。

使用場景：
  - 每週一至五 08:30 盤前管線尾端執行
  - 讀取 PREMARKET_TELEGRAM_TXT + RECOMMENDED_TELEGRAM_TXT 合併，
    由 LLM 重新排版為 LINE 相容格式後寫入 LINE_FORMATTED_REPORT
  - 純 Python（無 cron），不走 Agent，僅在管線內被呼叫

LINE Messaging API 支援的格式（2026-06-28 確認）：
  ✅ *bold*（部分支援，某些客戶端）
  ✅ _italic_（部分支援）
  ✅ plain text + emoji
  ✅ \n 換行（每個 message block 最多 5000 字）
  ❌ | 表格（LINE 不支援 Markdown 表格）
  ❌ ~~strikethrough~~
  ❌ ||spoiler||
  ❌ code blocks / inline code
  ❌ headers (# ## ###)

輸入/輸出（使用 config 常數，不硬編碼）：
  輸入：
    PREMARKET_TELEGRAM_TXT → 盤前格式化報告（由 format_report_for_telegram.py 產出）
    RECOMMENDED_TELEGRAM_TXT → 選股推薦原始報告
  輸出：
    LINE_FORMATTED_REPORT → SYNC_DIR / "premarket_line.txt"（供 send_line_report.py 消費）

限制/注意事項：
  - API token 從 config.py 的 MINIMAX_API_KEY 讀取
  - 絕對不改變任何數字、股票代碼、名稱、數據內容
  - 只調整版面：段落間距、換行、emoji 使用
  - LINE 不支援表格 → 將表格轉為 bullet list
  - 輸出為純文字，LINE API 吃 text type
  - LLM 格式化失敗時降級寫入原始內容（不中斷管線）
"""

import sys, json, re
from pathlib import Path
from datetime import datetime
import urllib.request

SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))

from config import (
    MINIMAX_API_KEY,
    PREMARKET_TELEGRAM_TXT,
    RECOMMENDED_TELEGRAM_TXT,
    LINE_FORMATTED_REPORT,
)

API_BASE = "https://api.minimaxi.chat/v1"


def _load_raw() -> str:
    """讀取並合併兩個來源檔案，沒有的檔案視為空。"""
    parts = []
    for path in [PREMARKET_TELEGRAM_TXT, RECOMMENDED_TELEGRAM_TXT]:
        if path.exists():
            parts.append(f"=== {path.name} ===\n{path.read_text(encoding='utf-8')}")
        else:
            parts.append(f"=== {path.name} ===\n（檔案不存在）")
    return "\n\n".join(parts)


def _save(text: str) -> None:
    """寫入 LINE 格式化結果。"""
    LINE_FORMATTED_REPORT.parent.mkdir(parents=True, exist_ok=True)
    LINE_FORMATTED_REPORT.write_text(text, encoding="utf-8")
    print(f"[format_for_line] 已寫入 {LINE_FORMATTED_REPORT}")


SYSTEM_PROMPT = r"""你是一個專門將台股報告轉換為 LINE 相容格式的助手。

【LINE 格式限制】
- ✅ *bold* / _italic_ 部分客戶端支援
- ✅ emoji（如 📊 🔥 🟢 ▲ ▼）
- ✅ 純文字 + 換行
- ❌ 絕對禁止：| 表格（LINE 不支援）
- ❌ 絕對禁止：~~strikethrough~~、||spoiler||、code blocks、# 標題
- ❌ 絕對禁止：``` 包裝

【輸出格式規則】
- 每個訊息區塊以 emoji 標題開頭（如 📊、🔥、🟢）
- 表格內容轉為 bullet list（- 項目）或「代碼 名稱 價格 ▲▼%」單行
- 段落之間用空行隔開
- 總長度控制在 5000 字以內（LINE message 上限）
- 股票格式：「代碼 名稱 價格 ▲▼%（漲跌）」

【轉換原則】
| 表格（禁止） | → bullet list 或單行濃縮 |
| ## 標題（禁止） | → emoji + 粗體標題 |
| code blocks（禁止） | → 純文字 |

【輸出】
直接輸出格式化後的文字，不要加 ```markdown 或 ```，也不要加任何說明。"""


def _call_llm(raw_text: str) -> str:
    """呼叫 MiniMax LLM 格式化。"""
    if not MINIMAX_API_KEY:
        print("[format_for_line] MINIMAX_API_KEY 未設定，降級寫入原始內容")
        return raw_text

    url = f"{API_BASE}/text/chatcompletion_v2"
    headers = {
        "Authorization": f"Bearer {MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "MiniMax-Text-01",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"請將以下報告轉換為 LINE 相容格式：\n\n{raw_text}"},
        ],
        "max_tokens": 4000,
        "temperature": 0.3,
    }

    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode())
            return result["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"[format_for_line] LLM 格式化失敗: {e}，降級寫入原始內容")
        return raw_text


def main():
    print(f"[format_for_line] 開始 LINE 格式化...")
    raw = _load_raw()
    if not raw.strip():
        print("[format_for_line] 原始內容為空，跳過")
        return

    formatted = _call_llm(raw)
    _save(formatted)
    print(f"[format_for_line] 完成，共 {len(formatted)} 字")


if __name__ == "__main__":
    main()
