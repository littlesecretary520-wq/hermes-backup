"""
發送 08:30 盤前報告到 LINE。

使用場景：
  - 每週一至五 08:30 盤前管線執行（由 send_0830_report.py 呼叫）
  - 讀取 LINE_FORMATTED_REPORT（即 premarket_line.txt），透過 LINE Messaging API 發送至 LINE group
  - 注意：premarket_line.txt 由 LLM Agent 直接產出，是 LINE 專用的純文字版本

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：LINE_FORMATTED_REPORT（premarket_line.txt）→ LLM Agent 直接產出
  輸出：LINE push → LINE group C82a8222c4a4d0c4f58d045d5aad6571d

限制/注意事項：
  - LINE 每月額度 500 則（2026-06-28 確認已用盡），
    預期會得到 429，正確執行完畢即可，不要特別處理錯誤。
  - LINE push message 每則最多 5000 字。
  - LINE_CHANNEL_ACCESS_TOKEN 從 config.py 的 LINE_CHANNEL_ACCESS_TOKEN 讀取。
  - 分塊發送：依 `=== xxx ===` 標記分段；兩塊合計 < 5000 字時合併成單一則，
    單塊超過 5000 字時自動在換行處切開再分組。
"""

import sys, json, urllib.request, urllib.error
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS_DIR))

from config import LINE_FORMATTED_REPORT, LINE_CHANNEL_ACCESS_TOKEN

LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"
LINE_GROUP_ID = "C82a8222c4a4d0c4f58d045d5aad6571d"


def _get_token() -> str:
    token = LINE_CHANNEL_ACCESS_TOKEN
    if not token:
        env_path = Path.home() / ".hermes" / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("LINE_CHANNEL_ACCESS_TOKEN="):
                    token = line.split("=", 1)[1].strip('"').strip("'")
                    break
    if not token:
        raise RuntimeError("LINE_CHANNEL_ACCESS_TOKEN 未設定")
    return token


def _send(text: str) -> bool:
    """發送文字到 LINE group，回傳成功與否。"""
    token = _get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    data = {
        "to": LINE_GROUP_ID,
        "messages": [{"type": "text", "text": text}],
    }
    req = urllib.request.Request(
        LINE_PUSH_URL,
        data=json.dumps(data).encode("utf-8"),
        headers=headers,
    )
    print(f"[line] DEBUG send {len(text)} chars")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"[line] ✅ 發送成功 ({resp.status}), {len(text)} 字")
            return True
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        if e.code == 429:
            print(f"[line] ⚠️ 429 額度用盡（正常，等下月額度）: {body}")
            return True
        print(f"[line] ❌ HTTP {e.code}: {body}")
        return False
    except Exception as e:
        print(f"[line] ❌ {e}")
        return False


def _split_blocks(text: str) -> list[str]:
    """依 `=== xxx ===` 標記將檔案切成獨立區塊。"""
    import re
    parts = re.split(r"(?==== .*? ===)", text)
    return [p.strip() for p in parts if p.strip()]


def _chunk_text(text: str, limit: int = 5000) -> list[str]:
    """將超過限制的文字切成 ≤ limit 的小塊（盡量在換行處斷開）。"""
    if len(text) <= limit:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = start + limit
        cut = text.rfind("\n", start, end)
        if cut > start:
            chunks.append(text[start:cut])
            start = cut + 1
        else:
            chunks.append(text[start:end])
            start = end
    return chunks


def _group_and_send(blocks: list[str]) -> bool:
    """
    貪心分組：依序遍覽 blocks，盡量把相鄰 blocks 合併到同一則訊息，
    條件是合計長度 < 5000。單一 block 超過 5000 字則自動切碎再分組。
    """
    all_ok = True
    current_chunks: list[str] = []
    current_len = 0

    for block in blocks:
        b_len = len(block)
        if b_len > 5000:
            if current_chunks:
                msg = "\n".join(current_chunks)
                if not _send(msg):
                    all_ok = False
                current_chunks = []
                current_len = 0
            for chunk in _chunk_text(block):
                c_len = len(chunk)
                if current_chunks and current_len + c_len + 1 > 5000:
                    msg = "\n".join(current_chunks)
                    if not _send(msg):
                        all_ok = False
                    current_chunks = []
                    current_len = 0
                current_chunks.append(chunk)
                current_len += c_len
            continue

        if current_chunks and current_len + b_len + 1 > 5000:
            msg = "\n".join(current_chunks)
            if not _send(msg):
                all_ok = False
            current_chunks = []
            current_len = 0
        current_chunks.append(block)
        current_len += b_len

    if current_chunks:
        msg = "\n".join(current_chunks)
        if not _send(msg):
            all_ok = False

    return all_ok


def main():
    if not LINE_FORMATTED_REPORT.exists():
        print(f"⏸  找不到 {LINE_FORMATTED_REPORT}，跳過 LINE 發送")
        return

    text = LINE_FORMATTED_REPORT.read_text(encoding="utf-8")
    if not text.strip():
        print("[line] 內容為空，跳過")
        return

    blocks = _split_blocks(text)
    print(f"[line] 切成 {len(blocks)} 個區塊，開始分組發送...")

    ok = _group_and_send(blocks)
    print(f"{'✅ LINE 發送完成' if ok else '❌ LINE 發送有誤'}")


if __name__ == "__main__":
    main()
