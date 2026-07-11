"""
111期末同樂會飲料訂單 → Excel
"""
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
import re
from datetime import datetime

SRC = r"C:\Users\Claw\AppData\Local\hermes\cache\documents\doc_f19e89f57927_111期末同樂會主綱 (5).docx"
DST = r"C:\Users\Claw\Documents\111期末同樂會飲料訂購清單.xlsx"

# 從 docx 抽出來的訂購明細（編號、品項、規格、價錢、備註）
# 編號 01~36 對應同學
orders = [
    ("01", "四季春珍波椰",   "少冰微糖",            50, ""),
    ("02", "混珠烏龍奶茶",   "大杯 無糖 微冰",     60, ""),
    ("03", "四季春珍波椰",   "少冰微糖",            50, ""),
    ("04", "烏龍波霸奶茶",   "大杯 無糖 微冰",     60, ""),
    ("05", "八冰茶",         "大杯 微冰 微糖",     60, ""),
    ("06", "四季春珍波椰",   "大杯 微冰無糖",      50, ""),
    ("08", "布丁紅茶",       "微冰微糖",            60, ""),
    ("09", "柚子紅茶加珍珠", "L 微糖微冰",          60, ""),
    ("10", "四季春珍波椰",   "大杯 微冰 無糖",     50, ""),
    ("11", "紅茶瑪奇朵",     "L 微冰無糖",          60, ""),
    ("12", "養樂多綠",       "大杯 微糖微冰",      60, ""),
    ("13", "四季春珍波椰",   "大杯 微糖微冰",      50, ""),
    ("15", "冰淇淋紅茶",     "大杯 半糖少冰",      60, ""),
    ("16", "四季春加珍波椰", "微糖去冰",            50, ""),
    ("17", "四季春珍波椰",   "大杯少冰 半糖",      50, ""),
    ("18", "波霸烏龍奶茶",   "加椰果加珍珠 微糖少冰", 70, ""),
    ("19", "波霸奶綠",       "大杯 微糖去冰",      60, ""),
    ("20", "四季春珍波椰",   "大杯 去冰微糖",      50, ""),
    ("22", "阿華田",         "大杯 加混珠&多一匙阿華田 無糖微冰", 70, ""),
    ("23", "珍珠奶茶",       "大杯加椰果 無糖微冰",  60, ""),
    ("24", "波霸奶茶",       "大杯 微冰微糖",      60, ""),
    ("25", "養樂多綠茶",     "L 微糖微冰",          60, ""),
    ("27", "養樂多綠",       "大杯微糖少冰",        60, ""),
    ("29", "四季春+珍波椰",  "大杯少冰微糖",        50, ""),
    ("31", "波霸奶茶",       "大杯 半糖去冰",      60, ""),
    ("32", "四季春+珍波椰",  "大杯 半糖少冰",      50, ""),
    ("34", "四季春珍波椰",   "大杯 去冰 微糖",     50, ""),
    ("35", "波霸奶茶",       "加珍珠加椰果 去冰微糖", 70, ""),
    ("36", "波霸奶茶",       "加珍珠加椰果 去冰微糖", 70, ""),
    ("家豪", "四季春珍波椰", "去冰無糖",            50, ""),
    ("品誼", "四季春珍波椰", "去冰微糖",            50, ""),
]

# 統計同品項
from collections import Counter
item_count = Counter()
item_revenue = Counter()
for _, item, _, price, _ in orders:
    item_count[item] += 1
    item_revenue[item] += price

# --- 寫 Excel ---
wb = openpyxl.Workbook()

# === Sheet 1: 訂購明細 ===
ws = wb.active
ws.title = "訂購明細"

headers = ["編號", "姓名/座號", "品項", "規格", "單價", "備註"]
ws.append(headers)

thin = Side(border_style="thin", color="888888")
border = Border(top=thin, left=thin, right=thin, bottom=thin)
for col in range(1, len(headers) + 1):
    c = ws.cell(row=1, column=col)
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor="4472C4")
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = border

total = 0
for code, item, spec, price, note in orders:
    ws.append([code, "", item, spec, price, note])
    total += price

# 合計列
ws.append(["", "", "", "合計", total, f"{len(orders)}杯 / 平均 {total/len(orders):.1f}元"])
for col in range(1, 7):
    c = ws.cell(row=ws.max_row, column=col)
    c.font = Font(bold=True)
    c.fill = PatternFill("solid", fgColor="FFE699")

# 欄寬
widths = [8, 12, 22, 30, 8, 20]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w

# 邊框
for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=6):
    for c in row:
        c.border = border

# === Sheet 2: 品項統計 ===
ws2 = wb.create_sheet("品項統計")
ws2.append(["品項", "杯數", "小計金額"])
for col in range(1, 4):
    c = ws2.cell(row=1, column=col)
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor="4472C4")
    c.alignment = Alignment(horizontal="center")
    c.border = border

for item, cnt in item_count.most_common():
    ws2.append([item, cnt, item_revenue[item]])

ws2.append(["合計", sum(item_count.values()), total])
for col in range(1, 4):
    c = ws2.cell(row=ws2.max_row, column=col)
    c.font = Font(bold=True)
    c.fill = PatternFill("solid", fgColor="FFE699")

for i, w in enumerate([25, 8, 12], 1):
    ws2.column_dimensions[get_column_letter(i)].width = w
for row in ws2.iter_rows(min_row=1, max_row=ws2.max_row, min_col=1, max_col=3):
    for c in row:
        c.border = border

# === Sheet 3: 未訂購名單 ===
ws3 = wb.create_sheet("未訂購名單")
all_codes = {f"{i:02d}" for i in range(1, 37)}
ordered_codes = {code for code, *_ in orders}
missing = sorted(all_codes - ordered_codes)
ws3.append(["座號"])
c = ws3.cell(row=1, column=1)
c.font = Font(bold=True, color="FFFFFF")
c.fill = PatternFill("solid", fgColor="C00000")
c.alignment = Alignment(horizontal="center")
for code in missing:
    ws3.append([code])
ws3.column_dimensions["A"].width = 12
for row in ws3.iter_rows(min_row=1, max_row=ws3.max_row, min_col=1, max_col=1):
    for c in row:
        c.border = border

# 標題資訊
ws.cell(row=1, column=1).comment = None
ws.title = f"111期末同樂會飲料單_{datetime.now().strftime('%Y%m%d')}"

wb.save(DST)
print(f"✅ 已輸出：{DST}")
print(f"   共 {len(orders)} 杯，總計 {total} 元")
print(f"   未訂購座號：{', '.join(missing)}")
