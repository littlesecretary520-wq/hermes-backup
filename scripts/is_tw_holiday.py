#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
is_tw_holiday.py

台灣國定假日守衛模組。

用途：
    - 檢查指定日期（預設今天，台灣時區）是否為台灣國定假日。
    - 被 cron 排程用於判斷是否跳過當日任務。

主要函式：
    is_tw_holiday(date=None) -> (bool, str)
        檢查是否為國定假日，回傳 (是否假日, 假日名稱)。
        找不到清單檔案或讀取失敗 → 回傳 (False, "")，不阻擋任務。

    guard_or_skip(date=None, quiet=False) -> int
        給 script 模式 cron 用的守衛。
        國定假日 → print 說明後 exit 0。
        非假日或找不到清單 → exit 0（繼續往下跑）。

    guard_prompt_block(date=None) -> str
        給 LLM 模式 cron 用的守衛，回傳 Markdown 區塊讓 LLM 知道要停止。

設計哲學：
    找不到資料 = 預設不阻擋。寧可多跑一次，也不要誤跳。

資料來源：
    ~/Documents/Holidays/YYYY-holidays.json（行政院人事行政總處公告）

用法：
    python is_tw_holiday.py [--date YYYY-MM-DD] [--json]
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

# 假日清單資料夾（與 download_tw_holidays.py 共用）
HOLIDAYS_DIR = Path.home() / "Documents" / "Holidays"


def _date_str(dt: datetime) -> str:
    """YYYYMMDD 格式（與 holidays.json 內 date 欄位一致）"""
    return dt.strftime("%Y%m%d")


def _load_holidays_for_year(year: int) -> list[dict]:
    """
    載入指定年度的假日清單。
    回傳 holidays list；找不到檔案回傳空 list。
    """
    path = HOLIDAYS_DIR / f"{year}-holidays.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("holidays", [])
    except (json.JSONDecodeError, OSError) as e:
        print(f"[is_tw_holiday] 讀取 {path} 失敗: {e}", file=sys.stderr)
        return []


def is_tw_holiday(date: datetime | None = None) -> tuple[bool, str]:
    """
    檢查指定日期是否為台灣國定假日。
    date 為 None 時，使用台灣時區的今天。

    回傳:
        (is_holiday, holiday_name)
        - 找不到清單 / 載入失敗 → (False, "") → 不阻擋任務
        - 該日是假日 → (True, "春節")
        - 該日不是假日 → (False, "")
    """
    if date is None:
        tz = timezone(timedelta(hours=8))
        date = datetime.now(tz)

    # 同年度 + 前一年度（避免 1/1 跨年剛好下個年度檔案還沒下載）
    years_to_check = [date.year, date.year - 1, date.year + 1]
    target = _date_str(date)

    for year in years_to_check:
        holidays = _load_holidays_for_year(year)
        for h in holidays:
            if h.get("date") == target and h.get("isHoliday"):
                return True, h.get("description", "國定假日")
    return False, ""


# === 給 cron 守衛用的兩個 helper ===

def guard_or_skip(date: datetime | None = None, quiet: bool = False) -> int:
    """
    給 script 模式 cron 用的守衛：
      - 今天是假日 → print 說明 + exit 0（讓 scheduler 視為成功、不 alert）
      - 今天不是假日 → exit 0（繼續往下跑）
      - 找不到清單 → exit 0（不阻擋，寧可多跑）

    用法（放在 cron script 的最前面）：
        from is_tw_holiday import guard_or_skip
        sys.exit(guard_or_skip())
    """
    is_holiday, name = is_tw_holiday(date)
    if is_holiday:
        tz = timezone(timedelta(hours=8))
        today = (date or datetime.now(tz)).strftime("%Y-%m-%d")
        if quiet:
            print(f"[skip] {today} 為國定假日「{name}」，略過此任務")
        else:
            print(f"⏸️  {today} 為國定假日「{name}」，略過此任務")
        return 0
    return 0  # 不是假日 → 不阻擋，繼續


def guard_prompt_block(date: datetime | None = None) -> str:
    """
    給 LLM 模式 cron 用的守衛：回傳一段 Markdown 區塊，
    讓 LLM 看到就會停止後續動作、輸出簡短訊息。
    若不是假日或找不到清單，回傳空字串（不影響 LLM 行為）。

    用法（放在 prompt 開頭）：
        [假日守衛]
        {guard_prompt_block()}

        ## 任務
        ...
    """
    is_holiday, name = is_tw_holiday(date)
    if not is_holiday:
        return ""  # 不阻擋

    tz = timezone(timedelta(hours=8))
    today = (date or datetime.now(tz)).strftime("%Y-%m-%d (%A)").replace(
        "Monday", "週一").replace("Tuesday", "週二").replace("Wednesday", "週三"
    ).replace("Thursday", "週四").replace("Friday", "週五")

    return (
        f"> ⚠️ **假日守衛觸發**：今天是國定假日「**{name}**」（{today}）。\n"
        f"> 依規則略過本任務，不執行後續動作。\n"
        f"> 請僅回覆：`⏸️ 今日為國定假日「{name}」，略過本任務。`"
    )


# === CLI 測試 ===

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="檢查今天是否為國定假日")
    parser.add_argument("--date", type=str, default=None,
                        help="指定日期 YYYY-MM-DD（預設今天）")
    parser.add_argument("--json", action="store_true",
                        help="以 JSON 格式輸出（給程式呼叫用）")
    args = parser.parse_args()

    if args.date:
        dt = datetime.strptime(args.date, "%Y-%m-%d").replace(
            tzinfo=timezone(timedelta(hours=8))
        )
    else:
        dt = None

    is_hol, name = is_tw_holiday(dt)
    if args.json:
        print(json.dumps({"is_holiday": is_hol, "name": name}, ensure_ascii=False))
    else:
        if is_hol:
            print(f"✅ 是國定假日：{name}")
        else:
            print("❌ 不是國定假日")
