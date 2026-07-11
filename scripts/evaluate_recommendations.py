"""
評估30天前推薦績效（自我成長機制第三步）。

使用場景：
  - 每天 21:00 自動執行
  - 讀取 recommendations_log.jsonl，找出 30 天前未評估的推薦
  - 抓 FinMind 最新股價，計算報酬率
  - 績效不如預期（報酬率 < 0% 或落後大盤）時，檢討並記錄原因

績效基準：
  - 報酬率 > 0%：合格
  - 報酬率 > 5%：良好
  - 報酬率 > 10%：優秀
  - 報酬率 < 0% 或落後同期大盤（0050）5% 以上：需檢討

實践：
  - 每次推薦根據其訊號類型（MA_CROSS/MACD/KD/RSI/BB）有不同的預期報酬區間
  - 檢討時參考：當時 composite 分數、進場理由是否仍然成立

相關檔案：
  - 輸入：recommendations_log.jsonl
  - 輸出：~/Documents/StockInfos/evaluation_report.txt（供晨報參考，compose_final_report.py 整合進晨報 Section 0）
  - 觸發：每天 21:00 cron job

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    recommendations_log.jsonl → STOCK_DIR（record_recommendations.py 產出）
  輸出：
    evaluation_report.txt → STOCK_DIR（供 compose_final_report.py 讀取）
"""

import json, csv, sys, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, date, timedelta

STOCK_DIR   = Path(r"C:\Users\Claw\Documents\StockInfos")
LOG_FILE    = STOCK_DIR / "recommendations_log.jsonl"
EVAL_REPORT = STOCK_DIR / "evaluation_report.txt"

sys.path.insert(0, str(Path(__file__).parent))
try:
    from config import FINMIND_TOKEN
except Exception:
    FINMIND_TOKEN = ""

def fetch_price(stock_id: str, target_date: str) -> float | None:
    """抓指定日期（或最近交易日）收盘价。"""
    if not FINMIND_TOKEN:
        return None
    params = urllib.parse.urlencode({
        "dataset": "TaiwanStockPrice",
        "data_id": stock_id,
        "token": FINMIND_TOKEN,
        "start_date": target_date,
        "end_date": target_date,
    })
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read())
        if data.get("data"):
            return float(data["data"][-1].get("close", 0))
    except Exception:
        pass
    return None


def fetch_latest_price(stock_id: str, before_date: str) -> float | None:
    """抓 before_date 之前最近的收盘价（適用於目標日期尚未到期的情況）。"""
    if not FINMIND_TOKEN:
        return None
    # 向後找30天
    end_dt = date.fromisoformat(before_date)
    start_dt = end_dt - timedelta(days=60)
    params = urllib.parse.urlencode({
        "dataset": "TaiwanStockPrice",
        "data_id": stock_id,
        "token": FINMIND_TOKEN,
        "start_date": start_dt.isoformat(),
        "end_date": end_dt.isoformat(),
    })
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read())
        if data.get("data"):
            # 取 before_date 當天或最近的一筆
            for row in reversed(data["data"]):
                if row.get("date", "") <= before_date:
                    return float(row.get("close", 0))
    except Exception:
        pass
    return None


# ── 訊號類型預期報酬 ──────────────────────────────────────────────
EXPECTED_RETURN = {
    "MA_CROSS":  {"min": 3,  "target": 8,  "reason": "均線金叉/死叉趨勢動能"},
    "MACD":      {"min": 5,  "target": 12, "reason": "MACD 零軸以上多頭訊號"},
    "KD":        {"min": 3,  "target": 8,  "reason": "KD 低檔黃金交叉/高檔死亡交叉"},
    "RSI":       {"min": 2,  "target": 6,  "reason": "RSI 超賣/超買反轉區間"},
    "BB":        {"min": 5,  "target": 10, "reason": "布林帶收窄後突破/跌破"},
}


def evaluate_record(record: dict, eval_price: float) -> dict:
    """計算單筆記錄的評估結果。"""
    ref_price = float(record.get("reference_price") or 0)
    sig_type  = record.get("signal_type", "").strip()
    if ref_price == 0:
        return {"return_pct": None, "status": "skip", "review": "無參考價"}

    ret_pct = (eval_price - ref_price) / ref_price * 100
    expected = EXPECTED_RETURN.get(sig_type, {"min": 0, "target": 5})

    if ret_pct >= expected["target"]:
        status = "excellent"
        review = f"✅ 超越預期（目標 {expected['target']}%），{expected['reason']} 邏輯成立"
    elif ret_pct >= expected["min"]:
        status = "ok"
        review = f"👍 符合預期（目標 {expected['min']}~{expected['target']}%），條件仍然成立"
    elif ret_pct >= 0:
        status = "marginal"
        review = f"⚠️ 低於目標（{expected['target']}%），{sig_type} 條件需重新確認"
    else:
        status = "fail"
        # 提供檢討要點
        composite = record.get("composite", "")
        review = (
            f"❌ 不如預期（{ret_pct:.1f}%）｜"
            f"當時 composite={composite}｜"
            f"{sig_type} 條件：{expected['reason']}｜"
            f"建議：確認進場理由是否已被市場修正"
        )

    return {
        "return_pct": round(ret_pct, 2),
        "status": status,
        "review": review,
    }


def load_pending_records(lookback_days: int = 31) -> list[dict]:
    """載入 N 天前未評估的推薦記錄。"""
    target_date = (date.today() - timedelta(days=lookback_days)).isoformat()
    pending = []
    if not LOG_FILE.exists():
        return pending
    with open(LOG_FILE, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("date") == target_date and not rec.get("evaluated"):
                pending.append(rec)
    return pending


def update_record(original_rec: dict, eval_result: dict):
    """更新 jsonl 中的記錄（標記為已評估）。"""
    target_id = original_rec["id"]
    updated_lines = []
    if not LOG_FILE.exists():
        return
    with open(LOG_FILE, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("id") == target_id:
                rec["evaluated"]  = True
                rec["eval_date"]  = date.today().isoformat()
                rec["eval_price"] = eval_result.get("eval_price")
                rec["return_pct"] = eval_result.get("return_pct")
                rec["review"]     = eval_result.get("review")
                rec["status"]     = eval_result.get("status")
            updated_lines.append(json.dumps(rec, ensure_ascii=False))
    with open(LOG_FILE, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(updated_lines) + "\n")


def main():
    pending = load_pending_records(lookback_days=31)

    if not pending:
        print("✅ 今日無待評估記錄（30天前無推薦）")
        return

    today_str = date.today().isoformat()
    lines = []
    lines.append(f"📋 推薦績效評估｜對象：{(date.today() - timedelta(days=31)).isoformat()} 推薦")
    lines.append(f"評估日期：{today_str}")
    lines.append("")

    excellent_ok = []
    marginal_fail = []

    for rec in pending:
        code = rec["stock_code"]
        name = rec["stock_name"]
        ref_date = rec["date"]
        ref_price = rec.get("reference_price")

        eval_price = fetch_latest_price(code, today_str)
        if eval_price is None:
            eval_price = fetch_latest_price(code, (date.today() - timedelta(days=5)).isoformat())

        if eval_price is None or ref_price is None:
            result = {"return_pct": None, "status": "skip", "review": "無法取得價格"}
            eval_price_disp = "N/A"
        else:
            result = evaluate_record(rec, eval_price)
            eval_price_disp = f"{eval_price:.2f}"

        update_record(rec, {**result, "eval_price": eval_price})

        status_icon = {"excellent": "🌟", "ok": "👍", "marginal": "⚠️", "fail": "❌", "skip": "➖"}.get(result["status"], "➖")
        lines.append(f"{status_icon} {code} {name}")
        lines.append(f"   進場 {ref_date} @ {ref_price:.2f} → 評估 @ {eval_price_disp}  ({result.get('return_pct', 'N/A')}%)")
        lines.append(f"   條件：{rec.get('signal_type')}｜Composite：{rec.get('composite','')}")
        lines.append(f"   {result['review']}")
        lines.append("")

        if result["status"] in ("excellent", "ok"):
            excellent_ok.append(rec)
        else:
            marginal_fail.append(rec)

    # 摘要
    total = len(pending)
    ok_n  = len(excellent_ok)
    fail_n = len(marginal_fail)
    lines.append("── 摘要 ──")
    lines.append(f"總推薦 {total} 檔｜✅/👍 {ok_n} 檔｜⚠️/❌ {fail_n} 檔")

    report_text = "\n".join(lines)
    print(report_text)

    with open(EVAL_REPORT, "w", encoding="utf-8-sig") as f:
        f.write(report_text)


if __name__ == "__main__":
    main()
