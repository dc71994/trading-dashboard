#!/usr/bin/env python3
"""Year-wise 50 SMA Reclaim Model Book Finder & Interactive Chart Book Generator.

Rules distilled from the Notion '50 Reclaim Model book' examples:
  1. Prior Power: Strong prior advance (>= +35%) above a rising 200 SMA & flat/rising 50 SMA.
  2. Controlled Reset: 8%-28% pullback over 10-90 bars dipping below the 50 SMA (HL / UC + vol dry-up).
  3. Trigger Bar: Strong upper-half green candle closing > 50 SMA + 10 EMA + 20 EMA,
     breaking the prior 5-day close pivot with volume/dry-up & turning-up RS.
  4. Model Book Ranking: Prioritizes setups with clean risk (PDL%) and strong follow-through.

Usage:
  python3 model_book_50_reclaim.py --year 2026
  python3 model_book_50_reclaim.py --year 2025 --min-ft 20
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OHLCV_LIVE_CACHE = os.path.join(BASE_DIR, "cache", "ohlcv_store.pkl")
MB_CACHE_FILE = os.path.join(BASE_DIR, "cache", "model_book_ohlcv.pkl")
INDUSTRY_MAP_FILE = os.path.join(BASE_DIR, "cache", "industry_map.csv")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

NOTION_BENCHMARK_NSE = [
    "APOLLOPIPE.NS",
    "CONFIPET.NS",
    "FINEORG.NS",
    "CDSL.NS",
    "DBL.NS",
    "GNA.NS",
    "HSCL.NS",
    "THYROCARE.NS",
    "MOTILALOFS.NS",
]


def load_universe_tickers() -> List[str]:
    """Load unique NSE tickers from live cache plus Notion calibration names."""
    tickers = set(NOTION_BENCHMARK_NSE)
    if os.path.exists(OHLCV_LIVE_CACHE):
        with open(OHLCV_LIVE_CACHE, "rb") as f:
            store = pickle.load(f)
        for k in store:
            if k != "__meta__" and k.endswith(".NS"):
                tickers.add(k)
    return sorted(tickers)


def load_industry_map() -> Dict[str, str]:
    """Load ticker -> industry label from cache/industry_map.csv if available."""
    if not os.path.exists(INDUSTRY_MAP_FILE):
        return {}
    try:
        df = pd.read_csv(INDUSTRY_MAP_FILE)
        return dict(zip(df["Ticker"], df["Industry"].fillna("Unknown")))
    except Exception:
        return {}


def fetch_or_load_history(
    tickers: List[str], start_date: str = "2019-01-01", force_refresh: bool = False
) -> Tuple[Dict[str, pd.DataFrame], pd.Series]:
    """Download multi-year daily OHLCV once and cache locally for fast year-wise scans."""
    if not force_refresh and os.path.exists(MB_CACHE_FILE):
        try:
            with open(MB_CACHE_FILE, "rb") as f:
                cached = pickle.load(f)
            if (
                isinstance(cached, dict)
                and "stocks" in cached
                and "nifty" in cached
                and cached.get("start_date") <= start_date
            ):
                print(
                    f"✓ Loaded multi-year cache ({len(cached['stocks'])} stocks, from {cached.get('start_date')})"
                )
                return cached["stocks"], cached["nifty"]
        except Exception:
            pass

    print(f"Downloading multi-year OHLCV ({start_date} -> today) for {len(tickers)} NSE stocks...")
    nifty_df = yf.download("^NSEI", start=start_date, progress=False, threads=False)
    if isinstance(nifty_df.columns, pd.MultiIndex):
        nifty_df.columns = [c[0] for c in nifty_df.columns]
    nifty_close = nifty_df["Close"].dropna().sort_index()

    stocks: Dict[str, pd.DataFrame] = {}
    batch_size = 150
    chunks = [tickers[i : i + batch_size] for i in range(0, len(tickers), batch_size)]

    for idx, chunk in enumerate(chunks, 1):
        try:
            raw = yf.download(
                " ".join(chunk),
                start=start_date,
                progress=False,
                threads=True,
                group_by="ticker",
            )
            if raw is None or raw.empty:
                continue
            for t in chunk:
                try:
                    sub = raw if len(chunk) == 1 else raw[t]
                    sub = sub[["Open", "High", "Low", "Close", "Volume"]].dropna(
                        subset=["Open", "High", "Low", "Close"]
                    )
                    sub = sub[sub["Close"] > 0].sort_index()
                    sub = sub[~sub.index.duplicated(keep="last")]
                    if len(sub) >= 120:
                        stocks[t] = sub
                except Exception:
                    continue
        except Exception as e:
            print(f"  Batch {idx}/{len(chunks)} error: {e}")
        print(f"  Batch {idx}/{len(chunks)} complete ({len(stocks)} loaded)")
        if idx < len(chunks):
            time.sleep(0.3)

    if len(stocks) > 0:
        os.makedirs(os.path.dirname(MB_CACHE_FILE), exist_ok=True)
        with open(MB_CACHE_FILE + ".tmp", "wb") as f:
            pickle.dump({"start_date": start_date, "stocks": stocks, "nifty": nifty_close}, f)
        os.replace(MB_CACHE_FILE + ".tmp", MB_CACHE_FILE)
        print(f"✓ Saved multi-year cache: {len(stocks)} stocks -> {MB_CACHE_FILE}")
    else:
        print("✗ Skipping cache save: 0 stocks downloaded.")
    return stocks, nifty_close


def scan_ticker_50_reclaims(
    ticker: str,
    df: pd.DataFrame,
    nifty_close: pd.Series,
    target_year: int,
    industry: str,
) -> List[dict]:
    """Detect textbook 50 Reclaim setups for a stock within target_year."""
    if len(df) < 230:
        return []

    close = df["Close"].to_numpy(dtype=float)
    open_ = df["Open"].to_numpy(dtype=float)
    high = df["High"].to_numpy(dtype=float)
    low = df["Low"].to_numpy(dtype=float)
    vol = df["Volume"].fillna(0).to_numpy(dtype=float)
    dates = df.index

    s_close = pd.Series(close, index=dates)
    ema10 = s_close.ewm(span=10, adjust=False).mean().to_numpy()
    ema20 = s_close.ewm(span=20, adjust=False).mean().to_numpy()
    sma50 = s_close.rolling(50).mean().to_numpy()
    sma200 = s_close.rolling(200).mean().to_numpy()
    vol_sma50 = pd.Series(vol).rolling(50).mean().to_numpy()
    turnover_20 = pd.Series(close * vol).rolling(20).mean().to_numpy() / 1e7
    rng_pct = (high - low) / np.maximum(close, 1e-6)

    nifty_aligned = nifty_close.reindex(dates).ffill().to_numpy(dtype=float)
    rs_line = np.where(nifty_aligned > 0, close / nifty_aligned, np.nan)
    rs_ma20 = pd.Series(rs_line).rolling(20).mean().to_numpy()

    year_mask = dates.year == target_year
    candidate_idxs = np.where(year_mask)[0]
    if len(candidate_idxs) == 0:
        return []

    hits: List[dict] = []
    last_signal_idx = -999
    n = len(df)

    for t in candidate_idxs:
        if t < 225 or (t - last_signal_idx) < 20:
            continue
        if np.isnan(sma200[t]) or np.isnan(sma50[t]) or np.isnan(vol_sma50[t]) or vol_sma50[t] <= 0:
            continue

        # Liquidity & price floor
        if close[t] < 40.0 or turnover_20[t] < 4.0:
            continue

        # 1. Rising 200 SMA & Flat/Rising 50 SMA cleanly above 200 SMA
        if sma200[t] < sma200[t - 20] * 0.998:
            continue
        if sma50[t] <= sma200[t] * 1.02 or sma50[t] < sma50[t - 20] * 0.99:
            continue

        # 2. Fresh 10 + 20 + 50 Reclaim with pinched MAs
        if close[t] <= sma50[t] or close[t] > sma50[t] * 1.075:
            continue
        if close[t] <= ema10[t] or close[t] <= ema20[t]:
            continue
        if close[t - 1] > sma50[t - 1] * 1.005:
            continue
        if close[t - 1] > sma50[t - 1] and close[t - 2] > sma50[t - 2]:
            continue
        pinch = max(abs(ema10[t - 1] / sma50[t - 1] - 1.0), abs(ema20[t - 1] / sma50[t - 1] - 1.0))
        if pinch > 0.065:
            continue

        # 3. Decisive reclaim candle + institutional volume (RVOL >= 1.25x)
        rng = high[t] - low[t]
        day_gain = (close[t] / close[t - 1] - 1.0) * 100.0
        close_pos = (close[t] - low[t]) / rng if rng > 0 else 0.0
        rvol = vol[t] / vol_sma50[t]
        if close[t] <= open_[t] or day_gain < 1.5 or close_pos < 0.58 or rvol < 1.25:
            continue

        # 4. Coherent Pullback Base strictly above rising 200 SMA
        win_start = max(0, t - 85)
        peak_slice = high[win_start : t - 10]
        if len(peak_slice) == 0:
            continue
        peak_idx = win_start + int(np.argmax(peak_slice))
        days_in_base = t - peak_idx
        if days_in_base < 14 or days_in_base > 85:
            continue

        peak_high = high[peak_idx]
        base_low = float(np.min(low[peak_idx:t]))
        if base_low <= sma200[t] * 1.015:
            continue
        base_dd = (peak_high - base_low) / peak_high * 100.0
        if base_dd < 8.5 or base_dd > 26.0:
            continue

        # 5. Clean Stage-2 Prior Impulse ("previous power" mostly above 50 SMA)
        prior_start = max(0, peak_idx - 125)
        prior_low = float(np.min(low[prior_start : peak_idx + 1]))
        prior_move = (peak_high - prior_low) / prior_low * 100.0
        if prior_move < 40.0:
            continue
        pr_start = max(50, peak_idx - 35)
        if float(np.mean(close[pr_start : peak_idx + 1] > sma50[pr_start : peak_idx + 1])) < 0.68:
            continue

        # 6. Meaningful reset below 50 + clear 7D pivot / upper-TL break or right-side contraction
        sub_start = max(peak_idx, t - 30)
        days_below_50 = int(np.sum(close[sub_start:t] < sma50[sub_start:t]))
        if days_below_50 < 4:
            continue
        if close[t] <= np.max(close[t - 7 : t]):
            continue
        tight_ok = float(np.mean(rng_pct[t - 5 : t])) <= float(np.mean(rng_pct[peak_idx:t])) * 1.15
        tl_ok = True
        if t - (peak_idx + 5) >= 5:
            mid_start = peak_idx + max(4, days_in_base // 3)
            best_slope = max((close[k] - close[peak_idx]) / (k - peak_idx) for k in range(mid_start, t - 1))
            if best_slope < 0:
                tl_val = close[peak_idx] + best_slope * (t - peak_idx)
                tl_ok = close[t] >= tl_val * 0.99
        if not (tl_ok or (tight_ok and close[t] > np.max(close[t - 10 : t]))):
            continue

        # Exclude circuit-locked / illiquid charts
        base_ranges = high[peak_idx : t + 1] - low[peak_idx : t + 1]
        locked_ratio = float(np.mean((base_ranges <= 1e-6) | (vol[peak_idx : t + 1] <= 0)))
        if locked_ratio > 0.10:
            continue

        # 7. Volume dry-up stat & RS Confirmation
        vol_dry_ratio = (
            float(np.min(pd.Series(vol[sub_start:t]).rolling(5).mean().dropna().min() / vol_sma50[t]))
            if (t - sub_start) >= 5
            else 1.0
        )

        rs_turning_up = (
            (not np.isnan(rs_ma20[t]) and rs_line[t] >= rs_ma20[t] * 0.995)
            or (rs_line[t] > rs_line[t - 5] * 1.015)
        )
        if not rs_turning_up:
            continue

        # 8. Post-Reclaim Follow-Through & Base Hold Check (no immediate base-low failure)
        fwd_end = min(n, t + 91)
        bars_after = fwd_end - (t + 1)
        if bars_after > 0:
            if float(np.min(low[t + 1 : min(n, t + 11)])) < base_low * 0.98:
                continue
            stop_bar = fwd_end
            consec_breaks = 0
            for f in range(t + 5, fwd_end):
                if close[f] < sma50[f] * 0.96:
                    consec_breaks += 1
                    if consec_breaks >= 2:
                        stop_bar = f + 1
                        break
                else:
                    consec_breaks = 0

            fwd_highs = high[t + 1 : stop_bar]
            max_idx_rel = int(np.argmax(fwd_highs))
            peak_fwd_price = float(fwd_highs[max_idx_rel])
            ft_gain = (peak_fwd_price / close[t] - 1.0) * 100.0
            ft_days = max_idx_rel + 1
            pdl_hit = bool(np.min(low[t + 1 : min(n, t + 6)]) < low[t])
            close_now_gain = (close[-1] / close[t] - 1.0) * 100.0
        else:
            ft_gain = 0.0
            ft_days = 0
            pdl_hit = False
            close_now_gain = 0.0

        risk_pdl = (close[t] - low[t]) / close[t] * 100.0
        mb_score = (
            min(ft_gain, 120.0) * 1.3
            + min(prior_move, 160.0) * 0.35
            + min(rvol, 4.0) * 10.0
            + (12.0 if not pdl_hit else 0.0)
            - base_dd * 0.4
        )

        hits.append(
            {
                "Ticker": ticker,
                "Symbol": ticker.replace(".NS", ""),
                "Industry": industry,
                "Reclaim_Date": dates[t].strftime("%Y-%m-%d"),
                "Month": dates[t].strftime("%Y-%m"),
                "Trigger_Close": round(float(close[t]), 2),
                "Day_Gain_Pct": round(float(day_gain), 2),
                "Reclaim_RVOL": round(float(rvol), 2),
                "Prior_Move_Pct": round(float(prior_move), 1),
                "Base_DD_Pct": round(float(base_dd), 1),
                "Days_In_Base": int(days_in_base),
                "Days_Below_50": int(days_below_50),
                "Vol_Dry_Ratio": round(float(vol_dry_ratio), 2),
                "Avg_Turnover_Cr": round(float(turnover_20[t]), 1),
                "Risk_PDL_Pct": round(float(risk_pdl), 2),
                "Bars_Since_Reclaim": int((n - 1) - t),
                "FT_Peak_Pct": round(float(ft_gain), 1),
                "FT_Days": int(ft_days),
                "PDL_Hit_5D": pdl_hit,
                "Return_To_Date_Pct": round(float(close_now_gain), 1),
                "MB_Score": round(float(mb_score), 1),
                "_t_idx": int(t),
            }
        )
        last_signal_idx = t

    return hits


def build_chart_payload(df: pd.DataFrame, t_idx: int) -> dict:
    """Slice ~115 bars before and ~95 bars after trigger with 10/20/50/200 MAs."""
    dates = df.index
    close = df["Close"]
    ema10 = close.ewm(span=10, adjust=False).mean()
    ema20 = close.ewm(span=20, adjust=False).mean()
    sma50 = close.rolling(50).mean()
    sma200 = close.rolling(200).mean()

    s_idx = max(0, t_idx - 115)
    e_idx = min(len(df), t_idx + 95)

    candles, volumes, m10, m20, m50, m200 = [], [], [], [], [], []
    for i in range(s_idx, e_idx):
        ts = dates[i].strftime("%Y-%m-%d")
        c = float(close.iloc[i])
        o = float(df["Open"].iloc[i])
        candles.append(
            {
                "time": ts,
                "open": round(o, 2),
                "high": round(float(df["High"].iloc[i]), 2),
                "low": round(float(df["Low"].iloc[i]), 2),
                "close": round(c, 2),
            }
        )
        volumes.append(
            {
                "time": ts,
                "value": float(df["Volume"].iloc[i]),
                "color": "rgba(38,166,154,0.45)" if c >= o else "rgba(239,83,80,0.45)",
            }
        )
        if not np.isnan(ema10.iloc[i]):
            m10.append({"time": ts, "value": round(float(ema10.iloc[i]), 2)})
        if not np.isnan(ema20.iloc[i]):
            m20.append({"time": ts, "value": round(float(ema20.iloc[i]), 2)})
        if not np.isnan(sma50.iloc[i]):
            m50.append({"time": ts, "value": round(float(sma50.iloc[i]), 2)})
        if not np.isnan(sma200.iloc[i]):
            m200.append({"time": ts, "value": round(float(sma200.iloc[i]), 2)})

    return {
        "candles": candles,
        "volume": volumes,
        "ema10": m10,
        "ema20": m20,
        "sma50": m50,
        "sma200": m200,
        "markerTime": dates[t_idx].strftime("%Y-%m-%d"),
    }


def generate_html_book(
    results: List[dict], stocks: Dict[str, pd.DataFrame], target_year: int, out_html: str
) -> None:
    """Write a self-contained interactive Chart Book HTML matching our dashboard look."""
    cards_meta = []
    charts_payload = {}

    for idx, row in enumerate(results):
        key = f"MB_{idx}_{row['Symbol']}"
        charts_payload[key] = build_chart_payload(stocks[row["Ticker"]], row["_t_idx"])
        cards_meta.append(
            {
                "key": key,
                "symbol": row["Symbol"],
                "industry": row["Industry"],
                "date": row["Reclaim_Date"],
                "month": row["Month"],
                "close": row["Trigger_Close"],
                "dayGain": row["Day_Gain_Pct"],
                "rvol": row["Reclaim_RVOL"],
                "priorMove": row["Prior_Move_Pct"],
                "baseDD": row["Base_DD_Pct"],
                "daysBase": row["Days_In_Base"],
                "daysBelow50": row["Days_Below_50"],
                "ftPeak": row["FT_Peak_Pct"],
                "ftDays": row["FT_Days"],
                "barsSince": row["Bars_Since_Reclaim"],
                "riskPdl": row["Risk_PDL_Pct"],
                "pdlHit": row["PDL_Hit_5D"],
                "score": row["MB_Score"],
            }
        )

    months = sorted({r["Month"] for r in results}, reverse=True)
    month_btns = "".join(
        f'<button class="chip" data-month="{m}" onclick="setMonth(\'{m}\')">{m}</button>'
        for m in months
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>50 Reclaim Model Book — {target_year}</title>
<script src="https://unpkg.com/lightweight-charts@4.1.1/dist/lightweight-charts.standalone.production.js"></script>
<style>
  :root {{
    --bg:#0b0e14; --panel:#111622; --border:#1e2638; --text:#e2e8f0;
    --muted:#8b9bb4; --accent:#22d3ee; --green:#22c55e; --orange:#f59e0b; --red:#ef4444;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text); font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
  header {{
    position:sticky; top:0; z-index:40; background:rgba(11,14,20,.94); backdrop-filter:blur(10px);
    border-bottom:1px solid var(--border); padding:12px 20px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between;
  }}
  .title {{ font-size:16px; font-weight:700; letter-spacing:.02em; }}
  .title span {{ color:var(--accent); }}
  .legend {{ display:flex; gap:12px; font-size:11px; color:var(--muted); align-items:center; }}
  .dot {{ width:10px; height:3px; display:inline-block; margin-right:4px; vertical-align:middle; }}
  .controls {{
    padding:12px 20px; border-bottom:1px solid var(--border); background:#0e131d;
    display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between;
  }}
  .chips {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; }}
  .chip {{
    background:var(--panel); color:var(--muted); border:1px solid var(--border); border-radius:999px;
    padding:4px 10px; font-size:11px; cursor:pointer;
  }}
  .chip.active, .chip:hover {{ color:var(--text); border-color:var(--accent); background:rgba(34,211,238,.12); }}
  input, select {{
    background:var(--panel); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:6px 10px; font-size:12px;
  }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(460px, 1fr)); gap:14px; padding:16px 20px 40px; }}
  .card {{
    background:var(--panel); border:1px solid var(--border); border-radius:10px; overflow:hidden; display:flex; flex-direction:column;
  }}
  .card-hd {{
    padding:10px 12px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:flex-start; gap:8px;
  }}
  .sym {{ font-size:14px; font-weight:700; color:#fff; }}
  .ind {{ font-size:11px; color:var(--muted); }}
  .badges {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:5px; }}
  .badge {{ font-size:11px; padding:2px 7px; border-radius:4px; background:#161e2e; border:1px solid var(--border); color:var(--muted); }}
  .badge.pos {{ color:var(--green); border-color:rgba(34,197,94,.35); background:rgba(34,197,94,.08); }}
  .badge.hi {{ color:var(--accent); border-color:rgba(34,211,238,.35); }}
  .chart-box {{ height:270px; width:100%; position:relative; }}
  .btn-exp {{
    background:#172033; color:var(--text); border:1px solid var(--border); border-radius:5px;
    padding:4px 8px; font-size:11px; cursor:pointer; white-space:nowrap;
  }}
  .btn-exp:hover {{ border-color:var(--accent); color:var(--accent); }}
  #modal {{
    display:none; position:fixed; inset:0; z-index:90; background:rgba(6,8,12,.92); padding:20px; flex-direction:column;
  }}
  #modal.open {{ display:flex; }}
  #modal-hd {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }}
  #modal-chart {{ flex:1; border:1px solid var(--border); border-radius:8px; background:var(--panel); }}
</style>
</head>
<body>
<header>
  <div>
    <div class="title"><span>//</span> 50 Reclaim Model Book — {target_year} (<span id="vis-count">{len(cards_meta)}</span> setups)</div>
    <div class="legend">
      <span><i class="dot" style="background:#22c55e"></i>10 EMA</span>
      <span><i class="dot" style="background:#94a3b8"></i>20 EMA</span>
      <span><i class="dot" style="background:#f59e0b"></i>50 SMA</span>
      <span><i class="dot" style="background:#ef4444"></i>200 SMA</span>
      <span>▲ Cyan arrow = Reclaim Date</span>
    </div>
  </div>
  <div style="display:flex;gap:8px;align-items:center;">
    <input id="search" placeholder="Search ticker or industry..." oninput="renderGrid()" />
    <select id="sortBy" onchange="renderGrid()">
      <option value="ft">Sort: Follow-Through %</option>
      <option value="score">Sort: Model Book Score</option>
      <option value="date">Sort: Reclaim Date (Newest)</option>
      <option value="prior">Sort: Prior Run %</option>
      <option value="rvol">Sort: Reclaim RVOL</option>
    </select>
  </div>
</header>
<div class="controls">
  <div class="chips">
    <button class="chip active" data-month="ALL" onclick="setMonth('ALL')">All Months</button>
    {month_btns}
  </div>
  <div style="color:var(--muted);font-size:11px;">
    Filters: Prior ≥ +35% | Base DD 8%–28% | ≥3d below 50 SMA | Reclaim 10+20+50 EMA/SMA + 5D pivot | Rising 200 SMA
  </div>
</div>
<div id="grid" class="grid"></div>

<div id="modal">
  <div id="modal-hd">
    <div id="modal-title" style="font-size:16px;font-weight:700;"></div>
    <button class="btn-exp" onclick="closeModal()">Close (Esc)</button>
  </div>
  <div id="modal-chart"></div>
</div>

<script>
const META = {json.dumps(cards_meta)};
const CHARTS = {json.dumps(charts_payload)};
let activeMonth = 'ALL';
let chartInstances = [];
let modalChart = null;

function setMonth(m) {{
  activeMonth = m;
  document.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.month === m));
  renderGrid();
}}

function drawChart(el, data, height) {{
  const chart = LightweightCharts.createChart(el, {{
    width: el.clientWidth,
    height: height || el.clientHeight,
    layout: {{ background: {{ color: '#111622' }}, textColor: '#8b9bb4', fontSize: 11 }},
    grid: {{ vertLines: {{ color: '#182032' }}, horzLines: {{ color: '#182032' }} }},
    rightPriceScale: {{ borderColor: '#1e2638' }},
    timeScale: {{ borderColor: '#1e2638', timeVisible: false }},
    crosshair: {{ mode: LightweightCharts.CrosshairMode.Normal }},
  }});
  const cs = chart.addCandlestickSeries({{
    upColor: '#22c55e', downColor: '#ef4444', borderVisible: false, wickUpColor: '#22c55e', wickDownColor: '#ef4444'
  }});
  cs.setData(data.candles);
  cs.setMarkers([{{
    time: data.markerTime, position: 'belowBar', color: '#22d3ee', shape: 'arrowUp', text: '50R'
  }}]);

  const vs = chart.addHistogramSeries({{ priceFormat: {{ type: 'volume' }}, priceScaleId: '', lastValueVisible: false }});
  chart.priceScale('').applyOptions({{ scaleMargins: {{ top: 0.80, bottom: 0 }} }});
  vs.setData(data.volume);

  const addMA = (pts, color, width) => {{
    if (!pts.length) return;
    const ls = chart.addLineSeries({{ color, lineWidth: width, priceLineVisible: false, lastValueVisible: false }});
    ls.setData(pts);
  }};
  addMA(data.ema10, '#22c55e', 1);
  addMA(data.ema20, '#94a3b8', 1);
  addMA(data.sma50, '#f59e0b', 2);
  addMA(data.sma200, '#ef4444', 1);
  chart.timeScale().fitContent();
  return chart;
}}

function renderGrid() {{
  chartInstances.forEach(c => c.remove());
  chartInstances = [];
  const q = document.getElementById('search').value.trim().toLowerCase();
  const sortBy = document.getElementById('sortBy').value;

  let list = META.filter(r => {{
    if (activeMonth !== 'ALL' && r.month !== activeMonth) return false;
    if (q && !r.symbol.toLowerCase().includes(q) && !r.industry.toLowerCase().includes(q)) return false;
    return true;
  }});

  list.sort((a, b) => {{
    if (sortBy === 'date') return b.date.localeCompare(a.date);
    if (sortBy === 'prior') return b.priorMove - a.priorMove;
    if (sortBy === 'rvol') return b.rvol - a.rvol;
    if (sortBy === 'score') return b.score - a.score;
    return b.ftPeak - a.ftPeak;
  }});

  document.getElementById('vis-count').textContent = list.length;
  const grid = document.getElementById('grid');
  grid.innerHTML = '';

  list.forEach(r => {{
    const card = document.createElement('div');
    card.className = 'card';
    const ftLabel = r.barsSince < 10 ? `Live (${{r.barsSince}}d): +${{r.ftPeak}}%` : `FT: +${{r.ftPeak}}% (${{r.ftDays}}d)`;
    card.innerHTML = `
      <div class="card-hd">
        <div>
          <div class="sym">${{r.symbol}} <span style="color:#8b9bb4;font-weight:400;font-size:12px;">· ${{r.date}} · ₹${{r.close}} (+${{r.dayGain}}%)</span></div>
          <div class="ind">${{r.industry}}</div>
          <div class="badges">
            <span class="badge pos">${{ftLabel}}</span>
            <span class="badge hi">Prior +${{r.priorMove}}%</span>
            <span class="badge">DD -${{r.baseDD}}% (${{r.daysBase}}d)</span>
            <span class="badge">Below50: ${{r.daysBelow50}}d</span>
            <span class="badge">RVOL ${{r.rvol}}x</span>
            <span class="badge">Risk -${{r.riskPdl}}%${{r.pdlHit ? ' (re-entry)' : ''}}</span>
          </div>
        </div>
        <button class="btn-exp" onclick="openModal('${{r.key}}')">Expand</button>
      </div>
      <div class="chart-box" id="box-${{r.key}}"></div>
    `;
    grid.appendChild(card);
    const box = card.querySelector('.chart-box');
    const c = drawChart(box, CHARTS[r.key], 270);
    chartInstances.push(c);
  }});
}}

function openModal(key) {{
  const r = META.find(x => x.key === key);
  document.getElementById('modal-title').textContent = `${{r.symbol}} — ${{r.date}} | Prior +${{r.priorMove}}% | Base -${{r.baseDD}}% | Follow-Through +${{r.ftPeak}}%`;
  document.getElementById('modal').classList.add('open');
  const box = document.getElementById('modal-chart');
  box.innerHTML = '';
  modalChart = drawChart(box, CHARTS[key], box.clientHeight);
}}
function closeModal() {{
  document.getElementById('modal').classList.remove('open');
  if (modalChart) {{ modalChart.remove(); modalChart = null; }}
}}
window.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeModal(); }});
window.addEventListener('resize', () => chartInstances.forEach((c, i) => {{}}));
renderGrid();
</script>
</body>
</html>
"""
    os.makedirs(os.path.dirname(out_html), exist_ok=True)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)


def to_tv_symbol(symbol: str) -> str:
    """Convert NSE symbol to TradingView format (e.g. M&M -> NSE:M_M)."""
    return "NSE:" + symbol.replace("&", "_").replace("-", "_")


def unique_tv_symbols(rows: List[dict], min_ft: float) -> List[str]:
    """Return unique TradingView NSE: symbols sorted by highest follow-through %."""
    seen = set()
    out: List[str] = []
    for r in sorted(rows, key=lambda x: (-x["FT_Peak_Pct"], -x["MB_Score"])):
        if r["FT_Peak_Pct"] < min_ft:
            continue
        tv = to_tv_symbol(r["Symbol"])
        if tv not in seen:
            seen.add(tv)
            out.append(tv)
    return out


def scan_and_export_year(
    year: int,
    stocks: Dict[str, pd.DataFrame],
    nifty_close: pd.Series,
    ind_map: Dict[str, str],
    min_ft: float,
    top: int,
) -> Tuple[List[dict], List[dict]]:
    """Scan one calendar year and write CSV + interactive Chart Book HTML."""
    all_hits: List[dict] = []
    for t, df in stocks.items():
        all_hits.extend(scan_ticker_50_reclaims(t, df, nifty_close, year, ind_map.get(t, "Unknown")))

    model_hits = [
        h for h in all_hits
        if (h["Bars_Since_Reclaim"] >= 10 and h["FT_Peak_Pct"] >= min_ft)
        or (h["Bars_Since_Reclaim"] < 10)
    ]
    model_hits.sort(key=lambda x: (-x["FT_Peak_Pct"], -x["MB_Score"]))
    for h in model_hits:
        h["Year"] = year
        h["TV_Symbol"] = to_tv_symbol(h["Symbol"])

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_csv = os.path.join(OUTPUT_DIR, f"ModelBook_50_Reclaim_{year}.csv")
    out_html = os.path.join(OUTPUT_DIR, f"ModelBook_50_Reclaim_{year}.html")

    export_cols = [
        "Year", "Symbol", "TV_Symbol", "Ticker", "Industry", "Reclaim_Date", "Month",
        "Trigger_Close", "Day_Gain_Pct", "Reclaim_RVOL", "Prior_Move_Pct",
        "Base_DD_Pct", "Days_In_Base", "Days_Below_50", "Vol_Dry_Ratio",
        "Avg_Turnover_Cr", "Risk_PDL_Pct", "Bars_Since_Reclaim",
        "FT_Peak_Pct", "FT_Days", "PDL_Hit_5D", "Return_To_Date_Pct", "MB_Score",
    ]
    if model_hits:
        pd.DataFrame(model_hits)[export_cols].to_csv(out_csv, index=False)
    else:
        pd.DataFrame(columns=export_cols).to_csv(out_csv, index=False)

    top_for_html = model_hits[:top]
    generate_html_book(top_for_html, stocks, year, out_html)

    print(f"\n=== {year} 50 RECLAIM MODEL BOOK ===")
    print(f"Total triggers: {len(all_hits)} | Qualifying (FT >= +{min_ft}%): {len(model_hits)} | HTML charts: {len(top_for_html)}")
    return all_hits, model_hits


def main() -> None:
    parser = argparse.ArgumentParser(description="Find 50 SMA Reclaim Model Book stocks by year.")
    parser.add_argument("--year", type=int, default=2026, help="Calendar year to scan (default: 2026)")
    parser.add_argument("--all-years", action="store_true", help="Scan all cached years (2026 down to 2020) and export TradingView watchlists")
    parser.add_argument("--min-ft", type=float, default=30.0, help="Min follow-through %% for completed setups (default: 30)")
    parser.add_argument("--top", type=int, default=100, help="Max cards to include in HTML Chart Book (default: 100)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download multi-year cache")
    parser.add_argument("--verify-notion", action="store_true", help="Also scan 2020-2025 on the 9 Notion stocks")
    args = parser.parse_args()

    tickers = load_universe_tickers()
    ind_map = load_industry_map()
    stocks, nifty_close = fetch_or_load_history(tickers, force_refresh=args.refresh)

    if args.verify_notion:
        print("\n[Calibration Check on Notion NSE Examples across 2020-2025]")
        for t in NOTION_BENCHMARK_NSE:
            if t not in stocks:
                continue
            for yr in range(2020, 2026):
                for h in scan_ticker_50_reclaims(t, stocks[t], nifty_close, yr, ind_map.get(t, "Unknown")):
                    if h["FT_Peak_Pct"] >= 15.0:
                        print(
                            f"  {h['Symbol']:12s} {h['Reclaim_Date']} | Prior +{h['Prior_Move_Pct']}% | DD -{h['Base_DD_Pct']}% | Below50 {h['Days_Below_50']}d | RVOL {h['Reclaim_RVOL']}x | FT +{h['FT_Peak_Pct']}%"
                        )

    years = list(range(2026, 2019, -1)) if args.all_years else [args.year]
    combined_rows: List[dict] = []
    tv_sections_tb: List[str] = []

    for yr in years:
        _, model_hits = scan_and_export_year(yr, stocks, nifty_close, ind_map, args.min_ft, args.top)
        combined_rows.extend(model_hits)
        syms_tb = unique_tv_symbols(model_hits, args.min_ft)
        if syms_tb:
            tv_sections_tb.append(f"###{yr}," + ",".join(syms_tb))
        print(f"TV_TEXTBOOK_{yr} ({len(syms_tb)}): {','.join(syms_tb)}")

    if args.all_years:
        all_csv = os.path.join(OUTPUT_DIR, "ModelBook_50_Reclaim_2020_2026_All.csv")
        export_cols = [
            "Year", "Symbol", "TV_Symbol", "Ticker", "Industry", "Reclaim_Date", "Month",
            "Trigger_Close", "Day_Gain_Pct", "Reclaim_RVOL", "Prior_Move_Pct",
            "Base_DD_Pct", "Days_In_Base", "Days_Below_50", "Vol_Dry_Ratio",
            "Avg_Turnover_Cr", "Risk_PDL_Pct", "Bars_Since_Reclaim",
            "FT_Peak_Pct", "FT_Days", "PDL_Hit_5D", "Return_To_Date_Pct", "MB_Score",
        ]
        pd.DataFrame(combined_rows)[export_cols].to_csv(all_csv, index=False)
        tv_path = os.path.join(OUTPUT_DIR, "ModelBook_50_Reclaim_TV_Textbook.txt")
        with open(tv_path, "w", encoding="utf-8") as f:
            f.write(",".join(tv_sections_tb))
        print(f"\nSaved combined CSV  : {all_csv} ({len(combined_rows)} setups)")
        print(f"Saved TV Textbook   : {tv_path}")


if __name__ == "__main__":
    main()
