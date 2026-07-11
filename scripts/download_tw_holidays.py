#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
download_tw_holidays.py

下載台灣國定假日清單（行政院人事行政總處公告）並存到 ~/Documents/Holidays/。

用途：
    - 每年 12/31 23:50 自動下載「下個年度」假日清單。
    - 保留歷年資料，供給 is_tw_holiday.py 與 is_settlement_day.py 使用。

資料來源（依序容錯）：
    1. jsDelivr CDN（imsyyuan/taiwan-holidays 社群鏡像，GitHub Actions 自動同步政府資料）
    2. 政府資料開放平臺多元格式 JSON（data.gov.tw/dataset/14718）
    3. 政府資料開放平臺原始 CSV（備用）

輸出：
    ~/Documents/Holidays/{year}-holidays.json

CLI 用法：
    python download_tw_holidays.py                        # 下載下個年度
    python download_tw_holidays.py --year 2027            # 指定年度
    python download_tw_holidays.py --retry                # 失敗時自動重試一次
"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

# === 設定 ===
DOCS_DIR = Path.home() / "Documents" / "Holidays"
TIMEOUT = 30  # 秒

# 來源 1: jsDelivr CDN 鏡像
JSDELIVR_BASE = "https://cdn.jsdelivr.net/gh/imsyuan/taiwan-holidays/data"

# 來源 2: 政府開放資料平臺（多元格式 JSON，需帶 user-agent）
DATA_GOV_DATASET = "https://data.gov.tw/api/v1/rest/dataset/14718"

# === 工具 ===

def now_taipei_str() -> str:
    """回傳台灣時區的當下時間字串（cron log 用）"""
    tz = timezone(timedelta(hours=8))
    return datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S %Z")


def http_get(url: str, headers: Optional[dict] = None, timeout: int = TIMEOUT) -> bytes:
    """GET URL，回傳 bytes。失敗拋例外。"""
    req = Request(url, headers={"User-Agent": "Hermes-Holiday-Downloader/1.0", **(headers or {})})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


# === 來源處理器 ===

def fetch_from_jsdelivr(year: int) -> Optional[dict]:
    """
    從 jsDelivr CDN 抓 holidays.json。
    回傳 holidays list（[{"date","week","isHoliday","description","lunar"}]）
    或 None 表示此來源不可用（年份尚未上架）。
    """
    url = f"{JSDELIVR_BASE}/{year}/holidays.json"
    try:
        data = http_get(url)
        holidays = json.loads(data.decode("utf-8"))
        if not isinstance(holidays, list):
            return None
        return {"source": url, "holidays": holidays}
    except HTTPError as e:
        if e.code == 404:
            print(f"[jsDelivr] {year} holidays.json 尚未上架 (404)")
        else:
            print(f"[jsDelivr] HTTP 錯誤 {e.code}: {url}")
        return None
    except (URLError, json.JSONDecodeError) as e:
        print(f"[jsDelivr] 失敗: {e}")
        return None


def fetch_from_data_gov_csv(year: int) -> Optional[dict]:
    """
    從 data.gov.tw 抓原始 CSV（連結由政府系統隨機產生，
    每次抓取時動態從 dataset 頁面解析出當年的下載 URL）。
    注意：通常不穩定，僅作為 jsDelivr 失敗時的備案。
    """
    try:
        # 先抓 dataset 頁面，找出該年度的 CSV 下載連結
        html = http_get(f"https://data.gov.tw/dataset/14718").decode("utf-8", errors="ignore")
        # 找 FileDownload 連結 + 包含年度 (民國/西元)
        import re
        links = re.findall(r'href="(https?://[^"]*FileDownload[^"]*)"', html)
        roc_year = year - 1911
        matched = None
        for link in links:
            # 政府檔名內通常含 "115年" 或 "115y" 之類
            if f"{roc_year}年" in link or f"{roc_year}y" in link.lower():
                matched = link
                break
        if not matched:
            print(f"[data.gov.tw] 找不到 {year}（民國 {roc_year}）的 CSV 連結")
            return None
        print(f"[data.gov.tw] 找到 CSV: {matched}")

        raw = http_get(matched).decode("utf-8-sig", errors="ignore")
        reader = csv.DictReader(io.StringIO(raw))
        holidays = []
        for row in reader:
            date = (row.get("西元日期") or "").strip()
            is_holiday = (row.get("是否放假") or "").strip()
            remark = (row.get("備註") or "").strip()
            if not date.startswith(str(year)):
                continue
            if is_holiday == "2":  # 2 = 放假
                # weekday 從日期推
                try:
                    dt = datetime.strptime(date, "%Y%m%d")
                    week_cn = "一二三四五六日"[dt.weekday()]
                except ValueError:
                    week_cn = "?"
                holidays.append({
                    "date": date,
                    "week": week_cn,
                    "isHoliday": True,
                    "description": remark or "國定假日",
                })
        if not holidays:
            return None
        return {"source": matched, "holidays": holidays}
    except Exception as e:
        print(f"[data.gov.tw] 失敗: {e}")
        return None


# === 主流程 ===

def download_year(year: int) -> Optional[Path]:
    """
    下載指定年度的國定假日清單並存檔。
    回傳寫入的檔案路徑，或 None 表示下載失敗。
    """
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DOCS_DIR / f"{year}-holidays.json"

    print(f"[{now_taipei_str()}] 開始下載 {year} 年國定假日清單...")

    # 主來源：jsDelivr
    result = fetch_from_jsdelivr(year)
    # 備案：data.gov.tw CSV
    if result is None:
        print(f"[{now_taipei_str()}] jsDelivr 失敗，嘗試備案 data.gov.tw CSV...")
        result = fetch_from_data_gov_csv(year)

    if result is None:
        print(f"[{now_taipei_str()}] ❌ {year} 年資料下載失敗（所有來源都不可用）")
        return None

    # 加上 metadata
    payload = {
        "year": year,
        "downloaded_at": now_taipei_str(),
        "source": result["source"],
        "provider_note": "原始提供機關：行政院人事行政總處（資料由社群鏡像自動同步）",
        "holiday_count": len(result["holidays"]),
        "holidays": result["holidays"],
    }

    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[{now_taipei_str()}] ✅ {year} 年資料下載成功：{len(result['holidays'])} 筆，存至 {out_path}")
    return out_path


def main() -> int:
    """
    預設下載「下個年度」（例如 2026/07/01 執行時下載 2027）。
    支援 --year 參數指定年度。
    支援 --retry 參數：失敗時自動重試一次（給排程用，7/1 抓兩次）。
    """
    import argparse
    import time
    parser = argparse.ArgumentParser(description="下載台灣國定假日清單到 ~/Documents/Holidays/")
    parser.add_argument("--year", type=int, default=None,
                        help="指定年度（預設為下個年度）")
    parser.add_argument("--retry", action="store_true",
                        help="失敗時自動重試一次（排程專用）")
    parser.add_argument("--retry-delay", type=int, default=60,
                        help="重試前等待秒數（預設 60）")
    args = parser.parse_args()

    if args.year:
        year = args.year
    else:
        # 預設：今年 + 1（7/1 跑就抓明年的）
        year = datetime.now().year + 1

    out = download_year(year)
    if out is None and args.retry:
        print(f"[{now_taipei_str()}] 第一次下載失敗，等待 {args.retry_delay} 秒後重試...")
        time.sleep(args.retry_delay)
        out = download_year(year)

    if out is None:
        # cron auto-delivery：失敗時輸出簡短錯誤訊息（system 會自動 alert）
        print(f"[FAIL] 國定假日下載失敗：{year} 年資料無法取得")
        return 1

    # 摘要提示
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
        names = [h["description"] for h in data["holidays"]]
        print(f"[{now_taipei_str()}] 摘要：{year} 年共有 {len(names)} 天國定假日")
        for n in names:
            print(f"  · {n}")
    except Exception:
        pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
