#!/usr/bin/env python3
"""
gold_forex_morning.py — 上午黃金監控（台灣銀行黃金存摺版）。

每週一至五 07:00 執行，抓取台灣銀行黃金存摺牌價並輸出早報。

快取策略：每月底資料單獨存檔（gold_{year}_{month}.json），
         避免重複下載，已快取的歷史月份直接讀取。

資料來源：https://rate.bot.com.tw/gold/chart
輸出：stdout，乾淨早報文字
功能：
  - curl POST 抓取台灣銀行黃金存摺歷史牌價
  - MA5、MA90 均線計算與趨勢判斷
  - 黃金交叉 / 死亡交叉偵測
  - 半年區間（高點/低點）計算
  - 波動幅度偵測（大於 3% 時警示）
  - 進場 / 觀望建議
"""

import os
import json
import subprocess
import re
from datetime import date, datetime, timedelta

# ── 設定 ──
FOREX_DIR   = os.path.expanduser("~/Documents/Forex")
CACHE_DIR   = os.path.join(FOREX_DIR, "gold_cache")  # 每月資料分開存
MA_SHORT    = 5
MA_LONG     = 90
VOLATILITY_THRESHOLD = 0.03  # 3%


def bot_cache_path(year, month):
    """回傳指定年月的快取檔路徑"""
    return os.path.join(CACHE_DIR, f"gold_{year}_{month:02d}.json")


def fetch_bot_month(year, month):
    """抓取台灣銀行黃金存摺指定月份的牌價"""
    cmd = [
        'curl', '-s', '-X', 'POST',
        'https://rate.bot.com.tw/gold/chart',
        '-H', 'Content-Type: application/x-www-form-urlencoded',
        '-H', 'User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
        '-H', 'Referer: https://rate.bot.com.tw/gold/passbook',
        '-d', f'year={year}&month={month:02d}&currency=USD&search_range=half'
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        html = result.stdout
        rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
        
        month_data = []
        for row in rows[1:]:
            cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.DOTALL | re.IGNORECASE)
            if cells and len(cells) >= 5:
                date_str = re.sub(r'<[^>]+>', '', cells[0]).strip()
                buy_price = re.sub(r'<[^>]+>', '', cells[3]).strip()
                sell_price = re.sub(r'<[^>]+>', '', cells[4]).strip()
                if '找不到' in date_str or not buy_price:
                    continue
                try:
                    dt = datetime.strptime(date_str, "%Y/%m/%d")
                    buy = float(buy_price.replace(',', ''))
                    sell = float(sell_price.replace(',', ''))
                    month_data.append({
                        'date': dt.strftime("%Y-%m-%d"),
                        'buy': buy,
                        'sell': sell,
                        'mid': round((buy + sell) / 2, 2)
                    })
                except:
                    pass
        return month_data
    except Exception as e:
        print(f"[WARN] fetch_bot_month({year}/{month}) failed: {e}")
        return []


def load_cached_month(year, month):
    """讀取單月份快取"""
    path = bot_cache_path(year, month)
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return []


def save_cached_month(year, month, data):
    """儲存單月份快取"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = bot_cache_path(year, month)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_all_cached_data():
    """讀取所有快取月份，合併後排序（由新到舊）"""
    all_data = []
    for fname in os.listdir(CACHE_DIR):
        if fname.startswith('gold_') and fname.endswith('.json'):
            try:
                year = int(fname[5:9])
                month = int(fname[10:12])
                data = load_cached_month(year, month)
                all_data.extend(data)
            except:
                pass
    
    # 去重
    seen = set()
    unique = []
    for d in all_data:
        if d['date'] not in seen:
            seen.add(d['date'])
            unique.append(d)
    
    unique.sort(key=lambda x: x['date'], reverse=True)
    return unique


def refresh_missing_months():
    """只下載尚未快取或已過期的月份"""
    today = date.today()
    os.makedirs(CACHE_DIR, exist_ok=True)
    
    # 抓今年過去幾個月 + 去年12月（覆盖90天）
    months_to_check = []
    
    # 今年/月
    for year_offset in range(0, 2):  # 2025, 2026
        for month in range(1, 13):
            y = today.year - year_offset
            m = month
            if y < 2025 or y > today.year:
                continue
            if y == today.year and m > today.month:
                continue
            # 只取涵蓋90天範圍
            days_ago = (date(today.year, today.month, 1) - date(y, m, 1)).days
            if days_ago > 300:  # 超過約10個月跳過
                continue
            months_to_check.append((y, m))
    
    months_to_check.sort()
    
    for year, month in months_to_check:
        existing = load_cached_month(year, month)
        
        if existing:
            # 當月：檢查是否需要更新
            if year == today.year and month == today.month:
                last_dates = [d['date'] for d in existing]
                latest_cached = max(last_dates) if last_dates else None
                if latest_cached != today.isoformat():
                    new_data = fetch_bot_month(year, month)
                    if new_data:
                        save_cached_month(year, month, new_data)
            # 歷史月份：有快取就不更新，安靜跳過
        else:
            # 快取缺失，下載
            new_data = fetch_bot_month(year, month)
            if new_data:
                save_cached_month(year, month, new_data)


def fetch_bot_gold_current():
    """抓取台灣銀行黃金存摺今日牌價（美金/USD）"""
    today = date.today()
    month_data = fetch_bot_month(today.year, today.month)
    
    for d in month_data:
        if d['date'] == today.isoformat():
            return d
    
    # 找不到今天就回傳最新
    return month_data[0] if month_data else None


def calc_ma(history, n):
    if len(history) < n:
        return None
    vals = [h['mid'] for h in history[:n]]
    return round(sum(vals) / n, 2)


def detect_volatility(history):
    if len(history) < 2:
        return None
    today_price = history[0]['mid']
    prev_price = history[1]['mid']
    change = (today_price - prev_price) / prev_price
    if abs(change) > VOLATILITY_THRESHOLD:
        icon = "📈" if change > 0 else "📉"
        return f"{icon} 大幅{('上漲' if change > 0 else '下跌')} {change*100:+.2f}%"
    return None


def detect_ma_trend(history, period, days=3):
    if len(history) < period * days:
        return 0
    vals = []
    for i in range(days):
        ma = calc_ma(history[i:i+period], period)
        if ma is not None:
            vals.append(ma)
    if len(vals) < 3:
        return 0
    if all(vals[i] < vals[i+1] for i in range(len(vals)-1)):
        return 1
    if all(vals[i] > vals[i+1] for i in range(len(vals)-1)):
        return -1
    return 0


def detect_cross(history):
    if len(history) < MA_LONG + 1:
        return None
    
    ma5_prev = calc_ma(history[1:], MA_SHORT)
    ma90_prev = calc_ma(history[1:], MA_LONG)
    ma5_curr = calc_ma(history, MA_SHORT)
    ma90_curr = calc_ma(history, MA_LONG)
    
    if None in [ma5_prev, ma90_prev, ma5_curr, ma90_curr]:
        return None
    
    if ma5_prev < ma90_prev and ma5_curr >= ma90_curr:
        return "🟡 黃金交叉（5日MA往上穿越90日MA）"
    if ma5_prev > ma90_prev and ma5_curr <= ma90_curr:
        return "🔴 死亡交叉（5日MA往下穿越90日MA）"
    return None


def get_recommendation(price, ma5, ma5_trend, half_low, half_high):
    if ma5 is None or half_high == 0:
        return "📊 資料不足"
    
    pos = (price - half_low) / (half_high - half_low) if half_high != half_low else 0.5
    
    if ma5_trend == 1 and price > ma5:
        if pos < 0.3:
            return "✅ 積極進場（低點 + MA5向上）"
        elif pos < 0.5:
            return "🔔 可考慮進場（偏離不大）"
        else:
            return "👀 觀望（價格偏高）"
    elif ma5_trend == -1:
        if pos > 0.7:
            return "⚠️ 分批離場（高點 + MA5向下）"
        else:
            return "👀 觀望（MA5向下）"
    return "➡️ 觀望（MA5走平）"


def build_message(current, history, analysis):
    lines = []
    lines.append(f"🌟 黃金存摺早報 {current['date']}")
    lines.append("")
    lines.append(f"💰 台灣銀行（美金）")
    lines.append(f"   買入 ${current['buy']:.2f}  /  賣出 ${current['sell']:.2f}")
    lines.append(f"   中間價 ${current['mid']:.2f}")
    lines.append("")
    lines.append(f"📊 均線狀態")
    
    ma5 = analysis['ma5']
    ma90 = analysis['ma90']
    lines.append(f"   MA5  ${ma5:.2f}" if ma5 else "   MA5  計算中")
    lines.append(f"   MA90 ${ma90:.2f}" if ma90 else "   MA90 需90天資料")
    
    if analysis.get('cross'):
        lines.append("")
        lines.append(f"{analysis['cross']}")
    
    if analysis.get('volatility'):
        lines.append(f"{analysis['volatility']}")
    
    trend_icon = "📈" if analysis['ma5_trend'] == 1 else "📉" if analysis['ma5_trend'] == -1 else "➡️"
    trend_text = "上升" if analysis['ma5_trend'] == 1 else "下降" if analysis['ma5_trend'] == -1 else "平穩"
    lines.append(f"{trend_icon} MA5 趨勢：{trend_text}")
    
    lines.append(f"   半年區間 ${analysis['half_low']:.2f} ~ ${analysis['half_high']:.2f}")
    pos = (current['mid'] - analysis['half_low']) / (analysis['half_high'] - analysis['half_low'])
    lines.append(f"   目前位置：{pos*100:.1f}%（{analysis['half_low']:.2f}=低）")
    
    lines.append("")
    lines.append(f"🎯 進場建議：{analysis['recommendation']}")
    
    return "\n".join(lines)


def main():
    import sys
    
    # 增量更新快取（安靜模式，不印到 stdout）
    refresh_missing_months()
    
    # 讀取所有快取資料
    history = get_all_cached_data()
    
    if len(history) < 5:
        print("❌ 資料不足，請確認網路或快取狀態", file=sys.stderr)
        return "❌ 資料不足"
    
    # 今日牌價
    current = fetch_bot_gold_current()
    if not current:
        current = history[0]
        print(f"[警告] 無法抓取今日牌價，使用快取：{current['date']}", file=sys.stderr)
    else:
        # 更新當月快取（包含今日）
        today = date.today()
        month_data = load_cached_month(today.year, today.month)
        existing_dates = {d['date'] for d in month_data}
        if current['date'] not in existing_dates:
            month_data.insert(0, current)
            save_cached_month(today.year, today.month, month_data)
    
    # 加入今日到歷史（如需要）
    if history and history[0]['date'] != current['date']:
        history.insert(0, current)
    
    # 分析
    ma5 = calc_ma(history, MA_SHORT)
    ma90 = calc_ma(history, MA_LONG) if len(history) >= MA_LONG else None
    ma5_trend = detect_ma_trend(history, MA_SHORT, 3)
    vol = detect_volatility(history)
    cross = detect_cross(history)
    
    prices = [h['mid'] for h in history]
    half_high = max(prices) if prices else 0
    half_low = min(prices) if prices else 0
    
    recommendation = get_recommendation(current['mid'], ma5, ma5_trend, half_low, half_high)
    
    analysis = {
        'ma5': ma5,
        'ma90': ma90,
        'ma5_trend': ma5_trend,
        'volatility': vol,
        'cross': cross,
        'half_high': half_high,
        'half_low': half_low,
        'recommendation': recommendation
    }
    
    msg = build_message(current, history, analysis)
    
    # 僅輸出早報訊息（stdout 乾淨，cron 只會發這段）
    print(msg)
    
    return msg


if __name__ == "__main__":
    main()