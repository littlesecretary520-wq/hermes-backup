#!/usr/bin/env python3
"""
台灣銀行黃金存摺爬蟲（Bot Gold Scrape — URL 探索版）。

嘗試多種 URL 構造方式探索台灣銀行黃金存摺頁面的可用端點：
  - Chart 頁面直接帶日期參數
  - OBU（外幣計價黃金存摺）頁面
  - 各頁面表單結構與 API 请求分析

資料來源：https://rate.bot.com.tw/gold
輸出：stdout（各 URL 嘗試結果與頁面內容分析）
用途：探索性腳本，用於確認可用 API 端點與資料格式。
"""

import asyncio
import json
import re
from datetime import datetime, timedelta
from playwright.async_api import async_playwright

async def scrape():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        
        # Try 1: Direct chart page with date params
        print("=== Try 1: Chart with date params ===")
        today = datetime.now()
        start = (today - timedelta(days=90)).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")
        
        urls_to_try = [
            f"https://rate.bot.com.tw/gold/chart?start={start}&end={end}&currency=USD",
            f"https://rate.bot.com.tw/gold/chart?Lang=zh-TW&start={start}&end={end}",
            "https://rate.bot.com.tw/gold/chart",
        ]
        
        for url in urls_to_try:
            print(f"\n→ 嘗試: {url}")
            await page.goto(url, timeout=30000)
            await page.wait_for_load_state("networkidle", timeout=20000)
            await asyncio.sleep(3)
            
            # Check current URL
            print(f"  URL: {page.url}")
            
            # Get all selects and their options
            selects = await page.query_selector_all("select")
            print(f"  找到 {len(selects)} 個 select")
            
            for sel in selects:
                id = await sel.get_attribute("id") or ""
                name = await sel.get_attribute("name") or ""
                cls = await sel.get_attribute("class") or ""
                opts = await sel.inner_text()
                print(f"    id={id}, name={name}, class={cls[:30]}")
                print(f"    opts: {opts[:200]}")
            
            # Get all inputs
            inputs = await page.query_selector_all("input")
            for inp in inputs:
                id = await inp.get_attribute("id") or ""
                name = await inp.get_attribute("name") or ""
                type = await inp.get_attribute("type") or ""
                placeholder = await inp.get_attribute("placeholder") or ""
                value = await inp.get_attribute("value") or ""
                if id or name or placeholder:
                    print(f"    input: id={id}, name={name}, type={type}, placeholder={placeholder}, value={value[:50]}")
            
            # Get form action
            forms = await page.query_selector_all("form")
            for form in forms:
                action = await form.get_attribute("action") or ""
                method = await form.get_attribute("method") or ""
                print(f"  form: action={action}, method={method}")
            
            # Check page content for any data
            content = await page.inner_text("body")
            if '找不到' in content or '抱歉' in content:
                print("  ⚠ 無資料")
            else:
                print("  ✓ 可能有資料")
                # Get the body text
                print(f"  Body text: {content[:500]}")
        
        # Try 2: Direct OBU page (外幣計價黃金存摺)
        print("\n=== Try 2: OBU page ===")
        await page.goto("https://rate.bot.com.tw/gold/obu", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=20000)
        await asyncio.sleep(3)
        
        content = await page.inner_text("body")
        print(f"  OBU body: {content[:800]}")
        
        selects = await page.query_selector_all("select")
        print(f"  找到 {len(selects)} 個 select")
        for sel in selects:
            id = await sel.get_attribute("id") or ""
            opts = await sel.inner_text()
            print(f"    id={id}: {opts[:200]}")
        
        await browser.close()
        print("\n完成!")

if __name__ == "__main__":
    asyncio.run(scrape())