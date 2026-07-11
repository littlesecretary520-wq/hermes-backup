def _draw_and_send_charts(picks: list):
    """Draw K-line charts and send to Telegram."""
    import yfinance as yf
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm

    fm.fontManager.addfont("C:/Windows/Fonts/msjhbd.ttc")
    plt.rcParams["font.family"] = "Microsoft JhengHei"
    plt.rcParams["axes.unicode_minus"] = False

    import csv as _csv
    _names = {}
    try:
        with open(STOCK_DIR / "StockMarketInfo.csv", encoding="utf-8-sig") as f:
            for row in _csv.DictReader(f):
                code = row.get("stock_id", "").strip()
                if code:
                    _names[code] = row.get("stock_name", "").strip()
    except Exception:
        pass

    def _sym(code):
        return code + ".TWO" if code in ["6823", "6785", "1595"] else code + ".TW"

    def _fetch(code, days=180):
        from datetime import datetime, timedelta
        sym = _sym(code)
        end = datetime.today()
        start = end - timedelta(days=days + 60)
        df = yf.download(sym, start=start.strftime("%Y-%m-%d"),
                        end=end.strftime("%Y-%m-%d"), progress=False)
        if df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()
        df["MA5"] = df["Close"].rolling(5).mean()
        df["MA20"] = df["Close"].rolling(20).mean()
        df["MA60"] = df["Close"].rolling(60).mean()
        return df.tail(days).copy()

    _data = {}
    for p in picks:
        code = p.get("code", "")
        name = _names.get(code) or p.get("name") or code
        df = _fetch(code)
        if df is not None and len(df) >= 60:
            _data[code] = (name, df)
            print(f"  [chart] {code} {name} ok")
        else:
            print(f"  [chart] {code} skipped (insufficient data)")

    if not _data:
        print("No data for charts")
        return

    BG = "#111111"
    AXBG = "#1a1a1a"
    GRID = "#333333"
    TEXT = "#e0e0e0"
    COLORS = {"up": "#e74c3c", "down": "#27ae60",
               "ma5": "#ff6b6b", "ma20": "#4dabf7", "ma60": "#69db7c"}

    n = len(_data)
    fig, axes = plt.subplots(n, 1, figsize=(16, 3.5 * n), squeeze=False)
    fig.patch.set_facecolor(BG)
    fig.suptitle("Individual Stock Charts - MA5/20/60 (180d)",
                 fontsize=16, fontweight="bold", y=1.0, color=TEXT)

    for idx, (code, (name, df)) in enumerate(_data.items()):
        ax = axes[idx][0]
        ax.set_facecolor(AXBG)
        for spine in ax.spines.values():
            spine.set_color(GRID)

        for i, (_, row) in enumerate(df.iterrows()):
            o = float(row["Open"].item())
            h = float(row["High"].item())
            l = float(row["Low"].item())
            c = float(row["Close"].item())
            color = COLORS["up"] if c >= o else COLORS["down"]
            ax.plot([i, i], [l, h], color=color, linewidth=0.7)
            bottom = min(o, c)
            height = max(abs(c - o), 0.001)
            ax.add_patch(plt.Rectangle((i - 0.3, bottom), 0.6, height,
                                       facecolor=color, edgecolor=color, linewidth=0.4))

        ax.plot(range(len(df)), df["MA5"],  color=COLORS["ma5"],  linewidth=1.3, label="MA5")
        ax.plot(range(len(df)), df["MA20"], color=COLORS["ma20"], linewidth=1.3, label="MA20")
        ax.plot(range(len(df)), df["MA60"], color=COLORS["ma60"], linewidth=1.3, label="MA60")

        lc = float(df["Close"].iloc[-1].item())
        l5  = float(df["MA5"].iloc[-1].item())
        l20 = float(df["MA20"].iloc[-1].item())
        l60 = float(df["MA60"].iloc[-1].item())
        ax.set_title(f"{code} {name}  Close:{lc:,.0f}  MA5:{l5:,.0f}  MA20:{l20:,.0f}  MA60:{l60:,.0f}",
                     fontsize=12, fontweight="bold", pad=5, loc="left", color=TEXT)
        ax.legend(loc="upper right", fontsize=8, framealpha=0.7,
                  facecolor=AXBG, labelcolor=TEXT)
        ax.grid(True, alpha=0.3, linestyle="--", color=GRID)
        ax.tick_params(colors=TEXT, labelcolor=TEXT)
        ax.set_xlim(-1, len(df))
        ax.set_ylabel("")
        ticks = list(range(0, len(df), 20))
        ax.set_xticks(ticks)
        ax.set_xticklabels([df.index[i].strftime("%m/%d") for i in ticks],
                           rotation=45, fontsize=8, color=TEXT)

    plt.subplots_adjust(left=0.06, right=0.94, top=0.95, bottom=0.05)
    chart_path = HERMES_ROOT / "profiles/bigdataanalyst/charts_09_stocks_180d.png"
    chart_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(chart_path, dpi=130, bbox_inches="tight", facecolor=BG)
    plt.close()
    print(f"  [chart] Saved: {chart_path}")

    try:
        from config import TELEGRAM_BOT_TOKEN, TELEGRAM_USER_ID
        import urllib.request as _urllib
        import json as _json

        url = "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendPhoto"
        with open(chart_path, "rb") as img:
            img_data = img.read()

        import uuid as _uuid
        boundary = _uuid.uuid4().hex
        bp = "--" + boundary
        CRLF = "\r\n"
        header = (bp + CRLF
                  + "Content-Disposition: form-data; name=\"chat_id\"" + CRLF + CRLF)
        footer = CRLF + bp + "--" + CRLF
        body = (header.encode()
                + str(TELEGRAM_USER_ID).encode()
                + (CRLF + bp + CRLF).encode()
                + ("Content-Disposition: form-data; name=\"photo\"; filename=\"" + chart_path.name + "\"" + CRLF).encode()
                + ("Content-Type: image/png" + CRLF + CRLF).encode()
                + img_data
                + footer.encode())

        req = _urllib.Request(url, data=body,
                              headers={"Content-Type": "multipart/form-data; boundary=" + boundary},
                              method="POST")
        with _urllib.urlopen(req, timeout=60) as resp:
            result = _json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                print("  [chart] Telegram photo sent ok")
            else:
                print(f"  [chart] Telegram error: {result}")
    except Exception as e:
        print(f"  [chart] Send failed: {e}")
