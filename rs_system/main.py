"""
Automated RS System — Main CLI Entry Point
Usage:
    python -m rs_system.main                     # Full scan, all outputs
    python -m rs_system.main --top 30            # Show top 30 stocks in terminal
    python -m rs_system.main --industry "Steel"  # Filter by industry
    python -m rs_system.main --no-dashboard      # Skip HTML generation
    python -m rs_system.main --min-volume 50000  # Override min avg volume filter
"""

import argparse
import sys
import time
import os
import warnings
from datetime import datetime

import pandas as pd

from . import config
from .data_fetcher import (
    fetch_universe,
    fetch_prices,
    fetch_prices_cached,
    fetch_benchmark,
    fetch_sectoral_indices,
    fetch_nse_indices_cached,
    backfill_missing_latest_bars,
)
from .rs_engine import (
    calculate_stock_rs,
    calculate_industry_rs,
    calculate_sector_index_rs,
    find_leaders_in_leading_groups,
    find_basing_stocks,
    find_launch_pad_stocks,
    find_reclaimed_10_sma_stocks,
    find_reclaimed_50_sma_stocks,
    find_tl_reclaim_stocks,
    find_rs_above_200ma_stocks,
    find_ipo_reclaimed_10_sma_stocks,
    find_breakaway_gap_stocks,
    find_gap_and_hold_stocks,
    find_ipo_gap_stocks,
    find_first_consolidation_stocks,
    find_power_base_reclaim_stocks,
    backfill_industry_10ma_history,
)
from .model_book import sync_model_book_cache, build_model_book_assets
from .report import (
    export_all_stocks,
    export_top_industries,
    export_sector_index_rs as export_sector_csv,
    export_leaders,
    generate_dashboard,
)

warnings.filterwarnings("ignore")


def print_banner():
    """Print startup banner."""
    print()
    print("=" * 60)
    print("  // AUTOMATED RELATIVE STRENGTH SYSTEM")
    print("  // NSE Full Market Scanner")
    print(f"  // {datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')}")
    print("=" * 60)
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Automated RS System — Full NSE Market Scanner"
    )
    parser.add_argument(
        "--top", type=int, default=20,
        help="Number of top stocks to display in terminal (default: 20)"
    )
    parser.add_argument(
        "--industry", type=str, default=None,
        help="Filter results to a specific industry (e.g., 'Steel')"
    )
    parser.add_argument(
        "--no-dashboard", action="store_true",
        help="Skip HTML dashboard generation"
    )
    parser.add_argument(
        "--min-volume", type=int, default=None,
        help=f"Override minimum avg volume filter (default: {config.MIN_AVG_VOLUME:,})"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Only fetch universe, skip price downloads (for testing connectivity)"
    )
    parser.add_argument(
        "--staging", action="store_true",
        help="Run using local OHLCV + NSE Index caches and write outputs to staging/ without touching live docs/ or output/"
    )
    parser.add_argument(
        "--force-refresh", action="store_true",
        help="Force full yfinance cache rebuild when running with --staging or cache mode"
    )
    parser.add_argument(
        "--legacy-yfinance", action="store_true",
        help="Bypass local OHLCV cache and download full 1y yfinance batches directly"
    )
    args = parser.parse_args()

    out_dir = config.STAGING_OUTPUT_DIR if args.staging else config.OUTPUT_DIR
    site_dir = config.STAGING_DIR if args.staging else config.SITE_DIR
    hist_dir = config.STAGING_HISTORY_DIR if args.staging else config.HISTORY_DIR

    print_banner()
    if args.staging:
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(site_dir, exist_ok=True)
        os.makedirs(hist_dir, exist_ok=True)
        print("  [STAGING MODE] Live docs/ and output/ will NOT be modified.\n")
    t_start = time.time()

    # ── Step 1: Fetch Universe ──────────────────────────────────────
    print("[1/6] Fetching NSE universe from TradingView...")
    try:
        universe = fetch_universe()
    except Exception as e:
        print(f"\n✗ Failed to fetch universe: {e}")
        print("  Check your internet connection and try again.")
        sys.exit(1)

    # Apply volume filter
    min_vol = args.min_volume if args.min_volume is not None else config.MIN_AVG_VOLUME
    pre_filter = len(universe)
    filters_applied = []

    if min_vol > 0 and 'Avg_Volume_10D' in universe.columns:
        universe = universe[universe['Avg_Volume_10D'].fillna(0) >= min_vol]
        filters_applied.append(f"Avg Volume ≥ {min_vol:,}")

    # Apply market cap filter
    if config.MIN_MARKET_CAP > 0 and 'Market_Cap' in universe.columns:
        universe = universe[universe['Market_Cap'].fillna(0) >= config.MIN_MARKET_CAP]
        filters_applied.append(f"Market Cap ≥ ₹{config.MIN_MARKET_CAP / 1e7:,.0f} Cr")

    # Apply minimum price filter
    if config.MIN_PRICE > 0 and 'Close' in universe.columns:
        universe = universe[universe['Close'].fillna(0) >= config.MIN_PRICE]
        filters_applied.append(f"Price ≥ ₹{config.MIN_PRICE}")

    universe = universe.reset_index(drop=True)
    print(f"  Filters ({', '.join(filters_applied)}): {pre_filter} → {len(universe)} stocks")

    tickers = universe['Ticker'].tolist()

    if args.dry_run:
        print(f"\n✓ Dry run complete. {len(tickers)} tickers ready.")
        print("  Top 10 by market cap:")
        if 'Market_Cap' in universe.columns:
            top_mc = universe.nlargest(10, 'Market_Cap')[['Symbol', 'Sector', 'Industry', 'Close']]
            print(top_mc.to_string(index=False))
        print(f"\n  Unique sectors: {universe['Sector'].nunique()}")
        print(f"  Unique industries: {universe['Industry'].nunique()}")
        return

    # ── Step 2: Fetch Benchmark ─────────────────────────────────────
    print(f"\n[2/6] Fetching benchmark ({config.BENCHMARK_NAME})...")
    benchmark = fetch_benchmark(config.BENCHMARK_SYMBOL, config.YFINANCE_PERIOD)
    if benchmark.empty:
        print("✗ Failed to fetch benchmark. Exiting.")
        sys.exit(1)
    print(f"  ✓ {len(benchmark)} days of benchmark data")

    # ── Step 3: Fetch Stock Prices ──────────────────────────────────
    t_prices = time.time()
    if args.legacy_yfinance and not args.staging:
        print(f"\n[3/6] Downloading price data for {len(tickers)} stocks (legacy yfinance batches of {config.YFINANCE_BATCH_SIZE})...")
        prices = fetch_prices(tickers, config.YFINANCE_PERIOD, config.YFINANCE_BATCH_SIZE)
        patched_cnt = backfill_missing_latest_bars(prices, universe, benchmark)
        print(f"  ✓ {len(prices)} stocks loaded in {time.time() - t_prices:.1f}s (filled {patched_cnt} lagging bars from TradingView)")
    else:
        print(f"\n[3/6] Loading OHLCV data for {len(tickers)} stocks (Local Cache + NSE Bhavcopy + TradingView)...")
        prices = fetch_prices_cached(tickers, universe, benchmark, force_refresh=args.force_refresh)
        print(f"  ✓ {len(prices)} stocks ready in {time.time() - t_prices:.1f}s")

    # ── Step 4: Fetch Sectoral, Thematic & Broad Market Indices ─────
    if args.legacy_yfinance and not args.staging:
        print(f"\n[4/6] Fetching {len(config.SECTORAL_INDICES)} sectoral indices (yfinance)...")
        sector_prices = fetch_sectoral_indices(config.YFINANCE_PERIOD)
        index_ohlcv, index_meta = {}, {}
    else:
        print(f"\n[4/6] Loading {len(config.NSE_TRACKED_INDICES)} NSE Sectoral, Thematic & Market-Cap indices...")
        sector_prices, index_ohlcv, index_meta = fetch_nse_indices_cached(benchmark, universe=universe)
        # Keep Nifty 50 benchmark aligned with official NSE close if Yahoo ^NSEI lags
        nifty_nse = sector_prices.get("Nifty 50")
        b_max = pd.Timestamp(benchmark.index.max())
        if b_max.tzinfo is not None:
            b_max = b_max.tz_convert('Asia/Kolkata').tz_localize(None)
        if nifty_nse is not None and not nifty_nse.empty and nifty_nse.index.max() > b_max.normalize():
            benchmark = nifty_nse
    print(f"  ✓ {len(sector_prices)} indices loaded")

    # ── Step 5: Calculate RS Metrics ────────────────────────────────
    print("\n[5/6] Calculating Relative Strength metrics...")

    stock_rs = calculate_stock_rs(prices, benchmark)
    print(f"  ✓ {len(stock_rs)} stocks rated")

    industry_rs = calculate_industry_rs(stock_rs, universe)
    print(f"  ✓ {len(industry_rs)} industries ranked")

    sector_rs = calculate_sector_index_rs(sector_prices, benchmark, index_meta=index_meta, index_ohlcv=index_ohlcv)
    print(f"  ✓ {len(sector_rs)} NSE indices compared")

    leaders = find_leaders_in_leading_groups(
        stock_rs, industry_rs, universe,
        top_n_industries=config.TOP_INDUSTRIES_COUNT,
        min_rs=config.RS_LEADER_THRESHOLD,
    )
    print(f"  ✓ {len(leaders)} leaders in top {config.TOP_INDUSTRIES_COUNT} industries")

    # ── Step 6: Generate Reports ────────────────────────────────────
    print(f"\n[6/6] Generating reports...")
    
    # --- HISTORY TRACKING ---
    date_stamp = datetime.now().strftime("%Y-%m-%d")
    history_file = os.path.join(hist_dir, "industry_rs_history.csv")
    sector_history_file = os.path.join(hist_dir, "sector_rs_history.csv")
    if args.staging and not os.path.exists(history_file) and os.path.exists(config.INDUSTRY_HISTORY_FILE):
        import shutil
        shutil.copy2(config.INDUSTRY_HISTORY_FILE, history_file)
    if args.staging and not os.path.exists(sector_history_file) and os.path.exists(os.path.join(config.HISTORY_DIR, "sector_rs_history.csv")):
        import shutil
        shutil.copy2(os.path.join(config.HISTORY_DIR, "sector_rs_history.csv"), sector_history_file)
    
    # 1. Prepare today's data for appending
    today_history = industry_rs[['Industry', 'Rank', 'Median_RS', 'Pct_Above_10MA']].copy()
    today_history['Date'] = date_stamp
    
    today_sector_hist = sector_rs[['Sector_Index', 'Rank', 'Composite_RS']].copy()
    today_sector_hist.rename(columns={'Sector_Index': 'Sector'}, inplace=True)
    today_sector_hist['Date'] = date_stamp
    
    # 2. Append to CSV
    os.makedirs(hist_dir, exist_ok=True)
    
    # Industry History
    if os.path.exists(history_file):
        old_hist = pd.read_csv(history_file)
        old_hist = old_hist[old_hist['Date'] != date_stamp]
        full_hist = pd.concat([old_hist, today_history], ignore_index=True)
    else:
        full_hist = today_history
    full_hist = backfill_industry_10ma_history(full_hist, prices, universe)
    full_hist.to_csv(history_file, index=False)
    
    # Sector History
    if os.path.exists(sector_history_file):
        old_sec_hist = pd.read_csv(sector_history_file)
        old_sec_hist = old_sec_hist[old_sec_hist['Date'] != date_stamp]
        sec_full_hist = pd.concat([old_sec_hist, today_sector_hist], ignore_index=True)
    else:
        sec_full_hist = today_sector_hist
    sec_full_hist.to_csv(sector_history_file, index=False)

    basing = find_basing_stocks(stock_rs, universe)
    launch_pad = find_launch_pad_stocks(stock_rs, universe)
    reclaimed_10_sma = find_reclaimed_10_sma_stocks(stock_rs, universe)
    ipo_reclaimed_10_sma = find_ipo_reclaimed_10_sma_stocks(stock_rs, universe)
    breakaway_gaps = find_breakaway_gap_stocks(stock_rs, universe)
    gap_and_hold = find_gap_and_hold_stocks(stock_rs, universe)
    ipo_gaps = find_ipo_gap_stocks(stock_rs, universe)
    first_consol = find_first_consolidation_stocks(stock_rs, universe)
    power_base = find_power_base_reclaim_stocks(stock_rs, universe)
    reclaimed_50_sma = find_reclaimed_50_sma_stocks(stock_rs, universe)
    tl_reclaim = find_tl_reclaim_stocks(stock_rs, universe)
    rs_above_200ma = find_rs_above_200ma_stocks(stock_rs, universe)

    # Sync multi-year Model Book cache & scan month-by-month (2020 -> present)
    mb_stocks, mb_nifty = sync_model_book_cache(prices, benchmark)
    mb_data_dirs = list(dict.fromkeys([os.path.join(site_dir, "data"), os.path.join(out_dir, "data")]))
    mb_meta, mb_years = build_model_book_assets(
        mb_stocks,
        mb_nifty,
        universe,
        stock_rs,
        target_data_dirs=mb_data_dirs,
        out_dir=out_dir,
        date_stamp=date_stamp,
        force_recompute=args.force_refresh,
    )
    print(f"  ✓ Model Book synced: {len(mb_meta)} breakouts across {len(mb_years)} years ({mb_years[-1] if mb_years else '-'}–{mb_years[0] if mb_years else '-'})")

    if args.staging:
        stock_rs.to_csv(os.path.join(out_dir, f"RS_All_Stocks_{date_stamp}.csv"), index=False)
        industry_rs.head(config.TOP_INDUSTRIES_COUNT).to_csv(os.path.join(out_dir, f"RS_Top_Industries_{date_stamp}.csv"), index=False)
        sector_rs.to_csv(os.path.join(out_dir, f"RS_Sector_Index_Ranking_{date_stamp}.csv"), index=False)
        leaders.to_csv(os.path.join(out_dir, f"RS_Leaders_In_Top_Groups_{date_stamp}.csv"), index=False)
    else:
        export_all_stocks(stock_rs)
        export_top_industries(industry_rs)
        export_sector_csv(sector_rs)
        export_leaders(leaders)
    
    date_stamp = datetime.now().strftime('%Y-%m-%d')
    basing.to_csv(os.path.join(out_dir, f'RS_Basing_Setups_{date_stamp}.csv'), index=False)
    launch_pad.to_csv(os.path.join(out_dir, f'RS_Launch_Pads_{date_stamp}.csv'), index=False)
    reclaimed_10_sma.to_csv(os.path.join(out_dir, f'RS_10_SMA_Reclaims_{date_stamp}.csv'), index=False)
    ipo_reclaimed_10_sma.to_csv(os.path.join(out_dir, f'RS_IPO_10_SMA_Reclaims_{date_stamp}.csv'), index=False)
    breakaway_gaps.to_csv(os.path.join(out_dir, f'RS_Breakaway_Gaps_{date_stamp}.csv'), index=False)
    gap_and_hold.to_csv(os.path.join(out_dir, f'RS_Gap_And_Hold_{date_stamp}.csv'), index=False)
    ipo_gaps.to_csv(os.path.join(out_dir, f'RS_IPO_Gaps_{date_stamp}.csv'), index=False)
    first_consol.to_csv(os.path.join(out_dir, f'RS_First_Consolidation_{date_stamp}.csv'), index=False)
    power_base.to_csv(os.path.join(out_dir, f'RS_Power_Base_Reclaim_{date_stamp}.csv'), index=False)
    reclaimed_50_sma.to_csv(os.path.join(out_dir, f'RS_50_SMA_Reclaims_{date_stamp}.csv'), index=False)
    tl_reclaim.to_csv(os.path.join(out_dir, f'RS_TL_Reclaims_{date_stamp}.csv'), index=False)
    rs_above_200ma.to_csv(os.path.join(out_dir, f'RS_Line_Above_200MA_{date_stamp}.csv'), index=False)

    if not args.no_dashboard:
        html_path = generate_dashboard(
            stock_rs, industry_rs, sector_rs, leaders,
            history_df=full_hist, sector_history_df=sec_full_hist,
            basing_df=basing, launch_pad_df=launch_pad,
            reclaimed_10_sma_df=reclaimed_10_sma,
            ipo_reclaimed_10_sma_df=ipo_reclaimed_10_sma,
            breakaway_gaps_df=breakaway_gaps,
            gap_and_hold_df=gap_and_hold,
            ipo_gaps_df=ipo_gaps,
            first_consol_df=first_consol,
            power_base_df=power_base,
            reclaimed_50_sma_df=reclaimed_50_sma,
            tl_reclaim_df=tl_reclaim,
            rs_above_200ma_df=rs_above_200ma,
            model_book_meta=mb_meta,
            model_book_years=mb_years,
            prices=prices,
            index_ohlcv=index_ohlcv,
            output_dir=out_dir,
            site_dir=site_dir,
        )
        print(f"  → {html_path}")
    else:
        print("  (HTML dashboard skipped)")

    # ── Summary ─────────────────────────────────────────────────────
    elapsed = time.time() - t_start
    print()
    print("=" * 60)
    print(f"  ✓ COMPLETE in {elapsed:.1f} seconds")
    print("=" * 60)

    # ── Terminal Output ─────────────────────────────────────────────

    # Apply industry filter if specified
    display_stocks = stock_rs.copy()
    display_leaders = leaders.copy()
    if args.industry:
        industry_filter = args.industry.lower()
        # Merge industry info for filtering
        merged = display_stocks.merge(
            universe[['Ticker', 'Industry']], on='Ticker', how='left'
        )
        merged = merged[merged['Industry'].str.lower().str.contains(industry_filter, na=False)]
        display_stocks = merged.drop(columns=['Industry'], errors='ignore')
        if not display_leaders.empty and 'Industry' in display_leaders.columns:
            display_leaders = display_leaders[
                display_leaders['Industry'].str.lower().str.contains(industry_filter, na=False)
            ]
        print(f"\n  Filtered to industry: '{args.industry}'")

    # Show Sector Index RS
    print("\n┌─ SECTORAL INDEX RS (vs Nifty 50) ───────────────────────┐")
    if not sector_rs.empty:
        display_cols = ['Rank', 'Sector_Index', 'Return_1M', 'Return_3M', 'Return_6M', 'Composite_RS']
        existing = [c for c in display_cols if c in sector_rs.columns]
        print(sector_rs[existing].to_string(index=False))
    print()

    # Show Top Industries
    print(f"┌─ TOP {config.TOP_INDUSTRIES_COUNT} INDUSTRIES ──────────────────────────────────┐")
    if not industry_rs.empty:
        display_cols = ['Rank', 'Industry', 'Median_RS', 'Pct_Above_70', 'Stock_Count', 'Top_Stock']
        existing = [c for c in display_cols if c in industry_rs.columns]
        print(industry_rs.head(config.TOP_INDUSTRIES_COUNT)[existing].to_string(index=False))
    print()

    # Show Top Stocks
    n = args.top
    print(f"┌─ TOP {n} STOCKS BY RS PERCENTILE ──────────────────────┐")
    if not display_stocks.empty:
        display_cols = ['Ticker', 'Current_Price', 'Pct_From_High', 'Return_3M', 'Return_6M', 'RS_Percentile']
        existing = [c for c in display_cols if c in display_stocks.columns]
        print(display_stocks.head(n)[existing].to_string(index=False))
    print()

    # Show Leaders
    if not display_leaders.empty:
        print(f"┌─ LEADERS IN TOP INDUSTRIES (RS ≥ {config.RS_LEADER_THRESHOLD}) ─────────────┐")
        display_cols = ['Ticker', 'Industry', 'RS_Percentile', 'Return_6M', 'Industry_Rank']
        existing = [c for c in display_cols if c in display_leaders.columns]
        print(display_leaders[existing].to_string(index=False))
        print()


if __name__ == "__main__":
    main()
