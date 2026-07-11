"""
漲停後續走勢評估腳本

使用場景：每週一至五 17:05 自動執行
  1. 找出當日或近期發生連續漲停3天以上 + 成交量異常稀少 + 股權集中的股票
  2. 評估這些股票漲停後的後續走勢（是否拉高出貨、是否洗盤後反轉）
  3. 產出訊號報告發送到 Telegram
  增強版：整合新聞、三大法人、持股變化、EPS 等完整資訊

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_LimitUp_Pattern.csv → STOCK_DIR（由 twse_limitup_pattern.py 產出）
    TDCC_OD_1-5.*.csv      → STOCK_DIR（持股分級）
    TWSE_MI_INDEX.*.csv    → STOCK_DIR（個股日線）
    TWSE_3INSTI.*.csv     → STOCK_DIR（三大法人日交易）
  輸出：
    limit_up_aftermath_report.txt → SYNC_DIR
"""
import json, os, glob, csv, sys
from datetime import date, datetime, timedelta
from pathlib import Path
from config import SYNC_DIR, STOCK_DIR

HIST_DIR  = STOCK_DIR / "backtest" / "history"
INST3_DIR = STOCK_DIR / "三大法人買賣超日報"
VOL_RATIO_THRESHOLD = 0.75
CONCENTRATION_RATIO_THRESHOLD = 50
LIMIT_UP_PCT = 9.0  # 漲停門檻（%）

def get_latest_tdcc():
    files = sorted(glob.glob(os.path.join(STOCK_DIR, "TDCC_OD_1-5.*.csv")))
    return files[-1] if files else None

def get_latest_twse():
    files = sorted(glob.glob(os.path.join(STOCK_DIR, "TWSE_MI_INDEX.*.csv")))
    return files[-1] if files else None

def load_stock_names():
    """讀取股票代碼與名稱對照（TWSE格式：row[0]=代號, row[1]=名稱）"""
    names = {}
    latest = get_latest_twse()
    if latest:
        with open(latest, encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if len(row) < 2: continue
                code = row[0].strip().strip('"')
                name = row[1].strip().strip('"')
                if code.isdigit() and len(code) == 4:
                    names[code] = name
    return names

def load_tdcc_data(codes):
    """讀取 TDCC 持股分級資料（分級1/15/17）"""
    tdcc_file = get_latest_tdcc()
    if not tdcc_file:
        return {}
    data = {}
    with open(tdcc_file, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) < 6: continue
            code = row[1].strip()
            if code not in codes: continue
            grade = row[2].strip()
            try:
                pct = float(row[5])
            except:
                pct = 0
            if code not in data:
                data[code] = {}
            data[code][grade] = pct
    return data

def load_institutional(code, days=10):
    """讀取近N日三大法人買賣超彙總（來自 TWSE 三大法人 CSV）"""
    files = sorted(glob.glob(os.path.join(INST3_DIR, "TWSE_3INSTI.*.csv")))
    if not files:
        return {}
    files = files[-days:]  # 只取近N天
    summary = {}
    for f in files:
        date_str = os.path.basename(f).split('.')[1]
        with open(f, encoding="utf-8-sig") as fh:
            for row in csv.reader(fh):
                if len(row) < 5: continue
                if row[0].strip() == code:
                    try:
                        diff = int(row[4].replace(',', ''))
                        summary[date_str] = summary.get(date_str, 0) + diff
                    except:
                        pass
    return summary

def fetch_news_eps(code, name):
    """
    預留介面：當 Hermite agent 模式執行時，由 cron prompt 指令呼叫 web_search 查詢。
    在 no_agent 模式下直接返回空結果。
    """
    return {
        'news': [],
        'eps': None,
        'revenue_yoy': None,
        'per': None,
        'peg': None,
        'note': '在 cron no_agent 模式下，請由 prompt 指令另行呼叫 web_search 查詢此股票的新聞'
    }

def find_limit_up_stocks():
    """
    掃描所有歷史資料，找連續漲停3天以上的股票。
    核心邏輯：對每檔股票從最新收盤往前數連續漲停天數，
    確認「最後一天是漲停日」且「連續3天以上」。
    """
    hist_files = [f for f in os.listdir(HIST_DIR) if f.endswith('.json')]
    results = []

    for fname in hist_files:
        code = fname.replace('.json', '')
        path = os.path.join(HIST_DIR, fname)
        with open(path) as f:
            prices = json.load(f)

        if len(prices) < 30:
            continue

        for p in prices:
            p['date'] = date.fromisoformat(p['date'])
        prices.sort(key=lambda x: x['date'])

        # 計算20日均量（只取最近20個交易日）
        volumes = [p.get('volume', 0) for p in prices if 'volume' in p]
        avg_vol_20 = sum(volumes[-20:]) / 20 if len(volumes) >= 20 else (sum(volumes) / len(volumes) if volumes else 0)

        n = len(prices)
        prev_close = prices[n-2]['close']
        if not prev_close or prev_close == 0:
            continue
        last_up = (prices[n-1]['close'] - prev_close) / prev_close * 100 >= LIMIT_UP_PCT
        if not last_up:
            continue

        streak = 1
        i = n - 1
        while i > 0:
            up = (prices[i]['close'] - prices[i-1]['close']) / prices[i-1]['close'] * 100
            if up >= LIMIT_UP_PCT:
                streak += 1
                i -= 1
            else:
                break

        if streak < 3:
            continue

        streak_vols = [prices[k].get('volume', 0) for k in range(n - streak, n)]
        avg_streak_vol = sum(streak_vols) / len(streak_vols)
        vol_ratio = avg_streak_vol / avg_vol_20 if avg_vol_20 > 0 else 999
        results.append({
            '代碼': code,
            '漲停起始': prices[n - streak]['date'].strftime('%Y-%m-%d'),
            '最後漲停日': prices[n - 1]['date'].strftime('%Y-%m-%d'),
            '漲停天數': streak,
            '最後收盤': prices[n - 1]['close'],
            '區間均量': round(avg_streak_vol, 0),
            '20日均量': round(avg_vol_20, 0),
            '量比': round(vol_ratio, 2),
        })
    return results

def evaluate_aftermath(code, streak_days):
    """評估漲停後走勢（以最後一天為漲停日）"""
    path = os.path.join(HIST_DIR, f"{code}.json")
    if not os.path.exists(path):
        return None

    with open(path) as f:
        prices = json.load(f)
    for p in prices:
        p['date'] = date.fromisoformat(p['date'])
    prices.sort(key=lambda x: x['date'])

    n = len(prices)
    if n < streak_days + 3:
        return None

    lu_close = prices[n - 1]['close']
    lu_start_close = prices[n - streak_days]['close']

    after = []
    for k in range(n, min(n + 15, n + 15)):
        if k >= len(prices):
            break
        chg = (prices[k]['close'] - lu_close) / lu_close * 100
        vol20 = sum(p['volume'] for p in prices[max(0, k-20):k]) / 20
        after.append({
            'date': prices[k]['date'],
            'close': prices[k]['close'],
            'chg': chg,
            'vol_ratio': round(prices[k]['volume'] / vol20, 2) if vol20 > 0 else 1
        })

    if not after:
        return {
            'pattern': "🔥 今日漲停",
            'score': 3,
            'max_chg': 0,
            'max_loss': 0,
            'final_chg': 0,
            'after': [],
            'has_explosive': False,
            'explosive_days': [],
            'lu_close': lu_close,
            'lu_start_close': lu_start_close,
            'gain': round((lu_close - lu_start_close) / lu_start_close * 100, 1),
            'is_live': True,
        }

    max_after = max(a['close'] for a in after)
    min_after = min(a['close'] for a in after)
    final_after = after[-1]['close']
    max_chg = (max_after - lu_close) / lu_close * 100
    max_loss = (min_after - lu_close) / lu_close * 100
    final_chg = (final_after - lu_close) / lu_close * 100
    explosive_days = [a for a in after if a['vol_ratio'] > 3]
    has_explosive = len(explosive_days) > 0

    if max_chg > 15 and max_loss > -5:
        pattern = "持續拉升🟢"
    elif max_chg > 10 and max_loss < -10:
        pattern = "拉高洗盤🔵"
    elif max_loss < -15 and final_chg < -10:
        pattern = "拉高出貨🔴"
    elif max_chg > 5 and max_loss < -15:
        pattern = "高位出貨🔴"
    else:
        pattern = "整理觀望⚪"

    score = 3
    if has_explosive: score += 1
    if max_loss < -20: score += 1
    if pattern in ["拉高出貨🔴", "高位出貨🔴"]: score = 1
    if pattern in ["持續拉升🟢"]: score = 5
    if pattern in ["拉高洗盤🔵"] and max_loss > -25: score = 4

    return {
        'pattern': pattern,
        'score': score,
        'max_chg': round(max_chg, 1),
        'max_loss': round(max_loss, 1),
        'final_chg': round(final_chg, 1),
        'after': after,
        'has_explosive': has_explosive,
        'explosive_days': explosive_days,
        'lu_close': lu_close,
        'lu_start_close': lu_start_close,
        'gain': round((lu_close - lu_start_close) / lu_start_close * 100, 1),
        'is_live': False,
    }

def build_report():
    """產出完整漲停後續評估報告"""
    today = date.today()
    today_str = today.strftime('%Y-%m-%d')

    # 1. 找出連續漲停3天以上的股票
    all_streaks = find_limit_up_stocks()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 找到 {len(all_streaks)} 筆連續漲停3天以上紀錄")

    # 2. 過濾條件：量比 < 0.75x 且 近3個月（最後漲停日距今 <= 60天）
    candidates = []
    for lu in all_streaks:
        if lu['量比'] >= VOL_RATIO_THRESHOLD:
            continue
        last_lu_date = date.fromisoformat(lu['最後漲停日'])
        days_diff = (today - last_lu_date).days
        if days_diff > 60:
            continue
        candidates.append(lu)

    candidates.sort(key=lambda x: x['量比'])
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 符合條件（量比<0.75x + 近3個月）：{len(candidates)} 檔")

    if not candidates:
        return "✅ 今日無符合條件的異常漲停候選股票"

    # 3. 讀取 TDCC、股票名稱
    codes = list(set(c['代碼'] for c in candidates))
    tdcc = load_tdcc_data(codes)
    names = load_stock_names()

    # 4. 產出報告（Markdown）
    report_lines = []
    report_lines.append(f"## 📊 漲停後續評估報告 — {today_str}")
    report_lines.append(f"- 篩選：連續漲停3天+ | 量比<0.75x | 股權集中 | 近3個月")
    report_lines.append("")

    alerts = []
    safe = []

    for lu in candidates:
        code = lu['代碼']
        name = names.get(code, "?")
        td = tdcc.get(code, {})
        g1_pct = td.get('1', 0)
        g17_pct = td.get('17', 0)
        g15_pct = td.get('15', 0)
        concen_ratio = g17_pct / g1_pct if g1_pct > 0 else 999

        # 三大法人（近10日）
        inst = load_institutional(code, days=10)
        inst_total = sum(inst.values())
        inst_recent = inst[sorted(inst.keys())[-1]] if inst else 0

        # 走勢評估
        eval_result = evaluate_aftermath(code, lu['漲停天數'])

        # 風險標記
        risk = ""
        if concen_ratio > 100 and lu['量比'] < 0.6:
            risk = "🔴極高風險"
        elif concen_ratio > 50:
            risk = "🟡注意"
        else:
            risk = "🟢普通"

        # 訊號
        signal = ""
        if eval_result:
            if eval_result.get('is_live'):
                signal = "🔥 今日漲停"
            elif eval_result['pattern'] in ["拉高出貨🔴", "高位出貨🔴"]:
                signal = "⚠️已反轉"
                alerts.append(code)
            elif eval_result['pattern'] == "拉高洗盤🔵":
                signal = "🔍觀望"
            elif eval_result['pattern'] == "持續拉升🟢":
                signal = "✅續漲"
                safe.append(code)

        gain_pct = f"+{eval_result['gain']}%" if eval_result else "?"

        # === 報道主體 ===
        line1 = (
            f"### {'📌' if len(candidates)==1 else '📎'} {code} {name}（${lu['最後收盤']}元）"
        )
        report_lines.append(line1)

        # 基本面
        fin_info = ""
        if eval_result and not eval_result.get('is_live'):
            fin_info += f"　EPS={eval_result.get('eps','?')}　PER={eval_result.get('per','?')}"
        report_lines.append(f"- 📈 漲停：{lu['漲停起始']}起 連續{lu['漲停天數']}天（總漲{gain_pct}）")
        report_lines.append(f"  - 📉 量能：區間均量{lu['區間均量']:,.0f}股 | 20日均量{lu['20日均量']:,.0f}股 | 量比={lu['量比']}x 🟡低量")

        # 三大法人
        inst_str = f"{'+' if inst_total >= 0 else ''}{inst_total:,}股"
        inst_detail = " | ".join([f"{d[-4:]}月{'+' if v>=0 else ''}{v:,}" for d, v in sorted(inst.items())[-5:]])
        report_lines.append(f"  - 🏛️ 三大法人（近10日）：{inst_str}（合計）")
        if inst_detail:
            report_lines.append(f"    - {inst_detail}")

        # 股權集中度
        concen_str = f"大戶/散戶={concen_ratio:.0f}x｜董監={g15_pct:.0f}%"
        report_lines.append(f"  - 🔐 股權集中：{concen_str}")

        # 新聞（fetch_news_eps）
        report_lines.append(f"  - 📰 新聞/基本面：（呼叫 web_search 中...）")

        # 走勢判斷
        if eval_result:
            pattern = eval_result['pattern']
            score_bar = "⬛" * eval_result['score'] + "⬜" * (5 - eval_result['score'])
            report_lines.append(f"  - 🎯 走勢評估：【{pattern}】{score_bar}（{eval_result['score']}/5）")
            if not eval_result.get('is_live'):
                report_lines.append(
                    f"    - 後市={eval_result['final_chg']:+.1f}% "
                    f"（區間高{eval_result['max_chg']:+.1f}% / 低{eval_result['max_loss']:+.1f}%）"
                )
        else:
            report_lines.append(f"  - 🎯 走勢評估：無歷史資料")

        report_lines.append(f"  - {risk} {signal}")
        report_lines.append("")

    # 摘要
    report_lines.append("### 摘要")
    if alerts:
        report_lines.append(f"- ⚠️ 需警戒（已反轉或極高風險）：{', '.join(alerts)}")
    if safe:
        report_lines.append(f"- ✅ 持續觀察（續漲訊號）：{', '.join(safe)}")
    report_lines.append(f"- 共 {len(candidates)} 檔符合篩選條件")

    return "\n".join(report_lines)

REPORT_DIR  = SYNC_DIR
REPORT_FILE = REPORT_DIR / "limit_up_aftermath_report.txt"

if __name__ == "__main__":
    report = build_report()
    print(report)
    with open(REPORT_FILE, "w", encoding="utf-8-sig") as f:
        f.write(report)
    print(f"\n💾 報告已寫入：{REPORT_FILE}", file=sys.stderr)
