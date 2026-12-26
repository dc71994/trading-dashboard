"""
rs_engine.py

Core Relative Strength (RS) calculation engine for the automated RS stock screening system.
"""

import pandas as pd
import numpy as np

# Fallback in case MIN_INDUSTRY_STOCKS is not found in config
try:
    from . import config
    MIN_INDUSTRY_STOCKS = getattr(config, 'MIN_INDUSTRY_STOCKS', 3)
except ImportError:
    MIN_INDUSTRY_STOCKS = 3

from .model_book import precompute_ticker_arrays, evaluate_tl_reclaim_bar


def _detect_50_sma_reclaim(df: pd.DataFrame, bench_close: pd.Series) -> dict:
    """Detect textbook 50 SMA + 10/20 EMA reclaim within the last 10 sessions while still holding."""
    empty = {
        'Is_50_Reclaim': False,
        'Rec50_Date': '',
        'Rec50_Days_Ago': -1,
        'Rec50_Prior_Gain': 0.0,
        'Rec50_Base_DD': 0.0,
        'Rec50_Base_Days': 0,
        'Rec50_Below_50_Days': 0,
        'Rec50_RVOL': 0.0,
        'Rec50_Risk_PDL': 0.0,
    }
    n = len(df)
    if n < 225 or 'Open' not in df.columns:
        return empty

    c = df['Close'].to_numpy(dtype=float)
    o = df['Open'].to_numpy(dtype=float)
    h = df['High'].to_numpy(dtype=float)
    l = df['Low'].to_numpy(dtype=float)
    v = df['Volume'].fillna(0).to_numpy(dtype=float)
    dates = df.index
    if hasattr(dates, 'tz') and dates.tz is not None:
        dates = dates.tz_localize(None)

    s = pd.Series(c, index=dates)
    ema10 = s.ewm(span=10, adjust=False).mean().to_numpy()
    ema20 = s.ewm(span=20, adjust=False).mean().to_numpy()
    sma50 = s.rolling(50).mean().to_numpy()
    sma200 = s.rolling(200).mean().to_numpy()
    vs50 = pd.Series(v).rolling(50).mean().to_numpy()
    tov20 = pd.Series(c * v).rolling(20).mean().to_numpy() / 1e7

    if bench_close is not None and not bench_close.empty:
        nf = bench_close.reindex(dates).ffill().to_numpy(dtype=float)
        rs_line = np.where(nf > 0, c / nf, np.nan)
        rs20 = pd.Series(rs_line).rolling(20).mean().to_numpy()
    else:
        rs_line = None
        rs20 = None

    for ago in range(10):
        t = n - 1 - ago
        if t < 225:
            break
        if np.isnan(sma200[t]) or np.isnan(sma50[t]) or np.isnan(vs50[t]) or vs50[t] <= 0:
            continue
        if c[t] < 40.0 or tov20[t] < 4.0:
            continue

        # 1. Stage-2 trend: rising 200 SMA and flat/rising 50 SMA above 200 SMA
        if sma200[t] < sma200[t - 20] * 0.995:
            continue
        if sma50[t] <= sma200[t] * 1.01 or sma50[t] < sma50[t - 20] * 0.985:
            continue

        # 2. Fresh 10 + 20 + 50 Reclaim with pinched moving averages
        if c[t] <= sma50[t] or c[t] > sma50[t] * 1.08:
            continue
        if c[t] <= ema10[t] or c[t] <= ema20[t]:
            continue
        if c[t - 1] > sma50[t - 1] * 1.005:
            continue
        if c[t - 1] > sma50[t - 1] and c[t - 2] > sma50[t - 2]:
            continue
        pinch = max(abs(ema10[t - 1] / sma50[t - 1] - 1.0), abs(ema20[t - 1] / sma50[t - 1] - 1.0))
        if pinch > 0.07:
            continue

        # 3. Decisive green reclaim candle + volume + 5D minor pivot break
        rng = h[t] - l[t]
        day_gain = (c[t] / c[t - 1] - 1.0) * 100.0
        cpos = (c[t] - l[t]) / rng if rng > 0 else 0.0
        rvol = v[t] / vs50[t]
        if c[t] <= o[t] or day_gain < 1.0 or cpos < 0.50 or rvol < 1.0:
            continue
        if c[t] <= np.max(c[t - 5 : t]):
            continue

        # 4. Coherent pullback base above 200 SMA after prior Stage-2 impulse
        ws = max(0, t - 85)
        peak_slice = h[ws : t - 10]
        if len(peak_slice) == 0:
            continue
        peak_idx = ws + int(np.argmax(peak_slice))
        base_days = t - peak_idx
        if base_days < 14 or base_days > 85:
            continue
        base_low = float(np.min(l[peak_idx:t]))
        if base_low <= sma200[t]:
            continue
        base_dd = (h[peak_idx] - base_low) / h[peak_idx] * 100.0
        if base_dd < 8.0 or base_dd > 27.0:
            continue

        p_low = float(np.min(l[max(0, peak_idx - 125) : peak_idx + 1]))
        prior_gain = (h[peak_idx] - p_low) / p_low * 100.0 if p_low > 0 else 0.0
        if prior_gain < 35.0:
            continue
        pr_s = max(50, peak_idx - 35)
        if float(np.mean(c[pr_s : peak_idx + 1] > sma50[pr_s : peak_idx + 1])) < 0.65:
            continue

        sub_s = max(peak_idx, t - 30)
        below_50_days = int(np.sum(c[sub_s:t] < sma50[sub_s:t]))
        if below_50_days < 3:
            continue

        # 5. Relative strength turning up
        if rs_line is not None and not np.isnan(rs20[t]):
            if rs_line[t] < rs20[t] * 0.99 and rs_line[t] <= rs_line[t - 5] * 1.01:
                continue

        # 6. Actionable hold check through latest session
        if ago > 0:
            if c[-1] < sma50[-1] * 0.99 or float(np.min(l[t:])) < l[t] * 0.97 or c[-1] > sma50[-1] * 1.10:
                continue

        risk_pdl = max(0.0, (c[-1] - l[t]) / c[-1] * 100.0) if c[-1] > 0 else 0.0
        d_val = dates[t]
        return {
            'Is_50_Reclaim': True,
            'Rec50_Date': d_val.strftime('%Y-%m-%d') if hasattr(d_val, 'strftime') else str(d_val)[:10],
            'Rec50_Days_Ago': int(ago),
            'Rec50_Prior_Gain': round(float(prior_gain), 1),
            'Rec50_Base_DD': round(-float(base_dd), 1),
            'Rec50_Base_Days': int(base_days),
            'Rec50_Below_50_Days': int(below_50_days),
            'Rec50_RVOL': round(float(rvol), 2),
            'Rec50_Risk_PDL': round(float(risk_pdl), 1),
        }

    return empty


def _detect_tl_reclaim(df: pd.DataFrame, bench_close: pd.Series) -> dict:
    """Detect inside-base slant/flat trendline break + 10/50 SMA reclaim in last 7 sessions."""
    empty = {
        'Is_TL_Reclaim': False,
        'TL_Type': '',
        'TL_Desc': '',
        'TL_Date': '',
        'TL_Days_Ago': -1,
        'TL_Gain_Pct': 0.0,
        'TL_RVOL': 0.0,
        'TL_Prior_Gain': 0.0,
        'TL_Base_DD': 0.0,
        'TL_Base_Days': 0,
        'TL_Below_MA_Days': 0,
        'TL_Vs_52H': 0.0,
        'TL_Risk_PDL': 0.0,
    }
    arr = precompute_ticker_arrays(df, bench_close)
    if arr is None:
        return empty
    c = arr['close']
    l = arr['low']
    dates = arr['dates']
    n = len(c)

    for ago in range(7):
        t = n - 1 - ago
        if t < 220:
            break
        sig = evaluate_tl_reclaim_bar(arr, t)
        if sig is None:
            continue
        if ago > 0:
            if c[-1] < l[t] * 0.97 or float(np.min(l[t:])) < l[t] * 0.96 or c[-1] > sig['pk_h'] * 1.05:
                continue
        risk_pdl = max(0.0, (c[-1] - l[t]) / c[-1] * 100.0) if c[-1] > 0 else 0.0
        return {
            'Is_TL_Reclaim': True,
            'TL_Type': sig['type'],
            'TL_Desc': sig['tl_desc'],
            'TL_Date': dates[t].strftime('%Y-%m-%d'),
            'TL_Days_Ago': int(ago),
            'TL_Gain_Pct': round(float(sig['day_gain']), 1),
            'TL_RVOL': round(float(sig['rvol']), 2),
            'TL_Prior_Gain': round(float(sig['prior_move']), 1),
            'TL_Base_DD': round(-float(sig['base_dd']), 1),
            'TL_Base_Days': int(sig['base_days']),
            'TL_Below_MA_Days': int(sig['below_ma']),
            'TL_Vs_52H': round(float(sig['vs_52h']), 1),
            'TL_Risk_PDL': round(float(risk_pdl), 1),
        }
    return empty


def _detect_dv_rs_200_cross(df: pd.DataFrame, bench_close: pd.Series) -> dict:
    """Detect dormant/underperforming stocks waking up with strong RS & price ROC + 3x+ RVOL."""
    empty = {
        'Is_RS_Above_200MA': False,
        'RS200_Cross_Date': '',
        'RS200_Days_Ago': -1,
        'RS200_Dist_Pct': 0.0,
        'RS200_Pre_Below': 0,
        'RS200_MA1_Cross': False,
        'RS200_NH_Before_Price': False,
        'RS_ROC_1M': 0.0,
        'Max_RVOL_20D': 0.0,
        'RS200_Phase': '',
    }
    if df is None or len(df) < 210 or bench_close is None or bench_close.empty:
        return empty

    c = df['Close'].astype(float).copy()
    v = df['Volume'].fillna(0).astype(float).copy()
    idx = pd.to_datetime(c.index)
    if idx.tz is not None:
        idx = idx.tz_convert('Asia/Kolkata').tz_localize(None)
    c.index = idx.normalize()
    v.index = c.index
    c = c[~c.index.duplicated(keep='last')].sort_index()
    v = v[~v.index.duplicated(keep='last')].sort_index()

    nf = bench_close.reindex(c.index).ffill()
    valid = nf.notna() & (nf > 0)
    c = c[valid]
    v = v[valid]
    nf = nf[valid]
    if len(c) < 210:
        return empty

    ratio = c / nf
    rs = ratio * 1000.0 + 30.0
    rs_ma1 = rs.rolling(20).mean()
    rs_ma2 = rs.rolling(200).mean()
    price_50 = c.rolling(50).mean()
    price_200 = c.rolling(200).mean()
    vol_sma50 = v.rolling(50).mean()

    if (
        pd.isna(rs_ma2.iloc[-1])
        or pd.isna(rs_ma1.iloc[-1])
        or pd.isna(price_50.iloc[-1])
        or pd.isna(price_200.iloc[-1])
        or pd.isna(vol_sma50.iloc[-1])
        or vol_sma50.iloc[-1] <= 0
    ):
        return empty

    # 1. Dormancy in [-65:-15] bars: below RS 200 SMA &/or Price 200 SMA, or tight sleepy coil
    pre_rs_below = int((rs.iloc[-65:-15] < rs_ma2.iloc[-65:-15]).dropna().sum())
    pre_p_below = int((c.iloc[-65:-15] < price_200.iloc[-65:-15]).dropna().sum())
    dorm_c = c.iloc[max(0, len(c) - 126):-22]
    dorm_rng = float((dorm_c.max() / dorm_c.min() - 1.0) * 100.0) if len(dorm_c) > 10 else 999.0
    was_dormant = (pre_rs_below >= 25) or (pre_p_below >= 25) or (dorm_rng <= 22.0 and pre_rs_below >= 15)
    if not (was_dormant and pre_rs_below >= 15):
        return empty

    # 2. Sharp sudden Rate of Change on both Price & un-offset RS Ratio
    ret_1w = (float(c.iloc[-1]) / float(c.iloc[-6]) - 1.0) * 100.0
    ret_2w = (float(c.iloc[-1]) / float(c.iloc[-11]) - 1.0) * 100.0
    ret_1m = (float(c.iloc[-1]) / float(c.iloc[-22]) - 1.0) * 100.0
    rs_roc_1m = (float(ratio.iloc[-1]) / float(ratio.iloc[-22]) - 1.0) * 100.0
    if ret_1m < 14.0 or ret_2w < 11.0 or ret_1w < 6.0 or rs_roc_1m < 10.0:
        return empty

    # 3. Trend & RS turn confirmed, plus >= 3.0x institutional volume footprint in last 20d
    if float(c.iloc[-1]) <= float(price_50.iloc[-1]) or float(c.iloc[-1]) <= float(price_200.iloc[-1]):
        return empty
    if float(rs.iloc[-1]) <= float(rs_ma1.iloc[-1]):
        return empty
    max_rv20 = float((v.iloc[-20:] / vol_sma50.iloc[-20:].replace(0, np.nan)).max())
    if np.isnan(max_rv20) or max_rv20 < 3.0:
        return empty

    rs_v = rs.to_numpy()
    m1_v = rs_ma1.to_numpy()
    m2_v = rs_ma2.to_numpy()
    p_v = c.to_numpy()
    n = len(rs_v)
    rs_vs_200 = (rs_v[-1] / m2_v[-1] - 1.0) * 100.0

    # Locate most recent RS > 200 SMA crossover (if already crossed)
    cross_date = ''
    days_ago = -1
    if rs_vs_200 > 0:
        for ago in range(min(30, n - 201)):
            t = n - 1 - ago
            if not np.isnan(m2_v[t - 1]) and rs_v[t] > m2_v[t] and rs_v[t - 1] <= m2_v[t - 1]:
                cross_date = c.index[t].strftime('%Y-%m-%d')
                days_ago = int(ago)
                break

    phase = 'PRE-200RS' if rs_vs_200 <= 0 else ('FRESH<=5d' if (rs_v[-6] <= m2_v[-6]) else 'EXT>5d')
    ma1_cross_up = False
    for k in range(max(201, n - 10), n):
        if not np.isnan(m1_v[k - 1]) and not np.isnan(m2_v[k - 1]):
            if m1_v[k] > m2_v[k] and m1_v[k - 1] <= m2_v[k - 1]:
                ma1_cross_up = True
                break

    lb = min(252, n)
    is_rs_nh = rs_v[-1] >= float(np.max(rs_v[-lb:]))
    is_px_nh = p_v[-1] >= float(np.max(p_v[-lb:]))
    return {
        'Is_RS_Above_200MA': True,
        'RS200_Cross_Date': cross_date,
        'RS200_Days_Ago': days_ago,
        'RS200_Dist_Pct': round(float(rs_vs_200), 2),
        'RS200_Pre_Below': pre_rs_below,
        'RS200_MA1_Cross': ma1_cross_up,
        'RS200_NH_Before_Price': bool(is_rs_nh and not is_px_nh),
        'RS_ROC_1M': round(float(rs_roc_1m), 1),
        'Max_RVOL_20D': round(float(max_rv20), 1),
        'RS200_Phase': phase,
    }


def calculate_stock_rs(prices: dict, benchmark: pd.Series) -> pd.DataFrame:
    """
    Calculates RS percentile rating for every stock in the given prices dictionary.
    
    Args:
        prices: dict of {ticker: DataFrame} with OHLCV columns
        benchmark: pd.Series of benchmark (e.g. Nifty 50) Close prices
        
    Returns:
        pd.DataFrame with RS percentiles and return metrics, sorted by RS_Percentile descending.
    """
    results = []
    bench_norm = None
    if benchmark is not None and not benchmark.empty:
        bench_norm = benchmark.dropna().sort_index()
        if hasattr(bench_norm.index, 'tz') and bench_norm.index.tz is not None:
            bench_norm.index = bench_norm.index.tz_localize(None)
    
    for ticker, df in prices.items():
        if df is None or df.empty or 'Close' not in df.columns or 'High' not in df.columns or 'Volume' not in df.columns:
            continue
            
        df = df.dropna(subset=['Close', 'High', 'Low']).copy()
        if len(df) < 10:
            continue

        current_price = df['Close'].iloc[-1]
        high_52w = df['High'].max()
        low_52w = df['Low'].min()
        pct_from_high = ((current_price / high_52w) - 1) * 100 if high_52w > 0 else 0
        pct_from_low = ((current_price / low_52w) - 1) * 100 if low_52w > 0 else 0
        avg_volume = df['Volume'].mean()
        
        # Helper to compute returns
        def get_return(days):
            if len(df) > days:
                past_close = df['Close'].iloc[-days-1]
            elif len(df) > 1:
                past_close = df['Close'].iloc[0]
            else:
                past_close = current_price
                
            if past_close == 0 or pd.isna(past_close):
                return 0.0
            return (current_price / past_close) - 1.0
            
        r_6m = get_return(126)
        r_3m = get_return(63)
        r_1m = get_return(21)
        r_1w = get_return(5)
        
        # Composite RS formula
        rs_composite = 0.40 * r_6m + 0.30 * r_3m + 0.20 * r_1m + 0.10 * r_1w
        
        # Moving Averages calculations
        close_series = df['Close'].dropna()
        
        # 10 SMA
        sma_10 = close_series.rolling(window=10).mean().iloc[-1] if len(close_series) >= 10 else None
        # 10 EMA
        ema_10 = close_series.ewm(span=10, adjust=False).mean().iloc[-1] if len(close_series) >= 10 else None
        # 20 EMA
        ema_20 = close_series.ewm(span=20, adjust=False).mean().iloc[-1] if len(close_series) >= 20 else None
        # 50 SMA
        sma_50 = close_series.rolling(window=50).mean().iloc[-1] if len(close_series) >= 50 else None
        # 50 SMA 10 days ago (for slope)
        sma_50_past = close_series.rolling(window=50).mean().iloc[-11] if len(close_series) >= 61 else None
        sma_50_rising = (sma_50 >= sma_50_past) if (sma_50 is not None and sma_50_past is not None) else False

        # 100 SMA
        sma_100 = close_series.rolling(window=100).mean().iloc[-1] if len(close_series) >= 100 else None
        # 200 SMA
        sma_200 = close_series.rolling(window=200).mean().iloc[-1] if len(close_series) >= 200 else None
        # 200 SMA 20 days ago (for slope)
        sma_200_past = close_series.rolling(window=200).mean().iloc[-21] if len(close_series) >= 221 else None
        sma_200_rising = (sma_200 >= sma_200_past) if (sma_200 is not None and sma_200_past is not None) else False
        
        # Check 10 SMA Reclaim in the last 5 days:
        # Currently above 10 SMA, but was below (or equal to) 10 SMA at least once in the last 5 bars
        reclaimed_10_sma = False
        if len(close_series) >= 15:
            sma_10_series = close_series.rolling(window=10).mean()
            last_5_close = close_series.iloc[-5:]
            last_5_sma10 = sma_10_series.iloc[-5:]
            if current_price > sma_10_series.iloc[-1]:
                # was below or touched SMA 10 in the last 5 days
                if (last_5_close <= last_5_sma10).any():
                    reclaimed_10_sma = True

        # --- VCP / Basing specific metrics ---
        days_since_peak = 0
        max_base_dd = 0.0
        prior_leg_gain = 0.0
        vol_dry_up = False
        listing_bars = len(df)
        listing_day_low = df['Low'].iloc[0] if len(df) > 0 else 0
        
        base_low_price = current_price
        if len(df) >= 15:
            peak_idx = int(df['High'].argmax())
            days_since_peak = len(df) - 1 - peak_idx
            
            if days_since_peak > 0:
                base_low_price = df['Low'].iloc[peak_idx:].min()
                max_base_dd = ((base_low_price / high_52w) - 1) * 100 if high_52w > 0 else 0
            else:
                max_base_dd = 0
                
            start_of_run_idx = max(0, peak_idx - 40)
            price_before_run = df['Close'].iloc[start_of_run_idx]
            peak_close = df['Close'].iloc[peak_idx]
            prior_leg_gain = ((peak_close / price_before_run) - 1) * 100 if price_before_run > 0 else 0
            
            # Volume dry up: latest 5 days average volume < 50% of 50-day average volume
            if len(df) >= 50:
                vol_5d = df['Volume'].iloc[-5:].mean()
                vol_50d = df['Volume'].iloc[-50:].mean()
                vol_dry_up = (vol_5d < (vol_50d * 0.6))

        # --- Gap Analysis Metrics (Last 10 bars) ---
        has_breakaway_gap = False
        gap_days_ago = -1
        gap_pct = 0.0
        gap_day_low = 0.0
        gap_rvol = 0.0
        is_gap_and_hold = False
        is_ipo_gap = False

        if len(df) >= 15:
            # Check for gap occurrence in recent 10 bars (from bar -1 to bar -10)
            # A gap up occurs when Open[i] >= High[i-1] * 1.015 or Open[i] >= Close[i-1] * 1.025
            vol_50_series = df['Volume'].rolling(window=min(len(df), 50), min_periods=10).mean()
            
            # Scan from most recent bar backwards
            lookback_gap = min(10, len(df) - 1)
            for i in range(1, lookback_gap + 1):
                idx = len(df) - i
                prev_idx = idx - 1
                
                bar_open = df['Open'].iloc[idx]
                bar_close = df['Close'].iloc[idx]
                bar_high = df['High'].iloc[idx]
                bar_low = df['Low'].iloc[idx]
                bar_vol = df['Volume'].iloc[idx]
                
                prev_close = df['Close'].iloc[prev_idx]
                prev_high = df['High'].iloc[prev_idx]
                
                avg_v = vol_50_series.iloc[prev_idx] if prev_idx < len(vol_50_series) else df['Volume'].mean()
                if avg_v <= 0 or pd.isna(avg_v):
                    avg_v = 1.0
                rvol = bar_vol / avg_v
                
                calc_gap = ((bar_open / prev_close) - 1) * 100 if prev_close > 0 else 0
                
                # Gap Up Criteria:
                # 1. Gap size >= 2.5% (Open vs prev Close) or Open > prev High
                # 2. Volume expansion: RVOL >= 1.8x
                # 3. Closed well: Close >= Open * 0.985 and Close > prev_close
                if calc_gap >= 2.5 and rvol >= 1.8 and bar_close > prev_close and (bar_high > bar_low):
                    bar_candle_pct = (bar_close - bar_low) / (bar_high - bar_low)
                    if bar_candle_pct >= 0.40: # closed in upper 60% of day's range
                        gap_days_ago = i - 1  # 0 means today, 1 means yesterday, etc.
                        gap_pct = calc_gap
                        gap_day_low = bar_low
                        gap_rvol = rvol
                        
                        # Breakaway Gap: happened in last 2 days (today or yesterday)
                        if gap_days_ago <= 1:
                            has_breakaway_gap = True
                            
                        # Gap & Hold: happened 2 to 10 days ago, and price has NOT undercut gap day low
                        if gap_days_ago >= 2:
                            subsequent_low = df['Low'].iloc[idx:].min()
                            # Holds above gap day low (or within 1% buffer)
                            if subsequent_low >= gap_day_low * 0.99 and current_price >= gap_day_low:
                                is_gap_and_hold = True
                                
                        # IPO Gap: Listing bars 15 to 150, gap happened within last 10 days
                        if 15 <= listing_bars <= 150 and (has_breakaway_gap or is_gap_and_hold):
                            is_ipo_gap = True
                            
                        break # Found most recent prominent gap

        # --- Big Base + First Consolidation Analysis ---
        is_first_consolidation = False
        first_consol_days = 0
        first_consol_dd = 0.0
        first_breakout_gain = 0.0
        first_base_bars = 0
        first_base_depth = 0.0
        first_vol_dry_ratio = 1.0

        if len(df) >= 160:
            # 1. First consolidation window: peak within last 4 to 28 trading days
            recent_sub = df.iloc[-35:]
            pk_idx_loc = recent_sub['High'].argmax()
            pk_idx = len(df) - 35 + pk_idx_loc
            ds_peak = len(df) - 1 - pk_idx

            if 4 <= ds_peak <= 28:
                pk_val = df['High'].iloc[pk_idx]
                pb_dd = ((current_price / pk_val) - 1) * 100

                # Orderly consolidation: -1% to -14%
                if -14.0 <= pb_dd <= 0:
                    # 2. Breakout Leg: Search back 15 to 45 bars prior to the peak
                    leg_start = max(0, pk_idx - 45)
                    leg_low_loc = df['Low'].iloc[leg_start:pk_idx].argmin()
                    leg_low_idx = leg_start + leg_low_loc
                    leg_low_val = df['Low'].iloc[leg_low_idx]

                    b_gain = ((pk_val / leg_low_val) - 1) * 100 if leg_low_val > 0 else 0
                    if 20.0 <= b_gain <= 90.0:
                        # 3. Big Base prior to breakout: >= 55 bars, depth <= 36%
                        if leg_low_idx >= 55:
                            b_start = max(0, leg_low_idx - 130)
                            b_sub = df.iloc[b_start:leg_low_idx]
                            b_bars = len(b_sub)
                            b_high = b_sub['High'].max()
                            b_low = b_sub['Low'].min()
                            b_dd = ((b_low / b_high) - 1) * 100 if b_high > 0 else 0

                            if b_bars >= 55 and b_dd >= -36.0:
                                # 4. Holding above or within 2% of the prior big base high
                                if current_price >= (b_high * 0.98):
                                    # 5. Volume contraction ratio
                                    v_5d = df['Volume'].iloc[-5:].mean()
                                    v_50d = df['Volume'].iloc[-50:].mean()
                                    v_dry = (v_5d / v_50d) if v_50d > 0 else 1.0

                                    is_first_consolidation = True
                                    first_consol_days = ds_peak
                                    first_consol_dd = pb_dd
                                    first_breakout_gain = b_gain
                                    first_base_bars = b_bars
                                    first_base_depth = b_dd
                                    first_vol_dry_ratio = v_dry

        # --- Power Impulse -> Base -> Reclaim (Within 5% of 10 SMA) ---
        is_power_base_reclaim = False
        pb_imp_gain = 0.0
        pb_power_bars = 0
        pb_peak_rvol = 0.0
        pb_base_days = 0
        pb_base_dd = 0.0
        pb_from_peak = 0.0
        pb_dist_10sma = 0.0
        pb_vol_dry = 1.0

        if len(df) >= 70 and sma_10 is not None and ema_20 is not None and sma_50 is not None:
            dist_10_pct = ((current_price / sma_10) - 1) * 100 if sma_10 > 0 else 999
            dist_50_pct = ((current_price / sma_50) - 1) * 100 if sma_50 > 0 else 999
            above_200 = (sma_200 is None) or (current_price > sma_200)

            # Strictly within 5% above 10 SMA, above 20 EMA & 50 SMA, not far from 50 SMA
            if (0.0 < dist_10_pct <= 5.0) and (current_price > ema_20) and (current_price > sma_50) and above_200 and (dist_50_pct <= 18.0):
                lb_start = max(0, len(df) - 90)
                lb_slice = df.iloc[lb_start:len(df) - 5]
                if not lb_slice.empty:
                    pk_rel = int(lb_slice['High'].argmax())
                    pk_i = lb_start + pk_rel
                    ds_pk = len(df) - 1 - pk_i
                    if 15 <= ds_pk <= 85:
                        pk_hi = float(df['High'].iloc[pk_i])
                        from_pk = ((current_price / pk_hi) - 1) * 100 if pk_hi > 0 else -999
                        if -20.0 <= from_pk <= 2.5:
                            b_slice = df.iloc[pk_i:]
                            b_lo = float(b_slice['Low'].min())
                            b_dd_pct = ((b_lo / pk_hi) - 1) * 100 if pk_hi > 0 else -999
                            if -35.0 <= b_dd_pct <= -7.0:
                                sma50_full = close_series.rolling(window=50).mean()
                                b_lo_idx = pk_i + int(b_slice['Low'].argmin())
                                s50_low = float(sma50_full.iloc[b_lo_idx]) if (b_lo_idx < len(sma50_full) and not pd.isna(sma50_full.iloc[b_lo_idx])) else float(sma_50)
                                b_rng = pk_hi - b_lo
                                b_pos = ((current_price - b_lo) / b_rng * 100) if b_rng > 0 else 0
                                if b_lo >= s50_low * 0.90 and b_pos >= 40.0:
                                    imp_s = max(0, pk_i - 50)
                                    imp_w = df.iloc[imp_s:pk_i + 1]
                                    if len(imp_w) >= 10:
                                        ll_rel = int(imp_w['Low'].iloc[:-3].argmin()) if len(imp_w) > 5 else 0
                                        ll_idx = imp_s + ll_rel
                                        ll_val = float(df['Low'].iloc[ll_idx])
                                        i_gain = ((pk_hi / ll_val) - 1) * 100 if ll_val > 0 else 0
                                        if i_gain >= 30.0:
                                            imp_leg = df.iloc[ll_idx:pk_i + 1]
                                            open_col = df['Open'] if 'Open' in df.columns else df['Close']
                                            p_bars = 0
                                            for j in range(1, len(imp_leg)):
                                                idx_j = ll_idx + j
                                                c_j = float(df['Close'].iloc[idx_j])
                                                c_p = float(df['Close'].iloc[idx_j - 1])
                                                o_j = float(open_col.iloc[idx_j])
                                                h_j = float(df['High'].iloc[idx_j])
                                                l_j = float(df['Low'].iloc[idx_j])
                                                d_chg = ((c_j / c_p) - 1) * 100 if c_p > 0 else 0
                                                rng_j = h_j - l_j
                                                c_pos = (c_j - l_j) / rng_j if rng_j > 0 else 0
                                                if d_chg >= 3.0 and c_j > o_j and c_pos >= 0.60:
                                                    p_bars += 1
                                            if p_bars >= 2:
                                                pre_s = max(0, ll_idx - 50)
                                                pre_v = float(df['Volume'].iloc[pre_s:ll_idx].mean()) if ll_idx > pre_s + 5 else float(df['Volume'].iloc[:pk_i].mean())
                                                if pre_v > 0:
                                                    pk_rv = float(imp_leg['Volume'].max()) / pre_v
                                                    imp_av = float(imp_leg['Volume'].mean())
                                                    rec_v10 = float(df['Volume'].iloc[-10:].mean())
                                                    v_dry_pb = rec_v10 / imp_av if imp_av > 0 else 1.0
                                                    if pk_rv >= 1.8:
                                                        is_power_base_reclaim = True
                                                        pb_imp_gain = i_gain
                                                        pb_power_bars = p_bars
                                                        pb_peak_rvol = pk_rv
                                                        pb_base_days = ds_pk
                                                        pb_base_dd = b_dd_pct
                                                        pb_from_peak = from_pk
                                                        pb_dist_10sma = dist_10_pct
                                                        pb_vol_dry = v_dry_pb

        rec50 = _detect_50_sma_reclaim(df, bench_norm)
        tl_rec = _detect_tl_reclaim(df, bench_norm)
        dv_rs200 = _detect_dv_rs_200_cross(df, bench_norm)

        results.append({
            'Ticker': ticker,
            'Current_Price': current_price,
            'High_52W': high_52w,
            'Low_52W': low_52w,
            'Pct_From_High': pct_from_high,
            'Pct_From_Low': pct_from_low,
            'Avg_Volume': avg_volume,
            'Return_1W': r_1w * 100,
            'Return_1M': r_1m * 100,
            'Return_3M': r_3m * 100,
            'Return_6M': r_6m * 100,
            'RS_Composite': rs_composite,
            'SMA_10': sma_10,
            'EMA_10': ema_10,
            'EMA_20': ema_20,
            'SMA_50': sma_50,
            'SMA_100': sma_100,
            'SMA_200': sma_200,
            'SMA_50_Rising': sma_50_rising,
            'SMA_200_Rising': sma_200_rising,
            'Base_Low_Price': base_low_price,
            'Listing_Bars': listing_bars,
            'Listing_Day_Low': listing_day_low,
            'Reclaimed_10_SMA': reclaimed_10_sma,
            'Days_Since_Peak': days_since_peak,
            'Max_Base_DD': max_base_dd,
            'Prior_Leg_Gain': prior_leg_gain,
            'Vol_Dry_Up': vol_dry_up,
            'Has_Breakaway_Gap': has_breakaway_gap,
            'Is_Gap_And_Hold': is_gap_and_hold,
            'Is_IPO_Gap': is_ipo_gap,
            'Gap_Days_Ago': gap_days_ago,
            'Gap_Pct': gap_pct,
            'Gap_Day_Low': gap_day_low,
            'Gap_RVOL': gap_rvol,
            'Is_First_Consolidation': is_first_consolidation,
            'First_Consol_Days': first_consol_days,
            'First_Consol_DD': first_consol_dd,
            'First_Breakout_Gain': first_breakout_gain,
            'First_Base_Bars': first_base_bars,
            'First_Base_Depth': first_base_depth,
            'First_Vol_Dry_Ratio': first_vol_dry_ratio,
            'Is_Power_Base_Reclaim': is_power_base_reclaim,
            'PB_Imp_Gain': pb_imp_gain,
            'PB_Power_Bars': pb_power_bars,
            'PB_Peak_RVOL': pb_peak_rvol,
            'PB_Base_Days': pb_base_days,
            'PB_Base_DD': pb_base_dd,
            'PB_From_Peak': pb_from_peak,
            'PB_Dist_10SMA': pb_dist_10sma,
            'PB_Vol_Dry': pb_vol_dry,
            **rec50,
            **tl_rec,
            **dv_rs200
        })

        
    res_df = pd.DataFrame(results)
    
    if res_df.empty:
        return pd.DataFrame(columns=[
            'Ticker', 'Current_Price', 'High_52W', 'Low_52W', 'Pct_From_High', 'Pct_From_Low', 'Avg_Volume',
            'Return_1W', 'Return_1M', 'Return_3M', 'Return_6M',
            'RS_Composite', 'RS_Percentile',
            'SMA_10', 'EMA_10', 'EMA_20', 'SMA_50', 'SMA_100', 'SMA_200', 'SMA_50_Rising', 'SMA_200_Rising', 'Base_Low_Price', 'Listing_Bars', 'Listing_Day_Low', 'Reclaimed_10_SMA', 'Days_Since_Peak', 'Max_Base_DD', 'Prior_Leg_Gain', 'Vol_Dry_Up',
            'Has_Breakaway_Gap', 'Is_Gap_And_Hold', 'Is_IPO_Gap', 'Gap_Days_Ago', 'Gap_Pct', 'Gap_Day_Low', 'Gap_RVOL',
            'Is_First_Consolidation', 'First_Consol_Days', 'First_Consol_DD', 'First_Breakout_Gain', 'First_Base_Bars', 'First_Base_Depth', 'First_Vol_Dry_Ratio',
            'Is_Power_Base_Reclaim', 'PB_Imp_Gain', 'PB_Power_Bars', 'PB_Peak_RVOL', 'PB_Base_Days', 'PB_Base_DD', 'PB_From_Peak', 'PB_Dist_10SMA', 'PB_Vol_Dry',
            'Is_50_Reclaim', 'Rec50_Date', 'Rec50_Days_Ago', 'Rec50_Prior_Gain', 'Rec50_Base_DD', 'Rec50_Base_Days', 'Rec50_Below_50_Days', 'Rec50_RVOL', 'Rec50_Risk_PDL',
            'Is_TL_Reclaim', 'TL_Type', 'TL_Desc', 'TL_Date', 'TL_Days_Ago', 'TL_Gain_Pct', 'TL_RVOL', 'TL_Prior_Gain', 'TL_Base_DD', 'TL_Base_Days', 'TL_Below_MA_Days', 'TL_Vs_52H', 'TL_Risk_PDL',
            'Is_RS_Above_200MA', 'RS200_Cross_Date', 'RS200_Days_Ago', 'RS200_Dist_Pct', 'RS200_Pre_Below', 'RS200_MA1_Cross', 'RS200_NH_Before_Price', 'RS_ROC_1M', 'Max_RVOL_20D', 'RS200_Phase'
        ])
        
    # Rank and calculate percentile (0-99)
    res_df['RS_Percentile'] = res_df['RS_Composite'].rank(pct=True) * 99
    res_df['RS_Percentile'] = res_df['RS_Percentile'].fillna(0).round().astype(int)
    
    res_df = res_df.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    
    return res_df


def calculate_industry_rs(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregates stock-level RS into industry rankings.
    
    Args:
        stock_rs: DataFrame from calculate_stock_rs
        universe: DataFrame from data_fetcher.fetch_universe (has Ticker, Sector, Industry)
        
    Returns:
        pd.DataFrame with industry RS rankings and statistics.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame(columns=[
            'Rank', 'Industry', 'Sector', 'Median_RS', 'Mean_RS', 'Pct_Above_70', 'Pct_Near_High',
            'Pct_Above_10MA', 'Stock_Count', 'Top_Stock', 'Top_Stock_RS', 'Industry_Rank_Score'
        ])
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    
    industry_data = []
    
    for industry, group in merged.groupby('Industry'):
        stock_count = len(group)
        if stock_count < MIN_INDUSTRY_STOCKS:
            continue
            
        median_rs = group['RS_Percentile'].median()
        mean_rs = group['RS_Percentile'].mean()
        pct_above_70 = (group['RS_Percentile'] >= 70).mean() * 100
        pct_near_high = (group['Pct_From_High'] >= -10).mean() * 100
        valid_10 = group['SMA_10'].notna() if 'SMA_10' in group.columns else pd.Series(False, index=group.index)
        pct_above_10ma = (group.loc[valid_10, 'Current_Price'] > group.loc[valid_10, 'SMA_10']).mean() * 100 if valid_10.any() else 0.0
        
        sector_mode = group['Sector'].mode()
        sector = sector_mode.iloc[0] if not sector_mode.empty else group['Sector'].iloc[0]
        
        top_stock_idx = group['RS_Percentile'].idxmax()
        top_stock = group.loc[top_stock_idx, 'Ticker']
        top_stock_rs = group.loc[top_stock_idx, 'RS_Percentile']
        
        industry_rank_score = 0.50 * median_rs + 0.30 * pct_above_70 + 0.20 * pct_near_high
        
        industry_data.append({
            'Industry': industry,
            'Sector': sector,
            'Median_RS': median_rs,
            'Mean_RS': mean_rs,
            'Pct_Above_70': pct_above_70,
            'Pct_Near_High': pct_near_high,
            'Pct_Above_10MA': pct_above_10ma,
            'Stock_Count': stock_count,
            'Top_Stock': top_stock,
            'Top_Stock_RS': top_stock_rs,
            'Industry_Rank_Score': industry_rank_score
        })
        
    ind_df = pd.DataFrame(industry_data)
    
    if ind_df.empty:
        return pd.DataFrame(columns=[
            'Rank', 'Industry', 'Sector', 'Median_RS', 'Mean_RS', 'Pct_Above_70', 'Pct_Near_High',
            'Pct_Above_10MA', 'Stock_Count', 'Top_Stock', 'Top_Stock_RS', 'Industry_Rank_Score'
        ])
        
    ind_df = ind_df.sort_values(by='Industry_Rank_Score', ascending=False).reset_index(drop=True)
    ind_df.insert(0, 'Rank', ind_df.index + 1)
    
    return ind_df


def calculate_sector_index_rs(
    sector_prices: dict,
    benchmark: pd.Series,
    index_meta: dict = None,
    index_ohlcv: dict = None,
) -> pd.DataFrame:
    """
    Direct RS comparison of NSE sectoral, thematic, and broad indices vs Nifty 50.
    
    Args:
        sector_prices: dict of {index_name: close_series}
        benchmark: pd.Series of Nifty 50 Close
        index_meta: optional dict of {index_name: {Category, Advances, Declines, ...}}
        index_ohlcv: optional dict of {index_name: OHLCV DataFrame}
        
    Returns:
        pd.DataFrame with index rankings based on relative strength vs benchmark.
    """
    cols_empty = [
        'Rank', 'Sector_Index', 'Category', 'Current_Price', 'Pct_From_High',
        'Max_Base_DD', 'Return_1W', 'Return_1M', 'Return_3M', 'Return_6M',
        'RS_Spread_1M', 'RS_Spread_3M', 'RS_Spread_6M', 'Composite_RS',
        'Advances', 'Declines',
    ]
    if benchmark.empty:
        return pd.DataFrame(columns=cols_empty)
        
    def get_returns(series):
        if series.empty:
            return pd.Series({'1W': 0.0, '1M': 0.0, '3M': 0.0, '6M': 0.0})
        current = series.iloc[-1]
        
        def r(days):
            if len(series) > days:
                past = series.iloc[-days-1]
            elif len(series) > 1:
                past = series.iloc[0]
            else:
                past = current
            if past == 0 or pd.isna(past): return 0.0
            return (current / past) - 1.0
            
        return pd.Series({'1W': r(5), '1M': r(21), '3M': r(63), '6M': r(126)})
        
    bm_ret = get_returns(benchmark)
    
    res = []
    for sec, series in sector_prices.items():
        if series is None or series.empty:
            continue
            
        sec_ret = get_returns(series)
        spread_1m = (sec_ret['1M'] - bm_ret['1M']) * 100
        spread_3m = (sec_ret['3M'] - bm_ret['3M']) * 100
        spread_6m = (sec_ret['6M'] - bm_ret['6M']) * 100
        comp_rs = 0.40 * spread_6m + 0.35 * spread_3m + 0.25 * spread_1m

        current_val = float(series.iloc[-1])
        high_52w = float(series.max())
        pct_from_high = ((current_val / high_52w) - 1.0) * 100.0 if high_52w > 0 else 0.0

        recent_90 = series.tail(90)
        peak_90 = float(recent_90.max())
        low_after_peak = float(recent_90.loc[recent_90.idxmax():].min()) if len(recent_90) > 0 else current_val
        base_dd = ((low_after_peak / peak_90) - 1.0) * 100.0 if peak_90 > 0 else 0.0

        meta = (index_meta or {}).get(sec, {})
        res.append({
            'Sector_Index': sec,
            'Category': meta.get('Category', 'Sectoral'),
            'Current_Price': current_val,
            'Pct_From_High': pct_from_high,
            'Max_Base_DD': base_dd,
            'Return_1W': sec_ret['1W'] * 100,
            'Return_1M': sec_ret['1M'] * 100,
            'Return_3M': sec_ret['3M'] * 100,
            'Return_6M': sec_ret['6M'] * 100,
            'RS_Spread_1M': spread_1m,
            'RS_Spread_3M': spread_3m,
            'RS_Spread_6M': spread_6m,
            'Composite_RS': comp_rs,
            'Advances': meta.get('Advances'),
            'Declines': meta.get('Declines'),
        })
        
    df = pd.DataFrame(res)
    if df.empty:
        return pd.DataFrame(columns=cols_empty)
        
    df = df.sort_values(by='Composite_RS', ascending=False).reset_index(drop=True)
    df.insert(0, 'Rank', df.index + 1)
    return df


def find_leaders_in_leading_groups(stock_rs: pd.DataFrame, industry_rs: pd.DataFrame, universe: pd.DataFrame, 
                                  top_n_industries: int = 15, min_rs: int = 80) -> pd.DataFrame:
    """
    Finds the strongest stocks within the strongest industries.
    
    Args:
        stock_rs: DataFrame from calculate_stock_rs
        industry_rs: DataFrame from calculate_industry_rs
        universe: DataFrame with Universe data
        top_n_industries: number of top industries to consider
        min_rs: minimum RS percentile a stock must have to be considered a leader
        
    Returns:
        pd.DataFrame containing the leading stocks in the leading industries.
    """
    if industry_rs.empty or stock_rs.empty or universe.empty:
        return pd.DataFrame(columns=[
            'Ticker', 'Industry', 'Sector', 'Current_Price', 'High_52W', 'Pct_From_High', 
            'RS_Percentile', 'Return_3M', 'Return_6M', 'Avg_Volume', 'Industry_Rank'
        ])
        
    top_inds = industry_rs.head(top_n_industries)[['Industry', 'Rank']].rename(columns={'Rank': 'Industry_Rank'})
    
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    merged = merged.merge(top_inds, on='Industry', how='inner')
    
    filtered = merged[merged['RS_Percentile'] >= min_rs]
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    
    cols = ['Ticker', 'Industry', 'Sector', 'Current_Price', 'High_52W', 'Pct_From_High', 
            'Return_3M', 'Return_6M', 'RS_Percentile', 'Industry_Rank', 'Avg_Volume',
            'EMA_10', 'EMA_20', 'SMA_50', 'SMA_100', 'SMA_200', 'Days_Since_Peak', 'Max_Base_DD', 'Prior_Leg_Gain', 'Vol_Dry_Up']
    
    # Only return columns that exist (in case of changes)
    existing_cols = [col for col in cols if col in filtered.columns]
    
    return filtered[existing_cols]

def find_basing_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """Finds stocks consolidating in constructive Stage 2 bases."""
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    
    if 'Days_Since_Peak' not in merged.columns:
        return pd.DataFrame()
        
    # Valid MAs check
    valid_ma = merged[['SMA_50', 'SMA_200']].notna().all(axis=1)
    df = merged[valid_ma].copy()
    if df.empty:
        return df

    # Stage 2 Trend Template:
    # 1. Moving Average Alignment: Current Price > 50 SMA > 200 SMA
    ma_align = (df['Current_Price'] > df['SMA_50']) & (df['SMA_50'] > df['SMA_200'])
    
    # 2. Upward Trend Slopes: 200 SMA and 50 SMA rising
    rising_ma = (df['SMA_200_Rising'] == True) & (df['SMA_50_Rising'] == True)
    
    # 3. Base support: Base low must not violate deeply below the 200 SMA (support respected)
    base_floor = df['Base_Low_Price'] >= (df['SMA_200'] * 0.95)
    
    # 4. Above 52W low by at least 25%
    low_clearance = df['Pct_From_Low'] >= 25.0
    
    # 5. Base context: 25-150 days consolidation, max drawdown <= 35%, within 35% of 52W high
    base_cond = (df['Days_Since_Peak'] >= 25) & (df['Days_Since_Peak'] <= 150)
    dd_cond = (df['Max_Base_DD'] >= -35.0) & (df['Pct_From_High'] >= -35.0)
    
    # 6. Prior momentum
    prior_leg_cond = (df['Prior_Leg_Gain'] >= 25.0) | (df['Return_3M'] >= 25.0) | (df['Return_6M'] >= 25.0)
    
    filtered = df[ma_align & rising_ma & base_floor & low_clearance & base_cond & dd_cond & prior_leg_cond].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    
    return filtered


def find_reclaimed_10_sma_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds Stage 2 stocks that consolidated for >=15 bars and reclaimed their 10-day SMA in the last 5 days.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    
    if 'Reclaimed_10_SMA' not in merged.columns or 'Days_Since_Peak' not in merged.columns:
        return pd.DataFrame()
        
    # Valid MAs check
    valid_ma = merged[['SMA_10', 'SMA_50', 'SMA_200']].notna().all(axis=1)
    df = merged[valid_ma].copy()
    if df.empty:
        return df

    # 1. Reclaimed 10 SMA in the last 5 days
    reclaim_cond = df['Reclaimed_10_SMA'] == True
    
    # 2. Stage 2 Trend Template:
    # Current Price > 50 SMA > 200 SMA
    ma_align = (df['Current_Price'] > df['SMA_50']) & (df['SMA_50'] > df['SMA_200'])
    # 200 SMA rising
    rising_ma = df['SMA_200_Rising'] == True
    # Base low respecting 200 SMA
    base_floor = df['Base_Low_Price'] >= (df['SMA_200'] * 0.95)
    # Above 52W low by >= 25%
    low_clearance = df['Pct_From_Low'] >= 25.0
    # Prior uptrend / momentum
    prior_cond = (df['Prior_Leg_Gain'] >= 25.0) | (df['Return_3M'] >= 25.0) | (df['Return_6M'] >= 25.0)
    
    # 3. Consolidation: >= 15 bars, max depth up to 35%
    base_cond = (df['Days_Since_Peak'] >= 15) & (df['Days_Since_Peak'] <= 150)
    dd_cond = (df['Max_Base_DD'] >= -35.0) & (df['Pct_From_High'] >= -35.0)
    
    filtered = df[reclaim_cond & ma_align & rising_ma & base_floor & low_clearance & prior_cond & base_cond & dd_cond].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    
    return filtered


def find_ipo_reclaimed_10_sma_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds newly listed / IPO stocks (15 to 150 trading days history) that consolidated and reclaimed their 10 SMA.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    
    if 'Reclaimed_10_SMA' not in merged.columns or 'Listing_Bars' not in merged.columns:
        return pd.DataFrame()
        
    # Check valid 10 SMA
    valid_ma = merged['SMA_10'].notna()
    df = merged[valid_ma].copy()
    if df.empty:
        return df

    # 1. IPO Listing Age: between 15 and 150 trading days
    ipo_age = (df['Listing_Bars'] >= 15) & (df['Listing_Bars'] <= 150)
    
    # 2. Reclaimed 10 SMA in the last 5 days
    reclaim_cond = df['Reclaimed_10_SMA'] == True
    
    # 3. IPO Support & Trend:
    # - Price above listing day low (no broken IPOs)
    floor_cond = df['Current_Price'] >= df['Listing_Day_Low']
    # - If 20 EMA is available, Price > 20 EMA
    ema20_cond = df['EMA_20'].isna() | (df['Current_Price'] >= df['EMA_20'])
    # - If 50 SMA is available, Price > 50 SMA
    sma50_cond = df['SMA_50'].isna() | (df['Current_Price'] >= df['SMA_50'])
    
    # 4. Prior IPO Run-Up / Demand: gained >= 15% from listing low to high OR from recent low
    momentum_cond = (df['Pct_From_Low'] >= 15.0) | (df['Prior_Leg_Gain'] >= 15.0) | (df['Return_1M'] >= 10.0)
    
    # 5. Consolidation: >= 8 bars base, max depth <= 35%
    base_cond = (df['Days_Since_Peak'] >= 8) & (df['Days_Since_Peak'] <= 120)
    dd_cond = (df['Max_Base_DD'] >= -35.0) & (df['Pct_From_High'] >= -35.0)
    
    filtered = df[ipo_age & reclaim_cond & floor_cond & ema20_cond & sma50_cond & momentum_cond & base_cond & dd_cond].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    
    return filtered


def find_launch_pad_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """Finds Stage 2 stocks resting on tight MA clusters with 10 EMA above 20 EMA near 50 SMA."""
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    
    if 'Days_Since_Peak' not in merged.columns:
        return pd.DataFrame()
    
    # Valid MAs
    valid_ma = merged[['EMA_10', 'EMA_20', 'SMA_50', 'SMA_200']].notna().all(axis=1)
    df = merged[valid_ma].copy()
    if df.empty:
        return df

    # 1. 10 EMA above 20 EMA
    ema_cond = df['EMA_10'] >= df['EMA_20']

    # 2. Tightness with 50 SMA (MA cluster within 8%)
    df['MA_Max'] = df[['EMA_10', 'EMA_20', 'SMA_50']].max(axis=1)
    df['MA_Min'] = df[['EMA_10', 'EMA_20', 'SMA_50']].min(axis=1)
    bunching_cond = (df['MA_Max'] / df['MA_Min'] - 1) <= 0.08

    # 3. Price near the MA cluster
    price_cond = (df['Current_Price'] >= df['MA_Min'] * 0.96) & (df['Current_Price'] <= df['MA_Max'] * 1.08)

    # 4. Stage 2 Trend Template:
    # 50 SMA > 200 SMA and Price > 200 SMA
    ma_align = (df['Current_Price'] > df['SMA_200']) & (df['SMA_50'] > df['SMA_200'])
    # 200 SMA rising
    rising_ma = df['SMA_200_Rising'] == True
    # Base low respecting 200 SMA
    base_floor = df['Base_Low_Price'] >= (df['SMA_200'] * 0.95)
    # Above 52W low by >= 25%
    low_clearance = df['Pct_From_Low'] >= 25.0

    # 5. Base context
    base_days = (df['Days_Since_Peak'] >= 15) & (df['Days_Since_Peak'] <= 150)
    dd_cond = (df['Max_Base_DD'] >= -30.0) & (df['Pct_From_High'] >= -25.0)

    # 6. Prior trend / momentum
    prior_cond = (df['Prior_Leg_Gain'] >= 25.0) | (df['Return_3M'] >= 25.0) | (df['Return_6M'] >= 25.0)

    filtered = df[ema_cond & bunching_cond & price_cond & ma_align & rising_ma & base_floor & low_clearance & base_days & dd_cond & prior_cond].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)

    filtered = filtered.drop(columns=['MA_Max', 'MA_Min'])
    return filtered


def find_breakaway_gap_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds High Volume Breakaway / Institutional Gap Up stocks (occurred today or yesterday).
    Criteria:
    - Gap up >= 2.5% on Day 1
    - Relative Volume >= 1.8x
    - In an uptrend or Stage 2 structure: Price > 50 SMA (or within 2%), Price > 200 SMA (if available)
    - Within 25% of 52-week high (not a deep downtrend dead-cat bounce)
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Has_Breakaway_Gap' not in merged.columns:
        return pd.DataFrame()
        
    df = merged[merged['Has_Breakaway_Gap'] == True].copy()
    if df.empty:
        return df
        
    # Trend alignment: Above or within 2% of 50 SMA
    trend_50 = df['SMA_50'].isna() | (df['Current_Price'] >= df['SMA_50'] * 0.98)
    # Above 200 SMA if available
    trend_200 = df['SMA_200'].isna() | (df['Current_Price'] >= df['SMA_200'] * 0.95)
    # Proximity to 52W high: within 28% of 52W high
    near_high = df['Pct_From_High'] >= -28.0
    
    filtered = df[trend_50 & trend_200 & near_high].copy()
    filtered = filtered.sort_values(by=['Gap_Days_Ago', 'Gap_RVOL'], ascending=[True, False]).reset_index(drop=True)
    return filtered


def find_gap_and_hold_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds stocks that had a high-volume gap up 2 to 10 trading days ago and are now
    orderly consolidating/holding above the gap-day low.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_Gap_And_Hold' not in merged.columns:
        return pd.DataFrame()
        
    df = merged[merged['Is_Gap_And_Hold'] == True].copy()
    if df.empty:
        return df
        
    # Above 50 SMA and 200 SMA
    trend_50 = df['SMA_50'].isna() | (df['Current_Price'] >= df['SMA_50'] * 0.98)
    trend_200 = df['SMA_200'].isna() | (df['Current_Price'] >= df['SMA_200'] * 0.95)
    near_high = df['Pct_From_High'] >= -25.0
    
    filtered = df[trend_50 & trend_200 & near_high].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    return filtered


def find_ipo_gap_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds IPO / recent listing stocks (15 to 150 trading days) with an institutional gap up.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_IPO_Gap' not in merged.columns:
        return pd.DataFrame()
        
    df = merged[merged['Is_IPO_Gap'] == True].copy()
    if df.empty:
        return df
        
    # IPO Listing Age & support
    ipo_age = (df['Listing_Bars'] >= 15) & (df['Listing_Bars'] <= 150)
    floor_cond = df['Current_Price'] >= df['Listing_Day_Low']
    near_high = df['Pct_From_High'] >= -25.0
    
    filtered = df[ipo_age & floor_cond & near_high].copy()
    filtered = filtered.sort_values(by='RS_Percentile', ascending=False).reset_index(drop=True)
    return filtered


def find_first_consolidation_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds Stage 2 stocks breaking out of a big base (4 to 9 months) and now forming their
    FIRST orderly consolidation / flag / pause right above the base pivot.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()
        
    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_First_Consolidation' not in merged.columns:
        return pd.DataFrame()
        
    df = merged[merged['Is_First_Consolidation'] == True].copy()
    if df.empty:
        return df
        
    # Stage 2 trend alignment: Price > 200 SMA, 50 SMA > 200 SMA, 200 SMA rising
    trend_200 = df['SMA_200'].notna() & (df['Current_Price'] > df['SMA_200'])
    trend_50 = df['SMA_50'].notna() & (df['SMA_50'] > df['SMA_200'])
    
    # RS Filter: RS >= 75
    rs_cond = df['RS_Percentile'] >= 75
    
    # Orderly pause: within 14% of peak
    pullback_cond = df['First_Consol_DD'] >= -14.0
    
    filtered = df[trend_200 & trend_50 & rs_cond & pullback_cond].copy()
    filtered = filtered.sort_values(by=['RS_Percentile', 'First_Consol_Days'], ascending=[False, True]).reset_index(drop=True)
    return filtered


def backfill_industry_10ma_history(history_df: pd.DataFrame, prices: dict, universe: pd.DataFrame) -> pd.DataFrame:
    """Fills missing historical Pct_Above_10MA values in industry_rs_history using 1y price histories."""
    if history_df.empty or not prices or universe.empty:
        return history_df

    df = history_df.copy()
    if 'Pct_Above_10MA' not in df.columns:
        df['Pct_Above_10MA'] = np.nan

    missing_dates = df.loc[df['Pct_Above_10MA'].isna(), 'Date'].unique()
    if len(missing_dates) == 0:
        return df

    ticker_to_ind = dict(zip(universe['Ticker'], universe['Industry']))
    ind_series_map = {}
    for t, p_df in prices.items():
        ind = ticker_to_ind.get(t)
        if not ind or p_df is None or p_df.empty or 'Close' not in p_df.columns:
            continue
        c = p_df['Close'].dropna()
        if len(c) < 10:
            continue
        sma10 = c.rolling(window=10).mean()
        valid = sma10.notna()
        if valid.any():
            s_above = (c[valid] > sma10[valid])
            if hasattr(s_above.index, 'tz') and s_above.index.tz is not None:
                s_above.index = s_above.index.tz_localize(None)
            ind_series_map.setdefault(ind, []).append(s_above)

    for d_str in missing_dates:
        ts = pd.Timestamp(d_str) + pd.Timedelta(hours=23, minutes=59)
        mask_date = (df['Date'] == d_str) & df['Pct_Above_10MA'].isna()
        for ind in df.loc[mask_date, 'Industry'].unique():
            series_list = ind_series_map.get(ind, [])
            if not series_list:
                continue
            above_flags = []
            for s in series_list:
                sub = s[s.index <= ts]
                if not sub.empty:
                    above_flags.append(bool(sub.iloc[-1]))
            if above_flags:
                pct = (sum(above_flags) / len(above_flags)) * 100.0
                df.loc[mask_date & (df['Industry'] == ind), 'Pct_Above_10MA'] = pct

    return df


def find_power_base_reclaim_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds stocks with a strong institutional impulse move (power green candles + volume spikes),
    followed by an orderly multi-week base above 50 SMA, now reclaiming/sitting strictly within 5% of 10 SMA.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()

    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_Power_Base_Reclaim' not in merged.columns:
        return pd.DataFrame()

    df = merged[
        (merged['Is_Power_Base_Reclaim'] == True) &
        (merged['RS_Percentile'] >= 65) &
        (merged['Avg_Volume'] >= 15000)
    ].copy()
    if df.empty:
        return df

    df = df.sort_values(by=['PB_Imp_Gain', 'PB_Peak_RVOL'], ascending=[False, False]).reset_index(drop=True)
    return df


def find_reclaimed_50_sma_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds Stage-2 stocks with strong prior advances that pulled back cleanly above the rising 200 SMA
    and reclaimed their 50 SMA + 10/20 EMAs within the last 10 sessions while holding gains.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()

    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_50_Reclaim' not in merged.columns:
        return pd.DataFrame()

    df = merged[
        (merged['Is_50_Reclaim'] == True) &
        (merged['RS_Percentile'] >= 60) &
        (merged['Avg_Volume'] >= 15000)
    ].copy()
    if df.empty:
        return df

    df = df.sort_values(by=['Rec50_Days_Ago', 'RS_Percentile'], ascending=[True, False]).reset_index(drop=True)
    return df


def find_rs_above_200ma_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds Awakening Movers: dormant/underperforming stocks (below RS/Price 200 SMA or tight coil)
    that broke out with RS >= 75, RS 1M ROC >= +10%, Price ROC (1M >= 14%, 2W >= 11%, 1W >= 6%), and >= 3x RVOL.
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()

    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_RS_Above_200MA' not in merged.columns:
        return pd.DataFrame()

    df = merged[
        (merged['Is_RS_Above_200MA'] == True) &
        (merged['RS_Percentile'] >= 75) &
        (merged['Avg_Volume'] >= 15000)
    ].copy()
    if df.empty:
        return df

    df = df.sort_values(
        by=['RS_Percentile', 'RS_ROC_1M', 'Max_RVOL_20D'],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    return df


def find_tl_reclaim_stocks(stock_rs: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """
    Finds Stage-2 stocks inside an ongoing consolidation breaking a downward slant trendline
    or flat shelf while reclaiming/launching off the 10 SMA or 50 SMA (last 7 sessions).
    """
    if stock_rs.empty or universe.empty:
        return pd.DataFrame()

    merged = stock_rs.merge(universe[['Ticker', 'Sector', 'Industry']], on='Ticker', how='inner')
    if 'Is_TL_Reclaim' not in merged.columns:
        return pd.DataFrame()

    df = merged[
        (merged['Is_TL_Reclaim'] == True) &
        (merged['RS_Percentile'] >= 60) &
        (merged['Avg_Volume'] >= 15000)
    ].copy()
    if df.empty:
        return df

    df = df.sort_values(by=['TL_Days_Ago', 'RS_Percentile', 'TL_RVOL'], ascending=[True, False, False]).reset_index(drop=True)
    return df
