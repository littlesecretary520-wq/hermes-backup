"""
download_twse_tdcc.py — TWSE 日線 + TDCC 持股分級下載

使用場景：
  - 17:00 pipeline Phase 1 第一步（step 1）
  - 下載 TWSE 個股日線（TWSE_MI_INDEX）和 TDCC 持股分級（TDCC_OD_1-5）
  - 寫入 ~/Documents/StockInfos/

更新頻率：
  - 每日 17:00（TWSE 日線每日更新）
  - TDCC 持股分級每週五更新一次（非每日）

資料來源：
  TWSE 日線：https://www.twse.com.tw/rwd/zh/afterTrading/MAOETFL
  TDCC 持股：https://www.tdcc.com.tw/siPlatform/si2.html

限制/注意事項：
  - TWSE 回傳 cp950（Big5），需以二進制讀取再 decode
  - TDCC 有雙 BOM（\ufeff\ufeff），需 encoding="utf-8-sig"
  - 刪除 N 天前的舊檔（預設 365 天）
  - 新增（2026-06-27）：下載新 TDCC 後自動複製一份到 TDCC_Prev/ 目錄，
    供 stock_picker.py 的 load_tdcc_change() 計算週變化（main_retail_change）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸出：
    TWSE_MI_INDEX.*.csv  → STOCK_DIR（個股日線）
    TDCC_OD_1-5.*.csv   → STOCK_DIR（持股分級，雙 BOM）
    TDCC_OD_1-5.*.csv   → TDCC_PREV_DIR（上週備份，供 stock_picker.py 週變化計算）
"""
import os
import time
import re
import random
import datetime
import ssl
import urllib.request
import shutil as _shutil
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
import sys as _sys
_sys.path.insert(0, str(SCRIPTS_DIR))
from config import STOCK_DIR, TDCC_PREV_DIR

# ── 參數 ────────────────────────────────────────────────────────────────────
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8"
}
_SSL_CTX = ssl._create_unverified_context()
YEAR_MS = 365  # 刪除 N 天前的舊檔（1年 = 365天）

# ── 工具函式 ────────────────────────────────────────────────────────────────
def _req(url, verify_ssl=True):
    req = urllib.request.Request(url, headers=HEADERS)
    ctx = _SSL_CTX if not verify_ssl else None
    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
        # TWSE 回傳 cp950（Windows ANSI / Big5），先以原編碼讀取
        raw = r.read()
        try:
            return raw.decode("cp950")
        except Exception:
            return raw.decode("utf-8", errors="replace")


def _save(content, path, is_twse=False):
    """
    寫入 UTF-8（BOM）並檢查：
    - 是否只有標頭（無實質資料）→ 不留存
    - 否則正常寫入
    """
    lines = content.strip().split("\n")

    # TWSE csv：前9列是元大收盤說明，實質資料從第10列開始
    # TDCC csv：第1列是標題說明，第2列開始才是資料
    if is_twse:
        data_start = 9   # 跳過 TWSE 前9列說明
    else:
        data_start = 1   # TDCC 第0列是標題，第1列開始是資料

    data_lines = [l for l in lines[data_start:] if l.strip()]
    if not data_lines:
        print(f"⚠️  只有標頭，無實質資料，刪除：{os.path.basename(path)}")
        return False     # 不寫入，也不留檔

    # 寫入 UTF-8 with BOM（Excel 相容）
    with open(path, "w", encoding="utf-8-sig", errors="replace") as f:
        f.write(content)
    print(f"✅  已儲存：{os.path.basename(path)}（{len(data_lines)} 筆資料）")
    return True


def _sleep():
    sec = random.uniform(5, 10)
    print(f"⏳  隨機等待 {sec:.1f}s ...")
    time.sleep(sec)


def _cleanup_old_files():
    """刪除一年前的舊檔（以檔名日期判斷）"""
    today = datetime.datetime.now()
    pattern = re.compile(r"(\d{8})\.csv$")
    removed = []

    for fname in os.listdir(STOCK_DIR):
        m = pattern.search(fname)
        if not m:
            continue
        try:
            file_date = datetime.datetime.strptime(m.group(1), "%Y%m%d")
        except ValueError:
            continue

        age_days = (today - file_date).days
        if age_days > YEAR_MS:
            fpath = os.path.join(STOCK_DIR, fname)
            try:
                os.remove(fpath)
                removed.append(f"{fname}（{age_days}天前）")
            except Exception as e:
                print(f"❌  刪除失敗 {fname}：{e}")

    if removed:
        print(f"🗑️  已刪除 {len(removed)} 筆舊檔：")
        for r in removed:
            print(f"    - {r}")
    else:
        print("🗑️  無需清理的舊檔（一年內都保留）")


# ── 主程式 ──────────────────────────────────────────────────────────────────
today = datetime.datetime.now().strftime("%Y%m%d")
STOCK_DIR.mkdir(parents=True, exist_ok=True)

print("=" * 50)
print(f"📅  下載日期：{today}")
print("=" * 50)

# ── 清理舊檔（先做）──────────────────────────────────────────────────────────
_cleanup_old_files()
print()

# ── 1. TDCC 集保持股明细（券商分散程度）─────────────────────────────────────
tdcc_url = "https://smart.tdcc.com.tw/opendata/getOD.ashx?id=1-5"
tdcc_path = os.path.join(STOCK_DIR, f"TDCC_OD_1-5.{today}.csv")
print(f"📥  正在下載 TDCC 持股明細...")
try:
    content = _req(tdcc_url, verify_ssl=False)
    _saved = _save(content, tdcc_path, is_twse=False)
    # ── TDCC 上週備份（供 stock_picker.py 的 main_retail_change 週變化計算）──
    if _saved and os.path.exists(tdcc_path):
        _prev_dir = TDCC_PREV_DIR.resolve()
        _prev_dir.mkdir(parents=True, exist_ok=True)
        _prev_path = os.path.join(_prev_dir, f"TDCC_OD_1-5.{today}.csv")
        _shutil.copy2(tdcc_path, _prev_path)
        print(f"   📋 TDCC 上週備份已保存至 TDCC_Prev/")
except Exception as e:
    print(f"❌  TDCC 下載失敗：{e}")

_sleep()

# ── 2. TWSE 個股日本線（加權指數、各股日成交資訊）────────────────────────────
# 白天執行時（股市尚未結算）今日資料為空，改取昨日
import datetime as _dt
_twse_date = today
_twse_url = f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=csv&date={_twse_date}&type=ALL"
_twse_path = os.path.join(STOCK_DIR, f"TWSE_MI_INDEX.{_twse_date}.csv")
print(f"📥  正在下載 TWSE 加權/個股日本線...")
try:
    content = _req(_twse_url)
    _saved = _save(content, _twse_path, is_twse=True)
    # 若今日下載失敗（只有標頭），自動改取昨日
    if not _saved:
        _yesterday = (_dt.datetime.now() - _dt.timedelta(days=1)).strftime("%Y%m%d")
        _twse_url = f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=csv&date={_yesterday}&type=ALL"
        _twse_path = os.path.join(STOCK_DIR, f"TWSE_MI_INDEX.{_yesterday}.csv")
        print(f"⚠️  今日TWSE為空，改取昨日 {_yesterday}...")
        content = _req(_twse_url)
        _save(content, _twse_path, is_twse=True)
except Exception as e:
    print(f"❌  TWSE 下載失敗：{e}")

_sleep()

# ── 3. TWSE 三大法人買賣超日报（上市）────────────────────────────────────────
twse_inst_url = f"https://www.twse.com.tw/rwd/zh/fund/T86?response=csv&date={today}&selectType=ALL"
twse_inst_path = os.path.join(STOCK_DIR, "三大法人買賣超日報", f"TWSE_3INSTI.{today}.csv")
os.makedirs(os.path.join(STOCK_DIR, "三大法人買賣超日報"), exist_ok=True)
print(f"📥  正在下載 TWSE 三大法人（上市）...")
try:
    content = _req(twse_inst_url)
    # 檢查是否為有效 CSV（不是錯誤頁面）
    if content and "錯誤" not in content[:200] and len(content) > 100:
        with open(twse_inst_path, "w", encoding="utf-8-sig", errors="replace") as f:
            f.write(content)
        print(f"✅  已儲存：TWSE_3INSTI.{today}.csv")
    else:
        print(f"⚠️  TWSE 三大法人下載失敗（無效回應）")
except Exception as e:
    print(f"❌  TWSE 三大法人下載失敗：{e}")

_sleep()

# ── 4. TPEx 三大法人買賣超日报（上櫃）────────────────────────────────────────
# TPEx OpenAPI：https://www.tpex.org.tw/openapi/v1/tpex_3insti_dealer_trading
# 回傳 JSON，無需日期參數（抓當日）
import json as _json

tpex_url = "https://www.tpex.org.tw/openapi/v1/tpex_3insti_dealer_trading"
tpex_path = os.path.join(STOCK_DIR, "三大法人買賣超日報", f"TPEX_3INSTI.{today}.json")
print(f"📥  正在下載 TPEx 三大法人（上櫃）...")
try:
    req = urllib.request.Request(tpex_url, headers=HEADERS)
    ctx = _SSL_CTX
    with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
        raw = r.read()
        try:
            data = _json.loads(raw.decode("utf-8"))
        except Exception:
            data = _json.loads(raw.decode("cp950", errors="replace"))

    if data and isinstance(data, (dict, list)):
        with open(tpex_path, "w", encoding="utf-8", errors="replace") as f:
            _json.dump(data, f, ensure_ascii=False, indent=2)
        items = len(data) if isinstance(data, list) else len(data.get("data", []))
        print(f"✅  已儲存：TPEX_3INSTI.{today}.json（{items} 筆）")
    else:
        print(f"⚠️  TPEx 三大法人無有效資料")
except Exception as e:
    print(f"❌  TPEx 三大法人下載失敗：{e}")

print()
print("🎉 今日下載任務完成！")