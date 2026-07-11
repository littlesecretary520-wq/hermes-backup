#!/usr/bin/env python3
"""列出所有排程任務（jobs.json）為 Telegram 適用的 Markdown 表格。

輸出格式：
| Job ID | 名稱 | 觸發時間 | 狀態 |
每列依 state 顯示 ✅（scheduled）或 ⏸️（其他）。
"""

import json
from pathlib import Path

JOBS_FILE = Path.home() / "AppData/Local/hermes/cron/jobs.json"

with open(JOBS_FILE, encoding="utf-8") as f:
    data = json.load(f)

jobs = data.get("jobs", [])

headers = ["Job ID", "名稱", "觸發時間", "狀態"]
rows = []
for j in jobs:
    name = j.get("name", "")[:18]
    sched_raw = j.get("schedule", "")
    if isinstance(sched_raw, dict):
        sched = sched_raw.get("display", str(sched_raw))
    else:
        sched = str(sched_raw)
    jid = j.get("id", "")[:12]
    state = j.get("state", "unknown")
    status = "✅" if state == "scheduled" else "⏸️"
    rows.append((jid, name, sched, status))

header_str = "| " + " | ".join(headers) + " |"
sep_str = "| " + " | ".join(["---"] * len(headers)) + " |"
body_lines = []
for row in rows:
    body_lines.append("| " + " | ".join(str(c) for c in row) + " |")
body_str = "\n".join(body_lines)

output = header_str + "\n" + sep_str + "\n" + body_str
print(output)
