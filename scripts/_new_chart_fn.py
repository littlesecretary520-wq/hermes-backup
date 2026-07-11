def _draw_and_send_charts(picks: list):
    """Draw K-line charts from local history JSON and send to Telegram."""
    import pandas as pd
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm
    from pathlib import Path

    fm.fontManager.addfont("C:/Windows/Fonts/msjhbd.ttc")
    plt.rcParams["font.family"] = "Microsoft JhengHei"
    plt.rcParams["axes.unicode_minus"] = False

    # Local history path
    HISTORY_DIR = Path("C:/Users/Claw/Documents/StockInfos/backtest/history")

    # Build code -> name map from TWSE CSV
    import csv as _csv
    _names = {}
    try:
        twse_files = sorted(Path("C:/Users/Claw/Documents/StockInfos").glob("TWSE_MI_INDEX.2026*.csv"))
        if twse_files:
            with open(twse_files[-1], encoding="utf-8-sig") as f:
                for row in _csv.DictReader(f):
                    code = row.get("stock_id", "").strip()
                    if code:
                        _names[code] = row.get("stock_name", "").strip()
    except Exception:
        pass

    def _load_history(code: str, days: int = 180) -> pd.DataFrame | None:
        hist_file = HISTORY_DIR / f"{code}.json"
        if not hist_file.exists():
            return None
        with open(hist_file) as f:
            raw = json.load(f)
        if not raw:
            return None
        df = pd.DataFrame(raw)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").tail(days).reset_index(drop=True)
        df["MA5"]  = df["close"].rolling(5).mean()
        df["MA20"] = df["close"].rolling(20).mean()
        df["MA60"] = df["close"].rolling(60).mean()
        return df

    import json as _json

    _data = {}
    for p in picks:
        code = p.get("code", "")
        name = _names.get(code) or p.get("name") or code
        df = _load_history(code, days=180)
        if df is not None and len(df) >= 60:
            _data[code] = (name, df)
            print(f"  [chart] {code} {name} ok ({len(df)} days)")
        else:
            print(f"  [chart] {code} skipped (insufficient data)")

    if not _data:
        print("No data for charts")
        return

    BG    = "#111111"
    AXBG  = "#1a1a1a"
    GRID  = "#333333"
    TEXT  = "#e0e0e0"
    COLORS = {
        "up":   "#e74c3c",
        "down": "#27ae60",
        "ma5":  "#ff6b6b",
        "ma20": "#4dabf7",
        "ma60": "#69db7c",
    }

    from matplotlib.gridspec import GridSpec

    n = len(_data)
    fig = plt.figure(figsize=(16, 4.0 * n), facecolor=BG)

    # n stocks × 2 rows each (price 3x, vol 1x), share x within each pair
    gs = GridSpec(
        n * 2, 1,
        figure=fig,
        height_ratios=[3, 1] * n,
        hspace=0.05,
    )
    fig.suptitle(
        "個股技術線圖  MA5 / MA20 / MA60（近180日）",
        fontsize=16, fontweight="bold", y=0.995, color=TEXT,
        fontfamily="Microsoft JhengHei",
    )

    for idx, (code, (name, df)) in enumerate(_data.items()):
        ax_price = fig.add_subplot(gs[idx * 2])
        ax_vol   = fig.add_subplot(gs[idx * 2 + 1], sharex=ax_price)

        # ── Volume (drawn first = behind) ────────────────────────────────
        ax_vol.set_facecolor(AXBG)
        for spine in ax_vol.spines.values():
            spine.set_color(GRID)
        ax_vol.tick_params(labelcolor=TEXT, colors=TEXT, labelsize=7)
        ax_vol.set_xlim(-1, len(df))
        ax_vol.set_xticks([])
        ax_vol.set_yticks([])
        for spine in ax_vol.spines.values():
            spine.set_color(GRID)

        max_vol = df["volume"].max()
        min_vol = df["volume"].min()
        norm_vol = plt.Normalize(min_vol, max_vol)
        vol_colors = [plt.cm.Blues(0.30 + 0.70 * (1 - norm_vol(v))) for v in df["volume"]]

        ax_vol.set_ylim(0, max_vol * 1.05)
        ax_vol.set_xlim(-0.6, len(df) - 0.4)
        ax_vol.spines["top"].set_visible(False)
        ax_vol.spines["right"].set_visible(False)
        ax_vol.spines["left"].set_visible(False)
        ax_vol.tick_params(bottom=False, labelbottom=False, left=False, labelleft=False)
        x_pos = np.arange(len(df))
        ax_vol.bar(
            x_pos, df["volume"].values,
            color=vol_colors, width=0.7, linewidth=0,
            align="center", zorder=1,
        )

        # ── Price axis (on top of volume) ────────────────────────────────
        ax_price.set_facecolor(AXBG)
        for spine in ax_price.spines.values():
            spine.set_color(GRID)
        ax_price.tick_params(labelcolor=TEXT, colors=TEXT, labelsize=8)
        ax_price.set_xlim(-1, len(df))
        ax_price.set_xticks(list(range(0, len(df), 20)))
        ax_price.set_xticklabels([])
        ax_price.set_ylabel("")

        lc  = df["close"].iloc[-1]
        l5  = df["MA5"].iloc[-1]
        l20 = df["MA20"].iloc[-1]
        l60 = df["MA60"].iloc[-1]
        # Title top-right
        ax_price.set_title(
            f"{code} {name}  Close:{lc:,.0f}  MA5:{l5:,.0f}  MA20:{l20:,.0f}  MA60:{l60:,.0f}",
            fontsize=12, fontweight="bold", pad=30, loc="right", color=TEXT,
            fontfamily="Microsoft JhengHei",
        )
        # K-candle on top of volume
        for i, row in df.iterrows():
            o, h, l, c = row["open"], row["high"], row["low"], row["close"]
            color = COLORS["up"] if c >= o else COLORS["down"]
            ax_price.plot([i, i], [l, h], color=color, linewidth=0.8, zorder=2)
            bottom = min(o, c)
            height = max(abs(c - o), 0.001)
            ax_price.add_patch(plt.Rectangle(
                (i - 0.35, bottom), 0.7, height,
                facecolor=color, edgecolor=color, linewidth=0.4, zorder=2,
            ))
        ax_price.plot(df.index, df["MA5"],  color=COLORS["ma5"],  linewidth=1.2, label="MA5",  zorder=3)
        ax_price.plot(df.index, df["MA20"], color=COLORS["ma20"], linewidth=1.2, label="MA20", zorder=3)
        ax_price.plot(df.index, df["MA60"], color=COLORS["ma60"], linewidth=1.2, label="MA60", zorder=3)
        # Price axis on the right
        ax_price.yaxis.set_ticks_position("right")
        ax_price.yaxis.set_label_position("right")
        ax_price.legend(loc="upper left", fontsize=8, framealpha=0.6,
                        facecolor=AXBG, labelcolor=TEXT, edgecolor=GRID)
        ax_price.grid(True, alpha=0.25, linestyle="--", color=GRID)

    fig.subplots_adjust(left=0.06, right=0.94, top=0.93, bottom=0.03)
    chart_path = Path("C:/Users/Claw/AppData/Local/hermes/profiles/bigdataanalyst/charts_09_stocks_180d.png")
    chart_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(chart_path, dpi=130, facecolor=BG)
    plt.close()
    print(f"  [chart] Saved: {chart_path}")

    # ── Send to Telegram ──────────────────────────────────────────────
    try:
        from config import TELEGRAM_BOT_TOKEN, TELEGRAM_USER_ID
        import urllib.request as _urllib
        import uuid as _uuid

        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
        with open(chart_path, "rb") as img:
            img_data = img.read()

        boundary = _uuid.uuid4().hex
        bp = "--" + boundary
        CRLF = "\r\n"
        parts = (
            f"{bp}{CRLF}"
            f'Content-Disposition: form-data; name="chat_id"{CRLF}{CRLF}'
            f"{TELEGRAM_USER_ID}{CRLF}"
            f"{bp}{CRLF}"
            f'Content-Disposition: form-data; name="photo"; filename="{chart_path.name}"{CRLF}'
            f"Content-Type: image/png{CRLF}{CRLF}"
        ).encode()
        body = parts + img_data + f"{CRLF}{bp}--{CRLF}".encode()

        req = _urllib.Request(
            url, data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with _urllib.urlopen(req, timeout=60) as resp:
            result = _json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                print("  [chart] Telegram photo sent ok")
            else:
                print(f"  [chart] Telegram error: {result}")
    except Exception as e:
        print(f"  [chart] Send failed: {e}")
