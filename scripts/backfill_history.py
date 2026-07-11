#!/usr/bin/env python3
"""
backfill_history.py — 用 FinMind API 補歷史日線

使用場景：
  - 補充 history/*.json 中不足 65 日的股票
  - 補齊 backtest_pending.json 中無法從 Yahoo Finance 取得的股票
  - 每日排程執行，逐步擴充覆蓋率

輸入/輸出路徑（使用 config 常數）：
  輸入：
    history/*.json                  → HISTORY_DIR（已有歷史，補不足部分）
    backtest_pending.json           → BACKTEST_DIR（待補清單）
  輸出：
    history/*.json（更新）          → HISTORY_DIR（寫入新資料）
    backfill_pending.json           → BACKTEST_DIR（今日仍缺的股票）

FinMind API：
  Dataset: TaiwanStockPriceDaily
  Token: FINMIND_TOKEN（從 config.py 讀取）
  每次請求最多 1200 row，若需更多則分多頁

限制/注意事項：
  - FinMind 有請求頻率限制（約 5 次/秒），使用滑動視窗控制
  - 補歷史範圍：從個股第一筆到最新，每日向前追加
  - 僅補 O/H/L/C/V 欄位，不含 adjclose（多數分析不需要）
"""

from __future__ import annotations
import sys, os, json, time
from pathlib import Path
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent))
from config import HISTORY_DIR, BACKTEST_DIR, FINMIND_TOKEN

HIST_DIR       = HISTORY_DIR
PENDING_IN     = BACKTEST_DIR / "backtest_pending.json"   # Yahoo Finance 補不到的清單
PENDING_OUT    = BACKTEST_DIR / "backfill_pending.json"   # FinMind 仍缺的清單
os.makedirs(HIST_DIR, exist_ok=True)

# ── FinMind API ─────────────────────────────────────────

def finmind_request(dataset: str, data_id: str | None = None,
                    start_date: str = "2020-01-01",
                    end_date: str | None = None,
                    token: str = "") -> list[dict]:
    """向 FinMind API 請求資料（TaiwanStockPriceDaily）"""
    if not token:
        return []
    import urllib.request, urllib.parse

    if end_date is None:
        end_date = datetime.now().strftime("%Y-%m-%d")

    params = {
        "dataset":   dataset,
        "token":     token,
        "data_id":   data_id or "",
        "start_date": start_date,
        "end_date":   end_date,
    }
    url = "https://api.finmindtrade.com/api/v4/data?" + urllib.parse.urlencode(params)

    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("status") == 200:
                    return data.get("data", [])
                else:
                    print(f"    FinMind status={data.get('status')}: {data.get('msg','')}")
                    return []
        except Exception as e:
            print(f"    URL request error (attempt {attempt+1}): {e}")
            time.sleep(2 ** attempt)
    return []

def fetch_finmind_daily(code: str, token: str) -> list[dict]:
    """
    從 FinMind 取得個股完整日線歷史。
    FinMind TaiwanStockPriceDaily 一次最多回傳 1200 row，
    若歷史超過範圍，自動向後延伸。
    """
    records = []
    cursor_date = "2010-01-01"  # 從盡量早的時間開始
    max_pages = 10

    for page in range(max_pages):
        data = finmind_request(
            dataset   = "TaiwanStockPriceDaily",
            data_id   = code,
            start_date = cursor_date,
            token     = token,
        )
        if not data:
            break

        page_records = []
        for row in data:
            date = row.get("date", "")
            if not date:
                continue
            page_records.append({
                "date":   date,
                "open":   float(row.get("open", 0) or 0),
                "high":   float(row.get("high", 0) or 0),
                "low":    float(row.get("low", 0) or 0),
                "close":  float(row.get("close", 0) or 0),
                "volume": int(float(row.get("TradingVolume", 0) or 0)),
            })

        if not page_records:
            break

        records.extend(page_records)
        # 移動 cursor 到下一段
        last_date = page_records[-1]["date"]
        cursor_dt = datetime.strptime(last_date, "%Y-%m-%d")
        cursor_date = (cursor_dt + timedelta(days=1)).strftime("%Y-%m-%d")

        # 若的最後一筆已接近現在，就不需要再請求
        if cursor_dt >= datetime.now() - timedelta(days=10):
            break

        # 若未取滿 1200 row，表示已到盡頭
        if len(page_records) < 1200:
            break

        time.sleep(0.2)  # 避免過快請求

    # 去重並排序
    seen, unique = set(), []
    for r in records:
        if r["date"] not in seen:
            seen.add(r["date"])
            unique.append(r)
    unique.sort(key=lambda x: x["date"])
    return unique

# ── 合併新舊資料 ────────────────────────────────────────

def merge_history(code: str, new_records: list[dict]) -> list[dict]:
    """將 FinMind 新資料與現有 history/*.json 合併"""
    hist_file = HIST_DIR / f"{code}.json"
    existing = []

    if hist_file.exists():
        try:
            existing = json.loads(hist_file.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    # 以 date 為 key 合併
    date_map = {r["date"]: r for r in existing}
    for r in new_records:
        date_map[r["date"]] = r

    merged = sorted(date_map.values(), key=lambda x: x["date"])
    return merged

# ── 主流程 ─────────────────────────────────────────────

def backfill_missing(max_stocks: int = 100,
                     token: str = "") -> dict:
    """
    補歷史日線。
    優先順序：
      1. backtest_pending.json 中的股票（Yahoo Finance 失敗的）
      2. history/*.json 中筆數不足 65 日的股票
    """
    if not token:
        from config import FINMIND_TOKEN
        token = FINMIND_TOKEN

    # 讀取待補股票清單
    to_backfill = set()

    # 1. 讀取 backtest_pending（Yahoo Finance 失敗的）
    if PENDING_IN.exists():
        try:
            pending = json.loads(PENDING_IN.read_text(encoding="utf-8"))
            to_backfill.update(pending)
            print(f"📋 從 backtest_pending.json 載入 {len(pending)} 檔")
        except Exception as e:
            print(f"⚠️  無法讀取 backtest_pending.json: {e}")

    # 2. 檢查 history/*.json 筆數不足的
    import os as _os
    for fname in _os.listdir(HIST_DIR):
        if not fname.endswith(".json"):
            continue
        code = fname[:-5]
        if code.startswith("pending_"):
            continue
        fpath = HIST_DIR / fname
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
            if len(data) < 65:
                to_backfill.add(code)
        except Exception:
            to_backfill.add(code)

    if not to_backfill:
        print("✅ 無需補歷史（全部已 >= 65 筆）")
        return {"status": "ok", "backfilled": 0, "pending": 0}

    to_backfill = sorted(to_backfill)[:max_stocks]
    print(f"\n{'='*60}")
    print(f"FinMind 補歷史日線：{len(to_backfill)} 檔")
    print(f"{'='*60}\n")

    success, failed = 0, []

    for i, code in enumerate(to_backfill, 1):
        print(f"[{i}/{len(to_backfill)}] {code} ...", end=" ", flush=True)

        records = fetch_finmind_daily(code, token)
        if not records:
            print("無資料")
            failed.append(code)
            continue

        merged = merge_history(code, records)
        hist_file = HIST_DIR / f"{code}.json"
        try:
            hist_file.write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
            print(f"寫入 {len(merged)} 筆（+{len(records)} 新）")
            success += 1
        except Exception as e:
            print(f"寫入失敗: {e}")
            failed.append(code)

        time.sleep(0.25)  # FinMind 約 5 req/s

    # 寫出仍未補到的（明日再跑）
    if failed:
        PENDING_OUT.write_text(json.dumps(failed, ensure_ascii=False), encoding="utf-8")
        print(f"\n⚠️  代補清單已寫入（{len(failed)} 檔）: {PENDING_OUT}")

    print(f"\n{'='*60}")
    print(f"✅ FinMind 補歷史完成：{success} 檔成功 | {len(failed)} 檔仍缺")
    print(f"{'='*60}")
    return {"status": "ok", "backfilled": success, "pending": len(failed)}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="FinMind 補歷史日線")
    parser.add_argument("--max", type=int, default=100, help="最多補 N 檔（每次執行量）")
    args = parser.parse_args()
    backfill_missing(max_stocks=args.max)
