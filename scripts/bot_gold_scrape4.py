#!/usr/bin/env python3
"""
台灣銀行黃金存摺爬蟲（Bot Gold Scrape — 網路監控版）。

使用 Playwright 深度監控所有網路請求，找出黃金存摺頁面的真實 API 端點。
同時直接用 curl POST 嘗試 /gold/chart 端點。

資料來源：https://rate.bot.com.tw/gold
輸出：stdout（所有相關網路請求與 POST 結果分析）
用途：探索性腳本，用於確認頁面背後的 AJAX/API 呼叫模式。
"""

import asyncio
import json
from datetime import datetime, timedelta
from playwright.async_api import async_playwright

async def scrape():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        
        # Capture ALL network requests
        all_requests = []
        page.on("request", lambda r: all_requests.append({'url': r.url, 'method': r.method, 'post_data': r.post_data}))
        page.on("response", lambda r: None)  # just trigger capture
        
        print("→ 前往黃金存摺頁面...")
        await page.goto("https://rate.bot.com.tw/gold/passbook", timeout=30000)
        await page.wait_for_load_state("networkidle", timeout=20000)
        await asyncio.sleep(2)
        
        # Try clicking on chart link
        try:
            links = await page.query_selector_all("a")
            for link in links:
                href = await link.get_attribute("href") or ""
                text = await link.inner_text()
                if 'chart' in href.lower():
                    print(f"  找到 chart link: href={href}, text={text.strip()}")
                    await link.click()
                    await asyncio.sleep(3)
                    print(f"  → 點擊後 URL: {page.url}")
                    await page.wait_for_load_state("networkidle", timeout=15000)
                    await asyncio.sleep(2)
                    break
        except Exception as e:
            print(f"  link click: {e}")
        
        print(f"\n=== All requests ({len(all_requests)}) ===")
        for req in all_requests:
            url = req['url']
            method = req['method']
            post = req.get('post_data')
            if any(x in url for x in ['gold', 'xrt', 'chart', 'ajax', 'json', 'api', 'data', 'hist']):
                print(f"  [{method}] {url[:150]}")
                if post:
                    print(f"    POST data: {str(post)[:200]}")
        
        await browser.close()
        
        # Now try POST to gold/chart directly with curl
        print("\n=== 嘗試 POST 黃金 chart ===")
        import subprocess
        result = subprocess.run([
            'curl', '-s', '-X', 'POST',
            'https://rate.bot.com.tw/gold/chart',
            '-H', 'Content-Type: application/x-www-form-urlencoded',
            '-d', 'start=2026-03-08&end=2026-06-06&currency=USD'
        ], capture_output=True, text=True, timeout=15)
        print(f"POST result length: {len(result.stdout)}")
        print(f"POST stdout: {result.stdout[:1000]}")

if __name__ == "__main__":
    asyncio.run(scrape())