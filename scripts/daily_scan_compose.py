#!/usr/bin/env python3
"""
組合最終台股早報（僅 Telegram，不發 LINE）。

使用場景：
  Option A：整合前一晚 17:00 的 CSV 分析結果（vol_stable、漲停埋伏、複合指標）
  Option B：將前一晚 17:00 的完整報告段落附加在早報最後

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    /tmp/twse/scan_results.json → temp（由 daily_scan_analyze.py 產出）
    vol_stable_alert.csv       → SYNC_DIR
    TWSE_LimitUp_Pattern.csv   → STOCK_DIR
    indicators_history.csv      → STOCK_DIR
  輸出：
    /tmp/twse/daily_report.txt（由 daily_scan_compose.py 自己消費）
"""
import json, csv, tempfile, os
from pathlib import Path
from datetime import datetime, date

# 共用 formatter（個股格式化统一入口）
import sys
sys.path.insert(0, str(Path(__file__).parent))
from stock_news_formatter import format_scan_entry

TMP = Path(tempfile.gettempdir()) / "twse"
SCAN = TMP / "scan_results.json"
NEWS = TMP / "news_results.json"

# ── Option A：前一晚 17:00 CSV 分析結果的路徑 ────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from config import SYNC_DIR, STOCK_DIR, BACKTEST_DIR

VOL_CSV    = SYNC_DIR / "vol_stable_alert.csv"          # 低價潛力股
LU_CSV     = STOCK_DIR  / "TWSE_LimitUp_Pattern.csv"     # 漲停埋伏
INDIC_CSV  = BACKTEST_DIR / "indicators_history.csv"        # Phase3 複合指標

# ── Option B：前一晚 17:00 報告檔 ──────────────────────────────────────────
# 這些由各分析腳本在 17:00 寫入，assemble_1700_report.py 組裝後印出
# 這裡只負責讀取並附加
LU_AFTM_RPT = SYNC_DIR / "limit_up_aftermath_report.txt"   # 漲停後續
FIN_RPT     = SYNC_DIR / "analyze_financial_report.txt"    # 財報摘要
IND_FLOW_DIR  = STOCK_DIR / "IndustryFlow"
IND_FLOW_RPT = IND_FLOW_DIR / f"industry_flow_{datetime.now().strftime('%Y%m%d')}.txt"  # 產業資金流向


def format_tg_table(headers, rows):
    """將資料轉換為等寬 Markdown 表格（```markdown block）"""
    header_str = "| " + " | ".join(headers) + " |"
    sep_str    = "| " + " | ".join(["---"] * len(headers)) + " |"
    body_lines = ["| " + " | ".join(str(item) for item in row) + " |" for row in rows]
    return f"\n```markdown\n{header_str}\n{sep_str}\n" + "\n".join(body_lines) + "\n```\n"


def read_csv_text(path, max_rows=5):
    """讀 CSV 並回傳等寬格式化文字（供 blockquote 使用）"""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = list(csv.DictReader(f))
        if not reader:
            return ""
        # 用第一列當標題
        headers = list(reader[0].keys())
        lines = []
        for r in reader[:max_rows]:
            vals = [str(r.get(h, "")) for h in headers]
            lines.append("  " + "  ".join(f"{v:<10}" for v in vals))
        if len(reader) > max_rows:
            lines.append(f"  …還有 {len(reader) - max_rows} 檔（見 CSV）")
        return "\n".join([", ".join(headers)] + lines)
    except Exception:
        return ""


def load_composite_map():
    """從 indicators_history.csv 取出 StockList 各檔今日最新 composite，
       回傳 {code: {composite, foreign_5d, inst_streak, ratio}}"""
    indic_csv = BACKTEST_DIR / "indicators_history.csv"
    comp = {}
    try:
        with open(indic_csv, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    except Exception:
        return comp

    # 讀 StockList 股票代號白名單
    stocklist_codes = set()
    sl_path = STOCK_DIR / "StockList.csv"
    if sl_path.exists():
        with open(sl_path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                c = r.get("股票代號", "").strip()
                if c:
                    stocklist_codes.add(c)

    today_str = datetime.now().strftime("%Y%m%d")
    # 最後一個 encountered 就是最新
    for r in rows:
        if r.get("date", "").strip() == today_str and r.get("code", "").strip() in stocklist_codes:
            code = r["code"].strip()
            comp[code] = {
                "composite":   r.get("composite", ""),
                "foreign_5d":  r.get("foreign_5d", ""),
                "inst_streak": r.get("inst_streak", ""),
                "ratio":       r.get("ratio", ""),
            }
    return comp


def read_prev_report(path):
    """讀取前一晚報告檔，回傳內容（失敗回空字串）"""
    try:
        return Path(path).read_text(encoding="utf-8-sig").strip()
    except Exception:
        return ""


def prev_day_str():
    """回傳前一交易日的 YYYYMMDD 字串（用於標題）"""
    d = date.today()
    # 简单往回減1天（平日：週一~週五）
    return d.strftime("%Y/%m/%d")


# ════════════════════════════════════════════════════════════════════════════
# 黃金參考（FinMind GoldPrice）
# ════════════════════════════════════════════════════════════════════════════
def load_gold_price(days: int = 3) -> dict | None:
    """
    從 FinMind GoldPrice 取近 N 日收盤價，回傳 {date: price} 或 None。
    """
    try:
        from pathlib import Path
        import ssl, urllib.request, json as _json

        env_path = Path.home() / ".hermes" / ".env"
        token = None
        with open(env_path) as f:
            for line in f:
                if "FINMIND" in line:
                    token = line.split("=", 1)[1].strip()
                    break
        if not token:
            return None

        start_date = (datetime.now() - __import__("datetime").timedelta(days=days)).strftime("%Y-%m-%d")
        params = f"token={token}&dataset=GoldPrice&start_date={start_date}"
        url = f"https://api.finmindtrade.com/api/v4/data?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
            raw = _json.loads(r.read())
        if raw.get("status") != 200 or not raw.get("data"):
            return None
        rows = raw["data"]
        result = {}
        for r in rows:
            result[r.get("date", "")] = float(r.get("Price", 0))
        return result
    except Exception:
        return None


# ════════════════════════════════════════════════════════════════════════════
# 主組合邏輯
# ════════════════════════════════════════════════════════════════════════════

with open(SCAN, encoding="utf-8") as f:
    scan = json.load(f)
with open(NEWS, encoding="utf-8") as f:
    news = json.load(f)

# ── 黃金參考行（加在報頭）──────────────────────────────────────────────
gold = load_gold_price(days=3)
if gold:
    sorted_gold = sorted(gold.items(), key=lambda x: x[0], reverse=True)
    latest_date, latest_price = sorted_gold[0]
    prev_price = float(sorted_gold[1][1]) if len(sorted_gold) > 1 else latest_price
    chg = latest_price - prev_price
    chg_pct = (chg / prev_price * 100) if prev_price else 0
    arrow = "▲" if chg >= 0 else "▼"
    gold_str = f"🏅 黃金 {latest_date[5:]}: ${latest_price:,.0f} {arrow}{abs(chg_pct):.2f}%"
else:
    gold_str = ""

# 排序：依進場訊號（綠色進場）> 紅色出金 > 其他
def sort_key(r):
    if "error" in r:
        return (3, "")
    sig = r.get("signal", "")
    if "🟢" in sig:
        return (0, r["code"])
    if "🔴" in sig:
        return (1, r["code"])
    return (2, r["code"])

scan.sort(key=sort_key)

def news_summary(code):
    info = news.get(code, {})
    items = info.get("news", [])
    if not items:
        return "無近三日新聞"
    return items[0]["title"]

# 載入 Composite（indicators_history.csv → StockList 各檔）
comp_map = load_composite_map()

lines = []
today_str = datetime.now().strftime("%Y/%m/%d")
weekday = ["週一","週二","週三","週四","週五","週六","週日"][datetime.now().weekday()]
lines.append(f"📊 台股早報（{today_str} {weekday}）\n")
if gold_str:
    lines.append(f"{gold_str}")
# ── 上下游供應鏈摘要 ──────────────────────────────────────────────────
SC_RPT = STOCK_DIR / "supply_chain_summary.txt"
if SC_RPT.exists():
    try:
        with open(SC_RPT, encoding="utf-8-sig") as f:
            sc_text = f.read().strip()
        if sc_text:
            lines.append(sc_text)
            lines.append("")
    except Exception:
        pass

lines.append("依訊號強度排序：🟢進場 > 🔴出金 > 觀望")
lines.append("=" * 56)
lines.append("")

for r in scan:
    code = r.get("code", "")
    co = comp_map.get(code, {})

    # 從 news_results.json 查該檔新聞摘要
    ns = news_summary(code)

    # 統一由 formatter 處理
    entry_lines = format_scan_entry(r, co, news_summary=ns).splitlines()
    lines.extend(entry_lines)

    # 績效（ formatter 不含這行，故額外附加）
    if "error" not in r:
        ret = r.get("return_pct", "")
        # return_pct 可能回傳 dict（e.g. {'slow': 20}）或數字；取合理的呈現值
        if isinstance(ret, dict):
            ret = ret.get("slow", ret.get("fast", ret.get("medium", "")))
        lines.append(f"📈績效：{ret}% 勝率{r.get('win_rate','')} 交易次數{r.get('trades','')}")
    lines.append("")

# 訊號統計表格
greens = [r for r in scan if "🟢" in r.get("signal", "")]
reds   = [r for r in scan if "🔴" in r.get("signal", "")]

lines.append("=" * 56)
lines.append("")
lines.append("｜進場訊號｜")
green_rows = [(r["code"], r["name"], r.get("signal", "")) for r in greens]
lines.append(format_tg_table(["代碼", "名稱", "訊號"], green_rows) if green_rows else "無")

lines.append("")
lines.append("｜出金訊號｜")
red_rows = [(r["code"], r["name"], r.get("signal", "")) for r in reds]
lines.append(format_tg_table(["代碼", "名稱", "訊號"], red_rows) if red_rows else "無")

lines.append("")
lines.append("=" * 56)
lines.append(f"🟢 進場 {len(greens)} 檔　🔴 出金 {len(reds)} 檔")

# ════════════════════════════════════════════════════════════════════════════
# Option A：附加前一晚 17:00 的 CSV 分析結果
# ════════════════════════════════════════════════════════════════════════════

# ── ① 低價潛力股 ────────────────────────────────────────────────────────────
vol_rows = []
try:
    with open(VOL_CSV, encoding="utf-8-sig", newline="") as f:
        vol_rows = list(csv.DictReader(f))
except Exception:
    pass

if vol_rows:
    lines.append("")
    lines.append("─" * 48)
    lines.append(f"📈 前日（17:00）低價潛力股｜MA5量增選股")
    lines.append(f"  股票     P/E     收盤      MA5均量         增幅     波幅     漲跌")
    display = vol_rows[:5]
    for r in display:
        lines.append(
            f"  {r.get('股票代號',''):5} "
            f"{float(r.get('P/E',0)):>6.1f} "
            f"{float(r.get('收盤價',0)):>7.2f} "
            f"{int(float(r.get('MA5均量','0').replace(',',''))):>12,} "
            f"{r.get('量增幅%',''):>6} "
            f"{r.get('波幅比',''):>5} "
            f"{r.get('漲跌%',''):>7}"
        )
    if len(vol_rows) > 5:
        lines.append(f"  …還有 {len(vol_rows)-5} 檔（見 vol_stable_alert.csv）")
    lines.append(f"  共 {len(vol_rows)} 檔｜已依P/E排序")

# ── ② 漲停埋伏策略 ─────────────────────────────────────────────────────────
lu_rows = []
try:
    with open(LU_CSV, encoding="utf-8-sig", newline="") as f:
        lu_rows = list(csv.DictReader(f))
except Exception:
    pass

if lu_rows:
    lines.append("")
    lines.append("─" * 48)
    lines.append(f"🚀 前日（17:00）漲停埋伏策略｜連續兩日漲停")
    for r in lu_rows[:5]:
        lines.append(
            f"  {r.get('code','')} {r.get('name','')} "
            f"{r.get('close','')}｜今{r.get('t_pct','')}% 昨{r.get('t1_pct','')}%"
        )
    if len(lu_rows) > 5:
        lines.append(f"  …還有 {len(lu_rows)-5} 檔")
    lines.append(f"  共 {len(lu_rows)} 檔")

# ════════════════════════════════════════════════════════════════════════════
# 寫入 daily_report.txt（供 LLM cron job 讀取並發送 LINE）
# ════════════════════════════════════════════════════════════════════════════

aftm = read_prev_report(LU_AFTM_RPT)
fin  = read_prev_report(FIN_RPT)
ind_flow = read_prev_report(IND_FLOW_RPT)

if aftm or fin or ind_flow:
    lines.append("")
    lines.append("─" * 48)
    lines.append(f"🔥 前日（17:00）漲停後續評估")
    if aftm:
        for line in aftm.splitlines():
            stripped = line.strip()
            # 跳過純裝飾線
            if stripped and stripped not in ("═" * 48, "─" * 48, "── 摘要 ──"):
                lines.append("  " + line)
            elif stripped == "── 摘要 ──":
                lines.append("  " + stripped)
            elif not stripped:
                lines.append("")
    else:
        lines.append("  無資料")

    lines.append("")
    lines.append("─" * 48)
    lines.append(f"📋 前日（17:00）財報摘要｜StockList")
    if fin:
        for line in fin.splitlines():
            stripped = line.strip()
            if stripped and not (stripped.startswith("=") and len(stripped) > 30):
                lines.append("  " + line)
            elif not stripped:
                lines.append("")
    else:
        lines.append("  無資料")

    if ind_flow:
        lines.append("")
        lines.append("─" * 48)
        lines.append(f"📊 台股產業資金流向｜晨報整合")
        for line in ind_flow.splitlines():
            stripped = line.strip()
            if stripped and not (stripped.startswith("=") and len(stripped) > 30):
                lines.append("  " + stripped)
            elif not stripped:
                lines.append("")

# ════════════════════════════════════════════════════════════════════════════
# 寫入 daily_report.txt（供 LLM cron job 讀取並發送 LINE）
# ════════════════════════════════════════════════════════════════════════════
out_path = TMP / "daily_report.txt"
with open(out_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print("\n".join(lines))
print(f"\n[報告寫入: {out_path}]")
