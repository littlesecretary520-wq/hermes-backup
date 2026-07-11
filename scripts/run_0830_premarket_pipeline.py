"""
台股 08:30 盤前資訊管線（Python 直接查資料，直接寫檔）。

使用場景：
  - 每週一至五 08:30 cron job（job_id: 75e912e2e59b）自動執行
  - 也可手動：python run_0830_premarket_pipeline.py

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    stock_picker_result.json → STOCK_PICKER_JSON（由 stock_picker.py 產出，供 get_stock_picks() 讀取）
  輸出：
    premarket_telegram.txt → PREMARKET_TELEGRAM_TXT（由 send_0830_report.py 發送至 Telegram）
    premarket_line.txt     → LINE_FORMATTED_REPORT（由 send_0830_report.py 發送至 LINE）

限制/注意事項：
  - 開頭自檢是否為國定假日，是則直接結束不走管線
  - 所有 web 查詢由 Python urllib 直接執行，100% 自動化
  - timeout：各子腳本 120s，資料蒐集合計 180s
  - 任何一個查詢失敗都不中斷，使用 fallback 值
  - 英文 Fed 新聞透過 MyMemory API 翻譯成繁體中文（失敗則回原文）
"""

import subprocess
import sys
import json
import os
import re
import urllib.parse
import urllib.request
import time
from datetime import date, timedelta
from pathlib import Path

from config import SCRIPTS_DIR, STOCK_PICKER_JSON, SCREEN_RESULTS_JSON, PREMARKET_TELEGRAM_TXT, LINE_FORMATTED_REPORT
import csv

# 匯入假日守衛
sys.path.insert(0, str(SCRIPTS_DIR))
from is_tw_holiday import is_tw_holiday


# ── 子任務 ──────────────────────────────────────────────────────────────────

def run_script(filename: str, timeout: int = 120) -> tuple[bool, str]:
    """執行單一腳本，回傳 (成功與否, stdout)"""
    script_path = SCRIPTS_DIR / filename
    if not script_path.exists():
        return False, f"[找不到 {filename}]"
    try:
        result = subprocess.run(
            [sys.executable, str(script_path)],
            capture_output=True, text=True, timeout=timeout,
            cwd=str(SCRIPTS_DIR),
        )
        return result.returncode == 0, result.stdout
    except subprocess.TimeoutExpired:
        return False, f"[{filename} timeout]"
    except Exception as e:
        return False, f"[{filename} error: {e}]"


def prev_us_trading_day() -> date:
    """回傳前一美股交易日（美股 GMT-5，比台灣慢 13-14 小時）。

    邏輯：
    - 周一～周四：前一交易日 = yesterday
    - 周五～周日：前一交易日 = 上周五（周末期間美股不開盤）"""
    today = date.today()
    wd = today.weekday()  # Mon=0, Fri=4, Sat=5, Sun=6
    if wd == 0:  # Monday → Friday
        return today - timedelta(days=3)
    elif wd == 5:  # Saturday → Friday
        return today - timedelta(days=1)
    elif wd == 6:  # Sunday → Friday
        return today - timedelta(days=2)
    else:
        return today - timedelta(days=1)


# ── Yahoo Finance 查加權指數 ──────────────────────────────────────────────

def get_twii() -> str:
    """用 urllib 直接查 Yahoo Finance 加權指數，交叉驗證兩個節點"""
    import urllib.request

    def fetch(node: str) -> dict:
        url = f"https://{node}.finance.yahoo.com/v8/finance/chart/%5ETWII?interval=1d&range=2d"
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            })
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                m = data["chart"]["result"][0]["meta"]
                return {
                    "price": m.get("regularMarketPrice"),
                    "prev": m.get("chartPreviousClose"),
                }
        except Exception as e:
            return {}

    r1, r2 = fetch("query1"), fetch("query2")
    p1, p2 = r1.get("price"), r2.get("price")
    prev = r1.get("prev") or r2.get("prev")

    if p1 and p2:
        if abs(p1 - p2) > 1:
            price = (p1 + p2) / 2
        else:
            price = p1 if p1 == p2 else (p1 + p2) / 2
    elif p1:
        price = p1
    elif p2:
        price = p2
    else:
        return "無法取得加權指數"

    prev_close = prev or 0
    change = price - prev_close
    pct = (change / prev_close * 100) if prev_close else 0
    arrow = "▲" if change >= 0 else "▼"
    return f"加權指數 {price:,.0f} {arrow} {change:+,.0f}（{pct:+.2f}%）"


# ── 美股查詢（urllib） ───────────────────────────────────────────────────────

def get_us_markets() -> str:
    """用 urllib 直接查 Yahoo Finance 美股三大指數"""
    import urllib.request

    symbols = {
        "S&P 500": "^GSPC",
        "Nasdaq": "^IXIC",
        "Dow Jones": "^DJI",
    }
    results = []
    for name, sym in symbols.items():
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=2d"
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            })
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                m = data["chart"]["result"][0]["meta"]
                price = m.get("regularMarketPrice")
                prev = m.get("chartPreviousClose")
                if price and prev:
                    chg = price - prev
                    pct = chg / prev * 100
                    arrow = "▲" if chg >= 0 else "▼"
                    results.append(f"{name}: {price:,.0f} {arrow} {pct:+.2f}%")
                else:
                    results.append(f"{name}: 無法取得")
        except Exception:
            results.append(f"{name}: 無法取得")
    return "\n".join(results) if results else "美股資料無法取得"


# ── Fed 動態（urllib 直接抓 Bing News RSS） ────────────────────────────────

# ── 英文翻中文（MyMemory API，免費免 key）─────────────────────────────────

def translate_en2zh(text: str, timeout: int = 8) -> str:
    """用 MyMemory API 將英文翻成繁體中文，失敗時回傳原文"""
    if not text or len(text.strip()) < 3:
        return text
    try:
        import urllib.request, urllib.parse
        url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode({
            "q": text, "langpair": "en|zh-TW"
        })
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read())
        if raw.get("responseStatus") == 200:
            return raw["responseData"]["translatedText"]
    except Exception:
        pass
    return text


# ── Fed 動態（urllib 直接抓 Bing News RSS，翻中文）────────────────────────

def get_fed_news() -> str:
    """用 urllib 抓 Bing News RSS 搜尋 Fed 動態"""
    import urllib.request

    try:
        query = "Fed interest rate news 2026"
        encoded = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read().decode("utf-8")
        titles = re.findall(r"<title>(.*?)</title>", content)
        # 跳過前2個（頻道標題 + Google News 自己）
        headlines = [t.strip() for t in titles[2:] if t and len(t) > 15][:4]
        if headlines:
            lines = []
            for h in headlines:
                zh = translate_en2zh(h)
                lines.append(f"- {zh}\n")
            return "".join(lines)
        return "- 今日無重大 Fed 消息"
    except Exception:
        return "- Fed 動態查詢失敗"


# ── 台股新聞（urllib 直接抓 Bing News RSS） ────────────────────────────────

def get_tw_news() -> str:
    """用 urllib 抓 Bing News RSS 搜尋台股新聞"""
    import urllib.request

    try:
        query = "台股 股市"
        encoded = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read().decode("utf-8")
        titles = re.findall(r"<title>(.*?)</title>", content)
        # 跳過前2個（頻道標題 + Google 新聞自己）
        headlines = [t.strip() for t in titles[2:] if t and len(t) > 15][:5]
        if headlines:
            return "".join(f"- {h}\n" for h in headlines)
        return "- 今日無重大台股新聞"
    except Exception:
        return "- 台股新聞查詢失敗"


# ── 匯率讀取 ────────────────────────────────────────────────────────────────

def get_forex_rate() -> str:
    """從本地 forex 目錄讀取最新台幣匯率"""
    try:
        forex_dir = Path.home() / "Documents" / "Forex"
        today = date.today()
        for i in range(7):
            d = today - timedelta(days=i)
            p = forex_dir / f"{d}.json"
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                rate = data["rates"]["USD/TWD"]
                return f"USD/TWD 參考價：{rate}"
        return "台幣匯率：無資料"
    except Exception as e:
        return f"台幣匯率：查詢失敗({e})"


# ── 讀取個股基本資料（代號→名稱，產業別）───────────────────────────────

def load_stock_basics() -> dict:
    """
    從 TWSE MI INDEX CSV 建立 {代號: {name, industry}} 字典。
    TWSE MI INDEX 涵蓋上市普通股（~900檔），足供盤前報告使用。
    """
    basics = {}
    try:
        # 找最新 TWSE MI INDEX CSV
        stock_dir = Path.home() / "Documents" / "StockInfos"
        csv_files = sorted(stock_dir.glob("TWSE_MI_INDEX.*.csv"), reverse=True)
        if not csv_files:
            return basics
        csv_path = csv_files[0]

        import csv as csvmod
        with open(csv_path, encoding="utf-8-sig") as f:
            reader = csvmod.reader(f)
            for row in reader:
                if len(row) < 2:
                    continue
                raw = row[0].strip()
                code = raw.lstrip("=").strip('"').lstrip("0")
                name = row[1].strip().strip('"')
                # 只留 4-6 位數純數字代號（過濾權證、ETF首碼）
                if code.isdigit() and 4 <= len(code) <= 6 and name:
                    basics[code] = {"name": name}
    except Exception:
        pass
    return basics


# ── 讀取供應鏈資料（產品、上下游）────────────────────────────────────────

def load_supply_chain_info() -> dict:
    """從 daily_report.txt 快取讀取供應鏈摘要（產品服務、上下游）"""
    sc = {}
    try:
        report_path = Path.home() / "Documents" / "StockInfos" / "WhaleReport" / "WhaleReport_latest.txt"
        if not report_path.exists():
            # 嘗試找最新檔
            reports = sorted(Path.home() / "Documents" / "StockInfos" / "WhaleReport".glob("WhaleReport_*.txt"))
            if reports:
                report_path = reports[-1]
        if report_path.exists():
            content = report_path.read_text(encoding="utf-8")
            # 找 ### 上下游章節
            import re
            # 解析 CODE: description 格式
            pattern = r"\*(\d+)\s+([^\*]+)\|([^\|]+)\|([^\-]+)"
            for m in re.finditer(pattern, content):
                code, prod, upstream, downstream = m.group(1), m.group(2).strip(), m.group(3).strip(), m.group(4).strip()
                sc[code] = {"product": prod, "upstream": upstream, "downstream": downstream}
    except Exception:
        pass
    return sc


# ── 讀 stock_picker 結果（v2 雙策略版：短線/長線分開） ────────────────

def get_stock_picks() -> str:
    """
    讀取篩選系統 screen_results.json（v2 格式），輸出短線與長線推薦。

    v2 JSON 結構：
      {
        "short_term": [...],   # 成長股 + MA(5,20) 黃金交叉
        "long_term":  [...],   # 價值股 + MA(20,60) 黃金交叉
        "all":        [...],   # 全部候選池（v1 fallback 用）
        "market":     {...},
      }

    若為舊版（無 short_term/long_term），則 fallback 為原本的
    Top 10 in_entry 邏輯。
    """
    try:
        if not SCREEN_RESULTS_JSON.exists():
            return "選股推薦：篩選系統尚無資料（請先執行 screen_stocks_v2.py）"

        with open(SCREEN_RESULTS_JSON, encoding="utf-8") as f:
            data = json.load(f)

        market = data.get("market", {})
        regime_labels = {
            "trending_up":   "多頭趨勢",
            "trending_down": "空頭趨勢",
            "ranging":       "盤整",
            "mixed":         "混合",
            "unknown":       "未知",
        }
        regime = regime_labels.get(market.get("regime", ""), market.get("regime", "未知"))
        adx_val = market.get("adx")

        # 載入 StockMarketInfo 補足股票名稱
        stock_names = {}
        smi_path = Path("C:/Users/Claw/Documents/StockInfos/StockMarketInfo.csv")
        if smi_path.exists():
            with open(smi_path, encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    code = row.get("stock_id", "").strip()
                    name = row.get("stock_name", "").strip()
                    if code:
                        stock_names[code] = name

        def format_picks(picks: list, tag: str) -> list:
            """將股票列表格式化為 Markdown 行。"""
            lines = []
            for i, p in enumerate(picks, 1):
                sig = p.get("current_signal") or {}
                detail = sig.get("detail", "")
                price = sig.get("price", "")
                code = p["stock_code"]
                name = stock_names.get(code, p.get("stock_name", ""))
                lines.append(
                    str(i) + ". **" + code + "** " + name + " " + str(price) + "｜" + detail
                )
                score_val = p.get("score", 0)
                ret_val = p.get("total_return", 0)
                win_val = p.get("win_rate", 0)
                trades_val = p.get("num_trades", 0)
                lines.append(
                    "> 評分：" + str(int(score_val)) +
                    "｜報酬：" + str(int(ret_val)) + "%" +
                    "｜勝率：" + str(int(win_val)) + "%" +
                    "｜" + str(trades_val) + "次交易"
                )
                lines.append("")
            if picks:
                lines.append("> 共 " + str(len(picks)) + " 檔" + tag)
            return lines

        # ── v2 邏輯：讀 short_term / long_term ──────────────────────
        short_term = data.get("short_term", [])
        long_term  = data.get("long_term", [])

        if short_term or long_term:
            result_lines = []
            result_lines.append("📈 **目前在進場段**（大盤：" + regime + "）")
            result_lines.append("")

            # 短線推薦（Top 2）
            if short_term[:2]:
                result_lines.append("🚀 **短線推薦**（成長股 + MA(5,20) 黃金交叉）")
                result_lines.append("")
                result_lines.extend(format_picks(short_term[:2], "短線"))
                result_lines.append("")
            else:
                result_lines.append("🚀 **短線推薦**：今日無短線進場訊號")
                result_lines.append("")

            # 長線推薦（Top 5）
            if long_term[:5]:
                result_lines.append("📈 **長線推薦**（價值股 + MA(20,60) 黃金交叉）")
                result_lines.append("")
                result_lines.extend(format_picks(long_term[:5], "長線"))
                result_lines.append("")
            else:
                result_lines.append("📈 **長線推薦**：今日無長線進場訊號")
                result_lines.append("")

            result_lines.append("> 大盤環境：" + regime + "（ADX=" + str(adx_val) + "）")
            return "\n".join(result_lines)

        # ── v1 fallback：舊版邏輯（讀 all，取 Top 10 in_entry） ────
        in_entry = [
            r for r in data.get("all", [])
            if r and (r.get("current_signal") or {}).get("in_entry") == True
        ]

        if not in_entry:
            msg = (
                "目前無符合進場段的股票\n"
                "> 大盤環境：" + regime + "（ADX=" + str(adx_val) + "）\n"
                "> 今日在進場段：0 檔（市場膠著，建議觀望）"
            )
            return msg

        in_entry.sort(key=lambda x: x.get("score", 0), reverse=True)
        picks = in_entry[:10]

        lines = []
        lines.append("📈 **目前在進場段**（大盤：" + regime + "）")
        lines.append("")
        lines.extend(format_picks(picks, ""))
        total_count = len(in_entry)
        lines.append("> 共 " + str(total_count) + " 檔在進場段，顯示 Top " + str(len(picks)))
        return "\n".join(lines)

    except Exception as e:
        return "選股推薦：讀取失敗(" + str(e) + ")"




# ── 組合 Markdown 版（Telegram） ───────────────────────────────────────────

def build_telegram_report(twii: str, forex: str, us: str, fed: str, news: str, picks: str) -> str:
    today_str = date.today().strftime("%Y/%m/%d")
    lines = [
        f"# 📊 台股盤前快報（{today_str}）",
        "",
        f"💵 **台幣匯率**：{forex}",
        "",
        f"📈 **加權指數**：{twii}",
        "",
        f"🇺🇸 **美股概況**：",
        us,
        "",
        "🏛️ **Fed動態**：",
        fed,
        "",
        "📰 **台股相關新聞**：",
        news,
        "",
        "🎯 **選股推薦**：",
        picks,
        "",
        "⚠️ 僅供參考，不構成投資建議",
    ]
    return "\n".join(lines)


# ── 組合純文字版（LINE） ───────────────────────────────────────────────────

def build_line_report(twii: str, forex: str, us: str, fed: str, news: str, picks: str) -> str:
    today_str = date.today().strftime("%Y/%m/%d")
    lines = [
        f"【台股盤前快報 {today_str}】",
        "",
        f"[匯率] {forex}",
        f"[加權] {twii}",
        "",
        "[Fed動態]",
        fed,
        "",
        "[台股新聞]",
        news,
        "",
        "[選股推薦]",
        picks,
        "",
        "⚠️ 僅供參考，不構成投資建議",
    ]
    return "\n".join(lines)


# ── 主程式 ─────────────────────────────────────────────────────────────────

def main():
    is_holiday, holiday_name = is_tw_holiday()
    if is_holiday:
        print(f"⏸️  今日為國定假日「{holiday_name}」，管線不執行")
        sys.exit(0)

    print("── 08:30 盤前資料蒐集（Python 直接查詢）──")

    # 1. 讀取選股結果（由 cron job Step 1 screen_stocks_v2.py 預先產生）
    # screen_results.json 由 screen_stocks_v2.py 寫入，BUILD_DIR 為 BACKTEST_DIR

    # 2. 台幣匯率
    forex = get_forex_rate()
    print(f"  {forex}")

    # 2. 加權指數
    print("  查詢加權指數...")
    twii = get_twii()
    print(f"  {twii}")

    # 3. 美股三大指數
    print("  查詢美股...")
    us = get_us_markets()
    print(f"  {us[:80]}")

    # 4. Fed 動態
    print("  查詢 Fed 動態...")
    fed = get_fed_news()
    print(f"  {fed[:60]}")

    # 5. 台股新聞
    print("  查詢台股新聞...")
    news = get_tw_news()
    print(f"  {news[:60]}")

    # 6. 選股推薦
    print("  讀取選股結果...")
    picks = get_stock_picks()
    print(f"  {picks[:80]}")

    # 7. 寫入 Telegram 版
    tg = build_telegram_report(twii, forex, us, fed, news, picks)
    PREMARKET_TELEGRAM_TXT.parent.mkdir(parents=True, exist_ok=True)
    PREMARKET_TELEGRAM_TXT.write_text(tg, encoding="utf-8")
    print(f"\n✅ Telegram 報告已寫入 {PREMARKET_TELEGRAM_TXT}（{len(tg)} 字）")

    # 8. 寫入 LINE 版
    line = build_line_report(twii, forex, us, fed, news, picks)
    LINE_FORMATTED_REPORT.write_text(line, encoding="utf-8")
    print(f"✅ LINE 報告已寫入 {LINE_FORMATTED_REPORT}（{len(line)} 字）")

    print("\n── 資料蒐集完成 ──")


if __name__ == "__main__":
    main()
