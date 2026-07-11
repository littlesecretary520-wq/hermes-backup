"""
每日郵件檢查腳本。

使用場景：每天早上 09:00 自動檢查 Gmail 未讀信件，
如有重要信件（security、GitHub、TWSE、相關通知）則發送 Telegram 摘要給帥哥。

限制/注意事項：
- 只主動通知「需要處理的信件」，純行銷/公關郵件不通知
- 使用 himalaya CLI，format=plain 輸出
- 安靜模式下（無未讀）不發送任何訊息

相關檔案：
- 輸入：Gmail INBOX（透過 himalaya）
- 輸出：Telegram 通知（如有重要郵件）
- Cron job_id：bc849760c4af
"""

import subprocess
import datetime
import re
import urllib.parse

# ── 重要寄件者/關鍵字（需要通知的條件）────────────────────────
IMPORTANT_SENDER_PATTERNS = [
    r"github\.com",
    r"noreply@github",
    r"security",
    r"twse",
    r"certificate",
    r"ngrok",
    r"google",
    r"apple",
    r"aws",
    r"gcp",
    r"azure",
    r"line",
    r"meta",
    r"telegram",
    r"binance",
    r"kraken",
    r"coinbase",
    r"bank",
    r"credit",
]

IMPORTANT_SUBJECT_PATTERNS = [
    r"security",
    r"alert",
    r"warning",
    r"unusual",
    r"sign-in",
    r"login",
    r"password",
    r"two-factor",
    r"2fa",
    r"emergency",
    r"breach",
    r"leak",
    r"可疑",
    r"安全",
    r"異常",
    r"警告",
    r"未授權",
    r"important",
    r"urgent",
    r"GitHub",
    r"PAT",
    r"token",
    r"ngrok",
    r"endpoint",
    r"firewall",
    r"certificate",
    r"到期",
    r"expire",
]

EXCLUDE_SUBJECT = [
    r"Welcome to",
    r"Get started",
    r"Newsletter",
    r"Promotional",
    r"marketing",
    r"unsubscribe",
]


def is_important(from_addr: str, subject: str) -> bool:
    """判斷信件是否需要通知。"""
    s_lower = subject.lower()
    f_lower = from_addr.lower()

    # 明確排除
    for pat in EXCLUDE_SUBJECT:
        if re.search(pat, subject, re.IGNORECASE):
            return False

    # 重要寄件者
    for pat in IMPORTANT_SENDER_PATTERNS:
        if re.search(pat, f_lower):
            # 但還是要看標題不是明顯垃圾
            return True

    # 重要關鍵字
    for pat in IMPORTANT_SUBJECT_PATTERNS:
        if re.search(pat, s_lower):
            return True

    return False


def get_unread_envelopes() -> list[dict]:
    """取得 INBOX 所有信件（含已讀）並找出未讀的。"""
    try:
        result = subprocess.run(
            ["himalaya", "envelope", "list", "--page-size", "30", "--output", "plain"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return []
    except Exception:
        return []

    lines = result.stdout.strip().split("\n")
    envelopes = []
    for line in lines:
        # 解析格式：| ID | FLAGS | SUBJECT | FROM | DATE |
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 5:
            continue
        try:
            msg_id = parts[1].strip()
            flags = parts[2].strip()
            subject = parts[3].strip()
            sender = parts[4].strip()
            date = parts[5].strip() if len(parts) > 5 else ""
            envelopes.append({
                "id": msg_id,
                "flags": flags,
                "subject": subject,
                "from": sender,
                "date": date,
                "unread": "*" in flags or "recent" in flags,
            })
        except Exception:
            continue
    return envelopes


def send_telegram(text: str) -> bool:
    """發送 Telegram 通知。"""
    try:
        import urllib.request
        import urllib.parse

        # 讀取 token
        env_path = None
        for candidate in [
            r"C:\Users\Claw\AppData\Local\hermes\.env",
            r"C:\Users\Claw\AppData\Local\hermes\profiles\fayprofile\.env",
        ]:
            import os
            if os.path.exists(candidate):
                env_path = candidate
                break

        token = None
        chat_id = "8098495225"  # 帥哥
        if env_path:
            with open(env_path, "rb") as f:
                for line in f.read().split(b"\n"):
                    if b"TELEGRAM_BOT_TOKEN" in line and b"=" in line:
                        t = line.split(b"=", 1)[1].decode("utf-8", errors="replace")
                        token = t.strip().strip('"').strip()
                        break

        if not token:
            return False

        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_notification": "false",
        }).encode()
        req = urllib.request.Request(url, data=payload, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    envelopes = get_unread_envelopes()
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")

    important = [
        e for e in envelopes
        if e["unread"] and is_important(e["from"], e["subject"])
    ]

    if not important:
        print(f"[{today_str}] No important unread emails.")
        return

    # 組合訊息
    lines = [f"📬 <b>重要郵件提醒</b>（{today_str}）\n"]
    for e in important:
        lines.append(f"\n• <b>{e['subject']}</b>")
        lines.append(f"  寄件：{e['from']}  |  {e['date']}")
        lines.append(f"  ID: {e['id']}")

    text = "\n".join(lines)
    print(text)

    ok = send_telegram(text)
    print(f"Telegram sent: {ok}")

    # 把這些標為已讀
    for e in important:
        try:
            subprocess.run(
                ["himalaya", "flag", "add", e["id"], "--", "--seen"],
                capture_output=True, timeout=10,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
