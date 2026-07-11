"""
is_settlement_day.py

判斷指定日期是否為台指期結算日。

用途：
    - 台指期結算日為每月第三個週三，13:30 收盤後結算。
    - 被 cron 排程用於「結算日提醒」前置判斷。

結算日規則：
    每月第三個週三為結算日。
    若當天是國定假日，依期交所公告順延至次一交易日（簡化版：順延到下個工作日）。

輸出格式（JSON，便於 shell 串接）：
    {
        "is_settlement_day": true|false,
        "next_settlement_date": "YYYY-MM-DD",
        "days_until": N,
        "holiday_push": false|true,
        "note": "..."
    }

CLI 用法：
    python is_settlement_day.py --json              # 預設今天
    python is_settlement_day.py --date 2026-06-17   # 查指定日期
    python is_settlement_day.py --days 7            # 查未來 7 天內是否有結算日

資料來源：
    ~/Documents/Holidays/YYYY-holidays.json（國定假日清單）

限制：
    - 不處理國定假日順延的複雜邊界（農曆年/中秋/端午等連假）。
    - 不處理 2026 年後台指期結算規則變動。
"""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# 假日清單路徑（沿用 is_tw_holiday.py 慣例）
HOLIDAY_DIR = Path.home() / "Documents" / "Holidays"


def is_tw_holiday(check_date: date) -> tuple[bool, str]:
    """查詢指定日期是否為國定假日。

    沿用 is_tw_holiday.py 的 JSON 格式：
        {"is_holiday": true, "name": "..."} 或 {"is_holiday": false, "name": ""}

    若找不到對應年份的清單，預設「非假日」（避免誤判為順延）。
    """
    year_file = HOLIDAY_DIR / f"{check_date.year}-holidays.json"
    if not year_file.exists():
        return (False, "")

    try:
        with open(year_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        # 支援兩種格式：dict (date_str -> name) 或 list
        if isinstance(data, dict):
            date_str = check_date.isoformat()
            if date_str in data:
                return (True, data[date_str])
            return (False, "")
        elif isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and entry.get("date") == check_date.isoformat():
                    return (True, entry.get("name", ""))
            return (False, "")
    except Exception as e:
        # 讀取失敗：預設非假日，不阻斷流程
        print(f"[warn] 讀取 {year_file} 失敗: {e}", file=sys.stderr)
        return (False, "")


def get_nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """取得指定年月的「第 n 個週 weekday」（0=週一, 2=週三）。"""
    first = date(year, month, 1)
    # 第一個 weekday
    days_ahead = weekday - first.weekday()
    if days_ahead < 0:
        days_ahead += 7
    first_weekday = first + timedelta(days=days_ahead)
    return first_weekday + timedelta(weeks=n - 1)


def get_settlement_date(year: int, month: int) -> date:
    """取得指定年月的台指期結算日（第三個週三，遇假日順延）。"""
    base = get_nth_weekday(year, month, 2, 3)  # 週三 = weekday 2
    # 順延：若當天是假日，往後找下一個工作日（最多順延 5 天）
    for _ in range(5):
        is_hol, name = is_tw_holiday(base)
        if not is_hol:
            # 也檢查是否為週末（防呆：理論上第三個週三不會是週末，但保險起見）
            if base.weekday() < 5:
                return base
        base = base + timedelta(days=1)
    # 連續 5 天都假日（不可能但防呆）
    return base


def check_settlement_day(check_date: date) -> dict:
    """檢查指定日期是否為結算日，回傳完整資訊。"""
    settle = get_settlement_date(check_date.year, check_date.month)
    days_until = (settle - check_date).days
    return {
        "is_settlement_day": check_date == settle,
        "next_settlement_date": settle.isoformat(),
        "days_until": days_until,
        "check_date": check_date.isoformat(),
        "note": "今天就是當月結算日" if check_date == settle
                else f"距離本月結算日還有 {days_until} 天"
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="判斷今天是否為台指期結算日")
    parser.add_argument("--json", action="store_true", help="輸出 JSON 格式（預設）")
    parser.add_argument("--date", type=str, help="指定查詢日期（YYYY-MM-DD），預設今天")
    parser.add_argument("--days", type=int, default=0,
                        help="查未來 N 天內是否有結算日（例：--days 7）")
    args = parser.parse_args()

    if args.date:
        check_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    else:
        check_date = date.today()

    result = check_settlement_day(check_date)

    if args.days > 0:
        # 額外加一個「未來 N 天內是否有結算日」的檢查
        result["within_days"] = 0 <= result["days_until"] <= args.days

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
