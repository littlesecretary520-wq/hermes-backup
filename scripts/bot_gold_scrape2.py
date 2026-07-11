#!/usr/bin/env python3
"""
台灣銀行黃金存摺爬蟲（Bot Gold Scrape — Playwright 完整版）。

使用 Playwright 自動化抓取台灣銀行黃金存摺歷史牌價的完整流程：
  1. 前往 chart 頁面
  2. 設定日期範圍（90 天）
  3. 選擇幣別 USD
  4. 點擊查詢
  5. 擷取 Highcharts 圖表資料（series data）

資料來源：https://rate.bot.com.tw/gold/chart
輸出：stdout（圖表 series 資料分析）
用途：探索性腳本，測試 Playwright 與 Highcharts 圖表的互動方式。
"""

import asyncio
import json
import re
from datetime import datetime, timedelta
from playwright.async_api import async_playwright

SAVE_PATH = "~/Documents/Forex/bot_gold_90d.json"

async def scrape():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        
        print("→ 前往黃金牌價查詢頁...")
        await page.goto("https://rate.bot.com.tw/gold/chart", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=20000)
        await asyncio.sleep(3)
        
        # 找日期範圍下拉選單
        print("→ 尋找日期範圍選項...")
        selects = await page.query_selector_all("select")
        for sel in selects:
            opts = await sel.inner_text()
            id = await sel.get_attribute("id") or ""
            name = await sel.get_attribute("name") or ""
            if any(x in opts for x in ['月', '90', '3個', '三個']):
                print(f"  找到日期相關select: id={id}, name={name}, opts={opts[:100]}")
        
        # 找幣別下拉選單
        print("\n→ 找幣別選擇...")
        for sel in selects:
            opts = await sel.inner_text()
            if 'USD' in opts or '美金' in opts:
                print(f"  找到幣別select: opts={opts[:100]}")
                await sel.select_option("USD")
                await asyncio.sleep(1)
                print("  ✓ 已選 USD")
                break
        
        # 嘗試點擊「最近三個月」之類的選項
        buttons = await page.query_selector_all("button, a")
        for btn in buttons:
            text = await btn.inner_text()
            if any(x in text for x in ['90日', '三個月', '最近三', '月']):
                print(f"  找到日期按鈕: {text.strip()}")
                try:
                    await btn.click()
                    await asyncio.sleep(1)
                    print(f"  ✓ 點擊: {text.strip()}")
                except:
                    pass
        
        # 嘗試找日期下拉選單
        for sel in selects:
            id = await sel.get_attribute("id") or ""
            cls = await sel.get_attribute("class") or ""
            opts = await sel.inner_text()
            if len(opts) < 200 and any(x in opts for x in ['月', '90', '三個']):
                print(f"  Select id={id} class={cls}: {opts[:150]}")
        
        # 嘗試直接操作 Highcharts 的資料
        print("\n→ 嘗試執行圖表查詢...")
        
        # 點擊查詢按鈕
        try:
            submit_btns = await page.query_selector_all("button[type='submit'], input[type='submit']")
            for btn in submit_btns:
                text = await btn.inner_text()
                if not text.strip():
                    text = await btn.get_attribute("class") or ""
                print(f"  Submit button: {text.strip()[:50]}")
                await btn.click()
                await asyncio.sleep(3)
                print("  ✓ 點擊查詢")
                break
        except Exception as e:
            print(f"  查詢按鈕: {e}")
        
        await page.wait_for_load_state("networkidle", timeout=15000)
        await asyncio.sleep(2)
        
        # 嘗試提取 Highcharts 資料
        print("\n→ 提取 Highcharts 圖表資料...")
        chart_data = await page.evaluate("""
            async () => {
                // Find all Highcharts instances
                const charts = [];
                for (const chart of Highcharts.charts || []) {
                    if (chart && chart.series) {
                        for (const s of chart.series) {
                            if (s.data && s.data.length > 0) {
                                charts.push({
                                    name: s.name,
                                    type: s.type,
                                    data: s.data.map(p => [p.x, p.y])
                                });
                            }
                        }
                    }
                }
                return charts;
            }
        """)
        print(f"  找到 {len(chart_data)} 個 chart series")
        
        for series in chart_data:
            print(f"  Series: {series['name']}, {len(series['data'])} points")
        
        # 嘗試抓 table 資料
        print("\n→ 嘗試抓 table 資料...")
        tables = await page.query_selector_all("table")
        print(f"  找到 {len(tables)} 個表格")
        
        for i, tbl in enumerate(tables[:2]):
            rows = await tbl.query_selector_all("tr")
            print(f"  Table#{i}: {len(rows)} rows")
            if rows:
                header = await rows[0].inner_text()
                print(f"    Header: {header[:200]}")
                if len(rows) > 1:
                    row1 = await rows[1].inner_text()
                    print(f"    Row1: {row1[:200]}")
        
        await browser.close()
        print("\n完成!")

if __name__ == "__main__":
    asyncio.run(scrape())