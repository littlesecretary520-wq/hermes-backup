"""
Telegram 統一發送器（sendRichMessage 專用）。

使用場景：
  - 所有要發送 Markdown 報告到 Telegram 的腳本統一呼叫此模組
  - 讀取已格式化好的報告檔，直接走 Bot API sendRichMessage 發送

使用方式：
  from tg_utils.telegram_sender import send_markdown_report
  ok = send_markdown_report(formatted_report_path)   # 預設送到 TELEGRAM_USER_ID

限制/注意事項：
  - sendRichMessage 失敗不回拋例外，只回 False
  - 不做任何格式化，格式化由呼叫方負責（建議用 format_report_for_telegram.py）
"""

import json
import re
import urllib.error
import urllib.request

from pathlib import Path

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_USER_ID


# ── 後處理濾網 ─────────────────────────────────────────────

def _post_process(text: str) -> str:
    """
    修補 LLM 格式化常見錯誤：
    1. 偵測並移除重複區塊（同一段文字出現兩次，只留第一個）
    2. 修補漏掉 leading | 的表格行
    """
    # ① 去重：把內容完全相同的連續段落（以 \n\n 分隔）只留第一個
    blocks = re.split(r"\n{2,}", text)
    seen = set()
    unique_blocks = []
    for b in blocks:
        # 用「非空白字」數量當粗略指紋，過濾空白 blok
        fingerprint = re.sub(r"\s+", "", b)[:60]
        if fingerprint and fingerprint not in seen:
            seen.add(fingerprint)
            unique_blocks.append(b)
        elif fingerprint:
            pass  # 重複區塊，跳過
    text = "\n\n".join(unique_blocks)

    # ② 修補漏掉 leading | 的表格行
    # 邏輯：一行同時滿足 (a) 包含多個 | (b) 不是以 | 開頭 → 前面加上 |
    lines = text.splitlines()
    fixed_lines = []
    for line in lines:
        stripped = line.lstrip()
        # 計算 | 數量（不在開頭的 | 才算）
        bar_count = stripped.count("|")
        if bar_count >= 2 and not stripped.startswith("|") and not stripped.startswith("```"):
            line = " " + line  # 保持左側對齊
        fixed_lines.append(line)
    text = "\n".join(fixed_lines)

    return text


def send_markdown_report(
    formatted_report_path: Path,
    chat_id: str | None = None,
) -> bool:
    """
    讀取已格式化的 Markdown 報告，直接走 sendRichMessage 發送到 Telegram。

    參數：
      formatted_report_path - 已格式化好的 Markdown 報告檔
      chat_id              - 目標 Telegram ID，預設使用 TELEGRAM_USER_ID

    回傳：True = 成功，False = 失敗
    """
    if not formatted_report_path.exists():
        print(f"⚠️ 報告檔不存在：{formatted_report_path}，略過發送")
        return False

    content = formatted_report_path.read_text(encoding="utf-8").strip()
    if not content:
        print("⚠️ 報告內容空白，略過發送")
        return False

    # 安全濾網：移除 LLM 不小心包的 markdown code block 標記
    if content.startswith("```markdown"):
        content = content[len("```markdown") :].lstrip("\n").rstrip("\n")
    elif content.startswith("```"):
        content = content[3:].lstrip("\n").rstrip("\n")
    if content.endswith("```"):
        content = content[: -3].rstrip("\n").lstrip("\n")

    # 後處理：去重 + 修補漏掉 leading | 的表格行
    content = _post_process(content)

    target_id = chat_id or TELEGRAM_USER_ID

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendRichMessage"

    payload = {
        "chat_id": target_id,
        "rich_message": {"markdown": content.strip()},
    }

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                return True
            print(f"❌ sendRichMessage error：{result}", flush=True)
            return False
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        print(f"❌ HTTP {e.code}：{body[:300]}", flush=True)
        return False
    except Exception as e:
        print(f"❌ 發送失敗：{e}", flush=True)
        return False


# ── 供 no_agent cron 直接呼叫 ─────────────────────────────
if __name__ == "__main__":
    # python -m tg_utils.telegram_sender <formatted_report_path> [chat_id]
    import sys
    from config import REPORTS_DIR, TELEGRAM_FORMATTED_REPORT

    path = Path(sys.argv[1]) if len(sys.argv) > 1 else TELEGRAM_FORMATTED_REPORT
    cid = sys.argv[2] if len(sys.argv) > 2 else None
    ok = send_markdown_report(path, chat_id=cid)
    sys.exit(0 if ok else 1)
