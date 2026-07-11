#!/usr/bin/env python3
"""
自選股每日技術掃描核心計算：讀 StockList.csv → 用 Yahoo Finance 抓 3 個月日線
→ 算每檔自選指標（MA / MACD / KD / RSI / BB）→ 輸出進出場訊號 JSON。

使用場景：
- 排程 08:00 weekday_stock_news_scan (job_id: bc559f796369) 中，給 LLM 讀訊號用
- 用戶說「掃一下自選股」「今天我的股票有沒有訊號」「看 KD/RSI/MACD」時
- 跟 daily_scan_news.py（抓新聞）+ daily_scan_compose.py（組訊息）三件一組

限制 / 注意事項：
- **Yahoo Finance 漲跌% 陷阱**：meta.chartPreviousClose 不可信（圖表中前一根 K 線）
  → 必須用 closes[-1] - closes[-2] 算漲跌%
- **TPEx 上櫃 Yahoo 不支援**：.TWO 回 404，僅能算 .TW 上市個股
- **歷史 K 線不夠長**：用 range=3mo 抓近 3 個月；若股票上市 < 60 天則技術指標分母不足 → 給中性
- **StockList.csv 指標參數含逗號**且未跳脫 → 用 split 手動解析（見 load_indicator_from_csv）
- **指標參數格式**是 Python 單引號 dict → 解析時 .replace("'", '"') 轉雙引號給 json.loads
- 沒有新聞可抓的股票不影響這支腳本（新聞由 daily_scan_news.py 處理）

相關檔案：
- 輸入：~/Documents/StockInfos/StockList.csv
- 輸出：/tmp/daily_scan_signals.json（給 daily_scan_compose.py 組訊息用）
- 排程：bc559f796369（weekday_stock_news_scan，08:00 週一至五，假日守衛）
- 環境變數：無

對應的 skill：taiwan-stock-analysis-context 內「腳本功能速查表」
"""
import json
import os
import sys
import csv
import tempfile
from pathlib import Path

# 讀取股票清單
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_LIST_CSV

STOCKLIST = STOCK_LIST_CSV
# Windows: /tmp 不存在，使用 TEMP 目錄
TMP_DIR = Path(tempfile.gettempdir()) / "twse"
TMP_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR = TMP_DIR
OUT_JSON = TMP_DIR / "scan_results.json"

stocks = []
with open(STOCKLIST, encoding="utf-8") as f:
    # 指標參數欄位可能含逗號且沒引號，先讀 raw 再手動 split
    text = f.read()
# 解析第一行標頭
import io
header_line = text.splitlines()[0]
headers = [h.strip() for h in header_line.split(",")]
# 已知 8 個欄位：股票代號, 股票名稱, 產業別, 首選指標, 指標參數, 總報酬%, 勝率%, 交易次數
# 從第 6 欄倒推：總報酬% / 勝率% / 交易次數 都應該是純數字或百分比，
# 指標參數是 {...} 字典。所以可以從右邊吃掉 3 個欄位，剩下的第 5 個就是指標參數
for line in text.splitlines()[1:]:
    line = line.strip()
    if not line:
        continue
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 8:
        continue
    code = parts[0]
    name = parts[1]
    industry = parts[2]
    indicator = parts[3]
    params_str = ",".join(parts[4:-3])  # 中間可能含逗號
    ret = parts[-3]
    win = parts[-2]
    trades = parts[-1]
    params = {}
    try:
        params = eval(params_str)
    except Exception:
        params = {}
    stocks.append({
        "code": code,
        "name": name,
        "industry": industry,
        "indicator": indicator,
        "params": params,
        "return_pct": ret,
        "win_rate": win,
        "trades": trades,
    })

def ema(values, period):
    if len(values) < period:
        return [None] * len(values)
    out = [None] * len(values)
    k = 2 / (period + 1)
    # 起點用 SMA
    sma = sum(values[:period]) / period
    out[period - 1] = sma
    for i in range(period, len(values)):
        out[i] = values[i] * k + out[i - 1] * (1 - k)
    # 較早的位置保持 None
    return out

def sma(values, period):
    out = [None] * len(values)
    for i in range(period - 1, len(values)):
        out[i] = sum(values[i - period + 1: i + 1]) / period
    return out

def macd_calc(closes, fast, slow, signal_p):
    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    dif = []
    for a, b in zip(ema_fast, ema_slow):
        if a is None or b is None:
            dif.append(None)
        else:
            dif.append(a - b)
    # 對 DIF 計算 EMA 但跳過 None
    valid = [v for v in dif if v is not None]
    dea_full = [None] * len(dif)
    if len(valid) >= signal_p:
        k = 2 / (signal_p + 1)
        # 用 SMA 作為 DEA 起始
        dea_vals = []
        start = sum(valid[:signal_p]) / signal_p
        dea_vals.append(start)
        for v in valid[signal_p:]:
            dea_vals.append(v * k + dea_vals[-1] * (1 - k))
        # 將 dea_vals 對應回原 dif index
        idx = 0
        for i, v in enumerate(dif):
            if v is None:
                dea_full[i] = None
            else:
                if idx < signal_p - 1:
                    dea_full[i] = None
                else:
                    dea_full[i] = dea_vals[idx - (signal_p - 1)]
                idx += 1
    hist = []
    for d, e in zip(dif, dea_full):
        if d is None or e is None:
            hist.append(None)
        else:
            hist.append((d - e) * 2)
    return dif, dea_full, hist

def kd_calc(highs, lows, closes, k_period, d_period):
    k_vals = [None] * len(closes)
    for i in range(k_period - 1, len(closes)):
        win = highs[i - k_period + 1: i + 1]
        loss = lows[i - k_period + 1: i + 1]
        hh = max(win)
        ll = min(loss)
        if hh == ll:
            k_vals[i] = 50.0
        else:
            rsv = (closes[i] - ll) / (hh - ll) * 100
            if i == k_period - 1:
                k_vals[i] = rsv
            else:
                k_vals[i] = (k_vals[i - 1] * (d_period - 1) + rsv) / d_period
    d_vals = [None] * len(closes)
    for i in range(k_period - 1 + d_period - 1, len(closes)):
        d_vals[i] = (k_vals[i] * (d_period - 1) + (d_vals[i - 1] if d_vals[i - 1] is not None else k_vals[i])) / d_period
    return k_vals, d_vals

def rsi_calc(closes, period):
    gains, losses = [], []
    rsi = [None] * len(closes)
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i - 1]
        gains.append(max(ch, 0))
        losses.append(max(-ch, 0))
        if i >= period:
            avg_g = sum(gains[-period:]) / period
            avg_l = sum(losses[-period:]) / period
            if avg_l == 0:
                rsi[i] = 100
            else:
                rs = avg_g / avg_l
                rsi[i] = 100 - 100 / (1 + rs)
    return rsi

def bb_calc(closes, period, std_n):
    mid = sma(closes, period)
    upper, lower = [None] * len(closes), [None] * len(closes)
    for i in range(period - 1, len(closes)):
        s = sum(closes[i - period + 1: i + 1])
        m = mid[i]
        var = sum((c - m) ** 2 for c in closes[i - period + 1: i + 1]) / period
        sd = var ** 0.5
        upper[i] = m + std_n * sd
        lower[i] = m - std_n * sd
    return upper, mid, lower

def check_signal(indicator, params, closes, highs, lows, vols=None):
    """判斷最新一天的進場/出場/觀望訊號，回傳文字標籤。"""
    n = len(closes)
    if n < 2:
        return "資料不足"
    last = closes[-1]
    prev = closes[-2]

    if indicator == "MA_CROSS":
        f = int(params.get("fast", 5))
        s = int(params.get("slow", 20))
        if n < s + 1:
            return "資料不足"
        sma_f = sma(closes, f)
        sma_s = sma(closes, s)
        sf_now, ss_now = sma_f[-1], sma_s[-1]
        sf_prev, ss_prev = sma_f[-2], sma_s[-2]
        if None in (sf_now, ss_now, sf_prev, ss_prev):
            return "資料不足"
        if sf_now > ss_now and sf_prev <= ss_prev:
            return f"🟢 黃金交叉 MA{f}↑MA{s}"
        if sf_now < ss_now and sf_prev >= ss_prev:
            return f"🔴 死亡交叉 MA{f}↓MA{s}"
        if sf_now > ss_now:
            return f"⬆ MA{f}>MA{s}偏多"
        else:
            return f"⬇ MA{f}<MA{s}偏空"

    if indicator == "MACD":
        f = int(params.get("fast", 12))
        s = int(params.get("slow", 26))
        sig = int(params.get("signal", 9))
        if n < s + sig:
            return "資料不足"
        dif, dea, hist = macd_calc(closes, f, s, sig)
        h_now, h_prev = hist[-1], hist[-2]
        if h_now is None or h_prev is None:
            return "資料不足"
        if h_now > 0 and h_prev <= 0:
            return "🟢 MACD柱由負轉正"
        if h_now < 0 and h_prev >= 0:
            return "🔴 MACD柱由正轉負"
        if h_now > 0:
            return "⬆ MACD柱正值偏多"
        else:
            return "⬇ MACD柱負值偏空"

    if indicator == "KD":
        kp = int(params.get("k", 9))
        dp = int(params.get("d", 3))
        if n < kp + dp:
            return "資料不足"
        k_v, d_v = kd_calc(highs, lows, closes, kp, dp)
        k_now, d_now = k_v[-1], d_v[-1]
        if k_now is None or d_now is None:
            return "資料不足"
        if k_now < 20 and d_now < 20:
            return f"🟢 KD低於20(K={k_now:.1f},D={d_now:.1f})"
        if k_now > 80 and d_now > 80:
            return f"🔴 KD高於80(K={k_now:.1f},D={d_now:.1f})"
        if k_now > d_now:
            return f"⬆ K>D偏多(K={k_now:.1f})"
        else:
            return f"⬇ K<D偏空(K={k_now:.1f})"

    if indicator == "RSI":
        p = int(params.get("period", 14))
        buy = float(params.get("buy", 30))
        sell = float(params.get("sell", 70))
        if n < p + 1:
            return "資料不足"
        rsi = rsi_calc(closes, p)
        r_now = rsi[-1]
        if r_now is None:
            return "資料不足"
        if r_now < buy:
            return f"🟢 RSI={r_now:.1f} < {buy}"
        if r_now > sell:
            return f"🔴 RSI={r_now:.1f} > {sell}"
        return f"⚪ RSI={r_now:.1f} 中性"

    if indicator == "BB":
        p = int(params.get("period", 20))
        std = float(params.get("std", 2))
        if n < p:
            return "資料不足"
        upper, mid, lower = bb_calc(closes, p, std)
        u, l, m = upper[-1], lower[-1], mid[-1]
        if None in (u, l, m):
            return "資料不足"
        if last < l:
            return f"🟢 跌破下軌({l:.2f})"
        if last > u:
            return f"🔴 突破上軌({u:.2f})"
        if last > m:
            return f"⬆ 中軌上方偏多"
        else:
            return f"⬇ 中軌下方偏空"

    return "未知指標"

results = []
for st in stocks:
    code = st["code"]
    path = DATA_DIR / f"{code}.json"
    if not path.exists():
        results.append({**st, "error": "無資料"})
        continue
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:
        results.append({**st, "error": f"JSON 解析失敗: {e}"})
        continue

    r = d.get("chart", {}).get("result")
    if not r:
        results.append({**st, "error": "無 result"})
        continue
    meta = r[0].get("meta", {})
    ts = r[0].get("timestamp") or []
    ohlc = r[0].get("indicators", {}).get("quote", [])
    if not ohlc or not ts:
        results.append({**st, "error": "無時間軸"})
        continue
    q = ohlc[0]
    closes_raw = q.get("close", [])
    opens = q.get("open", [])
    highs = q.get("high", [])
    lows = q.get("low", [])
    volumes = q.get("volume", [])

    # 過濾 None
    valid = []
    for i, t in enumerate(ts):
        c = closes_raw[i] if i < len(closes_raw) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        if c is None or h is None or l is None:
            continue
        valid.append({"t": t, "o": opens[i] if i < len(opens) else None, "h": h, "l": l, "c": c, "v": volumes[i] if i < len(volumes) else 0})

    if len(valid) < 2:
        results.append({**st, "error": "有效資料不足"})
        continue

    current_price = meta.get("regularMarketPrice")
    # 優先用「圖表最後兩根 K 線的收盤」算今日漲跌，
    # 因為 meta.chartPreviousClose 在 Yahoo Finance 的語意是「圖表前一根 K 線（可能跨多日）的收盤」，
    # 對台股來說常會對到很久以前的價，導致漲跌% 嚴重失真。
    last_close = valid[-1]["c"] if valid else None
    prev_close_chart = valid[-2]["c"] if len(valid) >= 2 else None
    if current_price is None and last_close is not None:
        current_price = last_close
    if prev_close_chart is not None:
        # 用圖表前一根 K 線為主
        prev_close = prev_close_chart
    else:
        prev_close = meta.get("chartPreviousClose")
    try:
        current_price = float(current_price)
        prev_close = float(prev_close)
    except Exception:
        results.append({**st, "error": "價格解析失敗"})
        continue

    change = current_price - prev_close
    change_pct = (change / prev_close) * 100 if prev_close else 0.0

    closes = [v["c"] for v in valid]
    highs_l = [v["h"] for v in valid]
    lows_l = [v["l"] for v in valid]

    sig = check_signal(st["indicator"], st["params"], closes, highs_l, lows_l)

    # 對 0050 來說它就是 .TW ETF
    results.append({
        **st,
        "current_price": current_price,
        "prev_close": prev_close,
        "change": change,
        "change_pct": change_pct,
        "signal": sig,
        "n_bars": len(valid),
    })

# 輸出 JSON 供後續使用
with open(OUT_JSON, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2, default=str)

# 也輸出可讀的表格
print(f"{'代碼':<6}{'名稱':<10}{'價格':>10}{'漲跌%':>8}  訊號")
print("-" * 80)
for r in results:
    if "error" in r:
        print(f"{r['code']:<6}{r['name']:<10}{'ERR':>10}{'':>8}  {r['error']}")
        continue
    sym = "▲" if r["change"] >= 0 else "▼"
    print(f"{r['code']:<6}{r['name']:<10}{r['current_price']:>10.2f}{sym}{abs(r['change_pct']):>6.2f}%  {r['signal']}")
