import os
import io
import sys
import time
import pickle
import zipfile
import requests
import pandas as pd
import numpy as np
import yfinance as yf
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from . import config

warnings.filterwarnings('ignore')

def fetch_universe() -> pd.DataFrame:
    """
    Fetches the full NSE equity universe + industry/sector mapping from TradingView Scanner API.
    
    Returns:
        pd.DataFrame: DataFrame containing universe data.
    """
    url = "https://scanner.tradingview.com/india/scan"
    payload = {
        "filter": [
            {"left": "exchange", "operation": "equal", "right": "NSE"},
            {"left": "typespecs", "operation": "has", "right": ["common"]},
        ],
        "options": {"lang": "en"},
        "symbols": {"query": {"types": []}},
        "columns": [
            "name", "description", "sector", "industry",
            "open", "high", "low", "close", "volume", "average_volume_10d_calc",
            "High.All", "market_cap_basic", "time",
        ],
        "sort": {"sortBy": "name", "sortOrder": "asc"},
        "range": [0, 5000],
    }
    
    response = requests.post(url, json=payload)
    response.raise_for_status()
    data = response.json().get('data', [])
    
    rows = [row['d'] for row in data]
    
    df = pd.DataFrame(rows, columns=[
        'Symbol', 'Name', 'Sector', 'Industry', 'Open', 'High', 'Low', 'Close',
        'Volume', 'Avg_Volume_10D', 'High_All_Time', 'Market_Cap', 'TV_Time'
    ])
    
    df['Ticker'] = df['Symbol'] + '.NS'
    
    # Cache the industry mapping
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    df[['Ticker', 'Sector', 'Industry']].to_csv(config.INDUSTRY_MAP_CACHE, index=False)
    
    print(f"Fetched {len(df)} stocks from TradingView universe.")
    return df

def fetch_prices(tickers: list, period: str = '1y', batch_size: int = 80) -> dict:
    """
    Bulk downloads OHLCV data via yfinance in batches.
    
    Args:
        tickers (list): List of ticker symbols to download.
        period (str): Data period to fetch (e.g. '1y').
        batch_size (int): Number of tickers per batch.
        
    Returns:
        dict: A dictionary mapping ticker strings to their OHLCV DataFrames.
    """
    result = {}
    total_batches = (len(tickers) + batch_size - 1) // batch_size
    
    for i in range(total_batches):
        batch_tickers = tickers[i*batch_size : (i+1)*batch_size]
        chunk_str = " ".join(batch_tickers)
        
        success = False
        data = None
        for attempt in range(2):
            try:
                data = yf.download(chunk_str, period=period, progress=False, threads=True, group_by='ticker')
                success = True
                break
            except Exception as e:
                print(f"Batch {i+1} failed: {e}. Retrying in 2s...")
                time.sleep(2)
                
        if not success or data is None or data.empty:
            print(f"Failed to fetch data for batch {i+1}.")
            continue
            
        loaded_count = 0
        min_bars = getattr(config, 'MIN_TRADING_DAYS', 15)
        if len(batch_tickers) == 1:
            ticker = batch_tickers[0]
            df = data.copy()
            if isinstance(df.columns, pd.MultiIndex):
                # Flatten the MultiIndex returned by newer yfinance versions
                df.columns = [col[0] for col in df.columns]
            if 'Close' in df.columns:
                df = df.dropna(subset=['Close']).copy()
            if len(df) >= min_bars:
                result[ticker] = df
                loaded_count += 1
        else:
            for ticker in batch_tickers:
                if ticker in data:
                    df = data[ticker].copy()
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = [col[0] for col in df.columns]
                    if 'Close' in df.columns:
                        df = df.dropna(subset=['Close']).copy()
                    if len(df) >= min_bars:
                        result[ticker] = df
                        loaded_count += 1
                        
        print(f"Batch {i+1}/{total_batches} complete ({loaded_count} tickers loaded)")
        
    return result

def fetch_sectoral_indices(period: str = '1y') -> dict:
    """
    Downloads all NSE sectoral index histories.
    
    Returns:
        dict: A dictionary mapping index names to their Close price pd.Series.
    """
    # Use config indices, with fallback if not found
    indices = getattr(config, 'SECTORAL_INDICES', {
        "Nifty Bank": "^NSEBANK",
        "Nifty IT": "^CNXIT",
        "Nifty Auto": "^CNXAUTO",
        "Nifty FMCG": "^CNXFMCG",
        "Nifty Metal": "^CNXMETAL",
        "Nifty Pharma": "^CNXPHARMA",
        "Nifty Realty": "^CNXREALTY",
        "Nifty Energy": "^CNXENERGY",
        "Nifty Infra": "^CNXINFRA",
        "Nifty Media": "^CNXMEDIA",
        "Nifty PSU Bank": "^CNXPSUBANK",
        "Nifty Financial Services": "NIFTY_FIN_SERVICE.NS",
        "Nifty Private Bank": "NIFTY_PVT_BANK.NS",
        "Nifty Healthcare": "NIFTY_HEALTHCARE.NS",
        "Nifty Consumer Durables": "NIFTY_CONSR_DURBL.NS",
        "Nifty Oil & Gas": "NIFTY_OIL_AND_GAS.NS",
        "Nifty Commodities": "^CNXCMDT",
        "Nifty Consumption": "^CNXCONSUM",
        "Nifty PSE": "^CNXPSE",
        "Nifty Services": "^CNXSERVICE",
        "Nifty MNC": "^CNXMNC",
    })
    
    result = {}
    for name, ticker in indices.items():
        try:
            data = yf.download(ticker, period=period, progress=False, threads=False)
            if data is not None and not data.empty:
                df = data.copy()
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = [col[0] for col in df.columns]
                if 'Close' in df.columns:
                    result[name] = df['Close'].dropna()
        except Exception as e:
            print(f"Failed to fetch index {name} ({ticker}): {e}")
            
    return result

def fetch_benchmark(symbol: str = '^NSEI', period: str = '1y') -> pd.Series:
    """
    Downloads the benchmark (Nifty 50) Close series.
    
    Returns:
        pd.Series: Close prices for the benchmark.
    """
    try:
        data = yf.download(symbol, period=period, progress=False, threads=False)
        if data is not None and not data.empty:
            df = data.copy()
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [col[0] for col in df.columns]
            if 'Close' in df.columns:
                return df['Close'].dropna()
    except Exception as e:
        print(f"Failed to fetch benchmark {symbol}: {e}")
        
    return pd.Series(dtype=float)


def _infer_tv_latest_date(universe: pd.DataFrame) -> pd.Timestamp:
    """Return the modal NSE trading date from TradingView TV_Time, capped at today IST."""
    if universe is None or universe.empty or 'TV_Time' not in universe.columns:
        return None
    ts_vals = pd.to_numeric(universe['TV_Time'], errors='coerce').dropna()
    if ts_vals.empty:
        return None
    dt_vals = pd.to_datetime(ts_vals, unit='s', utc=True).dt.tz_convert('Asia/Kolkata').dt.tz_localize(None).dt.normalize()
    today_ist = pd.Timestamp.now(tz='Asia/Kolkata').tz_localize(None).normalize()
    dt_vals = dt_vals[dt_vals <= today_ist]
    if dt_vals.empty:
        return None
    return dt_vals.mode().iloc[0]


def _resolve_target_dates(benchmark: pd.Series, universe: pd.DataFrame = None, max_bars: int = 280) -> list:
    """Combine benchmark dates with any newer weekdays up to TradingView's latest session."""
    b_idx = pd.to_datetime(benchmark.index)
    if b_idx.tz is not None:
        b_idx = b_idx.tz_convert('Asia/Kolkata').tz_localize(None)
    dates_set = {d.normalize() for d in b_idx}
    bench_max = max(dates_set) if dates_set else None
    tv_latest = _infer_tv_latest_date(universe)
    if tv_latest is not None and (bench_max is None or tv_latest > bench_max):
        start_ext = (bench_max + pd.Timedelta(days=1)) if bench_max is not None else (tv_latest - pd.Timedelta(days=14))
        for d in pd.bdate_range(start_ext, tv_latest)[-10:]:
            dates_set.add(d.normalize())
    return sorted(dates_set)[-max_bars:]


def backfill_missing_latest_bars(prices: dict, universe: pd.DataFrame, benchmark: pd.Series) -> int:
    """
    Appends the latest NSE trading-day OHLCV bar from TradingView when Yahoo Finance
    returns NaN/lags behind the latest NSE session date.
    """
    if not prices or universe is None or universe.empty or benchmark is None or benchmark.empty:
        return 0
    required = {'Ticker', 'Open', 'High', 'Low', 'Close', 'Volume', 'TV_Time'}
    if not required.issubset(universe.columns):
        return 0

    bench_latest = pd.Timestamp(benchmark.index.max())
    if bench_latest.tzinfo is not None:
        bench_latest = bench_latest.tz_convert('Asia/Kolkata').tz_localize(None)
    bench_latest = bench_latest.normalize()
    tv_latest = _infer_tv_latest_date(universe)
    target_latest = max(bench_latest, tv_latest) if tv_latest is not None else bench_latest

    tv_lookup = universe.set_index('Ticker')
    patched = 0

    for ticker, df in prices.items():
        if df is None or df.empty or ticker not in tv_lookup.index:
            continue
        row = tv_lookup.loc[ticker]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]

        tv_ts = row.get('TV_Time')
        c_val = row.get('Close')
        if pd.isna(tv_ts) or pd.isna(c_val) or float(c_val) <= 0:
            continue

        tv_dt = pd.to_datetime(float(tv_ts), unit='s', utc=True).tz_convert('Asia/Kolkata').tz_localize(None).normalize()
        if tv_dt > target_latest:
            continue

        df_last = pd.Timestamp(df.index.max())
        if df_last.tzinfo is not None:
            df_last = df_last.tz_convert('Asia/Kolkata').tz_localize(None)
        df_last = df_last.normalize()

        if df_last < tv_dt:
            close_f = float(c_val)
            open_f = float(row['Open']) if pd.notna(row.get('Open')) and float(row['Open']) > 0 else close_f
            high_f = float(row['High']) if pd.notna(row.get('High')) and float(row['High']) > 0 else max(open_f, close_f)
            low_f = float(row['Low']) if pd.notna(row.get('Low')) and float(row['Low']) > 0 else min(open_f, close_f)
            vol_f = float(row['Volume']) if pd.notna(row.get('Volume')) else 0.0

            new_bar = {}
            for col in df.columns:
                if col == 'Open': new_bar[col] = open_f
                elif col == 'High': new_bar[col] = high_f
                elif col == 'Low': new_bar[col] = low_f
                elif col in ('Close', 'Adj Close'): new_bar[col] = close_f
                elif col == 'Volume': new_bar[col] = vol_f
                else: new_bar[col] = np.nan

            df.loc[tv_dt] = new_bar
            prices[ticker] = df.sort_index()
            patched += 1

    return patched


def _normalize_df_index(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize DatetimeIndex to tz-naive midnight, sorted and deduplicated."""
    if df is None or df.empty:
        return df
    out = df.copy()
    idx = pd.to_datetime(out.index)
    if idx.tz is not None:
        idx = idx.tz_convert('Asia/Kolkata').tz_localize(None)
    out.index = idx.normalize()
    out = out[~out.index.duplicated(keep='last')].sort_index()
    return out


def _atomic_save_pickle(obj, path: str) -> None:
    """Atomically write pickle cache file so interrupted runs cannot corrupt it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "wb") as f:
        pickle.dump(obj, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp_path, path)


def _new_nse_session(warm_cookies: bool = False) -> requests.Session:
    """Create a browser-header requests session for NSE archive and API endpoints."""
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    })
    if warm_cookies:
        try:
            s.get("https://www.nseindia.com", timeout=10)
        except Exception:
            pass
    return s


def fetch_nse_equity_bhavcopy(date_dt: pd.Timestamp, session: requests.Session = None) -> pd.DataFrame:
    """
    Download official NSE UDiFF CM Bhavcopy CSV for a given trading date.
    Returns DataFrame indexed by TradingView Symbol (EQ preferred, BE fallback).
    """
    s = session or _new_nse_session()
    ymd = pd.Timestamp(date_dt).strftime("%Y%m%d")
    url = f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip"
    try:
        r = s.get(url, timeout=15)
        if r.status_code != 200 or not r.content:
            return pd.DataFrame()
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            csv_name = zf.namelist()[0]
            raw = pd.read_csv(zf.open(csv_name))
        if raw.empty or 'TckrSymb' not in raw.columns:
            return pd.DataFrame()
        # Keep EQ/BE/SM/ST series; prioritize EQ when symbol appears multiple times
        priority = {'EQ': 0, 'BE': 1, 'SM': 2, 'ST': 3}
        raw['_prio'] = raw['SctySrs'].map(priority).fillna(9)
        raw = raw[raw['_prio'] < 9].sort_values('_prio').drop_duplicates(subset=['TckrSymb'], keep='first')
        out = pd.DataFrame({
            'Open': pd.to_numeric(raw['OpnPric'], errors='coerce').values,
            'High': pd.to_numeric(raw['HghPric'], errors='coerce').values,
            'Low': pd.to_numeric(raw['LwPric'], errors='coerce').values,
            'Close': pd.to_numeric(raw['ClsPric'], errors='coerce').values,
            'Volume': pd.to_numeric(raw['TtlTradgVol'], errors='coerce').fillna(0.0).values,
        }, index=raw['TckrSymb'].astype(str).values)
        return out.dropna(subset=['Close'])
    except Exception:
        return pd.DataFrame()


def fetch_prices_cached(
    tickers: list,
    universe: pd.DataFrame,
    benchmark: pd.Series,
    cache_path: str = None,
    force_refresh: bool = False,
) -> dict:
    """
    Hybrid Local OHLCV Cache + Official NSE Bhavcopy + TradingView Latest Bar.
    - Seeds missing/new tickers once via yfinance (split-adjusted 1y history).
    - Catches up any missed trading days via NSE UDiFF Bhavcopy zips.
    - Backfills the latest session from TradingView and auto-refreshes any split/bonus mismatch.
    """
    cache_file = cache_path or config.OHLCV_CACHE_FILE
    min_bars = getattr(config, 'MIN_TRADING_DAYS', 15)
    max_bars = getattr(config, 'CACHE_MAX_BARS', 280)

    store = {}
    if not force_refresh and os.path.exists(cache_file):
        try:
            with open(cache_file, "rb") as f:
                loaded = pickle.load(f)
                if isinstance(loaded, dict):
                    store = loaded
        except Exception as e:
            print(f"  ⚠ Could not read OHLCV cache ({e}); rebuilding fresh...")
            store = {}

    target_dates = _resolve_target_dates(benchmark, universe, max_bars)
    target_latest = target_dates[-1] if target_dates else pd.Timestamp.now(tz='Asia/Kolkata').tz_localize(None).normalize()

    today_str = pd.Timestamp.now().strftime('%Y-%m-%d')
    meta = store.get('__meta__', {}) if isinstance(store.get('__meta__'), dict) else {}
    failed_today = set(meta.get('failed', [])) if meta.get('date') == today_str else set()

    # 1. Seed any missing or under-length tickers from Yahoo Finance
    missing_tickers = [
        t for t in tickers
        if t not in failed_today and (t not in store or store[t] is None or len(store[t]) < min_bars)
    ]
    if missing_tickers:
        print(f"  Seeding {len(missing_tickers)} uncached/new tickers via yfinance...")
        seeded = fetch_prices(missing_tickers, config.YFINANCE_PERIOD, config.YFINANCE_BATCH_SIZE)
        for t, df in seeded.items():
            cols = [c for c in ['Open', 'High', 'Low', 'Close', 'Volume'] if c in df.columns]
            store[t] = _normalize_df_index(df[cols].copy())
        failed_today.update(t for t in missing_tickers if t not in seeded)
    store['__meta__'] = {'date': today_str, 'failed': sorted(failed_today)}

    # Build active price map for current universe
    prices = {}
    for t in tickers:
        if t in store and store[t] is not None and len(store[t]) >= min_bars:
            prices[t] = _normalize_df_index(store[t])

    # 2. Catch up missed trading days via NSE Official UDiFF Bhavcopy
    if prices:
        sample_max_dates = [df.index.max().normalize() for df in prices.values() if not df.empty]
        # Catch up any date between the most common latest cached date and bench_latest
        if sample_max_dates:
            median_last = pd.Series(sample_max_dates).mode().iloc[0]
            if median_last < target_latest:
                missed_dates = [d for d in target_dates if median_last < d <= target_latest][-10:]
                if missed_dates:
                    nse_sess = _new_nse_session()
                    bhav_applied = 0
                    for m_dt in missed_dates:
                        bhav = fetch_nse_equity_bhavcopy(m_dt, nse_sess)
                        if bhav.empty:
                            continue
                        for t, df in prices.items():
                            sym = t.replace('.NS', '')
                            if sym in bhav.index and m_dt not in df.index:
                                r_bh = bhav.loc[sym]
                                df.loc[m_dt] = {
                                    'Open': float(r_bh['Open']) if pd.notna(r_bh['Open']) and float(r_bh['Open']) > 0 else float(r_bh['Close']),
                                    'High': float(r_bh['High']) if pd.notna(r_bh['High']) and float(r_bh['High']) > 0 else float(r_bh['Close']),
                                    'Low': float(r_bh['Low']) if pd.notna(r_bh['Low']) and float(r_bh['Low']) > 0 else float(r_bh['Close']),
                                    'Close': float(r_bh['Close']),
                                    'Volume': float(r_bh['Volume']),
                                }
                                prices[t] = df.sort_index()
                        bhav_applied += 1
                    if bhav_applied:
                        print(f"  ✓ Applied {bhav_applied} NSE Bhavcopy session(s) to OHLCV cache")

    # 3. Ensure latest session from TradingView & guard against corporate splits/bonuses
    tv_patched = backfill_missing_latest_bars(prices, universe, benchmark)

    split_refresh = []
    if universe is not None and not universe.empty and {'Ticker', 'Close', 'TV_Time'}.issubset(universe.columns):
        tv_lookup = universe.set_index('Ticker')
        for t, df in prices.items():
            if df.empty or t not in tv_lookup.index:
                continue
            row = tv_lookup.loc[t]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            tv_ts, tv_c = row.get('TV_Time'), row.get('Close')
            if pd.isna(tv_ts) or pd.isna(tv_c) or float(tv_c) <= 0:
                continue
            tv_dt = pd.to_datetime(float(tv_ts), unit='s', utc=True).tz_convert('Asia/Kolkata').tz_localize(None).normalize()
            df_last_dt = df.index.max().normalize()
            if df_last_dt == tv_dt:
                c_cached = float(df['Close'].iloc[-1])
                if abs((c_cached / float(tv_c)) - 1.0) > 0.12:
                    split_refresh.append(t)

    if split_refresh:
        print(f"  ↻ Refreshing {len(split_refresh)} ticker(s) with split/corporate-action price change...")
        refreshed = fetch_prices(split_refresh, config.YFINANCE_PERIOD, config.YFINANCE_BATCH_SIZE)
        for t, df in refreshed.items():
            cols = [c for c in ['Open', 'High', 'Low', 'Close', 'Volume'] if c in df.columns]
            prices[t] = _normalize_df_index(df[cols].copy())
        backfill_missing_latest_bars(prices, universe, benchmark)

    # 4. Trim & persist cache atomically
    for t, df in prices.items():
        trimmed = df.tail(max_bars).copy()
        prices[t] = trimmed
        store[t] = trimmed
    _atomic_save_pickle(store, cache_file)

    on_latest = sum(1 for df in prices.values() if not df.empty and df.index.max().normalize() >= target_latest)
    print(f"  ✓ Cache ready: {len(prices)} stocks ({on_latest}/{len(prices)} on {target_latest.strftime('%Y-%m-%d')}, TV filled {tv_patched})")
    return prices


def _parse_ind_close_csv(content: bytes, tracked_map: dict, target_date: pd.Timestamp) -> dict:
    """Parse one NSE ind_close_all CSV payload into {canonical_name: row_dict}."""
    rows_out = {}
    df = pd.read_csv(io.BytesIO(content))
    if df.empty or 'Index Name' not in df.columns:
        return rows_out
    for _, r in df.iterrows():
        key_lower = str(r['Index Name']).strip().lower()
        if key_lower not in tracked_map:
            continue
        canon_name = tracked_map[key_lower]
        close_v = pd.to_numeric(r.get('Closing Index Value'), errors='coerce')
        if pd.isna(close_v) or close_v <= 0:
            continue
        open_v = pd.to_numeric(r.get('Open Index Value'), errors='coerce')
        high_v = pd.to_numeric(r.get('High Index Value'), errors='coerce')
        low_v = pd.to_numeric(r.get('Low Index Value'), errors='coerce')
        vol_v = pd.to_numeric(r.get('Volume'), errors='coerce')
        turn_v = pd.to_numeric(r.get('Turnover (Rs. Cr.)'), errors='coerce')
        o = float(open_v) if pd.notna(open_v) and open_v > 0 else float(close_v)
        h = float(high_v) if pd.notna(high_v) and high_v > 0 else max(o, float(close_v))
        l = float(low_v) if pd.notna(low_v) and low_v > 0 else min(o, float(close_v))
        rows_out[canon_name] = {
            'Date': target_date,
            'Open': o,
            'High': h,
            'Low': l,
            'Close': float(close_v),
            'Volume': float(vol_v) if pd.notna(vol_v) else 0.0,
            'Turnover_Cr': float(turn_v) if pd.notna(turn_v) else 0.0,
        }
    return rows_out


def fetch_nse_indices_cached(benchmark: pd.Series, cache_path: str = None, universe: pd.DataFrame = None) -> tuple:
    """
    Fetches and incrementally caches official NSE Broad, Sectoral, Thematic, and Factor indices
    from ind_close_all daily archives + live breadth from nseindia.com/api/allIndices.

    Returns:
        (sector_close_dict, index_ohlcv_dict, index_meta_dict)
    """
    cache_file = cache_path or config.NSE_INDEX_CACHE_FILE
    tracked = getattr(config, 'NSE_TRACKED_INDICES', {})
    tracked_lower = {k.lower(): k for k in tracked.keys()}

    store = {}
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "rb") as f:
                loaded = pickle.load(f)
                if isinstance(loaded, dict):
                    store = loaded
        except Exception:
            store = {}

    target_dates = _resolve_target_dates(benchmark, universe, getattr(config, 'CACHE_MAX_BARS', 280))

    # Determine which dates are missing from the index cache
    cached_dates = set()
    if "Nifty 50" in store and store["Nifty 50"] is not None and not store["Nifty 50"].empty:
        cached_dates = {pd.Timestamp(d).normalize() for d in store["Nifty 50"].index}
    missing_dates = [d for d in target_dates if d not in cached_dates]

    if missing_dates:
        print(f"  Fetching {len(missing_dates)} NSE index daily archive(s)...")
        def _fetch_one(dt_ts):
            s = _new_nse_session()
            dmy = dt_ts.strftime("%d%m%Y")
            url = f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{dmy}.csv"
            try:
                r = s.get(url, timeout=12)
                if r.status_code == 200 and r.content:
                    return dt_ts, _parse_ind_close_csv(r.content, tracked_lower, dt_ts)
            except Exception:
                pass
            return dt_ts, {}

        new_records_by_idx = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_fetch_one, d) for d in missing_dates]
            for fut in as_completed(futs):
                _, parsed = fut.result()
                for idx_name, row_d in parsed.items():
                    new_records_by_idx.setdefault(idx_name, []).append(row_d)

        for idx_name, rec_list in new_records_by_idx.items():
            add_df = pd.DataFrame(rec_list).set_index('Date').sort_index()
            if idx_name in store and store[idx_name] is not None and not store[idx_name].empty:
                merged = pd.concat([store[idx_name], add_df])
                store[idx_name] = _normalize_df_index(merged).tail(config.CACHE_MAX_BARS)
            else:
                store[idx_name] = _normalize_df_index(add_df).tail(config.CACHE_MAX_BARS)

        if store:
            _atomic_save_pickle(store, cache_file)

    # Fetch live advances/declines + 52W High/Low metadata from allIndices API
    index_meta = {}
    for idx_name, cat in tracked.items():
        index_meta[idx_name] = {'Category': cat, 'Advances': None, 'Declines': None, 'Unchanged': None}

    try:
        s_api = _new_nse_session(warm_cookies=True)
        r_api = s_api.get("https://www.nseindia.com/api/allIndices", timeout=12)
        if r_api.status_code == 200:
            for item in r_api.json().get('data', []):
                nm = str(item.get('index', '')).strip().lower()
                sym_nm = str(item.get('indexSymbol', '')).strip().lower()
                canon = tracked_lower.get(nm) or tracked_lower.get(sym_nm)
                if canon:
                    index_meta[canon].update({
                        'Advances': item.get('advances'),
                        'Declines': item.get('declines'),
                        'Unchanged': item.get('unchanged'),
                        'YearHigh': item.get('yearHigh'),
                        'YearLow': item.get('yearLow'),
                        'Pct_Change_1D': item.get('percentChange'),
                    })
    except Exception:
        pass

    sector_close = {}
    index_ohlcv = {}
    for idx_name, df in store.items():
        if df is not None and not df.empty and 'Close' in df.columns:
            index_ohlcv[idx_name] = df
            sector_close[idx_name] = df['Close'].dropna()

    # Fallback to Yahoo if NSE archives completely failed
    if not sector_close:
        print("  ⚠ NSE index archive unavailable, falling back to yfinance...")
        sector_close = fetch_sectoral_indices(config.YFINANCE_PERIOD)

    return sector_close, index_ohlcv, index_meta
