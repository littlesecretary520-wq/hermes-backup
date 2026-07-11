#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""手動測試 LINE 推送工具。

用途：手動執行以推送測試訊息到 LINE 群組（cron job 不使用此腳本，
由 deliver= 機制自動處理）。

用法：
    python send_line.py <group_id> < message_file
    python send_line.py C82a8222c4a4d0c4f58d045d5aad6571d  # 從 stdin 讀取訊息
"""

import os
import sys
import urllib.request
import urllib.parse

LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"

def get_token():
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not token:
        # 嘗試從 .env 讀
        env_path = os.path.expanduser("~/.hermes/.env")
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("LINE_CHANNEL_ACCESS_TOKEN="):
                        token = line.strip().split("=", 1)[1].strip('"').strip("'")
                        break
    if not token:
        print("ERROR: LINE_CHANNEL_ACCESS_TOKEN not set", file=sys.stderr)
        sys.exit(1)
    return token


def send(group_id: str, message: str):
    """推播訊息到 LINE 群組"""
    token = get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    data = {
        "to": group_id,
        "messages": [{"type": "text", "text": message[:5000]}],  # LINE 限制 5000 字
    }
    req = urllib.request.Request(
        LINE_PUSH_URL,
        data=__import__("json").dumps(data).encode("utf-8"),
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"OK ({resp.status})")
    except urllib.error.HTTPError as e:
        print(f"FAIL HTTP {e.code}: {e.read().decode()}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python send_line.py <group_id> [message_file]", file=sys.stderr)
        sys.exit(1)
    group_id = sys.argv[1]
    if len(sys.argv) >= 3:
        with open(sys.argv[2], encoding="utf-8") as f:
            message = f.read()
    else:
        message = sys.stdin.read()
    send(group_id, message)
