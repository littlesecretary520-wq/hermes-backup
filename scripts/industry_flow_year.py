"""
產業資金流向年度趨勢圖
===========================
讀取 TWSE 三大法人日買賣超 CSV（2024-07 起），依 StockMarketInfo.csv 的產業別
分組，彙總「外陸資」「投信」「自營商」三條線的淨買超，畫成年度折線圖。

 TWSE CSV 目錄：C:/Users/Claw/Documents/StockInfos/三大法人買賣超日報/
"""
import csv, io, re, warnings
from pathlib import Path
from datetime import datetime
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.dates as mdates
from matplotlib import rcParams
rcParams["font.sans-serif"] = ["Microsoft JhengHei", "DejaVu Sans"]
rcParams["axes.unicode_minus"] = False

warnings.filterwarnings("ignore")

# ── 路徑 ──────────────────────────────────────────────────────────
DATA_DIR = Path(r"C:\Users\Claw\Documents\StockInfos\三大法人買賣超日報")
OUT_DIR  = Path(r"C:\Users\Claw\Documents\HermesSync\industry_charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ── 載入個股→產業對照表 ──────────────────────────────────────────
def load_industry_map():
    smi = pd.read_csv(
        r"C:\Users\Claw\Documents\StockInfos\StockMarketInfo.csv",
        encoding="utf-8-sig",
        dtype={"stock_id": str},
    )
    # 過濾有產業的上市股票（排除 ETF/全部）
    smi = smi.dropna(subset=["industry_category"])
    smi = smi[smi["exchange"].isin(["TWSE", "TPES", "OTC"])]
    # stock_id 補齊 4 碼
    smi["code4"] = smi["stock_id"].str.zfill(4)
    return smi[["code4", "industry_category"]].drop_duplicates("code4")

INDUSTRY_MAP = load_industry_map()
print(f"✅ 產業對照表：{len(INDUSTRY_MAP)} 檔")

# ── 解析 TWSE 日 CSV ─────────────────────────────────────────────
def parse_twse_day(fpath):
    """
    解析 TWSE_3INSTI.{date}.csv，回傳 DataFrame（向量化版）
    """
    with open(fpath, encoding="utf-8-sig") as fh:
        raw_lines = fh.readlines()

    if not raw_lines:
        return pd.DataFrame()

    # 找到 header 行
    header_idx = None
    for i, l in enumerate(raw_lines):
        if "證券代號" in l:
            header_idx = i
            break
    if header_idx is None:
        return pd.DataFrame()

    data_text = "".join(raw_lines[header_idx:])
    try:
        df = pd.read_csv(io.StringIO(data_text), on_bad_lines="skip")
    except Exception:
        return pd.DataFrame()

    if df.empty or "證券代號" not in df.columns:
        return pd.DataFrame()

    df = df.dropna(subset=["證券代號"])
    if df.empty:
        return pd.DataFrame()

    # 向量化清理代號
    codes = (
        df["證券代號"].astype(str)
        .str.replace(r'="?([^"]+)"?', r'\1', regex=True)
        .str.strip()
        .str.lstrip('=')
        .str.strip('"')
        .str.zfill(4)
    )
    # 只留 4-6 碼數字
    mask = codes.str.match(r'^\d{4,6}$', na=False)
    df = df[mask]
    codes = codes[mask]

    if df.empty:
        return pd.DataFrame()

    date_str = fpath.stem.replace("TWSE_3INSTI.", "")

    # 向量化數值轉換
    def to_num_series(col):
        return (
            col.astype(str)
            .str.replace(",", "", regex=False)
            .str.strip()
            .replace(["", "-", "NA", "N/A"], 0.0)
            .pipe(lambda s: pd.to_numeric(s, errors="coerce"))
            .fillna(0.0)
        )

    # 找正確欄位（精確匹配，避免「不含外援自營商」被錯誤排除）
    # 外陸資：「外陸資」in c AND "買賣超" in c AND 包含"不含"（表示口徑統一）
    # 投信/自營商：直接 exact match
    foreign_col = next((c for c in df.columns
                        if "外陸資" in c and "買賣超" in c and "不含" in c), None)
    trust_col   = next((c for c in df.columns if c == "投信買賣超股數"), None)
    dealer_col  = next((c for c in df.columns if c == "自營商買賣超股數"), None)

    result = pd.DataFrame({
        "date":        date_str,
        "code":        codes.values,
        "foreign_net": to_num_series(df[foreign_col]) if foreign_col else 0.0,
        "trust_net":   to_num_series(df[trust_col])  if trust_col  else 0.0,
        "dealer_net":  to_num_series(df[dealer_col]) if dealer_col else 0.0,
    })
    return result

# ── 批次讀取所有 TWSE CSV（由新到舊）───────────────────────────
csv_files = sorted(DATA_DIR.glob("TWSE_3INSTI.*.csv"), reverse=True)
print(f"找到 {len(csv_files)} 個 TWSE 法人日檔案")

# 只取近 260 個交易日（約一年）
csv_files = csv_files[:260]
print(f"使用最近 {len(csv_files)} 個交易日（{csv_files[-1].stem} ~ {csv_files[0].stem}）")

all_daily = []
for f in csv_files:
    df_day = parse_twse_day(f)
    if not df_day.empty:
        all_daily.append(df_day)

if not all_daily:
    raise RuntimeError("❌ 無法讀取任何 TWSE CSV")
print(f"✅ 成功解析 {len(all_daily)} 個交易日")

# 合併 + 對齊日期格式
raw = pd.concat(all_daily, ignore_index=True)
raw["date"] = pd.to_datetime(raw["date"], format="%Y%m%d", errors="coerce")
raw = raw.dropna(subset=["date"])
raw = raw.sort_values("date")

# ── 與產業對照表合併 ─────────────────────────────────────────────
raw["code4"] = raw["code"]
raw = raw.merge(INDUSTRY_MAP, on="code4", how="inner")
print(f"與產業對照表匹配後：{len(raw)} 筆（{raw['date'].dt.date.nunique()} 個交易日）")

# ── 按「日期 × 產業」分組，彙總三大法人 ─────────────────────────
INDUSTRY_COLS = {
    "foreign_net": "外陸資(億)",
    "trust_net":   "投信(億)",
    "dealer_net":  "自營商(億)",
}

grp = raw.groupby(["date", "industry_category"])[list(INDUSTRY_COLS.keys())].sum()
grp = grp / 1e8  # 轉為億股
grp = grp.reset_index()
grp.columns = ["date", "industry_category", "外陸資(億)", "投信(億)", "自營商(億)"]

# 排除樣本數太少的產業（每日期錄筆數 < 3）
count_per_day = raw.groupby(["date", "industry_category"]).size().reset_index(name="n")
valid_industries = count_per_day[count_per_day["n"] >= 3]["industry_category"].unique()
grp = grp[grp["industry_category"].isin(valid_industries)]
print(f"有效產業數：{len(valid_industries)} 個")

# ── 繪圖：每個產業一張圖，三條折線（外陸資/投信/自營商）────────
INDUSTRIES = sorted(grp["industry_category"].unique())
N = len(INDUSTRIES)

# grp 已被命名為「外陸資(億)」等，直接用新欄位名
PLOT_COLS = [
    ("外陸資(億)", "外陸資"),
    ("投信(億)",   "投信"),
    ("自營商(億)", "自營商"),
]

print(f"\n開始繪製 {N} 張產業圖...")

# 全市場總體趨勢（所有產業合計）
fig_all, ax_all = plt.subplots(figsize=(14, 5))
for col, label in PLOT_COLS:
    total = grp.groupby("date")[col].sum()
    ax_all.plot(total.index, total.values, label=label, linewidth=1.2)
ax_all.set_title("台股全體上市股：三大法人淨買超年度趨勢（億股）", fontsize=13, fontweight="bold")
ax_all.set_xlabel("")
ax_all.set_ylabel("億股")
ax_all.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
ax_all.xaxis.set_major_locator(mdates.MonthLocator())
plt.xticks(rotation=45)
ax_all.legend()
ax_all.grid(alpha=0.25)
fig_all.tight_layout()
all_path = OUT_DIR / "industry_overview.png"
fig_all.savefig(all_path, dpi=120, bbox_inches="tight")
plt.close(fig_all)
print(f"✅ 總圖已儲存：{all_path.name}")

# 各產業分圖
saved = []
for ind in INDUSTRIES:
    sub = grp[grp["industry_category"] == ind].sort_values("date")
    if len(sub) < 10:
        continue

    fig, ax = plt.subplots(figsize=(12, 4.5))
    for col, label in PLOT_COLS:
        ax.plot(sub["date"], sub[col], label=label, linewidth=1.1, alpha=0.85)

    ax.axhline(0, color="gray", linewidth=0.8, linestyle="--")
    ax.set_title(f"【{ind}】三大法人淨買超趨勢（億股）", fontsize=11, fontweight="bold")
    ax.set_xlabel("")
    ax.set_ylabel("億股")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    plt.xticks(rotation=45)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.2)

    fig.tight_layout()
    fname = f"industry_{ind.replace(' ', '_').replace('/', '_')}.png"
    fpath = OUT_DIR / fname
    fig.savefig(fpath, dpi=100, bbox_inches="tight")
    plt.close(fig)
    saved.append((ind, fpath.name))
    print(f"  {'✅' if fpath.exists() else '❌'} {ind}")

print(f"\n✅ 產業圖完成：{len(saved)} 張")
print(f"📁 輸出目錄：{OUT_DIR}")

# ── 輸出各產業年度累計淨買超排名 ────────────────────────────────
summary = grp.groupby("industry_category")[["外陸資(億)","投信(億)","自營商(億)"]].sum()
summary = summary.sort_values("外陸資(億)", ascending=False)
summary_path = OUT_DIR / "industry_yearly_summary.csv"
summary.to_csv(summary_path, encoding="utf-8-sig")
print(f"\n📊 年度累計排名（外陸資）：")
print(summary["外陸資(億)"].head(15).to_string())
print(f"\n✅ 排名已寫出：{summary_path.name}")
