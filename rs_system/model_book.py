"""
model_book.py

Multi-year, month-wise Stage-2 Model Book breakout scanner & lazy JS chunk exporter.
Captures three institutional Stage-2 patterns across all cached years (2020 -> present):
  1. 50R (50 SMA TL Reclaim): Prior >= +35% impulse, ongoing consolidation (-7% to -25% DD)
     below 52W/base high with >= 3d below 50 SMA, reclaiming/launching off 50 SMA & 10 SMA
     while breaking a slant downward trendline or flat resistance shelf.
  2. 10R (10 SMA TL Reclaim): Prior >= +35% impulse, consolidation holding above 50 SMA
     (>= -8% at low bar), reclaiming/launching off 10 SMA while breaking a slant/flat shelf
     inside the base before making new highs.
  3. BO (Base Breakout): Stage-2 tight base/flag breaking a >= 15-session pivot high on >= 1.8x RVOL.
"""

from __future__ import annotations

import json
import os
import pickle
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import config

RULESET_VERSION = "v3_stage2_tl_reclaim"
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


def precompute_ticker_arrays(df: pd.DataFrame, nifty_close: pd.Series) -> Optional[dict]:
    """Compute technical indicator arrays once per stock across all available sessions."""
    if df is None or len(df) < 225:
        return None
    clean = _norm_index(df)
    if len(clean) < 225:
        return None

    close = clean["Close"].to_numpy(dtype=float)
    open_ = clean["Open"].to_numpy(dtype=float)
    high = clean["High"].to_numpy(dtype=float)
    low = clean["Low"].to_numpy(dtype=float)
    vol = clean["Volume"].fillna(0).to_numpy(dtype=float) if "Volume" in clean.columns else np.zeros(len(clean))
    dates = clean.index

    s_close = pd.Series(close, index=dates)
    sma10 = s_close.rolling(10).mean().to_numpy()
    ema20 = s_close.ewm(span=20, adjust=False).mean().to_numpy()
    sma50 = s_close.rolling(50).mean().to_numpy()
    sma200 = s_close.rolling(200).mean().to_numpy()
    vol_sma10 = pd.Series(vol).rolling(10).mean().to_numpy()
    vol_sma50 = pd.Series(vol).rolling(50).mean().to_numpy()
    turnover_20 = pd.Series(close * vol).rolling(20).mean().to_numpy() / 1e7

    nf = nifty_close.reindex(dates).ffill().to_numpy(dtype=float) if (nifty_close is not None and not nifty_close.empty) else np.full(len(clean), np.nan)
    rs_line = np.where(nf > 0, close / nf, np.nan)
    rs_ma20 = pd.Series(rs_line).rolling(20).mean().to_numpy()

    # Track unadjusted corporate action splits (overnight drop > 45%) to avoid corrupt stats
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
        "sma10": sma10,
        "ema20": ema20,
        "sma50": sma50,
        "sma200": sma200,
        "vol_sma10": vol_sma10,
        "vol_sma50": vol_sma50,
        "turnover_20": turnover_20,
        "rs_line": rs_line,
        "rs_ma20": rs_ma20,
        "split_bar": split_bar,
    }


def detect_slant_or_flat_tl_break(h: np.ndarray, c: np.ndarray, pk: int, i: int) -> Tuple[bool, str]:
    """
    Detect whether close[i] freshly breaks either:
      (A) A downward/flat trendline connecting two swing highs inside [pk .. i-3], OR
      (B) A clear horizontal flat shelf (>= 15-session closing high inside the base).
    """
    swings = [pk]
    for k in range(pk + 1, i - 2):
        if h[k] >= h[k - 1] and h[k] >= h[k + 1]:
            swings.append(k)
    swings = list(dict.fromkeys(swings))

    for a_idx in range(len(swings)):
        k1 = swings[a_idx]
        for b_idx in range(a_idx + 1, len(swings)):
            k2 = swings[b_idx]
            if (k2 - k1) < 4 or h[k2] > h[k1] * 1.005:
                continue
            slope = min(0.0, (h[k2] - h[k1]) / (k2 - k1))
            proj_i = h[k1] + slope * (i - k1)
            proj_prev = h[k1] + slope * (i - 1 - k1)
            if c[i] > proj_i and c[i - 1] <= proj_prev * 1.005:
                if c[i] > float(np.max(c[max(0, i - 8) : i])):
                    return True, f"TL({i - k1}->{i - k2})"

    if i >= 16:
        prev_15 = float(np.max(c[i - 15 : i]))
        prev_14 = float(np.max(c[i - 15 : i - 1]))
        if c[i] > prev_15 and c[i - 1] <= prev_14:
            return True, "Flat15D"
    return False, ""


def evaluate_tl_reclaim_bar(arr: dict, t: int) -> Optional[dict]:
    """
    Evaluate whether bar `t` is an Inside-Base Slant/Flat Trendline Break + 10/50 DMA Reclaim.
    Returns matched signal dict or None. Shared by both live scanner and Model Book.
    """
    if t < 220:
        return None
    c = arr["close"]
    o = arr["open"]
    h = arr["high"]
    l = arr["low"]
    v = arr["vol"]
    sma10 = arr["sma10"]
    sma50 = arr["sma50"]
    sma200 = arr["sma200"]
    vs10 = arr["vol_sma10"]
    vs50 = arr["vol_sma50"]
    tov20 = arr["turnover_20"]
    rs_line = arr["rs_line"]
    rs_ma20 = arr["rs_ma20"]
    split_bar = arr["split_bar"]

    if (
        np.isnan(sma200[t])
        or np.isnan(sma50[t])
        or np.isnan(sma10[t])
        or np.isnan(vs50[t])
        or vs50[t] <= 0
        or np.isnan(vs10[t - 1])
        or vs10[t - 1] <= 0
    ):
        return None
    if c[t] < 40.0 or tov20[t] < 5.0:
        return None

    # 1. Stage-2 trend alignment: rising 200 SMA, constructive 50 SMA
    if sma200[t] < sma200[t - 20] * 0.996:
        return None
    if sma50[t] < sma200[t] * 0.99 or sma50[t] < sma50[t - 20] * 0.975:
        return None

    # 2. Bar strength / gap-up + expansion
    rng = h[t] - l[t]
    day_gain = (c[t] / c[t - 1] - 1.0) * 100.0
    gap_pct = (o[t] / c[t - 1] - 1.0) * 100.0
    cpos = (c[t] - l[t]) / rng if rng > 0 else 0.0
    rvol50 = v[t] / vs50[t]
    rvol10_prev = v[t] / vs10[t - 1]
    if day_gain < 2.2 or c[t] < o[t] * 0.99:
        return None
    if gap_pct < 2.5 and cpos < 0.60:
        return None

    # 3. Ongoing consolidation base (14..75 bars), still inside base (not at extended new highs)
    ws = max(0, t - 80)
    pk_slice = h[ws : t - 8]
    if len(pk_slice) == 0:
        return None
    pk = ws + int(np.argmax(pk_slice))
    base_days = int(t - pk)
    if base_days < 14 or base_days > 75:
        return None
    if np.any(split_bar[max(0, pk - 125) : t + 1]):
        return None

    pk_h = float(h[pk])
    low_rel = int(np.argmin(l[pk : t + 1]))
    low_idx = pk + low_rel
    base_low = float(l[low_idx])
    base_dd = (pk_h - base_low) / pk_h * 100.0
    if base_dd < 7.0 or base_dd > 25.0 or base_low < sma200[t] * 0.98:
        return None

    hi_52w = float(np.max(h[max(0, t - 252) : t + 1]))
    pct_from_52h = (c[t] / hi_52w - 1.0) * 100.0 if hi_52w > 0 else -99.0
    if pct_from_52h < -13.0 or c[t] > pk_h * 1.02:
        return None

    p_low = float(np.min(l[max(0, pk - 125) : pk + 1]))
    prior_move = (pk_h / p_low - 1.0) * 100.0 if p_low > 0 else 0.0
    if prior_move < 35.0:
        return None

    # 4. 50 SMA or 10 SMA reclaim / day-1 follow-through
    sub50_s = max(pk, t - 35)
    below_50 = int(np.sum(c[sub50_s:t] < sma50[sub50_s:t]))
    is_50r = (
        c[t] > sma50[t]
        and c[t] > sma10[t]
        and c[t] <= sma50[t] * 1.08
        and below_50 >= 3
        and (c[t - 1] <= sma50[t - 1] * 1.01 or c[t - 2] <= sma50[t - 2] * 1.005)
    )

    sub10_s = max(pk, t - 16)
    below_10 = int(np.sum(c[sub10_s:t] < sma10[sub10_s:t]))
    s50_at_low = sma50[low_idx] if not np.isnan(sma50[low_idx]) else sma50[t]
    is_10r = (
        c[t] > sma10[t]
        and c[t] > sma50[t]
        and c[t] <= sma10[t] * 1.075
        and below_10 >= 2
        and (c[t - 1] <= sma10[t - 1] * 1.016 or c[t - 2] <= sma10[t - 2] * 1.005)
        and base_low >= s50_at_low * 0.92
    )
    if not (is_50r or is_10r):
        return None

    # 5. Break of slant downward trendline or flat resistance shelf
    tl_ok, tl_desc = detect_slant_or_flat_tl_break(h, c, pk, t)
    if not tl_ok:
        return None

    # 6. Volume expansion (or clean low-supply VCP TL break like BLISSGVS/CRAFTSMAN)
    vol_ok = (rvol50 >= 1.25) or (rvol10_prev >= 1.35)
    dry_tl_ok = tl_desc.startswith("TL(") and rvol50 >= 0.75 and cpos >= 0.65 and day_gain >= 2.5
    if not (vol_ok or dry_tl_ok):
        return None

    # 7. Exclude circuit-locked / thinly traded charts and deep RS laggards
    base_ranges = h[pk : t + 1] - l[pk : t + 1]
    if float(np.mean((base_ranges <= 1e-6) | (v[pk : t + 1] <= 0))) > 0.10:
        return None
    if not np.isnan(rs_ma20[t]) and rs_line[t] < rs_ma20[t] * 0.96 and rs_line[t] <= rs_line[t - 3]:
        return None

    return {
        "type": "50R" if is_50r else "10R",
        "tl_desc": tl_desc,
        "pk": pk,
        "pk_h": pk_h,
        "day_gain": day_gain,
        "rvol": rvol50,
        "prior_move": prior_move,
        "base_dd": base_dd,
        "base_days": base_days,
        "below_ma": below_50 if is_50r else below_10,
        "vs_52h": pct_from_52h,
    }


def _evaluate_bo_fallback(arr: dict, t: int) -> Optional[dict]:
    """Detect Stage-2 Base Breakout (15D pivot break near high) when not triggered as 10R/50R."""
    if t < 225:
        return None
    c = arr["close"]
    o = arr["open"]
    h = arr["high"]
    l = arr["low"]
    v = arr["vol"]
    sma10 = arr["sma10"]
    ema20 = arr["ema20"]
    sma50 = arr["sma50"]
    sma200 = arr["sma200"]
    vs50 = arr["vol_sma50"]
    tov20 = arr["turnover_20"]
    rs_line = arr["rs_line"]
    rs_ma20 = arr["rs_ma20"]
    split_bar = arr["split_bar"]

    if np.isnan(sma200[t]) or np.isnan(sma50[t]) or np.isnan(sma10[t]) or np.isnan(vs50[t]) or vs50[t] <= 0:
        return None
    if c[t] < 40.0 or tov20[t] < 5.0:
        return None
    if sma200[t] < sma200[t - 20] * 0.998 or sma50[t] <= sma200[t] * 1.02 or sma50[t] < sma50[t - 20] * 0.99:
        return None
    if c[t] <= sma50[t] or c[t] <= sma10[t] or c[t] <= ema20[t]:
        return None

    rng = h[t] - l[t]
    day_gain = (c[t] / c[t - 1] - 1.0) * 100.0
    cpos = (c[t] - l[t]) / rng if rng > 0 else 0.0
    rvol = v[t] / vs50[t]
    if c[t] <= o[t] or day_gain < 3.0 or cpos < 0.58 or rvol < 1.8 or c[t] > sma10[t] * 1.11:
        return None

    ws = max(0, t - 80)
    pk_slice = h[ws : t - 10]
    if len(pk_slice) == 0:
        return None
    pk = ws + int(np.argmax(pk_slice))
    base_days = int(t - pk)
    if base_days < 12 or base_days > 80 or np.any(split_bar[max(0, pk - 125) : t + 1]):
        return None

    pk_h = float(h[pk])
    base_low = float(np.min(l[pk:t]))
    base_dd = (pk_h - base_low) / pk_h * 100.0
    if base_low <= sma200[t] * 1.015 or base_dd < 6.0 or base_dd > 26.0:
        return None

    p_low = float(np.min(l[max(0, pk - 125) : pk + 1]))
    prior_move = (pk_h / p_low - 1.0) * 100.0 if p_low > 0 else 0.0
    if prior_move < 35.0:
        return None

    if not (c[t] > np.max(c[t - 15 : t]) and c[t] >= pk_h * 0.92 and c[t] <= sma50[t] * 1.14):
        return None
    base_ranges = h[pk : t + 1] - l[pk : t + 1]
    if float(np.mean((base_ranges <= 1e-6) | (v[pk : t + 1] <= 0))) > 0.10:
        return None
    if np.isnan(rs_ma20[t]) or (rs_line[t] < rs_ma20[t] * 0.995 and rs_line[t] <= rs_line[t - 5] * 1.02):
        return None
    rs_hi = float(np.nanmax(rs_line[max(0, t - 126) : t + 1]))
    if rs_line[t] < rs_hi * 0.88:
        return None

    hi_52w = float(np.max(h[max(0, t - 252) : t + 1]))
    pct_from_52h = (c[t] / hi_52w - 1.0) * 100.0 if hi_52w > 0 else 0.0
    below_50 = int(np.sum(c[max(pk, t - 30) : t] < sma50[max(pk, t - 30) : t]))

    return {
        "type": "BO",
        "tl_desc": "Base15D",
        "pk": pk,
        "pk_h": pk_h,
        "day_gain": day_gain,
        "rvol": rvol,
        "prior_move": prior_move,
        "base_dd": base_dd,
        "base_days": base_days,
        "below_ma": below_50,
        "vs_52h": pct_from_52h,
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
    h = arr["high"]
    l = arr["low"]
    split_bar = arr["split_bar"]
    dates = arr["dates"]
    n = len(c)

    hits: List[dict] = []
    last_i = -999
    sym = ticker.replace(".NS", "")

    for t in idxs:
        if t < 225 or (t - last_i) < 18:
            continue

        sig = evaluate_tl_reclaim_bar(arr, int(t)) or _evaluate_bo_fallback(arr, int(t))
        if sig is None:
            continue

        # Post-breakout follow-through (stopped cleanly before any corporate split cliff)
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
        mb_score = (
            min(max(ft_gain, 0.0), 120.0) * 1.15
            + min(sig["prior_move"], 160.0) * 0.30
            + min(sig["rvol"], 5.0) * 8.0
            + min(sig["day_gain"], 15.0) * 1.5
            - sig["base_dd"] * 0.35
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
                "type": sig["type"],
                "tlDesc": sig["tl_desc"],
                "vs52h": round(float(sig["vs_52h"]), 1),
                "ind": industry,
                "sec": sector,
                "close": round(float(c[t]), 2),
                "gain": round(float(sig["day_gain"]), 1),
                "rvol": round(float(sig["rvol"]), 1),
                "prior": round(float(sig["prior_move"]), 0),
                "dd": round(float(sig["base_dd"]), 1),
                "baseDays": int(sig["base_days"]),
                "below50": int(sig["below_ma"]),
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
    """Serialize compact bar array around breakout [-105, +75] with 10 SMA & 20/50/200 MAs."""
    s_idx = max(0, t_idx - 105)
    e_idx = min(post_end, t_idx + 76)
    dates = arr["dates"]
    o = arr["open"]
    h = arr["high"]
    l = arr["low"]
    c = arr["close"]
    v = arr["vol"]
    s10 = arr["sma10"]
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
                round(float(s10[i]), 2) if not np.isnan(s10[i]) else None,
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
    (`data/mb_<year>.js`) to every target data dir, export CSV, and return (meta_rows, years).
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

    cached_years: dict = scan_cache.get("years", {})
    years_needing_scan: List[int] = []
    for yr in years:
        entry = cached_years.get(yr)
        chunks_present = all(
            os.path.exists(os.path.join(d, f"mb_{yr}.js")) for d in target_data_dirs
        )
        if entry is None or yr >= latest_year - 1 or not chunks_present:
            years_needing_scan.append(yr)

    precomputed: Dict[str, dict] = {}
    if years_needing_scan:
        for ticker, df in stocks.items():
            arr = precompute_ticker_arrays(df, nifty_close)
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
            for r in yr_rows:
                r["rsLive"] = live_rs_map.get(r["ticker"], -1)

        all_meta.extend(yr_rows)

    all_meta.sort(key=lambda r: (r["date"], r["ft"], r["score"]), reverse=True)

    os.makedirs(os.path.dirname(scan_cache_path), exist_ok=True)
    tmp_cache = scan_cache_path + ".tmp"
    with open(tmp_cache, "wb") as f:
        pickle.dump(
            {"version": RULESET_VERSION, "latest_date": latest_date_str, "years": cached_years},
            f,
        )
    os.replace(tmp_cache, scan_cache_path)

    if all_meta and out_dir:
        os.makedirs(out_dir, exist_ok=True)
        df_all = pd.DataFrame(all_meta)
        df_all.to_csv(os.path.join(out_dir, f"RS_Model_Book_Monthly_{date_stamp}.csv"), index=False)
        df_tl = df_all[df_all["type"].isin(["10R", "50R"])]
        df_tl.to_csv(os.path.join(out_dir, f"RS_TL_Reclaim_Monthly_{date_stamp}.csv"), index=False)

    return all_meta, years
