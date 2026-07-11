"""
上下游供應鏈動態掃描器（進階版）。

使用場景：
  - run_0800_pipeline.py Step 10（取代基本版 supply_chain_summary.py）
  - 主動抓 FinMind 月營收，對下游重點客戶做趨勢分析
  - 無法取得時 fallback 回 supply_chain_data.json（基本版）

邏輯：
  1. 嘗試抓 FinMind TaiwanStockMonthRevenue（近3個月 vs 去年同期）
  2. 若抓到下游客戶月營收，呈現趨勢變化
  3. 若抓不到，回退到基本版靜態資料

相關檔案：
  - 輸入：supply_chain_data.json（基本資料）、FinMind API
  - 輸出：supply_chain_summary.txt（Markdown，供整合者讀取）
  - Fallback：supply_chain_data.json

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    supply_chain_data.json → STOCK_DIR（基本上下游關係）
    StockList.csv         → STOCK_DIR（個股列表）
  輸出：
    supply_chain_summary.txt → SYNC_DIR（供 compose_final_report.py、晨報讀取）
"""

import json, csv, sys, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, date

STOCK_DIR = Path(r"C:\Users\Claw\Documents\StockInfos")
sys.path.insert(0, str(Path(__file__).parent))
from config import SYNC_DIR, FINMIND_TOKEN
SC_DATA    = STOCK_DIR / "supply_chain_data.json"
SL_PATH    = STOCK_DIR / "StockList.csv"
OUT_FILE   = STOCK_DIR / "supply_chain_summary.txt"


# ── FinMind 月營收抓取 ──────────────────────────────────────────────
def fetch_monthly_revenue(stock_id: str, months: int = 3) -> list[dict]:
    """抓 FinMind TaiwanStockMonthRevenue，回傳近 N 個月的月營收資料。"""
    if not FINMIND_TOKEN:
        return []

    end_date = date.today()
    start_date = date(end_date.year, end_date.month - months + 1, 1)

    params = urllib.parse.urlencode({
        "dataset": "TaiwanStockMonthRevenue",
        "data_id": stock_id,
        "token": FINMIND_TOKEN,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    })
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    req = urllib.request.Request(url)

    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
        if data.get("data"):
            return data["data"]
    except Exception:
        pass
    return []


def revenue_trend(stock_id: str) -> str:
    """抓近3個月月營收，回傳趨勢描述。"""
    rows = fetch_monthly_revenue(stock_id, months=3)
    if len(rows) < 2:
        return ""

    month_vals = {}
    for r in rows:
        try:
            rm = int(r.get("revenue_month", 0))
            rev = float(r.get("revenue", 0))
            month_vals[rm] = rev
        except (ValueError, TypeError):
            continue

    if len(month_vals) < 2:
        return ""

    sorted_months = sorted(month_vals.keys(), reverse=True)
    latest = month_vals[sorted_months[0]]
    prev = month_vals[sorted_months[1]] if len(sorted_months) > 1 else None

    if not prev or prev == 0:
        return ""

    pct = (latest - prev) / prev * 100
    arrow = "▲" if pct > 0 else "▼"
    return f"{arrow}{abs(pct):.1f}%"


# ── 基本版靜態資料 ─────────────────────────────────────────────────
def load_stocklist_codes() -> set[str]:
    codes = set()
    if SL_PATH.exists():
        with open(SL_PATH, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                c = r.get("股票代號", "").strip()
                if c:
                    codes.add(c)
    return codes


def build_basic_summary(sc_db: dict, codes: set) -> str:
    """基本版：讀取 supply_chain_data.json，Markdown 格式輸出。"""
    available = {k: v for k, v in sc_db.items() if k in codes}
    if not available:
        return ""

    today = datetime.now().strftime("%Y/%m/%d")
    lines = []
    lines.append(f"## 🔗 上下游供應鏈｜{today}")
    lines.append("")

    for code, info in available.items():
        name = info.get("名稱", code)
        upstream = info.get("上游", "")
        downstream = info.get("下游", "")
        product = info.get("產品", "")
        note = info.get("备注", "")

        summary = product if product else ""
        if upstream:
            summary += f"｜{upstream}"
        if downstream:
            summary += f" → {downstream}"

        lines.append(f"- *{code} {name}*：{summary}")
        if note:
            lines.append(f"  - {note}")

    return "\n".join(lines)


# ── 下游客戶月營收趨勢 ─────────────────────────────────────────────
def downstream_trends(sc_db_entry: dict) -> list[str]:
    """對下游客戶代號抓月營收趨勢，回傳 ['代號▲x%', ...]"""
    downstream_codes = sc_db_entry.get("下游代號") or []
    trends = []
    for dcode in downstream_codes:
        trend = revenue_trend(dcode)
        if trend:
            trends.append(f"{dcode}{trend}")
    return trends


# ── 進階版動態摘要（Markdown）─────────────────────────────────────
def build_dynamic_summary(sc_db: dict, codes: set) -> str:
    """進階版：抓 FinMind 月營收，Markdown 格式輸出。"""
    available = {k: v for k, v in sc_db.items() if k in codes}
    if not available:
        return ""

    today = datetime.now().strftime("%Y/%m/%d")
    lines = []
    lines.append(f"## 🔗 上下游供應鏈（動態版）｜{today}")
    lines.append("")

    for code, info in available.items():
        name = info.get("名稱", code)
        upstream = info.get("上游", "")
        downstream = info.get("下游", "")
        product = info.get("產品", "")
        note = info.get("备注", "")

        # 本檔月營收趨勢
        my_trend = revenue_trend(code)

        # 下游客戶代號月營收趨勢
        ds_trends = downstream_trends(info)

        trend_parts = []
        if my_trend:
            trend_parts.append(f"自身月營收{my_trend}")
        if ds_trends:
            trend_parts.append("下游客戶：" + " ".join(ds_trends))

        trend_str = f" [{', '.join(trend_parts)}]" if trend_parts else ""

        summary = product if product else ""
        if upstream:
            summary += f"｜{upstream}"
        if downstream:
            summary += f" → {downstream}"

        lines.append(f"- *{code} {name}*{trend_str}：{summary}")
        if note:
            lines.append(f"  - {note}")

    return "\n".join(lines)


def main() -> str:
    # 讀基本資料
    if not SC_DATA.exists():
        return ""
    with open(SC_DATA, encoding="utf-8") as f:
        sc_db = json.load(f)

    codes = load_stocklist_codes()

    # 先試進階版（FinMind 月營收）
    dynamic_result = build_dynamic_summary(sc_db, codes)

    # 若進階版抓到任何趨勢資料，用進階版
    if "▲" in dynamic_result or "▼" in dynamic_result:
        return dynamic_result

    # 否則回退基本版
    return build_basic_summary(sc_db, codes)


if __name__ == "__main__":
    result = main()
    with open(OUT_FILE, "w", encoding="utf-8-sig") as f:
        f.write(result)
    print(result)
