#!/usr/bin/env python3
"""
台灣銀行黃金存摺爬蟲（Bot Gold Scrape — curl 完整版）。

使用 curl POST 到台灣銀行 /gold/chart 端點抓取黃金歷史牌價資料，
解析 HTML table 並計算均線（MA5、MA90）、交叉信號與進場建議。

資料來源：https://rate.bot.com.tw/gold/chart
輸出：~/Documents/Forex/bot_gold_90d.json（含原始資料與分析結果）
功能：
  - 抓取近 90 天歷史牌價
  - 計算 MA5、MA90 均線
  - 判斷均線交叉（黃金交叉 / 死亡交叉）
  - 計算單日波動幅度
  - 給出進場 / 觀望建議
"""

import asyncio
import json
import re
import subprocess
from datetime import datetime, timedelta

SAVE_PATH = "~/Documents/Forex/bot_gold_90d.json"

def fetch_bot_gold_history(year, month, currency="USD", search_range="half"):
    """用 curl POST 抓台銀黃金歷史"""
    cmd = [
        'curl', '-s', '-X', 'POST',
        'https://rate.bot.com.tw/gold/chart',
        '-H', 'Content-Type: application/x-www-form-urlencoded',
        '-H', 'User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        '-H', 'Referer: https://rate.bot.com.tw/gold/passbook',
        '-H', 'Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        '--data', f'year={year}&month={month:02d}&currency={currency}&search_range={search_range}'
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    html = result.stdout
    
    # 解析 table
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
    
    data = []
    for row in rows[1:]:  # skip header
        cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.DOTALL | re.IGNORECASE)
        if cells and len(cells) >= 5:
            date_str = re.sub(r'<[^>]+>', '', cells[0]).strip()
            buy_price = re.sub(r'<[^>]+>', '', cells[3]).strip()
            sell_price = re.sub(r'<[^>]+>', '', cells[4]).strip()
            
            # 跳過「找不到」
            if '找不到' in date_str or not buy_price:
                continue
            
            try:
                # Parse date: 2026/06/05
                dt = datetime.strptime(date_str, "%Y/%m/%d")
                # 價格可能是 "4,441.85" 格式
                buy = float(buy_price.replace(',', ''))
                sell = float(sell_price.replace(',', ''))
                # 取中間價
                mid = (buy + sell) / 2
                
                data.append({
                    'date': dt.strftime("%Y-%m-%d"),
                    'buy': buy,
                    'sell': sell,
                    'mid': mid
                })
            except Exception as e:
                print(f"  解析錯誤: {date_str} {buy_price} -> {e}")
    
    return data

def compute_ma(data, period):
    """計算簡單移動平均線"""
    if len(data) < period:
        return None
    prices = [d['mid'] for d in data]
    return sum(prices[-period:]) / period

def compute_ma_rising(ma_history, days=3):
    """判斷均線是否連續N天上漲/下跌"""
    if len(ma_history) < days:
        return 0  # 無法判斷
    
    recent = ma_history[-days:]
    if all(recent[i] < recent[i+1] for i in range(len(recent)-1)):
        return 1   # 連漲
    elif all(recent[i] > recent[i+1] for i in range(len(recent)-1)):
        return -1  # 連跌
    return 0

def analyze(data):
    """分析均線、交叉、進場建議"""
    if len(data) < 5:
        return None
    
    # 最新價格
    latest = data[0]
    latest_price = latest['mid']
    
    # 排序（由新到舊）
    sorted_data = sorted(data, key=lambda x: x['date'], reverse=True)
    
    # 計算均線
    ma5 = compute_ma(sorted_data, 5)
    ma90 = compute_ma(sorted_data, 90) if len(sorted_data) >= 90 else None
    
    # 前一天均線（用於判斷交叉）
    ma5_prev = compute_ma(sorted_data[1:], 5) if len(sorted_data) >= 6 else None
    
    # 均線方向（最近3天）
    ma5_history = [compute_ma(sorted_data[i:i+5], 5) for i in range(min(5, len(sorted_data)))]
    ma5_trend = compute_ma_rising([m for m in ma5_history if m is not None], 3)
    
    # 交叉判斷
    signal = None
    if ma5 is not None and ma5_prev is not None:
        if ma5_prev < ma90 and ma5 >= ma90:
            signal = "GOLDEN_CROSS"  # 黃金交叉
        elif ma5_prev > ma90 and ma5 <= ma90:
            signal = "DEATH_CROSS"   # 死亡交叉
    
    # 大幅波動 (>3%)
    volatility = 0
    if len(sorted_data) >= 2:
        prev = sorted_data[1]['mid']
        change = (latest_price - prev) / prev * 100
        volatility = round(change, 2)
    
    # 進場建議
    recommendation = "觀望"
    if ma5 is not None:
        if ma5_trend == 1 and latest_price > ma5:
            recommendation = "可考慮進場"  # 5日均線向上 + 價格站上均線
        elif ma5_trend == -1 and latest_price < ma5:
            recommendation = "觀望/分批離場"
    
    # 半年區間
    prices = [d['mid'] for d in sorted_data]
    half_high = max(prices)
    half_low = min(prices)
    
    return {
        'date': latest['date'],
        'price': round(latest_price, 2),
        'ma5': round(ma5, 2) if ma5 else None,
        'ma90': round(ma90, 2) if ma90 else None,
        'ma5_trend': ma5_trend,  # 1=漲, -1=跌, 0=平
        'volatility_pct': volatility,
        'signal': signal,
        'recommendation': recommendation,
        'half_high': round(half_high, 2),
        'half_low': round(half_low, 2),
        'data_points': len(sorted_data)
    }

def main():
    print("=== 台灣銀行黃金存摺爬蟲 ===\n")
    
    # 抓 2026 年上半年（覆蓋90天）
    all_data = []
    
    for year in [2026]:
        for month in range(1, 7):  # 1-6月
            print(f"→ 抓取 {year}/{month:02d}...")
            data = fetch_bot_gold_history(year, month, "USD", "half")
            if data:
                print(f"  取得 {len(data)} 筆資料")
                all_data.extend(data)
            else:
                print(f"  無資料")
    
    # 去重（同一日期可能有多筆）
    seen = set()
    unique_data = []
    for d in all_data:
        if d['date'] not in seen:
            seen.add(d['date'])
            unique_data.append(d)
    
    # 按日期排序（由新到舊）
    unique_data.sort(key=lambda x: x['date'], reverse=True)
    
    print(f"\n總共取得 {len(unique_data)} 筆不重複資料")
    print(f"日期範圍: {unique_data[-1]['date']} ~ {unique_data[0]['date']}")
    
    # 分析
    result = analyze(unique_data)
    
    print(f"\n=== 分析結果 ===")
    print(f"最新日期: {result['date']}")
    print(f"最新價格: ${result['price']}")
    print(f"5日均線: {result['ma5']}")
    print(f"90日均線: {result['ma90']}")
    print(f"5日均線趨勢: {'↑ 上升' if result['ma5_trend']==1 else '↓ 下降' if result['ma5_trend']==-1 else '→ 平穩'}")
    print(f"單日波動: {result['volatility_pct']:+.2f}%")
    print(f"均線交叉: {result['signal'] or '無'}")
    print(f"半年高點: ${result['half_high']}")
    print(f"半年低點: ${result['half_low']}")
    print(f"進場建議: {result['recommendation']}")
    print(f"資料筆數: {result['data_points']}")
    
    # 存檔
    output = {
        'updated': datetime.now().strftime("%Y-%m-%d %H:%M"),
        'source': '台灣銀行黃金存摺 (rate.bot.com.tw)',
        'raw_data': unique_data,
        'analysis': result
    }
    
    save_path = "C:/Users/Claw/Documents/Forex/bot_gold_90d.json"
    with open(save_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"\n✓ 資料已存到: {save_path}")
    
    # 顯示最近10筆
    print(f"\n=== 最近10筆資料 ===")
    for d in unique_data[:10]:
        print(f"  {d['date']}: buy={d['buy']}, sell={d['sell']}, mid={d['mid']}")

if __name__ == "__main__":
    main()