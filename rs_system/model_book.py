"""
model_book.py

Multi-year, month-wise Stage-2 Model Book breakout scanner & lazy JS chunk exporter.
Captures two institutional Stage-2 patterns across all cached years (2020 -> present):
  1. 50 Reclaim (50R): Prior >= +35% impulse, controlled pullback above rising 200 SMA
     with >= 3 sessions below 50 SMA, then a strong high-volume reclaim of 10+20+50 MAs.
  2. Base Breakout (BO): Prior >= +35% impulse, orderly Stage-2 base/flag (6%-26% DD)
     above rising 200 SMA, breaking a >= 15-session pivot high on >= 1.8x RVOL & strong close.
"""

from __future__ import annotations

import json
import os
import pickle
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import config

RULESET_VERSION = "v2_stage2_50r_bo"
MIN_MODEL_BOOK_YEAR = 2020


def _norm_index(df: pd.DataFrame) -> pd.DataFrame:
    """Return a clean tz-naive sorted OHLCV DataFrame without duplicate dates."""
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [c[0] for c in out.columns]
    cols = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in out.columns]
    if len(cols) < 4 or "Close" not in cols:
        return pd.DataFrame()
    out = out[cols].dropna(subset=["Open", "High", "Low", "Close"])
    out = out[out["Close"] > 0]
    idx = pd.to_datetime(out.index)
    if idx.tz is not None:
        idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
    out.index = idx.normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out


def _norm_series(s: pd.Series) -> pd.Series:
    """Normalize index timestamps of a benchmark close series."""
    if s is None or s.empty:
        return pd.Series(dtype=float)
    out = s.dropna().astype(float).copy()
    idx = pd.to_datetime(out.index)
    if idx.tz is not None:
        idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
    out.index = idx.normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out


def sync_model_book_cache(
    prices: Dict[str, pd.DataFrame],
    benchmark: pd.Series,
    cache_path: str = None,
) -> Tuple[Dict[str, pd.DataFrame], pd.Series]:
    """
    Merge latest daily live OHLCV & Nifty 50 closes onto the multi-year Model Book cache.
    Preserves adjusted multi-year history while appending newer sessions cleanly.
    """
    target_path = cache_path or config.MODEL_BOOK_CACHE_FILE
    stocks: Dict[str, pd.DataFrame] = {}
    mb_nifty = pd.Series(dtype=float)
    start_date = "2019-01-01"

    if os.path.exists(target_path):
        try:
            with open(target_path, "rb") as f:
                cached = pickle.load(f)
            if isinstance(cached, dict):
                stocks = cached.get("stocks", {}) or {}
                mb_nifty = cached.get("nifty", pd.Series(dtype=float))
                start_date = cached.get("start_date", start_date)
        except Exception:
            stocks = {}
            mb_nifty = pd.Series(dtype=float)

    prev_nifty_max = pd.Timestamp(mb_nifty.index.max()).normalize() if not mb_nifty.empty else None
    mb_nifty = _norm_series(mb_nifty)
    live_nifty = _norm_series(benchmark)
    if not live_nifty.empty:
        merged_nifty = pd.concat([mb_nifty, live_nifty]).sort_index()
        mb_nifty = merged_nifty[~merged_nifty.index.duplicated(keep="last")]

    changed = False
    if not mb_nifty.empty and (prev_nifty_max is None or mb_nifty.index.max() > prev_nifty_max):
        changed = True

    if prices:
        for ticker, live_df_raw in prices.items():
            if not ticker or ticker == "__meta__":
                continue
            live_df = _norm_index(live_df_raw)
            if live_df.empty:
                continue

            hist_raw = stocks.get(ticker)
            if hist_raw is None or hist_raw.empty:
                if len(live_df) >= 220:
                    stocks[ticker] = live_df
                    changed = True
                continue

            hist_df = _norm_index(hist_raw)
            if hist_df.empty:
                stocks[ticker] = live_df
                changed = True
                continue

            hist_max = hist_df.index.max()
            newer = live_df[live_df.index > hist_max]
            if not newer.empty:
                comb = pd.concat([hist_df, newer]).sort_index()
                comb = comb[~comb.index.duplicated(keep="last")]
                stocks[ticker] = comb
                changed = True
            elif len(hist_df) != len(hist_raw):
                stocks[ticker] = hist_df

    if changed and len(stocks) > 0:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        tmp_path = target_path + ".tmp"
        with open(tmp_path, "wb") as f:
            pickle.dump({"start_date": start_date, "stocks": stocks, "nifty": mb_nifty}, f)
        os.replace(tmp_path, target_path)

    return stocks, mb_nifty


def _precompute_ticker_arrays(df: pd.DataFrame, nifty_close: pd.Series) -> Optional[dict]:
    """Compute technical indicator arrays once per stock across all historical years."""
    if df is None or len(df) < 230:
        return None
    clean = _norm_index(df)
    if len(clean) < 230:
        return None

    close = clean["Close"].to_numpy(dtype=float)
    open_ = clean["Open"].to_numpy(dtype=float)
    high = clean["High"].to_numpy(dtype=float)
    low = clean["Low"].to_numpy(dtype=float)
    vol = clean["Volume"].fillna(0).to_numpy(dtype=float) if "Volume" in clean.columns else np.zeros(len(clean))
    dates = clean.index

    s_close = pd.Series(close, index=dates)
    ema10 = s_close.ewm(span=10, adjust=False).mean().to_numpy()
    ema20 = s_close.ewm(span=20, adjust=False).mean().to_numpy()
    sma50 = s_close.rolling(50).mean().to_numpy()
    sma200 = s_close.rolling(200).mean().to_numpy()
    vol_sma50 = pd.Series(vol).rolling(50).mean().to_numpy()
    turnover_20 = pd.Series(close * vol).rolling(20).mean().to_numpy() / 1e7

    nf = nifty_close.reindex(dates).ffill().to_numpy(dtype=float) if not nifty_close.empty else np.full(len(clean), np.nan)
    rs_line = np.where(nf > 0, close / nf, np.nan)
    rs_ma20 = pd.Series(rs_line).rolling(20).mean().to_numpy()

    # Track unadjusted corporate action splits (overnight drop > 45%) to avoid corrupt forward stats
    prev_close = np.roll(close, 1)
    prev_close[0] = close[0]
    split_bar = (open_ / np.maximum(prev_close, 1e-6) < 0.55) | (close / np.maximum(prev_close, 1e-6) < 0.55)
    split_bar[0] = False

    return {
        "dates": dates,
        "years": dates.year.to_numpy(),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "vol": vol,
        "ema10": ema10,
        "ema20": ema20,
        "sma50": sma50,
        "sma200": sma200,
        "vol_sma50": vol_sma50,
        "turnover_20": turnover_20,
        "rs_line": rs_line,
        "rs_ma20": rs_ma20,
        "split_bar": split_bar,
    }


def _scan_year_on_arrays(
    ticker: str,
    arr: dict,
    year: int,
    industry: str,
    sector: str,
    live_rs: int,
) -> List[dict]:
    """Scan a single calendar year on precomputed indicator arrays."""
    idxs = np.where(arr["years"] == year)[0]
    if len(idxs) == 0:
        return []

    c = arr["close"]
    o = arr["open"]
    h = arr["high"]
    l = arr["low"]
    v = arr["vol"]
    ema10 = arr["ema10"]
    ema20 = arr["ema20"]
    sma50 = arr["sma50"]
    sma200 = arr["sma200"]
    vs50 = arr["vol_sma50"]
    tov20 = arr["turnover_20"]
    rs_line = arr["rs_line"]
    rs_ma20 = arr["rs_ma20"]
    split_bar = arr["split_bar"]
    dates = arr["dates"]
    n = len(c)

    hits: List[dict] = []
    last_i = -999
    sym = ticker.replace(".NS", "")

    for t in idxs:
        if t < 225 or (t - last_i) < 20:
            continue
        if np.isnan(sma200[t]) or np.isnan(sma50[t]) or np.isnan(vs50[t]) or vs50[t] <= 0:
            continue
        if c[t] < 40.0 or tov20[t] < 5.0:
            continue

        # 1. Stage-2 trend alignment: rising 200 SMA, 50 SMA > 200 SMA, flat/rising 50 SMA
        if sma200[t] < sma200[t - 20] * 0.998:
            continue
        if sma50[t] <= sma200[t] * 1.02 or sma50[t] < sma50[t - 20] * 0.99:
            continue
        if c[t] <= sma50[t] or c[t] <= ema10[t] or c[t] <= ema20[t]:
            continue

        # 2. Breakout bar strength & institutional volume
        rng = h[t] - l[t]
        day_gain = (c[t] / c[t - 1] - 1.0) * 100.0
        cpos = (c[t] - l[t]) / rng if rng > 0 else 0.0
        rvol = v[t] / vs50[t]
        if c[t] <= o[t] or day_gain < 2.0 or cpos < 0.58 or rvol < 1.5:
            continue
        if c[t] > ema10[t] * 1.11:
            continue

        # 3. Coherent consolidation base strictly above rising 200 SMA
        ws = max(0, t - 80)
        pk_slice = h[ws : t - 10]
        if len(pk_slice) == 0:
            continue
        pk = ws + int(np.argmax(pk_slice))
        base_days = int(t - pk)
        if base_days < 12 or base_days > 80:
            continue

        # Skip if an unadjusted corporate split occurred inside the base window
        if np.any(split_bar[max(0, pk - 125) : t + 1]):
            continue

        pk_h = h[pk]
        base_low = float(np.min(l[pk:t]))
        if base_low <= sma200[t] * 1.015:
            continue
        base_dd = (pk_h - base_low) / pk_h * 100.0
        if base_dd < 6.0 or base_dd > 26.0:
            continue

        p_low = float(np.min(l[max(0, pk - 125) : pk + 1]))
        prior_move = (pk_h - p_low) / p_low * 100.0 if p_low > 0 else 0.0
        if prior_move < 35.0:
            continue

        # 4. Classify pattern: 50 SMA Reclaim vs Stage-2 Base Breakout
        sub_s = max(pk, t - 30)
        below_50 = int(np.sum(c[sub_s:t] < sma50[sub_s:t]))
        is_50r = (
            c[t - 1] <= sma50[t - 1] * 1.005
            and not (c[t - 1] > sma50[t - 1] and c[t - 2] > sma50[t - 2])
            and below_50 >= 3
            and c[t] <= sma50[t] * 1.08
            and c[t] > np.max(c[t - 7 : t])
        )
        is_bo = (
            c[t] > np.max(c[t - 15 : t])
            and c[t] >= pk_h * 0.92
            and day_gain >= 3.0
            and rvol >= 1.8
            and c[t] <= sma50[t] * 1.14
        )
        if not (is_50r or is_bo):
            continue

        # 5. Exclude circuit-locked / thinly traded charts
        base_ranges = h[pk : t + 1] - l[pk : t + 1]
        if float(np.mean((base_ranges <= 1e-6) | (v[pk : t + 1] <= 0))) > 0.10:
            continue

        # 6. RS leadership confirmation
        if np.isnan(rs_ma20[t]):
            continue
        if rs_line[t] < rs_ma20[t] * 0.995 and rs_line[t] <= rs_line[t - 5] * 1.02:
            continue
        rs_hi = float(np.nanmax(rs_line[max(0, t - 126) : t + 1]))
        if rs_line[t] < rs_hi * 0.88:
            continue

        # 7. Post-breakout follow-through (stopped cleanly before any corporate split cliff)
        post_end = n
        post_splits = np.where(split_bar[t + 1 :])[0]
        if len(post_splits) > 0:
            post_end = t + 1 + int(post_splits[0])

        fwd_end = min(post_end, t + 91)
        if fwd_end > t + 1:
            fwd_highs = h[t + 1 : fwd_end]
            max_rel = int(np.argmax(fwd_highs))
            ft_gain = (float(fwd_highs[max_rel]) / c[t] - 1.0) * 100.0
            ft_days = int(max_rel + 1)
            ret_now = (float(c[post_end - 1]) / c[t] - 1.0) * 100.0
        else:
            ft_gain = 0.0
            ft_days = 0
            ret_now = 0.0

        risk_pdl = max(0.0, (c[t] - l[t]) / c[t] * 100.0)
        setup_type = "50R" if is_50r else "BO"
        mb_score = (
            min(max(ft_gain, 0.0), 120.0) * 1.15
            + min(prior_move, 160.0) * 0.30
            + min(rvol, 5.0) * 8.0
            + min(day_gain, 15.0) * 1.5
            - base_dd * 0.35
        )
        d_str = dates[t].strftime("%Y-%m-%d")
        key = f"MB_{dates[t].strftime('%Y%m%d')}_{sym}"

        hits.append(
            {
                "key": key,
                "year": int(year),
                "month": dates[t].strftime("%Y-%m"),
                "date": d_str,
                "sym": sym,
                "ticker": ticker,
                "type": setup_type,
                "ind": industry,
                "sec": sector,
                "close": round(float(c[t]), 2),
                "gain": round(float(day_gain), 1),
                "rvol": round(float(rvol), 1),
                "prior": round(float(prior_move), 0),
                "dd": round(float(base_dd), 1),
                "baseDays": base_days,
                "below50": below_50,
                "risk": round(float(risk_pdl), 1),
                "ft": round(float(ft_gain), 1),
                "ftDays": ft_days,
                "retNow": round(float(ret_now), 1),
                "barsSince": int((n - 1) - t),
                "rsLive": int(live_rs),
                "score": round(float(mb_score), 1),
                "_t_idx": int(t),
                "_end_idx": int(post_end),
            }
        )
        last_i = t

    return hits


def _build_chart_chunk_entry(arr: dict, t_idx: int, post_end: int, setup_type: str) -> dict:
    """Serialize compact bar array around breakout [-105, +75] for lazy JS loading."""
    s_idx = max(0, t_idx - 105)
    e_idx = min(post_end, t_idx + 76)
    dates = arr["dates"]
    o = arr["open"]
    h = arr["high"]
    l = arr["low"]
    c = arr["close"]
    v = arr["vol"]
    e10 = arr["ema10"]
    e20 = arr["ema20"]
    s50 = arr["sma50"]
    s200 = arr["sma200"]

    bars = []
    for i in range(s_idx, e_idx):
        bars.append(
            [
                dates[i].strftime("%Y-%m-%d"),
                round(float(o[i]), 2),
                round(float(h[i]), 2),
                round(float(l[i]), 2),
                round(float(c[i]), 2),
                int(round(float(v[i]))),
                round(float(e10[i]), 2) if not np.isnan(e10[i]) else None,
                round(float(e20[i]), 2) if not np.isnan(e20[i]) else None,
                round(float(s50[i]), 2) if not np.isnan(s50[i]) else None,
                round(float(s200[i]), 2) if not np.isnan(s200[i]) else None,
            ]
        )

    return {
        "marker": dates[t_idx].strftime("%Y-%m-%d"),
        "type": setup_type,
        "bars": bars,
    }


def _strip_internal_fields(row: dict) -> dict:
    """Return a clean UI-serializable dict without private array indices."""
    return {k: v for k, v in row.items() if not k.startswith("_")}


def build_model_book_assets(
    stocks: Dict[str, pd.DataFrame],
    nifty_close: pd.Series,
    universe: pd.DataFrame,
    stock_rs: pd.DataFrame,
    target_data_dirs: List[str],
    out_dir: str,
    date_stamp: str,
    force_recompute: bool = False,
) -> Tuple[List[dict], List[int]]:
    """
    Scan all cached years (MIN_MODEL_BOOK_YEAR -> latest year), write lazy JS chart chunks
    (`data/mb_<year>.js`) to every target data dir, export full CSV & TradingView watchlists,
    and return (all_meta_rows_sorted, years_descending).
    """
    if not stocks or nifty_close is None or nifty_close.empty:
        return [], []

    ind_map: Dict[str, str] = {}
    sec_map: Dict[str, str] = {}
    if universe is not None and not universe.empty:
        ind_map = dict(zip(universe["Ticker"], universe["Industry"].fillna("Unknown")))
        if "Sector" in universe.columns:
            sec_map = dict(zip(universe["Ticker"], universe["Sector"].fillna("—")))

    live_rs_map: Dict[str, int] = {}
    if stock_rs is not None and not stock_rs.empty and "RS_Percentile" in stock_rs.columns:
        live_rs_map = {
            str(tk): int(rs)
            for tk, rs in zip(stock_rs["Ticker"], stock_rs["RS_Percentile"])
            if pd.notna(rs)
        }

    # Pre-check scan cache so frozen historical years don't need full recomputation daily
    scan_cache_path = config.MODEL_BOOK_SCAN_CACHE_FILE
    scan_cache: dict = {}
    if not force_recompute and os.path.exists(scan_cache_path):
        try:
            with open(scan_cache_path, "rb") as f:
                loaded = pickle.load(f)
            if isinstance(loaded, dict) and loaded.get("version") == RULESET_VERSION:
                scan_cache = loaded
        except Exception:
            scan_cache = {}

    latest_date = pd.Timestamp(nifty_close.index.max()).normalize()
    latest_date_str = latest_date.strftime("%Y-%m-%d")
    latest_year = int(latest_date.year)
    years = list(range(latest_year, MIN_MODEL_BOOK_YEAR - 1, -1))

    # Determine which years need scanning or JS chunk regeneration
    cached_years: dict = scan_cache.get("years", {})
    years_needing_scan: List[int] = []
    for yr in years:
        entry = cached_years.get(yr)
        chunks_present = all(
            os.path.exists(os.path.join(d, f"mb_{yr}.js")) for d in target_data_dirs
        )
        # Re-scan active year & prior year (for rolling 90-bar FT updates) or any missing chunk
        if entry is None or yr >= latest_year - 1 or not chunks_present:
            years_needing_scan.append(yr)

    precomputed: Dict[str, dict] = {}
    if years_needing_scan:
        for ticker, df in stocks.items():
            arr = _precompute_ticker_arrays(df, nifty_close)
            if arr is not None:
                precomputed[ticker] = arr

    for d in target_data_dirs:
        os.makedirs(d, exist_ok=True)

    all_meta: List[dict] = []
    for yr in years:
        if yr in years_needing_scan:
            yr_rows: List[dict] = []
            yr_charts: Dict[str, dict] = {}
            for ticker, arr in precomputed.items():
                hits = _scan_year_on_arrays(
                    ticker,
                    arr,
                    yr,
                    ind_map.get(ticker, "Unknown"),
                    sec_map.get(ticker, "—"),
                    live_rs_map.get(ticker, -1),
                )
                for row in hits:
                    yr_charts[row["key"]] = _build_chart_chunk_entry(
                        arr, row["_t_idx"], row["_end_idx"], row["type"]
                    )
                    yr_rows.append(_strip_internal_fields(row))

            yr_rows.sort(key=lambda r: (r["date"], r["ft"], r["score"]), reverse=True)
            js_payload = (
                f"window.__registerMBYear && window.__registerMBYear({yr}, "
                f"{json.dumps(yr_charts, separators=(',', ':'))});\n"
            )
            for d in target_data_dirs:
                js_path = os.path.join(d, f"mb_{yr}.js")
                with open(js_path, "w", encoding="utf-8") as f:
                    f.write(js_payload)

            cached_years[yr] = {"meta": yr_rows, "built_on": latest_date_str}
        else:
            yr_rows = cached_years[yr]["meta"]
            # Refresh current live RS rating without rebuilding heavy chart files
            for r in yr_rows:
                r["rsLive"] = live_rs_map.get(r["ticker"], -1)

        all_meta.extend(yr_rows)

    all_meta.sort(key=lambda r: (r["date"], r["ft"], r["score"]), reverse=True)

    # Persist scan cache atomically
    os.makedirs(os.path.dirname(scan_cache_path), exist_ok=True)
    tmp_cache = scan_cache_path + ".tmp"
    with open(tmp_cache, "wb") as f:
        pickle.dump(
            {"version": RULESET_VERSION, "latest_date": latest_date_str, "years": cached_years},
            f,
        )
    os.replace(tmp_cache, scan_cache_path)

    # Export clean flat CSV of all monthly breakouts
    if all_meta and out_dir:
        os.makedirs(out_dir, exist_ok=True)
        csv_path = os.path.join(out_dir, f"RS_Model_Book_Monthly_{date_stamp}.csv")
        pd.DataFrame(all_meta).to_csv(csv_path, index=False)

    return all_meta, years
