#!/usr/bin/env python3
"""
台灣銀行黃金存摺歷史牌價爬蟲（Bot Gold Scrape）。

使用場景：
  一次性探索腳本，用於確認台灣銀行黃金存摺頁面 DOM 結構
  與 Playwright 互動方式。無 cron，手動執行。

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：無
  輸出：分析結果寫入螢幕（stdout），無固定檔案

資料來源：https://rate.bot.com.tw/gold
"""

import asyncio
import json
import re
import sys
from datetime import datetime, timedelta
from playwright.async_api import async_playwright

HEADLESS = True
SAVE_PATH = "~/Documents/Forex/bot_gold_history.json"

async def scrape_bot_gold():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=HEADLESS)
        page = await browser.new_page()
        
        # 1. 前往黃金存摺頁面
        print("→ 前往台銀黃金存摺頁面...")
        await page.goto("https://rate.bot.com.tw/gold/passbook", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        await asyncio.sleep(2)
        
        # 2. 點擊「牌價查詢」或找到查詢功能
        print("→ 尋找牌價查詢功能...")
        
        # 嘗試點擊"牌價查詢"按鈕
        try:
            # 找查詢相關的連結或按鈕
            selectors_to_try = [
                "text=牌價查詢",
                "a[href*='chart']",
                "text=歷史牌價",
                "[class*='chart']",
                "text=黃金牌價查詢"
            ]
            
            for sel in selectors_to_try:
                try:
                    elem = await page.query_selector(sel)
                    if elem:
                        await elem.click()
                        print(f"  ✓ 點擊: {sel}")
                        await asyncio.sleep(2)
                        break
                except:
                    pass
        except Exception as e:
            print(f"  查詢按鈕嘗試: {e}")
        
        # 3. 嘗試直接導向 chart 頁面並帶查詢參數
        print("→ 嘗試 chart 頁面...")
        await page.goto("https://rate.bot.com.tw/gold/chart", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        await asyncio.sleep(2)
        
        # 打印頁面結構 (找出可交互元素)
        print("→ 分析頁面元素...")
        html = await page.content()
        
        # 找日期選擇器
        date_inputs = await page.query_selector_all("input[type='date'], input[type='text']")
        selects = await page.query_selector_all("select")
        
        print(f"  找到 {len(date_inputs)} 個 input, {len(selects)} 個 select")
        
        # 嘗試找幣別選擇器 (select 下拉選單)
        for sel in selects:
            opts = await sel.inner_text()
            if 'USD' in opts or '美金' in opts:
                print(f"  找到幣別選擇器!")
                await sel.select_option("USD")
                await asyncio.sleep(1)
                break
        
        # 找日期 input
        for inp in date_inputs:
            name = await inp.get_attribute("name") or ""
            id = await inp.get_attribute("id") or ""
            placeholder = await inp.get_attribute("placeholder") or ""
            if 'date' in name.lower() or 'date' in id.lower() or placeholder:
                print(f"  找到日期輸入: name={name}, id={id}, placeholder={placeholder}")
        
        # 打印所有 select 的 options
        print("\n=== 所有下拉選單選項 ===")
        for i, sel in enumerate(selects):
            opts = await sel.inner_text()
            print(f"  Select#{i}: {opts[:200]}")
        
        # 打印所有 input
        print("\n=== 所有 input 欄位 ===")
        for i, inp in enumerate(date_inputs):
            name = await inp.get_attribute("name")
            id = await inp.get_attribute("id")
            type = await inp.get_attribute("type")
            placeholder = await inp.get_attribute("placeholder")
            value = await inp.get_attribute("value")
            print(f"  Input#{i}: name={name}, id={id}, type={type}, placeholder={placeholder}, value={value}")
        
        # 找查詢按鈕
        buttons = await page.query_selector_all("button, input[type='submit'], input[type='button']")
        print(f"\n=== 找到 {len(buttons)} 個按鈕 ===")
        for btn in buttons:
            text = await btn.inner_text()
            type = await btn.get_attribute("type") or "button"
            id = await btn.get_attribute("id") or ""
            cls = await btn.get_attribute("class") or ""
            print(f"  btn: text={text!r}, type={type}, id={id}, class={cls[:50]}")
        
        await browser.close()
        print("\n完成分析階段")

if __name__ == "__main__":
    asyncio.run(scrape_bot_gold())