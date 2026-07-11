"""
上下游供應鏈摘要。

使用場景：
  - run_0800_pipeline.py Step 10
  - 讀取 StockList 各檔上下游資料，格式化為晨報用摘要

輸出：
  - stdout：格式化 Markdown 字串，嵌入晨報第三區塊（個股分析）頂部
  - 無符合資料時輸出空字串，不影響報告版面

相關檔案：
  - 輸入：~/Documents/StockInfos/supply_chain_data.json
  - 輸入：~/Documents/StockInfos/StockList.csv（股票代號白名單）
  - 輸出：stdout（直接嵌入 daily_scan_compose.py）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    supply_chain_data.json → STOCK_DIR（基本上下游關係）
    StockList.csv         → STOCK_DIR（白名單過濾）
  輸出：
    stdout → 直接傳給 daily_scan_compose.py（無磁碟檔案）
"""

import json, csv, sys
from pathlib import Path
from datetime import datetime

STOCK_DIR = Path(r"C:\Users\Claw\Documents\StockInfos")
SC_DATA   = STOCK_DIR / "supply_chain_data.json"
SL_PATH   = STOCK_DIR / "StockList.csv"


def load_stocklist_codes():
    """讀 StockList.csv，回傳感興趣的股票代號集合。"""
    codes = set()
    if SL_PATH.exists():
        with open(SL_PATH, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                c = r.get("股票代號", "").strip()
                if c:
                    codes.add(c)
    return codes


def main() -> str:
    # 讀上下游資料
    if not SC_DATA.exists():
        return ""

    with open(SC_DATA, encoding="utf-8") as f:
        sc_db = json.load(f)

    codes = load_stocklist_codes()

    # 只取有在 StockList 的股票
    available = {k: v for k, v in sc_db.items() if k in codes}

    if not available:
        return ""

    today = datetime.now().strftime("%Y/%m/%d")
    lines = []
    lines.append(f"🔗 上下游供應鏈｜{today}")
    lines.append("")

    for code, info in available.items():
        name = info.get("名稱", code)
        upstream = info.get("上游", "")
        downstream = info.get("下游", "")
        product = info.get("產品", "")
        note = info.get("备注", "")

        # 只取一行摘要（晨報不能太長）
        summary = f"{product}" if product else ""
        if upstream:
            summary += f"｜{upstream}"
        if downstream:
            summary += f" → {downstream}"

        lines.append(f"• {code} {name}：{summary}")

        if note:
            lines.append(f"  ↳ {note}")

    return "\n".join(lines)


if __name__ == "__main__":
    result = main()
    # 寫入供給 daily_scan_compose.py 讀取
    out_path = STOCK_DIR / "supply_chain_summary.txt"
    with open(out_path, "w", encoding="utf-8-sig") as f:
        f.write(result)
