#!/usr/bin/env python3
import urllib.request
import xml.etree.ElementTree as ET
import time

stocks = [
    ('0050', '0050+%E5%85%83%E5%A4%A7%E5%8F%B0%E7%81%A350'),
    ('1477', '1477+%E8%81%9A%E9%99%BD'),
    ('1563', '1563+%E5%B7%A7%E6%96%B0'),
    ('1734', '1734+%E6%9D%8F%E8%BE%89'),
    ('2027', '2027+%E5%A4%A7%E6%88%90%E9%8B%84'),
    ('2105', '2105+%E6%AD%A3%E6%96%B0'),
    ('2327', '2327+%E5%9C%8B%E5%B7%A8'),
    ('2330', '2330+%E5%8F%B0%E7%A9%8D%E9%9B%BB'),
    ('2351', '2351+%E9%A0%86%E5%BE%B7'),
    ('2462', '2462+%E8%89%AF%E5%BE%97%E9%9B%BB'),
    ('2609', '2609+%E9%99%BD%E6%98%8E'),
    ('2912', '2912+%E7%B2%92%E4%B8%80%E8%B6%85'),
    ('3005', '3005+%E7%A5%9E%E5%9F%BA'),
    ('3035', '3035+%E6%99%BA%E5%8E%9F'),
    ('3481', '3481+%E7%BE%A4%E5%88%9B'),
    ('3708', '3708+%E4%B8%8A%E7%B6%A6%E6%8A%95%E6%8E%A7'),
    ('5871', '5871+%E4%B8%AD%E7%A7%9F-KY'),
    ('6770', '6770+%E5%8A%9B%E7%A9%8D%E9%9B%BB'),
    ('8112', '8112+%E8%87%B3%E4%B8%8A'),
    ('8422', '8422+%E5%8F%AF%E5%AF%92%E8%A1%9B'),
    ('9921', '9921+%E5%B7%A8%E5%A4%A7'),
    ('9939', '9939+%E5%AE%8F%E5%85%A8'),
    ('9958', '9958+%E4%B8%96%E7%B4%84%E9%8B%A4'),
]

for sid, query in stocks:
    url = f"https://news.google.com/rss/search?q={query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read().decode('utf-8', errors='ignore')
        root = ET.fromstring(content)
        items = root.findall('.//item')
        results = []
        for it in items[:3]:
            t = it.find('title')
            p = it.find('pubDate')
            title = t.text if t is not None else ''
            pub = p.text if p is not None else ''
            results.append(f"{title}|{pub}")
        print(f"=== {sid} ===")
        for r in results:
            print(r)
    except Exception as e:
        print(f"=== {sid} === ERROR: {e}")
    time.sleep(6)
