"""
補下載 TWSE 三大法人日買賣超（填補 2025-01-02 ~ 2026-04-23 缺口）
使用 TWSE T86 API：https://www.twse.com.tw/rwd/zh/fund/T86
格式與 TWSE_3INSTI.{date}.csv 完全相容，可直接覆蓋寫入。
"""
import urllib.request, time
from pathlib import Path
from datetime import datetime, timedelta
from calendar import monthrange

OUT_DIR = Path("C:/Users/Claw/Documents/StockInfos/三大法人買賣超日報")

# 缺口區間（封閉區間）
START_DATE = datetime(2025, 1, 2)
END_DATE   = datetime(2026, 4, 23)

def download_day(date_obj, retries=3):
    """下載單日 T86 法人資料，回傳 (success: bool, message: str)"""
    date_str = date_obj.strftime("%Y%m%d")
    url = (f"https://www.twse.com.tw/rwd/zh/fund/T86"
           f"?response=open_data&download=ALL&date={date_str}")
    for attempt in range(retries):
        try:
            # Use HTTPS directly (port 443) — avoids CDN redirect loop on port 80
            import http.client
            conn = http.client.HTTPSConnection("www.twse.com.tw", timeout=15)
            path_qs = f"/rwd/zh/fund/T86?response=open_data&download=ALL&date={date_str}"
            conn.request("GET", path_qs, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Accept": "*/*"
            })
            resp = conn.getresponse()
            status = resp.status
            raw = resp.read().decode("utf-8-sig", errors="replace")
            conn.close()

            # 307 = CDN redirect to same path; use urlopen once to get final body
            if status == 307:
                import urllib.request
                req = urllib.request.Request(
                    f"https://www.twse.com.tw{path_qs}",
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                )
                with urllib.request.urlopen(req, timeout=15) as r:
                    raw = r.read().decode("utf-8-sig", errors="replace")

            if "證券代號" not in raw and len(raw.strip()) < 100:
                return False, "empty/no-data"

            fpath = OUT_DIR / f"TWSE_3INSTI.{date_str}.csv"
            with open(fpath, "w", encoding="utf-8-sig") as f:
                f.write(raw)
            return True, "ok"

        except Exception as e:
            last_err = str(e)
            if attempt < retries - 1:
                time.sleep(0.5 * (attempt + 1))

    return False, last_err

def get_trading_days(start, end):
    """產生區間內所有平日（排除週末）"""
    days = []
    d = start
    while d <= end:
        if d.weekday() < 5:  # Mon-Fri
            days.append(d)
        d += timedelta(days=1)
    return days

if __name__ == "__main__":
    days = get_trading_days(START_DATE, END_DATE)
    print(f"待補交易日：{len(days)} 天")
    print(f"區間：{START_DATE.date()} ~ {END_DATE.date()}")

    total_ok, total_fail = 0, 0
    batch_ok, batch_fail = 0, 0
    last_pct = -1

    for i, d in enumerate(days):
        pct = (i + 1) * 100 // len(days)
        if pct // 10 > last_pct // 10:
            print(f"  進度 {pct:3d}% ...", flush=True)
            last_pct = pct

        ok, msg = download_day(d)
        if ok:
            total_ok += 1
            batch_ok += 1
        else:
            total_fail += 1
            batch_fail += 1
            if "empty" not in msg:
                print(f"  ⚠ {d.strftime('%Y%m%d')}: {msg}")

        time.sleep(0.25)  # 禮貌性限速

        # 每 500 筆報告進度
        if (i + 1) % 500 == 0:
            print(f"  >>> 已完成 {i+1}/{len(days)}，成功 {total_ok}，失敗 {total_fail}")

    print(f"\n✅ 完成！成功 {total_ok}/{len(days)}，失敗 {total_fail}（多為無交易假日）")
