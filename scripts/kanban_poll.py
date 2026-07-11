#!/usr/bin/env python3
"""
看板-polling 腳本：檢查 default profile 的新任務，有新任務時印出來。

使用方式：no_agent cron job 呼叫 python3 scripts/kanban_poll.py
"""
import sqlite3, json, os
from datetime import datetime

DB = r'C:\Users\Claw\AppData\Local\hermes\kanban.db'
STATE_FILE = r'C:\Users\Claw\AppData\Local\hermes\kanban_poll_seen.json'

conn = sqlite3.connect(DB)
cur = conn.cursor()
cur.execute(
    "SELECT id, title, body, status FROM tasks WHERE assignee='default' AND status IN ('backlog','in_progress')"
)
rows = cur.fetchall()
conn.close()

if not rows:
    exit(0)

# 讀取上次已知的任務ID
seen = {}
if os.path.exists(STATE_FILE):
    with open(STATE_FILE) as f:
        seen = json.load(f)

new_ids = [r[0] for r in rows]
new_tasks = [r for r in rows if r[0] not in seen]

LOG_FILE = r'C:\Users\Claw\AppData\Local\hermes\kanban_poll.log'

if new_tasks:
    lines = []
    for tid, title, body, status in new_tasks:
        body_preview = (body or '')[:150].replace('\n', ' ')
        lines.append(f'📋 新任務 [{status}]: {title}')
        lines.append(f'   ID: {tid}')
        lines.append(f'   摘要: {body_preview}')
        lines.append('')
    output = '\n'.join(lines)
    print(output)
    # 寫入日誌檔
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f'[{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}]\n')
        f.write(output + '\n')
    # 更新已讀狀態
    with open(STATE_FILE, 'w') as f:
        json.dump({k: 1 for k in new_ids}, f)
