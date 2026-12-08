import os
import sys
import time
import requests
import pandas as pd
import numpy as np
import yfinance as yf
import warnings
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


def backfill_missing_latest_bars(prices: dict, universe: pd.DataFrame, benchmark: pd.Series) -> int:
    """
    Appends the latest NSE trading-day OHLCV bar from TradingView when Yahoo Finance
    returns NaN/lags behind the benchmark's latest session date.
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
        if tv_dt > bench_latest:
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
