#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
batch_add_holiday_guard.py

批次為指定的 LLM cron job 插入「假日守衛」指令。

用途：
    - 在 cron job 的 prompt 開頭插入守衛區塊（holiday guard block）。
    - 守衛會在執行任務前先檢查今天是否為台灣國定假日。
    - 是國定假日 → LLM 停止後續動作，只回覆一行假日提示。
    - 非假日 → 繼續執行原任務。

目標排程：
    - weekday_stock_news_scan     (08:00 台股新聞)
    - 台股大戶動向（08:00）
    - weekday_premarket_line      (08:30 盤前)
    - 主要貨幣匯率下午報           (14:30)
    - 台股大戶動向（17:00）
    - 漲停後續評估（17:05）

用法：
    python batch_add_holiday_guard.py

輸出：
    - 直接修改 ~/AppData/Local/hermes/cron/jobs.json（ensure_ascii=False，保留中文）
"""

import json
import sys
from pathlib import Path

JOBS_JSON = Path.home() / "AppData" / "Local" / "hermes" / "cron" / "jobs.json"

# 6 個要加守衛的 LLM 排程
TARGETS = {
    # job_id 前 12 碼
    "bc559f796369": "weekday_stock_news_scan (08:00 台股新聞)",
    "f329965c9e28": "台股大戶動向 (08:00)",
    "293b966b1a9a": "weekday_premarket_line (08:30 盤前)",
    "3950efb62407": "主要貨幣匯率下午報 (14:30)",
    "0bc406b47e81": "台股大戶動向 (17:00)",
    "38936713e581": "漲停後續評估 (17:05)",
}

# 守衛區塊（插到 prompt 開頭）
GUARD_BLOCK = """⏸️ **[假日守衛 — 必跑]**

在執行任何任務前，先在終端機執行以下指令確認今天是否為國定假日：

```bash
python ~/AppData/Local/hermes/scripts/is_tw_holiday.py --json
```

**根據 stdout 結果決定後續動作**：

- 若 stdout 為 `{"is_holiday": true, "name": "..."}` → **今日是國定假日**，立即停止後續所有動作，只回覆一行：
  `⏸️  今日為國定假日「{name}」，略過本任務。`
  **不要**執行下方任何步驟、**不要**發送任何訊息、**不要**呼叫任何 API。

- 若 stdout 為 `{"is_holiday": false, "name": ""}` → 今日非假日，繼續執行下方任務。

- 若 Python 腳本執行失敗（找不到檔案、JSON parse 失敗等）→ 預設繼續執行下方任務（寧可多跑不要誤跳）。

> 📋 假日清單來源：行政院人事行政總處公告（自動同步自 `~/Documents/Holidays/YYYY-holidays.json`）

---

"""


def main():
    data = json.loads(JOBS_JSON.read_text(encoding="utf-8"))
    modified = 0
    skipped = 0

    for job in data["jobs"]:
        jid = job.get("id", "")
        if jid not in TARGETS:
            continue
        name = TARGETS[jid]
        prompt = job.get("prompt", "")
        if "[假日守衛" in prompt[:100]:
            print(f"⏭️  跳過（已有守衛）: {name}")
            skipped += 1
            continue
        job["prompt"] = GUARD_BLOCK + prompt
        print(f"✅ 加入守衛: {name} (id={jid})")
        modified += 1

    if modified > 0:
        JOBS_JSON.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n💾 jobs.json 已更新（{modified} 個加守衛，{skipped} 個已存在）")
    else:
        print(f"\n⏭️  無變更（{skipped} 個已存在）")


if __name__ == "__main__":
    main()
