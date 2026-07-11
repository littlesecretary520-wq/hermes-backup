#!/usr/bin/env python3
"""修補 StockIndustry.json：補上 TPEx 漏掉的 6 開頭股票（包含 6023 元大期）。

功能：
1. 抓 TPEx openapi 當日全清單
2. 抓 TPEx 產業分類（從 daily_close_quotes）
3. 比對 StockIndustry.json 缺漏，補上
4. 寫回 JSON（保留中文）

執行：python fix_stockindustry_6023.py
"""
import json
import os
import urllib.request
import ssl
from collections import Counter

BASE = r'C:\Users\Claw\Documents\StockInfos'
IND_PATH = os.path.join(BASE, 'StockIndustry.json')

# 已知「期貨商」名單（因 TPEx 沒提供產業時兜底用）
FUTURES_CODES = {
    '6005': '金融保險業',   # 富邦期
    '6015': '金融保險業',   # 統一期
    '6016': '金融保險業',   # 康和期
    '6020': '金融保險業',   # 大昌期
    '6021': '金融保險業',   # 大慶票券（？）
    '6023': '金融保險業',   # 元大期
    '6024': '金融保險業',   # 凱基期
    '6026': '金融保險業',   # 元富期
    '6028': '金融保險業',   # 群益期
}


def fetch_tpex_quotes():
    """抓 TPEx 當日報價全清單"""
    ctx = ssl._create_unverified_context()
    url = 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, context=ctx, timeout=20) as r:
        return json.loads(r.read())


def fetch_tpex_industry():
    """抓 TPEx 產業分類（從 daily_close_quotes 的 Industry 欄位）"""
    ctx = ssl._create_unverified_context()
    url = 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    industry_map = {}
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=20) as r:
            data = json.loads(r.read())
        for d in data:
            code = str(d.get('SecuritiesCompanyCode', '')).strip()
            if code.isdigit() and len(code) == 4:
                ind = d.get('Industry') or d.get('IndustryName') or d.get('industry')
                if ind:
                    industry_map[code] = ind.strip()
        return industry_map
    except Exception as e:
        print(f'[warn] daily_close 抓取失敗: {e}')
        return {}


def main():
    # 1. 載入現有 StockIndustry.json
    if not os.path.exists(IND_PATH):
        print(f'❌ 找不到 {IND_PATH}')
        return
    with open(IND_PATH, 'r', encoding='utf-8') as f:
        ind = json.load(f)
    before_count = len(ind)
    print(f'StockIndustry 原本: {before_count} 檔')

    # 2. 抓 TPEx 全清單 + 產業
    tpex_quotes = fetch_tpex_quotes()
    industry_map = fetch_tpex_industry()
    print(f'TPEx 報價: {len(tpex_quotes)} 筆')
    print(f'TPEx 產業: {len(industry_map)} 筆')

    # 3. 找缺漏
    tpex_codes = set()
    for d in tpex_quotes:
        code = str(d.get('SecuritiesCompanyCode', '')).strip()
        if code.isdigit() and len(code) == 4:
            tpex_codes.add(code)
    ind_codes = set(k for k in ind.keys() if k.isdigit() and len(k) == 4)
    missing = sorted(tpex_codes - ind_codes)
    print(f'TPEx 有、StockIndustry 缺: {len(missing)} 檔')
    print(f'  含 6023 元大期: {"6023" in missing}')

    # 4. 補上缺漏
    added = 0
    fallback_count = 0
    for code in missing:
        if code in industry_map:
            ind[code] = industry_map[code]
        elif code in FUTURES_CODES:
            ind[code] = FUTURES_CODES[code]
            fallback_count += 1
        else:
            # 兜底：未分類
            ind[code] = '未分類'
            fallback_count += 1
        added += 1

    print(f'補上 {added} 檔（兜底 {fallback_count} 檔，TPEx 抓到的 {added - fallback_count} 檔）')

    # 5. 寫回 JSON
    with open(IND_PATH, 'w', encoding='utf-8') as f:
        json.dump(ind, f, ensure_ascii=False, indent=2)
    print(f'✅ 寫回 {IND_PATH}')

    # 6. 驗證
    with open(IND_PATH, 'r', encoding='utf-8') as f:
        check = json.load(f)
    print(f'總檔數: {before_count} → {len(check)}（+{len(check) - before_count}）')
    print()
    print('=== 重點驗證 ===')
    for code in ['6005', '6015', '6016', '6020', '6021', '6023', '6024', '6026', '6028']:
        print(f'  {code}: {check.get(code, "❌ 缺")}')

    # 7. 6 開頭分佈
    six_ind = {k: v for k, v in check.items() if k.startswith('6')}
    c = Counter(six_ind.values())
    print()
    print(f'=== 6 開頭分佈（共 {len(six_ind)} 檔）===')
    for k, v in c.most_common():
        print(f'  {k}: {v}')

    # 8. 找出還是「未分類」的（兜底失敗）
    uncategorized = [k for k, v in check.items() if v == '未分類']
    if uncategorized:
        print()
        print(f'⚠️  未分類股票 {len(uncategorized)} 檔：{uncategorized[:20]}')


if __name__ == '__main__':
    main()
