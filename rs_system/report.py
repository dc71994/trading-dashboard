"""
Automated RS System — Report Generator
Produces CSV exports and an interactive HTML dashboard.
"""

import os
import re
import json
import pandas as pd
from datetime import datetime
from .config import OUTPUT_DIR, SITE_DIR, HISTORY_DIR, TOP_INDUSTRIES_COUNT, TOP_STOCKS_DISPLAY, REGIME_INDEX_NAMES


def ensure_output_dir():
    """Create output directories if they don't exist."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(SITE_DIR, exist_ok=True)
    os.makedirs(HISTORY_DIR, exist_ok=True)
    # Ensure .nojekyll exists so GitHub Pages serves raw HTML cleanly
    open(os.path.join(SITE_DIR, ".nojekyll"), "a").close()


def get_date_stamp() -> str:
    """Return today's date as YYYY-MM-DD string."""
    return datetime.now().strftime("%Y-%m-%d")


# ─── CSV Report Generators ──────────────────────────────────────────

def export_all_stocks(stock_rs: pd.DataFrame) -> str:
    ensure_output_dir()
    path = os.path.join(OUTPUT_DIR, f"RS_All_Stocks_{get_date_stamp()}.csv")
    stock_rs.to_csv(path, index=False)
    return path


def export_top_industries(industry_rs: pd.DataFrame) -> str:
    ensure_output_dir()
    path = os.path.join(OUTPUT_DIR, f"RS_Top_Industries_{get_date_stamp()}.csv")
    top = industry_rs.head(TOP_INDUSTRIES_COUNT)
    top.to_csv(path, index=False)
    return path


def export_sector_index_rs(sector_rs: pd.DataFrame) -> str:
    ensure_output_dir()
    path = os.path.join(OUTPUT_DIR, f"RS_Sector_Index_Ranking_{get_date_stamp()}.csv")
    sector_rs.to_csv(path, index=False)
    return path


def export_leaders(leaders: pd.DataFrame) -> str:
    ensure_output_dir()
    path = os.path.join(OUTPUT_DIR, f"RS_Leaders_In_Top_Groups_{get_date_stamp()}.csv")
    leaders.to_csv(path, index=False)
    return path


# ─── HTML Dashboard Generator ───────────────────────────────────────

def _rs_color(val: float, is_pct: bool = False) -> str:
    if is_pct:
        if val > 30: return "#00e676"
        if val > 15: return "#66bb6a"
        if val > 5: return "#a5d6a7"
        if val > 0: return "#c8e6c9"
        if val > -5: return "#ffcdd2"
        if val > -15: return "#ef5350"
        return "#d32f2f"
    else:
        if val >= 90: return "#00e676"
        if val >= 80: return "#66bb6a"
        if val >= 70: return "#a5d6a7"
        if val >= 50: return "#78909c"
        if val >= 30: return "#ffcdd2"
        return "#ef5350"


def _format_num(val, decimals=1) -> str:
    try:
        if pd.isna(val): return "—"
        return f"{val:,.{decimals}f}"
    except:
        return str(val)


def _format_volume(val) -> str:
    try:
        if pd.isna(val): return "—"
        val = float(val)
        if val >= 1_000_000: return f"{val / 1_000_000:.1f}M"
        if val >= 1_000: return f"{val / 1_000:.0f}K"
        return f"{val:.0f}"
    except:
        return "—"


def _format_ma(price, ma_val) -> str:
    try:
        if pd.isna(ma_val) or ma_val is None or ma_val == 0:
            return "—"
        pct_diff = ((price / ma_val) - 1.0) * 100.0
        color = "#00e676" if pct_diff >= 0 else "#ef5350"
        sign = "+" if pct_diff >= 0 else ""
        return f"<div class='ma-cell'><span>₹{ma_val:,.1f}</span><span class='ma-pct' style='color:{color};'>{sign}{pct_diff:.1f}%</span></div>"
    except:
        return "—"


def get_copy_html(ticker_clean: str) -> str:
    """Returns the HTML for ticker + quick copy button."""
    return f"""<div class="ticker-cell">
        <span class="mono ticker-sym">{ticker_clean}</span>
        <button class="copy-btn" onclick="event.stopPropagation(); copyTicker(this, 'NSE:{ticker_clean}')" title="Copy NSE:{ticker_clean}" aria-label="Copy {ticker_clean}">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
            </svg>
        </button>
    </div>"""


def _card_actions_html(tab_key: str, ticker_clean: str, show_tv: bool = True) -> str:
    """Returns compact TradingView + Expand chart actions for a chart card header."""
    tv_html = ""
    if show_tv:
        tv_html = f"""<a class="icon-action-btn" href="https://www.tradingview.com/chart/?symbol=NSE:{ticker_clean}" target="_blank" rel="noopener" onclick="event.stopPropagation();" title="Open {ticker_clean} in TradingView" aria-label="Open {ticker_clean} in TradingView">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>
        </a>"""
    return f"""<div class="card-header-actions">
        {tv_html}
        <button class="icon-action-btn" onclick="event.stopPropagation(); openChartModal('{tab_key}', '{ticker_clean}')" title="Expand chart" aria-label="Expand {ticker_clean} chart">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 3 21 3 21 9"></polyline><polyline points="9 21 3 21 3 15"></polyline><line x1="21" y1="3" x2="14" y2="10"></line><line x1="3" y1="21" x2="10" y2="14"></line></svg>
        </button>
    </div>"""


def _grid_toolbar_html(tab_key: str, depth_filter_id: str = "") -> str:
    """Returns the unified control strip (view switch, col switch, depth/MA/Bars/Sort selects, search) for a Chart Grid tab."""
    extra_filter_html = ""
    if depth_filter_id:
        extra_filter_html = f"""<select id="{depth_filter_id}" class="ctrl-select" onchange="buildIndustryChips('{tab_key}'); applyTabFilters('{tab_key}')" aria-label="Max base depth">
              <option value="35">Max 35% Depth</option>
              <option value="30">Max 30% Depth</option>
              <option value="25">Max 25% Depth</option>
              <option value="20">Max 20% Depth</option>
              <option value="15">Max 15% Depth</option>
              <option value="10">Max 10% Depth</option>
            </select>"""
    return f"""
        <div class="toolbar-band">
          <div class="toolbar-controls">
            <div class="view-switch" role="group" aria-label="Display mode">
              <button class="view-switch-btn active" onclick="switchView('{tab_key}', 'table')" id="btn-view-{tab_key}-table">≡ Table</button>
              <button class="view-switch-btn" onclick="switchView('{tab_key}', 'grid')" id="btn-view-{tab_key}-grid">⊞ Chart Grid</button>
            </div>
            <div class="view-switch col-switch" id="col-switch-{tab_key}" style="display:none;" role="group" aria-label="Grid columns">
              <button class="view-switch-btn" onclick="updateGlobalCols(2)" id="btn-col-2-{tab_key}">2 Col</button>
              <button class="view-switch-btn active" onclick="updateGlobalCols(3)" id="btn-col-3-{tab_key}">3 Col</button>
            </div>
            {extra_filter_html}
            <select id="grid-ma-filter-{tab_key}" class="ctrl-select" onchange="updateGlobalMA(this.value)" aria-label="Moving averages">
              <option value="10-50">MAs: 10 EMA + 50 SMA</option>
              <option value="10-20-50">MAs: 10 + 20 + 50</option>
              <option value="all">MAs: All (10, 20, 50, 200)</option>
              <option value="none">MAs: Candles Only</option>
            </select>
            <select id="grid-bars-filter-{tab_key}" class="ctrl-select" onchange="updateGlobalBars(this.value)" aria-label="Chart bars window">
              <option value="120">Bars: 120 (~6M)</option>
              <option value="60">Bars: 60 (~3M)</option>
              <option value="180">Bars: 180 (~9M)</option>
              <option value="250">Bars: 250 (1 Year)</option>
            </select>
            <select id="grid-sort-filter-{tab_key}" class="ctrl-select" onchange="updateGlobalSort(this.value)" aria-label="Sort cards">
              <option value="default">Sort: Default (Setup/RS)</option>
              <option value="rs-desc">Sort: RS Percentile</option>
              <option value="depth-tight">Sort: Depth (Tightest)</option>
              <option value="depth-deep">Sort: Depth (Deepest)</option>
              <option value="high-close">Sort: % From High</option>
            </select>
          </div>
          <div class="toolbar-search">
            <svg class="search-icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><path d="m21 21-4.3-4.3"></path></svg>
            <input type="search" id="search-{tab_key}" class="ctrl-search" placeholder="Search ticker or industry..." oninput="applyTabFilters('{tab_key}')" aria-label="Search {tab_key} stocks" />
          </div>
        </div>"""


def _monthly_browser_panel_html(
    b_key: str,
    sec_num: str,
    title: str,
    total_count: int,
    type_options_html: str,
    show_tl_cols: bool = False,
) -> str:
    """Render a reusable Month-by-Month browser panel powered by lazy per-year chart chunks."""
    extra_th = "<th>Structure</th>" if show_tl_cols else ""
    extra_vs_th = "<th>vs 52W</th>" if show_tl_cols else ""
    return f"""
  <div id="tab-{b_key}" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--cyan); background:rgba(56,189,248,0.14);">{sec_num}</span>
            <span class="section-title">{title}</span>
            <span class="count-pill" id="count-badge-{b_key}">{total_count}</span>
          </div>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button class="copy-all-btn" onclick="copyMBTickers(this, false, '{b_key}')">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
              Copy Filtered
            </button>
            <button class="copy-all-btn" onclick="copyMBTickers(this, true, '{b_key}')" title="Copy TradingView sections grouped by month">
              Copy Month Tags
            </button>
          </div>
        </div>
        <div class="toolbar-band">
          <div class="toolbar-controls">
            <div class="view-switch" role="group" aria-label="Display mode">
              <button class="view-switch-btn active" onclick="switchMBView('table', '{b_key}')" id="btn-view-{b_key}-table">≡ Table</button>
              <button class="view-switch-btn" onclick="switchMBView('grid', '{b_key}')" id="btn-view-{b_key}-grid">⊞ Chart Grid</button>
            </div>
            <div class="view-switch col-switch" id="col-switch-{b_key}" style="display:none;" role="group" aria-label="Grid columns">
              <button class="view-switch-btn" onclick="updateGlobalCols(2)" id="btn-col-2-{b_key}">2 Col</button>
              <button class="view-switch-btn active" onclick="updateGlobalCols(3)" id="btn-col-3-{b_key}">3 Col</button>
            </div>
            <select id="{b_key}-type-filter" class="ctrl-select" onchange="mbSetType(this.value, '{b_key}')" aria-label="Setup type">
              {type_options_html}
            </select>
            <select id="{b_key}-ft-filter" class="ctrl-select" onchange="mbSetMinFT(this.value, '{b_key}')" aria-label="Minimum follow-through">
              <option value="-999">FT: All Moves</option>
              <option value="15">FT: +15%+</option>
              <option value="30">FT: +30%+ (Textbook)</option>
              <option value="50">FT: +50%+ (Super)</option>
            </select>
            <select id="grid-ma-filter-{b_key}" class="ctrl-select" onchange="updateGlobalMA(this.value)" aria-label="Moving averages">
              <option value="10-50">MAs: 10 SMA + 50 SMA</option>
              <option value="10-20-50">MAs: 10 + 20 + 50</option>
              <option value="all">MAs: All (10, 20, 50, 200)</option>
              <option value="none">MAs: Candles Only</option>
            </select>
            <select id="{b_key}-sort-filter" class="ctrl-select" onchange="mbSetSort(this.value, '{b_key}')" aria-label="Sort results">
              <option value="date-desc">Sort: Breakout Date (Newest)</option>
              <option value="ft-desc">Sort: Max Follow-Through %</option>
              <option value="now-desc">Sort: Return To Date %</option>
              <option value="prior-desc">Sort: Prior Run %</option>
              <option value="rvol-desc">Sort: Breakout RVOL</option>
              <option value="score-desc">Sort: Quality Score</option>
            </select>
          </div>
          <div class="toolbar-search">
            <svg class="search-icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><path d="m21 21-4.3-4.3"></path></svg>
            <input type="search" id="search-{b_key}" class="ctrl-search" placeholder="Search ticker or industry..." oninput="mbRender('{b_key}')" aria-label="Search setups" />
          </div>
        </div>
        <div class="chips-band" id="{b_key}-year-chips"></div>
        <div class="chips-band" id="{b_key}-month-chips"></div>
        <div class="chips-band" id="chips-{b_key}"></div>
      </div>
      <div class="table-wrap" id="view-table-{b_key}">
        <table id="table-{b_key}" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>MA</th>
              <th>Breakout</th>
              {extra_th}
              <th>Industry</th>
              <th>Close</th>
              <th>Day %</th>
              <th>RVOL</th>
              <th>Prior Run</th>
              <th>Base (Days / DD)</th>
              {extra_vs_th}
              <th>Max FT (90d)</th>
              <th>To Date</th>
              <th>Live RS</th>
              <th>Chart</th>
            </tr>
          </thead>
          <tbody id="{b_key}-table-body"></tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-{b_key}" style="display:none;"></div>
      <div id="{b_key}-grid-more-wrap" style="display:none; text-align:center; padding:16px 0;">
        <button class="copy-all-btn" onclick="mbLoadMoreCards('{b_key}')">Show More Charts</button>
      </div>
    </div>
  </div>"""


def generate_dashboard(
    stock_rs: pd.DataFrame,
    industry_rs: pd.DataFrame,
    sector_rs: pd.DataFrame,
    leaders: pd.DataFrame,
    history_df: pd.DataFrame = None,
    sector_history_df: pd.DataFrame = None,
    basing_df: pd.DataFrame = None,
    launch_pad_df: pd.DataFrame = None,
    reclaimed_10_sma_df: pd.DataFrame = None,
    ipo_reclaimed_10_sma_df: pd.DataFrame = None,
    breakaway_gaps_df: pd.DataFrame = None,
    gap_and_hold_df: pd.DataFrame = None,
    ipo_gaps_df: pd.DataFrame = None,
    first_consol_df: pd.DataFrame = None,
    power_base_df: pd.DataFrame = None,
    reclaimed_50_sma_df: pd.DataFrame = None,
    tl_reclaim_df: pd.DataFrame = None,
    rs_above_200ma_df: pd.DataFrame = None,
    model_book_meta: list = None,
    model_book_years: list = None,
    prices: dict = None,
    index_ohlcv: dict = None,
    output_dir: str = None,
    site_dir: str = None,
) -> str:
    out_dir = output_dir or OUTPUT_DIR
    target_site_dir = site_dir or SITE_DIR
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(target_site_dir, exist_ok=True)
    if target_site_dir == SITE_DIR:
        open(os.path.join(SITE_DIR, ".nojekyll"), "a").close()
    date_stamp = get_date_stamp()
    path = os.path.join(out_dir, f"RS_Dashboard_{date_stamp}.html")

    # ── History Data for Chart.js ──
    history_json = "[]"
    if history_df is not None and not history_df.empty:
        history_df = history_df.sort_values("Date")
        history_json = history_df.to_json(orient="records")
        
    sector_history_json = "[]"
    if sector_history_df is not None and not sector_history_df.empty:
        sector_history_df = sector_history_df.sort_values("Date")
        sector_history_json = sector_history_df.to_json(orient="records")

    breadth_json = "[]"
    if industry_rs is not None and not industry_rs.empty:
        cols_b = [c for c in ['Rank', 'Industry', 'Median_RS', 'Pct_Above_10MA', 'Stock_Count'] if c in industry_rs.columns]
        breadth_json = industry_rs.head(TOP_INDUSTRIES_COUNT)[cols_b].to_json(orient="records")

    # ── Stock Candle & MA Data for Grid View ──
    # Extract up to 250 bars (full 1 year) for Top Stocks, Leaders, and Setup tabs
    candidate_tickers = set()
    for df_cand in [
        stock_rs.head(TOP_STOCKS_DISPLAY) if stock_rs is not None else None,
        leaders,
        basing_df, launch_pad_df, reclaimed_10_sma_df, reclaimed_50_sma_df, tl_reclaim_df, rs_above_200ma_df,
        ipo_reclaimed_10_sma_df, breakaway_gaps_df, gap_and_hold_df, ipo_gaps_df, first_consol_df, power_base_df
    ]:
        if df_cand is not None and not df_cand.empty and 'Ticker' in df_cand.columns:
            candidate_tickers.update(df_cand['Ticker'].dropna().tolist())

    def _df_to_bars(df_raw):
        df_p = df_raw.dropna(subset=['Close']).copy()
        if isinstance(df_p.columns, pd.MultiIndex):
            df_p.columns = [c[0] for c in df_p.columns]
        if len(df_p) < 10:
            return []
        recent = df_p.tail(250)
        close_s = df_p['Close']
        ema10_s = close_s.ewm(span=10, adjust=False).mean()
        ema20_s = close_s.ewm(span=20, adjust=False).mean()
        sma50_s = close_s.rolling(window=50).mean()
        sma200_s = close_s.rolling(window=200).mean()
        vol_s = df_p['Volume'] if 'Volume' in df_p.columns else pd.Series(0.0, index=df_p.index)
        vol50_s = vol_s.rolling(window=50).mean()
        bars_out = []
        for idx, row in recent.iterrows():
            d_str = idx.strftime('%Y-%m-%d') if hasattr(idx, 'strftime') else str(idx)[:10]
            c_val = float(row.get('Close', 0))
            o_val = float(row.get('Open', c_val))
            h_val = float(row.get('High', max(c_val, o_val)))
            l_val = float(row.get('Low', min(c_val, o_val)))
            v_val = float(row.get('Volume', 0) or 0)
            e10 = float(ema10_s.loc[idx]) if idx in ema10_s and not pd.isna(ema10_s.loc[idx]) else None
            e20 = float(ema20_s.loc[idx]) if idx in ema20_s and not pd.isna(ema20_s.loc[idx]) else None
            s50 = float(sma50_s.loc[idx]) if idx in sma50_s and not pd.isna(sma50_s.loc[idx]) else None
            s200 = float(sma200_s.loc[idx]) if idx in sma200_s and not pd.isna(sma200_s.loc[idx]) else None
            v50 = float(vol50_s.loc[idx]) if idx in vol50_s and not pd.isna(vol50_s.loc[idx]) else None
            bars_out.append({
                'time': d_str, 'open': round(o_val, 2), 'high': round(h_val, 2),
                'low': round(l_val, 2), 'close': round(c_val, 2), 'volume': round(v_val, 0),
                'ema10': round(e10, 2) if e10 else None,
                'ema20': round(e20, 2) if e20 else None,
                'sma50': round(s50, 2) if s50 else None,
                'sma200': round(s200, 2) if s200 else None,
                'vol50': round(v50, 0) if v50 else None,
            })
        return bars_out

    candles_data = {}
    if prices is not None:
        for t in candidate_tickers:
            if t in prices and prices[t] is not None and not prices[t].empty:
                bars = _df_to_bars(prices[t])
                if bars:
                    candles_data[t.replace('.NS', '')] = bars

    # Build DV-RS Line + 20/200 SMA overlay data for RS > 200MA cards
    rs_line_data = {}
    nifty_series = None
    if index_ohlcv and "Nifty 50" in index_ohlcv and index_ohlcv["Nifty 50"] is not None and not index_ohlcv["Nifty 50"].empty:
        nifty_series = index_ohlcv["Nifty 50"]["Close"].dropna().astype(float).copy()
        n_idx = pd.to_datetime(nifty_series.index)
        if n_idx.tz is not None:
            n_idx = n_idx.tz_convert('Asia/Kolkata').tz_localize(None)
        nifty_series.index = n_idx.normalize()
        nifty_series = nifty_series[~nifty_series.index.duplicated(keep='last')].sort_index()

    if rs_above_200ma_df is not None and not rs_above_200ma_df.empty and prices is not None and nifty_series is not None:
        for _, r_row in rs_above_200ma_df.iterrows():
            tk = r_row.get('Ticker')
            if not tk or tk not in prices or prices[tk] is None or prices[tk].empty:
                continue
            c_s = prices[tk]['Close'].dropna().astype(float).copy()
            c_idx = pd.to_datetime(c_s.index)
            if c_idx.tz is not None:
                c_idx = c_idx.tz_convert('Asia/Kolkata').tz_localize(None)
            c_s.index = c_idx.normalize()
            c_s = c_s[~c_s.index.duplicated(keep='last')].sort_index()
            nf_aligned = nifty_series.reindex(c_s.index).ffill()
            valid_mask = nf_aligned.notna() & (nf_aligned > 0)
            c_s = c_s[valid_mask]
            nf_aligned = nf_aligned[valid_mask]
            if len(c_s) < 200:
                continue
            rs_s = (c_s / nf_aligned) * 1000.0 + 30.0
            ma1_s = rs_s.rolling(20).mean()
            ma2_s = rs_s.rolling(200).mean()
            pts = []
            for dt_i, rv in rs_s.tail(250).items():
                m1v = ma1_s.loc[dt_i]
                m2v = ma2_s.loc[dt_i]
                pts.append({
                    'time': dt_i.strftime('%Y-%m-%d'),
                    'rs': round(float(rv), 3),
                    'ma1': round(float(m1v), 3) if pd.notna(m1v) else None,
                    'ma2': round(float(m2v), 3) if pd.notna(m2v) else None,
                })
            rs_line_data[str(tk).replace('.NS', '')] = {
                'crossDate': str(r_row.get('RS200_Cross_Date', '')),
                'points': pts,
            }
    rs_line_json = json.dumps(rs_line_data)

    tl_reclaim_meta = {}
    if tl_reclaim_df is not None and not tl_reclaim_df.empty:
        for _, r_row in tl_reclaim_df.iterrows():
            sym_c = str(r_row.get('Ticker', '')).replace('.NS', '')
            if sym_c:
                tl_reclaim_meta[sym_c] = {
                    'date': str(r_row.get('TL_Date', '')),
                    'type': str(r_row.get('TL_Type', '10R')),
                }
    tl_reclaim_json = json.dumps(tl_reclaim_meta)

    # Extract NSE Sector/Thematic/Broad Index candlesticks & Market-Cap Regime chart data
    regime_payload = {"dates": [], "series": []}
    if index_ohlcv:
        for sec_name, df_idx in index_ohlcv.items():
            if df_idx is not None and not df_idx.empty:
                sec_key = "SEC_" + re.sub(r'[^A-Za-z0-9]+', '_', sec_name).strip('_').upper()
                bars = _df_to_bars(df_idx)
                if bars:
                    candles_data[sec_key] = bars

        # Normalized 6M Regime curves (Nifty 50 vs Midcap 150 vs Smallcap 250 vs Microcap 250 vs Momentum 50)
        if "Nifty 50" in index_ohlcv and not index_ohlcv["Nifty 50"].empty:
            base_dates = [d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d)[:10] for d in index_ohlcv["Nifty 50"].tail(126).index]
            regime_payload["dates"] = base_dates
            for r_name in REGIME_INDEX_NAMES:
                r_df = index_ohlcv.get(r_name)
                if r_df is None or r_df.empty:
                    continue
                date_map = {
                    (d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d)[:10]): float(v)
                    for d, v in r_df['Close'].items() if pd.notna(v) and float(v) > 0
                }
                raw_vals = [date_map.get(dt) for dt in base_dates]
                first_valid = next((v for v in raw_vals if v is not None), None)
                if first_valid:
                    norm_vals = [round((v / first_valid) * 100.0, 2) if v is not None else None for v in raw_vals]
                    regime_payload["series"].append({"label": r_name, "data": norm_vals})

    regime_json = json.dumps(regime_payload)

    # Sector Advances/Declines breadth payload for bar chart
    sec_breadth_rows = []
    if sector_rs is not None and not sector_rs.empty and 'Advances' in sector_rs.columns:
        sec_sub = sector_rs[sector_rs['Category'].isin(['Sectoral', 'Thematic'])].copy() if 'Category' in sector_rs.columns else sector_rs.copy()
        sec_sub = sec_sub[sec_sub['Advances'].notna() & sec_sub['Declines'].notna()].head(24)
        for _, r in sec_sub.iterrows():
            sec_breadth_rows.append({
                'name': r['Sector_Index'].replace('Nifty ', ''),
                'adv': int(r['Advances']),
                'dec': int(r['Declines']),
                'comp': round(float(r.get('Composite_RS', 0)), 1),
            })
    sector_breadth_json = json.dumps(sec_breadth_rows)
    candles_json = json.dumps(candles_data)

    # ── Build sector index table rows & Chart Grid cards ──
    sector_rows = ""
    sector_cards = ""
    sector_count = len(sector_rs) if sector_rs is not None else 0
    if sector_rs is not None:
        for i, (_, row) in enumerate(sector_rs.iterrows()):
            sec_name = str(row.get('Sector_Index', '—'))
            sec_key = "SEC_" + re.sub(r'[^A-Za-z0-9]+', '_', sec_name).strip('_').upper()
            cat_name = str(row.get('Category', 'Sectoral') or 'Sectoral')
            comp_rs = float(row.get('Composite_RS', 0) or 0)
            pct_high = float(row.get('Pct_From_High', 0) or 0)
            max_dd = float(row.get('Max_Base_DD', 0) or 0)
            cur_p = float(row.get('Current_Price', 0) or 0)
            r1w = float(row.get('Return_1W', 0) or 0)
            r1m = float(row.get('Return_1M', 0) or 0)
            r3m = float(row.get('Return_3M', 0) or 0)
            r6m = float(row.get('Return_6M', 0) or 0)
            adv = row.get('Advances')
            dec = row.get('Declines')
            adv_dec_html = "—"
            adv_dec_meta = ""
            if pd.notna(adv) and pd.notna(dec):
                adv_i, dec_i = int(adv), int(dec)
                adv_col = "#00e676" if adv_i >= dec_i else "#ef5350"
                adv_dec_html = f'<span class="mono" style="color:{adv_col};">{adv_i}</span> / <span class="mono" style="color:var(--text-muted);">{dec_i}</span>'
                adv_dec_meta = f'<span>A/D <strong style="color:{adv_col};">{adv_i}/{dec_i}</strong></span>'

            sector_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{cat_name}" data-rs="{comp_rs:.2f}" data-ticker="{sec_key}">
                <td class="rank-cell">{int(row.get('Rank', i + 1))}</td>
                <td class="sticky-col">{sec_name}</td>
                <td><span class="stat-pill">{cat_name}</span></td>
                <td class="num-cell">{adv_dec_html}</td>
                <td class="num-cell" style="color:{_rs_color(r1w, True)}">{_format_num(r1w)}%</td>
                <td class="num-cell" style="color:{_rs_color(r1m, True)}">{_format_num(r1m)}%</td>
                <td class="num-cell" style="color:{_rs_color(r3m, True)}">{_format_num(r3m)}%</td>
                <td class="num-cell" style="color:{_rs_color(r6m, True)}">{_format_num(r6m)}%</td>
                <td class="num-cell" style="color:{_rs_color(row.get('RS_Spread_6M', 0), True)}">{_format_num(row.get('RS_Spread_6M', 0))}%</td>
                <td class="rs-cell num-cell" style="color:{_rs_color(comp_rs, True)}">{_format_num(comp_rs)}%</td>
            </tr>"""

            if sec_key in candles_data:
                comp_col = "#00e676" if comp_rs >= 0 else "#ef5350"
                comp_sign = "+" if comp_rs >= 0 else ""
                sector_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{comp_rs:.2f}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{cat_name}" data-ticker="{sec_key}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            <span class="mono ticker-sym">{sec_name}</span>
                            <span class="chart-card-rs" style="color:{comp_col};">{comp_sign}{comp_rs:.1f}%</span>
                        </div>
                        {_card_actions_html('sectors', sec_key, show_tv=False)}
                    </div>
                    <div class="chart-card-meta"><span>{cur_p:,.0f}</span><span>{cat_name}</span>{adv_dec_meta}<span>1M <strong style="color:{_rs_color(r1m, True)}">{_format_num(r1m)}%</strong></span></div>
                </div>
                <div class="chart-card-canvas" id="chart-sectors-{sec_key}"></div>
            </div>"""

    # ── Build industry leaderboard rows ──
    industry_rows = ""
    for _, row in industry_rs.head(TOP_INDUSTRIES_COUNT).iterrows():
        pct_10ma = float(row.get('Pct_Above_10MA', 0) or 0)
        bar_col = "#00e676" if pct_10ma >= 70 else ("#38bdf8" if pct_10ma >= 45 else "#ff9100")
        industry_rows += f"""
        <tr>
            <td class="rank-cell">{int(row.get('Rank', 0))}</td>
            <td class="sticky-col">{row.get('Industry', '—')}</td>
            <td>{row.get('Sector', '—')}</td>
            <td class="num-cell" style="color:{_rs_color(row.get('Median_RS', 0))}">{_format_num(row.get('Median_RS', 0), 0)}</td>
            <td class="num-cell">{_format_num(row.get('Pct_Above_70', 0), 0)}%</td>
            <td class="num-cell">{_format_num(row.get('Pct_Near_High', 0), 0)}%</td>
            <td>
              <div class="breadth-bar-wrap">
                <div class="breadth-bar-track"><div class="breadth-bar-fill" style="width:{max(0.0, min(100.0, pct_10ma)):.0f}%; background:{bar_col};"></div></div>
                <span class="mono tabular-nums" style="color:{_rs_color(pct_10ma)}">{_format_num(pct_10ma, 0)}%</span>
              </div>
            </td>
            <td class="num-cell">{int(row.get('Stock_Count', 0))}</td>
            <td>{get_copy_html(row.get('Top_Stock', '—').replace('.NS', ''))}</td>
            <td class="num-cell" style="color:{_rs_color(row.get('Top_Stock_RS', 0))}">{_format_num(row.get('Top_Stock_RS', 0), 0)}</td>
        </tr>"""

    # ── Build top stocks rows & cards ──
    stock_rows = ""
    stock_cards = ""
    stock_count = len(stock_rs.head(TOP_STOCKS_DISPLAY))
    for i, (_, row) in enumerate(stock_rs.head(TOP_STOCKS_DISPLAY).iterrows()):
        ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
        price = row.get('Current_Price', 0)
        rs_val = int(row.get('RS_Percentile', 0))
        pct_high = row.get('Pct_From_High', 0)
        max_dd = row.get('Max_Base_DD', 0)
        ind_name = row.get('Industry', 'Unknown')
        stock_rows += f"""
        <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-rs="{rs_val}" data-ticker="{ticker_clean}">
            <td class="rank-cell">{i + 1}</td>
            <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
            <td class="num-cell">₹{_format_num(price)}</td>
            <td class="num-cell">₹{_format_num(row.get('High_52W', 0))}</td>
            <td class="num-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
            <td class="rs-cell num-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
            <td class="num-cell" style="color:{_rs_color(row.get('Return_1M', 0), True)}">{_format_num(row.get('Return_1M', 0))}%</td>
            <td class="num-cell" style="color:{_rs_color(row.get('Return_3M', 0), True)}">{_format_num(row.get('Return_3M', 0))}%</td>
            <td class="num-cell" style="color:{_rs_color(row.get('Return_6M', 0), True)}">{_format_num(row.get('Return_6M', 0))}%</td>
            <td>{_format_ma(price, row.get('EMA_10'))}</td>
            <td>{_format_ma(price, row.get('EMA_20'))}</td>
            <td>{_format_ma(price, row.get('SMA_50'))}</td>
            <td>{_format_ma(price, row.get('SMA_100'))}</td>
            <td>{_format_ma(price, row.get('SMA_200'))}</td>
            <td class="num-cell">{_format_volume(row.get('Avg_Volume', 0))}</td>
        </tr>"""
        stock_cards += f"""
        <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
            <div class="chart-card-header">
                <div class="chart-card-top">
                    <div class="chart-card-title">
                        {get_copy_html(ticker_clean)}
                        <span class="chart-card-rs">RS {rs_val}</span>
                    </div>
                    {_card_actions_html('stocks', ticker_clean)}
                </div>
                <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span><span>52W <strong style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</strong></span></div>
            </div>
            <div class="chart-card-canvas" id="chart-stocks-{ticker_clean}"></div>
        </div>"""

    # ── Build leaders rows & cards ──
    leader_rows = ""
    leader_cards = ""
    for i, (_, row) in enumerate(leaders.iterrows()):
        ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
        price = row.get('Current_Price', 0)
        rs_val = int(row.get('RS_Percentile', 0))
        pct_high = row.get('Pct_From_High', 0)
        max_dd = row.get('Max_Base_DD', 0)
        ind_name = row.get('Industry', '—')
        leader_rows += f"""
        <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
            <td class="rank-cell">{i + 1}</td>
            <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
            <td>{ind_name}</td>
            <td>{row.get('Sector', '—')}</td>
            <td>₹{_format_num(price)}</td>
            <td style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
            <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
            <td style="color:{_rs_color(row.get('Return_3M', 0), True)}">{_format_num(row.get('Return_3M', 0))}%</td>
            <td style="color:{_rs_color(row.get('Return_6M', 0), True)}">{_format_num(row.get('Return_6M', 0))}%</td>
            <td>{int(row.get('Industry_Rank', 0))}</td>
            <td>{_format_ma(price, row.get('EMA_10'))}</td>
            <td>{_format_ma(price, row.get('EMA_20'))}</td>
            <td>{_format_ma(price, row.get('SMA_50'))}</td>
            <td>{_format_ma(price, row.get('SMA_100'))}</td>
            <td>{_format_ma(price, row.get('SMA_200'))}</td>
            <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
        </tr>"""
        leader_cards += f"""
        <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
            <div class="chart-card-header">
                <div class="chart-card-top">
                    <div class="chart-card-title">
                        {get_copy_html(ticker_clean)}
                        <span class="chart-card-rs">RS {rs_val}</span>
                    </div>
                    {_card_actions_html('leaders', ticker_clean)}
                </div>
                <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span><span>52W <strong style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</strong></span></div>
            </div>
            <div class="chart-card-canvas" id="chart-leaders-{ticker_clean}"></div>
        </div>"""

    # ── Build basing rows & cards ──
    basing_rows = ""
    basing_cards = ""
    basing_count = 0
    if basing_df is not None:
        basing_count = len(basing_df)
        for i, (_, row) in enumerate(basing_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            basing_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</td>
                <td style="color:{_rs_color(row.get('Return_3M', 0), True)}">{_format_num(row.get('Return_3M', 0))}%</td>
                <td style="color:{_rs_color(row.get('Return_6M', 0), True)}">{_format_num(row.get('Return_6M', 0))}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            basing_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('basing', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span><span>52W <strong style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</strong></span></div>
                </div>
                <div class="chart-card-canvas" id="chart-basing-{ticker_clean}"></div>
            </div>"""

    # ── Build launch pad rows & cards ──
    launch_pad_rows = ""
    launch_pad_cards = ""
    launch_pad_count = 0
    if launch_pad_df is not None:
        launch_pad_count = len(launch_pad_df)
        for i, (_, row) in enumerate(launch_pad_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            launch_pad_rows += f"""
            <tr data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td>{_format_ma(price, row.get('EMA_10'))}</td>
                <td>{_format_ma(price, row.get('EMA_20'))}</td>
                <td>{_format_ma(price, row.get('SMA_50'))}</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            launch_pad_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('launchpad', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span><span>52W <strong style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</strong></span></div>
                </div>
                <div class="chart-card-canvas" id="chart-launchpad-{ticker_clean}"></div>
            </div>"""

    # ── Build 10 SMA Reclaim rows & cards ──
    reclaimed_10_sma_rows = ""
    reclaimed_10_sma_cards = ""
    reclaimed_10_sma_count = 0
    if reclaimed_10_sma_df is not None:
        reclaimed_10_sma_count = len(reclaimed_10_sma_df)
        for i, (_, row) in enumerate(reclaimed_10_sma_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            reclaimed_10_sma_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td>{_format_ma(price, row.get('SMA_10'))}</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</td>
                <td style="color:{_rs_color(row.get('Return_3M', 0), True)}">{_format_num(row.get('Return_3M', 0))}%</td>
                <td style="color:{_rs_color(row.get('Return_6M', 0), True)}">{_format_num(row.get('Return_6M', 0))}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            reclaimed_10_sma_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('reclaim10', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span><span>52W <strong style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</strong></span></div>
                </div>
                <div class="chart-card-canvas" id="chart-reclaim10-{ticker_clean}"></div>
            </div>"""

    # ── Build IPO 10 SMA Reclaim rows & cards ──
    ipo_reclaimed_10_sma_rows = ""
    ipo_reclaimed_10_sma_cards = ""
    ipo_reclaimed_10_sma_count = 0
    if ipo_reclaimed_10_sma_df is not None:
        ipo_reclaimed_10_sma_count = len(ipo_reclaimed_10_sma_df)
        for i, (_, row) in enumerate(ipo_reclaimed_10_sma_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            listing_bars = int(row.get('Listing_Bars', 0))
            ipo_reclaimed_10_sma_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td>{listing_bars}d</td>
                <td>{_format_ma(price, row.get('SMA_10'))}</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</td>
                <td style="color:{_rs_color(row.get('Return_1M', 0), True)}">{_format_num(row.get('Return_1M', 0))}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            ipo_reclaimed_10_sma_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('iporeclaim10', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>{listing_bars}d age</span><span>Depth <strong style="color:{_rs_color(max_dd, True)}">{_format_num(max_dd)}%</strong></span></div>
                </div>
                <div class="chart-card-canvas" id="chart-iporeclaim10-{ticker_clean}"></div>
            </div>"""

    # ── Build Breakaway Gaps rows & cards ──
    breakaway_gaps_rows = ""
    breakaway_gaps_cards = ""
    breakaway_gaps_count = 0
    if breakaway_gaps_df is not None:
        breakaway_gaps_count = len(breakaway_gaps_df)
        for i, (_, row) in enumerate(breakaway_gaps_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            gap_pct = row.get('Gap_Pct', 0)
            gap_rvol = row.get('Gap_RVOL', 0)
            gap_days = int(row.get('Gap_Days_Ago', 0))
            gap_time_str = "Today" if gap_days == 0 else f"{gap_days}d ago"
            breakaway_gaps_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td style="color:var(--accent); font-weight:600;">+{gap_pct:.1f}% ({gap_time_str})</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{gap_rvol:.1f}x</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td style="color:{_rs_color(row.get('Return_1M', 0), True)}">{_format_num(row.get('Return_1M', 0))}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            breakaway_gaps_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('breakaway', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span style="color:var(--accent);">Gap +{gap_pct:.1f}% ({gap_rvol:.1f}x)</span><span style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-breakaway-{ticker_clean}"></div>
            </div>"""

    # ── Build Gap & Hold rows & cards ──
    gap_and_hold_rows = ""
    gap_and_hold_cards = ""
    gap_and_hold_count = 0
    if gap_and_hold_df is not None:
        gap_and_hold_count = len(gap_and_hold_df)
        for i, (_, row) in enumerate(gap_and_hold_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            gap_pct = row.get('Gap_Pct', 0)
            gap_rvol = row.get('Gap_RVOL', 0)
            gap_days = int(row.get('Gap_Days_Ago', 0))
            gap_and_hold_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td style="color:var(--accent); font-weight:600;">+{gap_pct:.1f}% ({gap_days}d ago)</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{gap_rvol:.1f}x</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td style="color:{_rs_color(row.get('Return_1M', 0), True)}">{_format_num(row.get('Return_1M', 0))}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            gap_and_hold_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('gaphold', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span style="color:var(--accent);">Held {gap_days}d (+{gap_pct:.1f}%)</span><span style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-gaphold-{ticker_clean}"></div>
            </div>"""

    # ── Build IPO Gaps rows & cards ──
    ipo_gaps_rows = ""
    ipo_gaps_cards = ""
    ipo_gaps_count = 0
    if ipo_gaps_df is not None:
        ipo_gaps_count = len(ipo_gaps_df)
        for i, (_, row) in enumerate(ipo_gaps_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            max_dd = row.get('Max_Base_DD', 0)
            ind_name = row.get('Industry', 'Unknown')
            gap_pct = row.get('Gap_Pct', 0)
            gap_rvol = row.get('Gap_RVOL', 0)
            listing_bars = int(row.get('Listing_Bars', 0))
            gap_days = int(row.get('Gap_Days_Ago', 0))
            gap_time_str = "Today" if gap_days == 0 else f"{gap_days}d ago"
            ipo_gaps_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td>{listing_bars}d</td>
                <td style="color:var(--accent); font-weight:600;">+{gap_pct:.1f}% ({gap_time_str})</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{gap_rvol:.1f}x</td>
                <td class="pct-high-cell" style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            ipo_gaps_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{max_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('ipogap', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span>{listing_bars}d age</span><span style="color:var(--accent);">Gap +{gap_pct:.1f}%</span><span style="color:{_rs_color(pct_high, True)}">{_format_num(pct_high)}%</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-ipogap-{ticker_clean}"></div>
            </div>"""

    # ── Build Big Base + First Consolidation rows & cards ──
    first_consol_rows = ""
    first_consol_cards = ""
    first_consol_count = 0
    if first_consol_df is not None:
        first_consol_count = len(first_consol_df)
        for i, (_, row) in enumerate(first_consol_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            ind_name = row.get('Industry', 'Unknown')
            c_days = int(row.get('First_Consol_Days', 0))
            c_dd = row.get('First_Consol_DD', 0)
            b_gain = row.get('First_Breakout_Gain', 0)
            b_bars = int(row.get('First_Base_Bars', 0))
            v_dry = row.get('First_Vol_Dry_Ratio', 1.0)
            first_consol_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td><span style="color:var(--accent); font-weight:600;">{c_days}d</span> ({c_dd:.1f}%)</td>
                <td style="color:#00e5ff; font-weight:600;">+{b_gain:.1f}%</td>
                <td>{b_bars}d (~{b_bars//21}m)</td>
                <td style="color:{'#00e676' if v_dry <= 0.6 else '#ffee58'}; font-family:var(--mono); font-weight:600;">{v_dry:.2f}x</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            first_consol_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{c_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('firstconsol', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span style="color:var(--accent);">{c_days}d Flag ({c_dd:.1f}%)</span><span style="color:#38bdf8;">Breakout +{b_gain:.1f}%</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-firstconsol-{ticker_clean}"></div>
            </div>"""

    # ── Build Power Base Reclaim (Within 5% of 10 SMA) rows & cards ──
    power_base_rows = ""
    power_base_cards = ""
    power_base_count = 0
    if power_base_df is not None:
        power_base_count = len(power_base_df)
        for i, (_, row) in enumerate(power_base_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            ind_name = row.get('Industry', 'Unknown')
            imp_gain = row.get('PB_Imp_Gain', 0)
            p_bars = int(row.get('PB_Power_Bars', 0))
            pk_rvol = row.get('PB_Peak_RVOL', 0)
            b_days = int(row.get('PB_Base_Days', 0))
            b_dd = row.get('PB_Base_DD', 0)
            d_10 = row.get('PB_Dist_10SMA', 0)
            v_dry = row.get('PB_Vol_Dry', 1.0)
            power_base_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{b_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td style="color:var(--accent); font-weight:600;">+{d_10:.1f}%</td>
                <td style="color:#ff9100; font-weight:600;">+{imp_gain:.1f}%</td>
                <td>{p_bars} bars</td>
                <td style="color:#ffee58; font-family:var(--mono);">{pk_rvol:.1f}x</td>
                <td>{b_days}d (<span style="color:{_rs_color(b_dd, True)}">{b_dd:.1f}%</span>)</td>
                <td style="color:{'#00e676' if v_dry <= 0.6 else '#ffee58'}; font-family:var(--mono); font-weight:600;">{v_dry:.2f}x</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            power_base_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{b_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('powerbase', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span><strong style="color:var(--accent);">+{d_10:.1f}%</strong> vs 10MA</span><span><strong style="color:#ff9100;">+{imp_gain:.0f}%</strong> leg · {b_days}d ({b_dd:.1f}%)</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-powerbase-{ticker_clean}"></div>
            </div>"""

    # ── Build 50 SMA Reclaim rows & cards ──
    reclaimed_50_sma_rows = ""
    reclaimed_50_sma_cards = ""
    reclaimed_50_sma_count = 0
    if reclaimed_50_sma_df is not None:
        reclaimed_50_sma_count = len(reclaimed_50_sma_df)
        for i, (_, row) in enumerate(reclaimed_50_sma_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            ind_name = row.get('Industry', 'Unknown')
            rec_date = str(row.get('Rec50_Date', '—'))
            rec_ago = int(row.get('Rec50_Days_Ago', 0))
            rec_prior = row.get('Rec50_Prior_Gain', 0)
            rec_dd = row.get('Rec50_Base_DD', 0)
            rec_days = int(row.get('Rec50_Base_Days', 0))
            rec_below = int(row.get('Rec50_Below_50_Days', 0))
            rec_rvol = row.get('Rec50_RVOL', 0)
            rec_pdl = row.get('Rec50_Risk_PDL', 0)
            ago_txt = "Today" if rec_ago == 0 else f"{rec_ago}d ago"
            reclaimed_50_sma_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{rec_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td style="font-family:var(--mono); color:var(--cyan);">{rec_date} <span style="color:var(--text-muted);font-size:11px;">({ago_txt})</span></td>
                <td style="color:#ff9100; font-weight:600;">+{rec_prior:.1f}%</td>
                <td>{rec_days}d (<span style="color:{_rs_color(rec_dd, True)}">{rec_dd:.1f}%</span>)</td>
                <td style="font-family:var(--mono);">{rec_below}d</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{rec_rvol:.2f}x</td>
                <td style="font-family:var(--mono); color:{'#00e676' if rec_pdl <= 6.0 else '#ffee58'};">-{rec_pdl:.1f}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            reclaimed_50_sma_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{rec_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('reclaim50', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span><strong style="color:var(--cyan);">{rec_date}</strong> ({ago_txt})</span><span>+{rec_prior:.0f}% leg · {rec_days}d ({rec_dd:.1f}%) · {rec_rvol:.1f}x</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-reclaim50-{ticker_clean}"></div>
            </div>"""

    # ── Build Inside-Base TL Reclaim (10/50 DMA) rows & cards ──
    tl_reclaim_rows = ""
    tl_reclaim_cards = ""
    tl_reclaim_count = 0
    if tl_reclaim_df is not None:
        tl_reclaim_count = len(tl_reclaim_df)
        for i, (_, row) in enumerate(tl_reclaim_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            ind_name = row.get('Industry', 'Unknown')
            tl_type = str(row.get('TL_Type', '10R'))
            tl_desc = str(row.get('TL_Desc', '—'))
            tl_date = str(row.get('TL_Date', '—'))
            tl_ago = int(row.get('TL_Days_Ago', 0))
            tl_gain = row.get('TL_Gain_Pct', 0)
            tl_rvol = row.get('TL_RVOL', 0)
            tl_prior = row.get('TL_Prior_Gain', 0)
            tl_dd = row.get('TL_Base_DD', 0)
            tl_days = int(row.get('TL_Base_Days', 0))
            tl_vs52 = row.get('TL_Vs_52H', 0)
            tl_pdl = row.get('TL_Risk_PDL', 0)
            ago_txt = "Today" if tl_ago == 0 else f"{tl_ago}d ago"
            type_color = "#ff9100" if tl_type == "10R" else "#38bdf8"
            tl_reclaim_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{tl_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td><span style="color:{type_color}; font-family:var(--mono); font-weight:700; font-size:11px;">{tl_type}</span></td>
                <td style="font-family:var(--mono); color:var(--cyan);">{tl_date} <span style="color:var(--text-muted);font-size:11px;">({ago_txt})</span></td>
                <td class="industry-cell">{ind_name}</td>
                <td>₹{_format_num(price)}</td>
                <td style="color:#00e676; font-weight:600;">+{tl_gain:.1f}%</td>
                <td style="font-family:var(--mono); font-size:11px; color:var(--text-muted);">{tl_desc}</td>
                <td style="color:#ff9100; font-weight:600;">+{tl_prior:.0f}%</td>
                <td>{tl_days}d (<span style="color:{_rs_color(tl_dd, True)}">{tl_dd:.1f}%</span>)</td>
                <td style="color:{_rs_color(tl_vs52, True)}; font-family:var(--mono);">{tl_vs52:.1f}%</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{tl_rvol:.1f}x</td>
                <td style="font-family:var(--mono); color:{'#00e676' if tl_pdl <= 6.0 else '#ffee58'};">-{tl_pdl:.1f}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            tl_reclaim_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{tl_dd:.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs" style="color:{type_color};">{tl_type} · RS {rs_val}</span>
                        </div>
                        {_card_actions_html('tlreclaim', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span><strong style="color:var(--cyan);">{tl_date}</strong> ({tl_desc})</span><span>+{tl_gain:.1f}% · {tl_rvol:.1f}x · 52W {tl_vs52:.1f}%</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-tlreclaim-{ticker_clean}"></div>
            </div>"""

    # ── Build Awakening Movers (Dormant -> RS & HVE Turnaround) rows & cards ──
    rs200_rows = ""
    rs200_cards = ""
    rs200_count = 0
    if rs_above_200ma_df is not None:
        rs200_count = len(rs_above_200ma_df)
        for i, (_, row) in enumerate(rs_above_200ma_df.iterrows()):
            ticker_clean = str(row.get('Ticker', '—')).replace('.NS', '')
            price = row.get('Current_Price', 0)
            rs_val = int(row.get('RS_Percentile', 0))
            pct_high = row.get('Pct_From_High', 0)
            ind_name = row.get('Industry', 'Unknown')
            cross_date = str(row.get('RS200_Cross_Date', '') or '—')
            dist_200 = float(row.get('RS200_Dist_Pct', 0))
            pre_below = int(row.get('RS200_Pre_Below', 0))
            rs_roc_1m = float(row.get('RS_ROC_1M', 0))
            max_rv20 = float(row.get('Max_RVOL_20D', 0))
            phase = str(row.get('RS200_Phase', ''))
            r_1m = float(row.get('Return_1M', 0))
            r_1w = float(row.get('Return_1W', 0))

            phase_color = '#e879f9' if phase == 'PRE-200RS' else ('#00e676' if phase == 'FRESH<=5d' else '#38bdf8')
            phase_html = f'<span style="color:{phase_color};font-family:var(--mono);font-size:11px;font-weight:600;">{phase}</span>'
            if cross_date and cross_date != '—':
                phase_html += f' <span style="color:var(--text-muted);font-size:11px;">({cross_date})</span>'

            rs200_rows += f"""
            <tr data-pct-from-high="{pct_high:.2f}" data-base-depth="{row.get('Max_Base_DD', 0):.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <td class="rank-cell">{i + 1}</td>
                <td class="sticky-col">{get_copy_html(ticker_clean)}</td>
                <td class="industry-cell">{ind_name}</td>
                <td>{row.get('Sector', '—')}</td>
                <td>₹{_format_num(price)}</td>
                <td>{phase_html}</td>
                <td style="color:#00e676; font-family:var(--mono); font-weight:600;">+{rs_roc_1m:.1f}%</td>
                <td style="color:{_rs_color(dist_200, True)}; font-family:var(--mono);">{dist_200:+.1f}%</td>
                <td style="color:#ffee58; font-family:var(--mono); font-weight:600;">{max_rv20:.1f}x</td>
                <td style="font-family:var(--mono);">{pre_below}/50d</td>
                <td style="color:{_rs_color(r_1w, True)}">{_format_num(r_1w)}%</td>
                <td style="color:{_rs_color(r_1m, True)}">{_format_num(r_1m)}%</td>
                <td class="rs-cell" style="color:{_rs_color(rs_val)}">{rs_val}</td>
                <td>{_format_volume(row.get('Avg_Volume', 0))}</td>
            </tr>"""
            rs200_cards += f"""
            <div class="chart-card" data-orig-idx="{i}" data-rs="{rs_val}" data-pct-from-high="{pct_high:.2f}" data-base-depth="{row.get('Max_Base_DD', 0):.2f}" data-industry="{ind_name}" data-ticker="{ticker_clean}">
                <div class="chart-card-header">
                    <div class="chart-card-top">
                        <div class="chart-card-title">
                            {get_copy_html(ticker_clean)}
                            <span class="chart-card-rs">RS {rs_val}</span>
                        </div>
                        {_card_actions_html('rs200', ticker_clean)}
                    </div>
                    <div class="chart-card-meta"><span>₹{_format_num(price)}</span><span><strong style="color:{phase_color};">{phase}</strong></span><span>1M <strong style="color:#00e676;">+{r_1m:.1f}%</strong> · RS ROC +{rs_roc_1m:.0f}% · {max_rv20:.1f}x</span></div>
                </div>
                <div class="chart-card-canvas" id="chart-rs200-{ticker_clean}"></div>
            </div>"""

    # ── Assemble stats ──
    total_stocks = len(stock_rs)
    total_industries = len(industry_rs)
    stocks_above_80 = len(stock_rs[stock_rs['RS_Percentile'] >= 80]) if 'RS_Percentile' in stock_rs.columns else 0
    leader_count = len(leaders)
    model_book_list = model_book_meta or []
    model_book_count = len(model_book_list)
    tl_monthly_count = sum(1 for r in model_book_list if r.get('type') in ('10R', '50R'))
    model_book_json = json.dumps(model_book_list, separators=(',', ':'))
    model_book_years_json = json.dumps(
        model_book_years or sorted({int(r['year']) for r in model_book_list}, reverse=True)
    )
    tl_monthly_panel_html = _monthly_browser_panel_html(
        b_key="tlmonthly",
        sec_num="TM",
        title="Inside-Base Trendline + 10 / 50 DMA Reclaim (Monthly · Starts This Month)",
        total_count=tl_monthly_count,
        type_options_html="""
              <option value="ALL">All TL Reclaims (10R + 50R)</option>
              <option value="10R">10 SMA TL Reclaim (10R)</option>
              <option value="50R">50 SMA TL Reclaim (50R)</option>""",
        show_tl_cols=True,
    )
    model_book_panel_html = _monthly_browser_panel_html(
        b_key="modelbook",
        sec_num="MB",
        title="Stage-2 Model Book Breakouts (Month-by-Month · All Cached Years)",
        total_count=model_book_count,
        type_options_html="""
              <option value="ALL">All Setups (10R + 50R + BO)</option>
              <option value="10R">10 SMA TL Reclaim (10R)</option>
              <option value="50R">50 SMA TL Reclaim (50R)</option>
              <option value="BO">Base Breakout (BO)</option>""",
        show_tl_cols=False,
    )

    # ── Generate HTML ──
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>RS Dashboard — {date_stamp}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<script src="https://unpkg.com/lightweight-charts@4.1.1/dist/lightweight-charts.standalone.production.js"></script>
<style>
  :root {{
    --bg: #0b0e14;
    --surface: #121722;
    --surface-2: #19202e;
    --border: rgba(255,255,255,0.08);
    --border-strong: rgba(255,255,255,0.14);
    --text: #f0f2f6;
    --text-muted: #9499ad;
    --accent: #00e676;
    --accent-dim: rgba(0,230,118,0.14);
    --cyan: #38bdf8;
    --amber: #ff9100;
    --yellow: #ffee58;
    --red: #ef5350;
    --font: 'Inter', system-ui, sans-serif;
    --mono: 'JetBrains Mono', ui-monospace, monospace;
  }}

  * {{ margin: 0; padding: 0; box-sizing: border-box; }}

  body {{
    font-family: var(--font);
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }}

  button:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible {{
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }}

  .tabular-nums {{ font-variant-numeric: tabular-nums; }}

  /* ── Sticky Top Header & Nav ── */
  .top-chrome {{
    position: sticky;
    top: 0;
    z-index: 40;
    background: rgba(11, 14, 20, 0.92);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
  }}
  .top-chrome-inner {{
    max-width: 1440px;
    margin: 0 auto;
    padding: 12px 20px 0;
  }}

  .header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 12px;
    flex-wrap: wrap;
    gap: 12px;
  }}
  .brand-wrap {{
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }}
  .brand-mark {{
    width: 34px;
    height: 34px;
    border-radius: 8px;
    background: var(--accent-dim);
    border: 1px solid rgba(0, 230, 118, 0.4);
    color: var(--accent);
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .brand-title-row {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }}
  .header h1 {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--text);
  }}
  .header .date {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--text-muted);
    background: var(--surface);
    border: 1px solid var(--border);
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .brand-sub {{
    font-size: 12px;
    color: var(--text-muted);
    margin-top: 1px;
  }}
  .header-actions {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }}

  .copy-all-tagged-btn {{
    padding: 8px 14px;
    background: var(--accent);
    border: 1px solid var(--accent);
    color: #06130b;
    font-family: var(--font);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    border-radius: 8px;
    transition: opacity 0.15s, transform 0.15s;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    white-space: nowrap;
  }}
  .copy-all-tagged-btn:hover {{
    opacity: 0.9;
  }}
  .copy-all-tagged-btn.copied {{
    background: #ffffff;
    border-color: #ffffff;
    color: #06130b;
  }}

  /* ── Multi-Row Wrapped Pill Tab Bar (All Tabs Always Visible) ── */
  .tab-bar {{
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px 0 10px;
    border-top: 1px solid var(--border);
    flex-wrap: wrap;
  }}
  .tab-group-sep {{
    width: 1px;
    height: 16px;
    background: var(--border-strong);
    flex-shrink: 0;
    margin: 0 2px;
  }}
  .tab-btn {{
    padding: 5px 10px;
    font-family: var(--font);
    font-size: 11.5px;
    font-weight: 500;
    color: var(--text-muted);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.15s;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .tab-btn:hover {{
    color: var(--text);
    border-color: var(--border-strong);
    background: var(--surface-2);
  }}
  .tab-btn.active {{
    color: var(--accent);
    background: var(--accent-dim);
    border-color: rgba(0, 230, 118, 0.45);
    font-weight: 600;
  }}
  .tab-btn.tab-amber.active {{
    color: var(--amber);
    background: rgba(255, 145, 0, 0.14);
    border-color: rgba(255, 145, 0, 0.45);
  }}
  .tab-btn.tab-cyan.active {{
    color: var(--cyan);
    background: rgba(56, 189, 248, 0.14);
    border-color: rgba(56, 189, 248, 0.45);
  }}
  .tab-btn.tab-yellow.active {{
    color: var(--yellow);
    background: rgba(255, 238, 88, 0.14);
    border-color: rgba(255, 238, 88, 0.45);
  }}
  .tab-count {{
    font-family: var(--mono);
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 999px;
    background: rgba(255,255,255,0.06);
    color: inherit;
    font-variant-numeric: tabular-nums;
  }}

  .container {{
    max-width: 1440px;
    margin: 0 auto;
    padding: 20px 20px 72px;
  }}

  /* ── Stats Bar ── */
  .stats-bar {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 20px;
  }}
  .stat-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .stat-value {{
    font-size: 24px;
    font-weight: 700;
    color: var(--text);
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
  }}
  .stat-label {{
    font-size: 12px;
    color: var(--text-muted);
    margin-bottom: 2px;
  }}
  .stat-pill {{
    font-family: var(--mono);
    font-size: 11px;
    padding: 3px 8px;
    border-radius: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text-muted);
    white-space: nowrap;
  }}
  .stat-pill.accent {{
    background: var(--accent-dim);
    border-color: rgba(0,230,118,0.3);
    color: var(--accent);
  }}

  .tab-panel {{ display: none; }}
  .tab-panel.active {{ display: block; }}

  /* ── Section & Unified 3-Band Control Card ── */
  .section {{ margin-bottom: 28px; }}
  .panel-header-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px 16px;
    margin-bottom: 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .title-band {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .title-band-left {{
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    flex-wrap: wrap;
  }}
  .section-num {{
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 600;
    color: var(--accent);
    background: var(--accent-dim);
    padding: 3px 8px;
    border-radius: 6px;
    flex-shrink: 0;
  }}
  .section-title {{
    font-size: 17px;
    font-weight: 600;
    letter-spacing: -0.015em;
  }}
  .count-pill {{
    font-family: var(--mono);
    font-size: 12px;
    color: var(--text-muted);
    background: var(--bg);
    border: 1px solid var(--border);
    padding: 2px 9px;
    border-radius: 999px;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }}

  .toolbar-band {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--border);
    flex-wrap: wrap;
  }}
  .toolbar-controls {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .ctrl-select {{
    background: var(--surface-2);
    color: var(--text);
    border: 1px solid var(--border);
    padding: 6px 10px;
    border-radius: 7px;
    font-family: var(--font);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    white-space: nowrap;
    height: 32px;
  }}
  .ctrl-select:hover {{
    border-color: var(--border-strong);
  }}
  .toolbar-search {{
    position: relative;
    min-width: 210px;
    flex: 1;
    max-width: 270px;
  }}
  .search-icon {{
    position: absolute;
    left: 10px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--text-muted);
    pointer-events: none;
  }}
  .ctrl-search {{
    width: 100%;
    height: 32px;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 6px 10px 6px 30px;
    font-family: var(--font);
    font-size: 12px;
  }}
  .ctrl-search::placeholder {{ color: var(--text-muted); }}

  .chips-band {{
    display: flex;
    align-items: center;
    gap: 6px;
    overflow-x: auto;
    scrollbar-width: none;
    padding-top: 2px;
  }}
  .chips-band::-webkit-scrollbar {{ display: none; }}
  .ind-chip {{
    font-family: var(--font);
    font-size: 12px;
    font-weight: 500;
    padding: 4px 10px;
    border-radius: 999px;
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--text-muted);
    cursor: pointer;
    white-space: nowrap;
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    transition: all 0.15s;
  }}
  .ind-chip:hover {{
    color: var(--text);
    border-color: var(--border-strong);
  }}
  .ind-chip.active {{
    background: var(--accent-dim);
    border-color: rgba(0,230,118,0.45);
    color: var(--accent);
  }}

  /* ── Chart.js Container ── */
  .chart-container {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 18px;
    height: 440px;
    width: 100%;
    margin-bottom: 20px;
  }}

  /* ── Tables (Sticky Header + Sticky Rank/Ticker + Tabular Nums) ── */
  .table-wrap {{
    overflow: auto;
    max-height: 70vh;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--surface);
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  thead th {{
    background: var(--surface-2);
    padding: 10px 12px;
    text-align: left;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-muted);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    cursor: pointer;
    user-select: none;
    position: sticky;
    top: 0;
    z-index: 3;
  }}
  thead th:hover {{ color: var(--accent); }}
  thead th.sorted-asc::after {{ content: ' ▲'; color: var(--accent); font-size: 9px; }}
  thead th.sorted-desc::after {{ content: ' ▼'; color: var(--accent); font-size: 9px; }}

  tbody td {{
    padding: 9px 12px;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }}
  tbody tr:hover td {{ background: rgba(255,255,255,0.03); }}

  /* Sticky # and Ticker columns when tables overflow horizontally */
  table.sticky-first-two th:first-child, table.sticky-first-two td.rank-cell {{
    position: sticky;
    left: 0;
    z-index: 2;
    background: var(--surface);
    width: 40px;
    min-width: 40px;
  }}
  table.sticky-first-two thead th:first-child {{
    background: var(--surface-2);
    z-index: 4;
  }}
  table.sticky-first-two th:nth-child(2), table.sticky-first-two td.sticky-col {{
    position: sticky;
    left: 40px;
    z-index: 2;
    background: var(--surface);
    border-right: 1px solid var(--border);
  }}
  table.sticky-first-two thead th:nth-child(2) {{
    background: var(--surface-2);
    z-index: 4;
  }}
  table.sticky-first-two tbody tr:hover td.rank-cell,
  table.sticky-first-two tbody tr:hover td.sticky-col {{
    background: #171e2c;
  }}

  .rank-cell {{ font-family: var(--mono); color: var(--text-muted); font-size: 12px; }}
  .rs-cell {{ font-family: var(--mono); font-weight: 700; font-size: 13px; }}
  .num-cell {{ font-family: var(--mono); font-size: 12px; }}
  .mono {{ font-family: var(--mono); font-size: 12px; }}
  .sticky-col {{ font-weight: 600; }}
  .industry-cell {{
    max-width: 190px;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--text-muted);
  }}
  .ma-cell {{
    font-family: var(--mono);
    font-size: 12px;
    line-height: 1.25;
    display: flex;
    flex-direction: column;
  }}
  .ma-pct {{ font-size: 11px; font-weight: 600; }}

  .breadth-bar-wrap {{
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 135px;
  }}
  .breadth-bar-track {{
    flex: 1;
    height: 7px;
    border-radius: 999px;
    background: var(--bg);
    border: 1px solid var(--border);
    overflow: hidden;
  }}
  .breadth-bar-fill {{
    height: 100%;
    border-radius: 999px;
  }}

  /* ── Buttons & Ticker Cell ── */
  .ticker-cell {{ display: inline-flex; align-items: center; gap: 6px; }}
  .ticker-sym {{ font-weight: 600; color: var(--text); }}

  .copy-btn {{
    background: none;
    border: none;
    color: var(--text-muted);
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 4px;
    border-radius: 4px;
    transition: all 0.15s;
  }}
  .copy-btn:hover {{
    color: var(--accent);
    background: var(--surface-2);
  }}
  .copy-btn.copied {{
    color: #06130b;
    background: var(--accent);
  }}

  .copy-all-btn {{
    padding: 6px 12px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text);
    font-family: var(--font);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    border-radius: 7px;
    transition: all 0.15s;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    white-space: nowrap;
  }}
  .copy-all-btn:hover {{
    border-color: var(--accent);
    color: var(--accent);
  }}

  /* ── View Switcher Buttons ── */
  .view-switch {{
    display: inline-flex;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 2px;
    gap: 2px;
    height: 32px;
    align-items: center;
  }}
  .view-switch-btn {{
    background: none;
    border: none;
    color: var(--text-muted);
    font-family: var(--font);
    font-size: 12px;
    font-weight: 500;
    padding: 4px 10px;
    border-radius: 5px;
    cursor: pointer;
    transition: all 0.15s;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
  }}
  .view-switch-btn:hover {{ color: var(--text); }}
  .view-switch-btn.active {{
    background: var(--surface-2);
    color: var(--accent);
    font-weight: 600;
  }}

  /* ── Chart Grid ── */
  .chart-grid {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 14px;
    margin-top: 4px;
  }}
  .chart-grid.cols-2 {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
  .chart-grid.cols-2 .chart-card-canvas {{
    height: 340px;
  }}
  .chart-grid.cols-3 {{
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }}
  .chart-grid.cols-3 .chart-card-canvas {{
    height: 265px;
  }}

  .chart-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    min-width: 0;
    transition: border-color 0.2s, box-shadow 0.2s;
  }}
  .chart-card:hover {{
    border-color: rgba(0, 230, 118, 0.38);
    box-shadow: 0 8px 24px rgba(0,0,0,0.35);
  }}
  .chart-card-header {{
    padding: 10px 14px;
    background: var(--surface-2);
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 5px;
    cursor: pointer;
  }}
  .chart-card-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .chart-card-title {{
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }}
  .chart-card-rs {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 5px;
    background: var(--accent-dim);
    color: var(--accent);
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .card-header-actions {{
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }}
  .icon-action-btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text-muted);
    cursor: pointer;
    text-decoration: none;
    transition: all 0.15s;
  }}
  .icon-action-btn:hover {{
    color: var(--accent);
    border-color: rgba(0,230,118,0.4);
  }}
  .chart-card-meta {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
    font-size: 12px;
    color: var(--text-muted);
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
  }}
  .chart-card-canvas {{
    width: 100%;
    height: 265px;
    position: relative;
    background: #0d1119;
  }}

  /* ── Fullscreen Chart Modal ── */
  .modal-backdrop {{
    display: none;
    position: fixed;
    inset: 0;
    z-index: 100;
    background: rgba(5, 7, 11, 0.82);
    backdrop-filter: blur(6px);
    align-items: center;
    justify-content: center;
    padding: 16px;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal-panel {{
    background: var(--surface);
    border: 1px solid var(--border-strong);
    border-radius: 14px;
    width: 100%;
    max-width: 980px;
    overflow: hidden;
    box-shadow: 0 24px 60px rgba(0,0,0,0.6);
  }}
  .modal-header {{
    padding: 12px 16px;
    background: var(--surface-2);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }}
  .modal-title {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    font-size: 14px;
    font-weight: 600;
  }}
  .modal-actions {{
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  .modal-btn {{
    padding: 5px 10px;
    border-radius: 7px;
    border: 1px solid var(--border);
    background: var(--bg);
    color: var(--text);
    font-family: var(--font);
    font-size: 12px;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }}
  .modal-btn:hover {{
    border-color: var(--accent);
    color: var(--accent);
  }}
  .modal-canvas {{
    width: 100%;
    height: 480px;
    background: #0d1119;
  }}

  /* ── Responsive Breakpoints ── */
  @media (max-width: 1120px) {{
    .chart-grid.cols-3 {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
  }}
  @media (max-width: 900px) {{
    .stats-bar {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
    .chart-grid, .chart-grid.cols-2, .chart-grid.cols-3 {{
      grid-template-columns: 1fr;
    }}
    .col-switch {{ display: none !important; }}
    .chart-container {{ height: 340px; padding: 12px; }}
  }}
  @media (max-width: 600px) {{
    .top-chrome-inner {{ padding: 10px 14px 0; }}
    .container {{ padding: 14px 14px 56px; }}
    .brand-sub {{ display: none; }}
    .header h1 {{ font-size: 16px; }}
    .toolbar-search {{ max-width: 100%; min-width: 100%; }}
    .modal-canvas {{ height: 320px; }}
    table.sticky-first-two th:first-child, table.sticky-first-two td.rank-cell {{ position: static; }}
    table.sticky-first-two th:nth-child(2), table.sticky-first-two td.sticky-col {{ left: 0; }}
  }}

</style>
</head>
<body>

<div class="top-chrome">
  <div class="top-chrome-inner">
    <!-- Slim Sticky Header -->
    <div class="header">
      <div class="brand-wrap">
        <div class="brand-mark">RS</div>
        <div>
          <div class="brand-title-row">
            <h1>RS System — NSE Full Market</h1>
            <div class="date">Scan: {date_stamp}</div>
          </div>
          <div class="brand-sub">Relative Strength Leaders · Industry Breadth · Base &amp; Reclaim Setups</div>
        </div>
      </div>
      <div class="header-actions">
        <button class="copy-all-tagged-btn" onclick="copyAllTaggedLists(this)">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"></path><rect x="8" y="2" width="8" height="4" rx="1" ry="1"></rect></svg>
          Copy All Lists with Tags
        </button>
      </div>
    </div>

    <!-- Single-Line Horizontal Scrollable Pill Tabs with Live Counts -->
    <div class="tab-bar" role="tablist" aria-label="Scanner tabs">
      <button class="tab-btn active" data-tab="trend" onclick="showTab('trend', this)">Industry Trend</button>
      <button class="tab-btn" data-tab="sectors" onclick="showTab('sectors', this)">Sectors &amp; Themes <span class="tab-count">{sector_count}</span></button>
      <button class="tab-btn" data-tab="industries" onclick="showTab('industries', this)">Top Industries <span class="tab-count">{TOP_INDUSTRIES_COUNT}</span></button>
      <span class="tab-group-sep"></span>
      <button class="tab-btn" data-tab="stocks" onclick="showTab('stocks', this)">Top Stocks <span class="tab-count">{stock_count}</span></button>
      <button class="tab-btn" data-tab="leaders" onclick="showTab('leaders', this)">Leaders × Groups <span class="tab-count">{leader_count}</span></button>
      <span class="tab-group-sep"></span>
      <button class="tab-btn tab-amber" data-tab="powerbase" onclick="showTab('powerbase', this)">Power Base Reclaim <span class="tab-count">{power_base_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="firstconsol" onclick="showTab('firstconsol', this)">Big Base &amp; 1st Consol <span class="tab-count">{first_consol_count}</span></button>
      <button class="tab-btn" data-tab="basing" onclick="showTab('basing', this)">Basing Setups <span class="tab-count">{basing_count}</span></button>
      <button class="tab-btn" data-tab="launchpad" onclick="showTab('launchpad', this)">Launch Pads <span class="tab-count">{launch_pad_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="reclaim50" onclick="showTab('reclaim50', this)">50 SMA Reclaim <span class="tab-count">{reclaimed_50_sma_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="tlreclaim" onclick="showTab('tlreclaim', this)">TL Reclaim <span class="tab-count">{tl_reclaim_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="tlmonthly" onclick="showTab('tlmonthly', this)">TL Monthly <span class="tab-count">{tl_monthly_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="modelbook" onclick="showTab('modelbook', this)">Model Book <span class="tab-count">{model_book_count}</span></button>
      <button class="tab-btn tab-cyan" data-tab="rs200" onclick="showTab('rs200', this)">Awakening Movers <span class="tab-count">{rs200_count}</span></button>
      <button class="tab-btn" data-tab="reclaim10" onclick="showTab('reclaim10', this)">10 SMA Reclaim <span class="tab-count">{reclaimed_10_sma_count}</span></button>
      <button class="tab-btn" data-tab="iporeclaim10" onclick="showTab('iporeclaim10', this)">IPO 10 SMA <span class="tab-count">{ipo_reclaimed_10_sma_count}</span></button>
      <span class="tab-group-sep"></span>
      <button class="tab-btn tab-yellow" data-tab="breakaway" onclick="showTab('breakaway', this)">Breakaway Gaps <span class="tab-count">{breakaway_gaps_count}</span></button>
      <button class="tab-btn tab-yellow" data-tab="gaphold" onclick="showTab('gaphold', this)">Gap &amp; Hold <span class="tab-count">{gap_and_hold_count}</span></button>
      <button class="tab-btn tab-yellow" data-tab="ipogap" onclick="showTab('ipogap', this)">IPO Gaps <span class="tab-count">{ipo_gaps_count}</span></button>
    </div>
  </div>
</div>

<div class="container">

  <!-- Stats Bar -->
  <div class="stats-bar">
    <div class="stat-card">
      <div>
        <div class="stat-label">Stocks Scanned</div>
        <div class="stat-value">{total_stocks:,}</div>
      </div>
      <span class="stat-pill">NSE</span>
    </div>
    <div class="stat-card">
      <div>
        <div class="stat-label">Industries Ranked</div>
        <div class="stat-value">{total_industries}</div>
      </div>
      <span class="stat-pill">Top {TOP_INDUSTRIES_COUNT}</span>
    </div>
    <div class="stat-card">
      <div>
        <div class="stat-label">RS ≥ 80 Universe</div>
        <div class="stat-value" style="color:var(--accent);">{stocks_above_80}</div>
      </div>
      <span class="stat-pill accent">{leader_count} Leaders</span>
    </div>
    <div class="stat-card">
      <div>
        <div class="stat-label">Power Base Reclaim</div>
        <div class="stat-value" style="color:var(--amber);">{power_base_count}</div>
      </div>
      <span class="stat-pill">≤5% 10 SMA</span>
    </div>
  </div>
  
  <!-- Tab: Industry Trend -->
  <div id="tab-trend" class="tab-panel active">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">00</span>
            <span class="section-title">Industry RS Rotation</span>
          </div>
          <div class="toolbar-controls">
            <select id="industry-count-filter" class="ctrl-select" onchange="rebuildIndustryChart()">
              <option value="10">Top 10</option>
              <option value="20">Top 20</option>
            </select>
            <select id="industry-metric-filter" class="ctrl-select" onchange="rebuildIndustryChart()">
              <option value="rs">Metric: Median RS</option>
              <option value="10ma">Metric: % Above 10 MA</option>
            </select>
          </div>
        </div>
      </div>
      <div class="chart-container" style="height:460px;">
        <canvas id="industryChart"></canvas>
      </div>
    </div>

    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">01</span>
            <span class="section-title">Industry Breadth — % of Stocks Above 10 MA (Over Time)</span>
          </div>
          <div class="toolbar-controls">
            <select id="industry-breadth-count-filter" class="ctrl-select" onchange="rebuildIndustryChart()">
              <option value="10">Top 10</option>
              <option value="20">Top 20</option>
            </select>
          </div>
        </div>
      </div>
      <div class="chart-container" style="height:460px;">
        <canvas id="industryBreadthChart"></canvas>
      </div>
    </div>
    
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">02</span>
            <span class="section-title">Sector Index RS Rotation (vs Nifty 50)</span>
          </div>
        </div>
      </div>
      <div class="chart-container" style="height:460px;">
        <canvas id="sectorChart"></canvas>
      </div>
    </div>

    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">03</span>
            <span class="section-title">Market-Cap &amp; Factor Regime (6M Normalized · Start = 100)</span>
          </div>
        </div>
      </div>
      <div class="chart-container" style="height:420px;">
        <canvas id="regimeChart"></canvas>
      </div>
    </div>

    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">04</span>
            <span class="section-title">NSE Sector &amp; Thematic Breadth (Advances vs Declines)</span>
          </div>
        </div>
      </div>
      <div class="chart-container" style="height:460px;">
        <canvas id="sectorBreadthChart"></canvas>
      </div>
    </div>
  </div>

  <!-- Tab: Sector & Thematic Index RS -->
  <div id="tab-sectors" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">01</span>
            <span class="section-title">NSE Sectoral, Thematic &amp; Market-Cap Indices vs Nifty 50</span>
            <span class="count-pill" id="count-badge-sectors">{sector_count}</span>
          </div>
        </div>
        {_grid_toolbar_html('sectors')}
        <div class="chips-band" id="chips-sectors"></div>
      </div>
      <div class="table-wrap" id="view-table-sectors">
        <table id="table-sectors" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Sector / Index</th>
              <th>Category</th>
              <th>Adv / Dec</th>
              <th>1W</th>
              <th>1M</th>
              <th>3M</th>
              <th>6M</th>
              <th>RS Spread (6M)</th>
              <th>Composite RS</th>
            </tr>
          </thead>
          <tbody>{sector_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-sectors" style="display:none;">
        {sector_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Industry Leaderboard -->
  <div id="tab-industries" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">02</span>
            <span class="section-title">Top {TOP_INDUSTRIES_COUNT} Industries by Relative Strength</span>
          </div>
        </div>
      </div>
      <div class="table-wrap">
        <table id="table-industries" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Median RS</th>
              <th>% RS≥70</th>
              <th>% Near High</th>
              <th>% > 10 MA</th>
              <th>Stocks</th>
              <th>Top Stock</th>
              <th>Top RS</th>
            </tr>
          </thead>
          <tbody>{industry_rows}</tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- Tab: Top Stocks -->
  <div id="tab-stocks" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">03</span>
            <span class="section-title">Top {TOP_STOCKS_DISPLAY} Stocks by RS Percentile</span>
            <span class="count-pill" id="count-badge-stocks">{stock_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-stocks')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('stocks')}
        <div class="chips-band" id="chips-stocks"></div>
      </div>
      <div class="table-wrap" id="view-table-stocks">
        <table id="table-stocks" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Price</th>
              <th>52W High</th>
              <th>% From High</th>
              <th>RS</th>
              <th>1M</th>
              <th>3M</th>
              <th>6M</th>
              <th>10 EMA</th>
              <th>20 EMA</th>
              <th>50 SMA</th>
              <th>100 SMA</th>
              <th>200 SMA</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{stock_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-stocks" style="display:none;">
        {stock_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Leaders in Leading Groups -->
  <div id="tab-leaders" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">04</span>
            <span class="section-title">Leaders in Top {TOP_INDUSTRIES_COUNT} Industries (RS ≥ 80)</span>
            <span class="count-pill" id="count-badge-leaders">{leader_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-leaders')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('leaders')}
        <div class="chips-band" id="chips-leaders"></div>
      </div>
      <div class="table-wrap" id="view-table-leaders">
        <table id="table-leaders" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>% From High</th>
              <th>RS</th>
              <th>3M</th>
              <th>6M</th>
              <th>Ind. Rank</th>
              <th>10 EMA</th>
              <th>20 EMA</th>
              <th>50 SMA</th>
              <th>100 SMA</th>
              <th>200 SMA</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{leader_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-leaders" style="display:none;">
        {leader_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Basing Setups -->
  <div id="tab-basing" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">05</span>
            <span class="section-title">High Momentum Basing</span>
            <span class="count-pill" id="basing-count">{basing_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-basing')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('basing', 'base-depth-filter')}
        <div class="chips-band" id="chips-basing"></div>
      </div>
      <div class="table-wrap" id="view-table-basing">
        <table id="table-basing" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>% From High</th>
              <th>Base Depth</th>
              <th>3M</th>
              <th>6M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{basing_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-basing" style="display:none;">
        {basing_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Launch Pads -->
  <div id="tab-launchpad" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">06</span>
            <span class="section-title">Launch Pad Setups</span>
            <span class="count-pill" id="count-badge-launchpad">{launch_pad_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-launchpad')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('launchpad')}
        <div class="chips-band" id="chips-launchpad"></div>
      </div>
      <div class="table-wrap" id="view-table-launchpad">
        <table id="table-launchpad" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>10 EMA</th>
              <th>20 EMA</th>
              <th>50 SMA</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{launch_pad_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-launchpad" style="display:none;">
        {launch_pad_cards}
      </div>
    </div>
  </div>

  <!-- Tab: 50 SMA Reclaim -->
  <div id="tab-reclaim50" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">07</span>
            <span class="section-title">50-Day SMA Reclaim (Model Book Rules)</span>
            <span class="count-pill" id="reclaim50-count">{reclaimed_50_sma_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-reclaim50')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('reclaim50', 'reclaim50-depth-filter')}
        <div class="chips-band" id="chips-reclaim50"></div>
      </div>
      <div class="table-wrap" id="view-table-reclaim50">
        <table id="table-reclaim50" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Reclaim Date</th>
              <th>Prior Leg</th>
              <th>Base (Days / DD)</th>
              <th>Below 50</th>
              <th>Reclaim RVOL</th>
              <th>PDL Risk</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{reclaimed_50_sma_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-reclaim50" style="display:none;">
        {reclaimed_50_sma_cards}
      </div>
    </div>
  </div>

  <!-- Tab: TL Reclaim (Inside-Base Slant/Flat TL + 10/50 DMA Reclaim) -->
  <div id="tab-tlreclaim" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--cyan); background:rgba(56,189,248,0.14);">TL</span>
            <span class="section-title">Inside-Base Trendline Break + 10 / 50 DMA Reclaim (Last 7d)</span>
            <span class="count-pill" id="count-badge-tlreclaim">{tl_reclaim_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-tlreclaim')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('tlreclaim')}
        <div class="chips-band" id="chips-tlreclaim"></div>
      </div>
      <div class="table-wrap" id="view-table-tlreclaim">
        <table id="table-tlreclaim" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>MA</th>
              <th>Trigger Date</th>
              <th>Industry</th>
              <th>Price</th>
              <th>Day %</th>
              <th>Structure</th>
              <th>Prior Leg</th>
              <th>Base (Days / DD)</th>
              <th>vs 52W</th>
              <th>RVOL</th>
              <th>PDL Risk</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{tl_reclaim_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-tlreclaim" style="display:none;">
        {tl_reclaim_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Awakening Movers (Dormant -> High RS + ROC + HVE) -->
  <div id="tab-rs200" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">08</span>
            <span class="section-title">Awakening Movers (Dormant → High RS + Rate-of-Change)</span>
            <span class="count-pill" id="count-badge-rs200">{rs200_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-rs200')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('rs200')}
        <div class="chips-band" id="chips-rs200"></div>
      </div>
      <div class="table-wrap" id="view-table-rs200">
        <table id="table-rs200" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Phase (RS200 Cross)</th>
              <th>RS 1M ROC</th>
              <th>vs RS 200</th>
              <th>Max 20D RVOL</th>
              <th>Pre-Below (50d)</th>
              <th>1W</th>
              <th>1M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{rs200_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-rs200" style="display:none;">
        {rs200_cards}
      </div>
    </div>
  </div>

  <!-- Tab: 10 SMA Reclaim -->
  <div id="tab-reclaim10" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">07</span>
            <span class="section-title">10-Day SMA Reclaim</span>
            <span class="count-pill" id="reclaim-count">{reclaimed_10_sma_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-reclaim10')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('reclaim10', 'reclaim-depth-filter')}
        <div class="chips-band" id="chips-reclaim10"></div>
      </div>
      <div class="table-wrap" id="view-table-reclaim10">
        <table id="table-reclaim10" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>10 SMA</th>
              <th>% From High</th>
              <th>Base Depth</th>
              <th>3M</th>
              <th>6M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{reclaimed_10_sma_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-reclaim10" style="display:none;">
        {reclaimed_10_sma_cards}
      </div>
    </div>
  </div>

  <!-- Tab: IPO 10 SMA Reclaim -->
  <div id="tab-iporeclaim10" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num">08</span>
            <span class="section-title">IPO 10-Day SMA Reclaim</span>
            <span class="count-pill" id="ipo-reclaim-count">{ipo_reclaimed_10_sma_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-iporeclaim10')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('iporeclaim10', 'ipo-reclaim-depth-filter')}
        <div class="chips-band" id="chips-iporeclaim10"></div>
      </div>
      <div class="table-wrap" id="view-table-iporeclaim10">
        <table id="table-iporeclaim10" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Age</th>
              <th>10 SMA</th>
              <th>% From High</th>
              <th>Base Depth</th>
              <th>1M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{ipo_reclaimed_10_sma_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-iporeclaim10" style="display:none;">
        {ipo_reclaimed_10_sma_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Breakaway Gaps -->
  <div id="tab-breakaway" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--yellow); background:rgba(255,238,88,0.14);">09</span>
            <span class="section-title">Breakaway / High-Volume Gap-Ups</span>
            <span class="count-pill" id="count-badge-breakaway">{breakaway_gaps_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-breakaway')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('breakaway')}
        <div class="chips-band" id="chips-breakaway"></div>
      </div>
      <div class="table-wrap" id="view-table-breakaway">
        <table id="table-breakaway" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Gap %</th>
              <th>Gap RVOL</th>
              <th>% From High</th>
              <th>1M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{breakaway_gaps_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-breakaway" style="display:none;">
        {breakaway_gaps_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Gap & Hold -->
  <div id="tab-gaphold" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--yellow); background:rgba(255,238,88,0.14);">10</span>
            <span class="section-title">Gap &amp; Hold / Consolidation</span>
            <span class="count-pill" id="count-badge-gaphold">{gap_and_hold_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-gaphold')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('gaphold')}
        <div class="chips-band" id="chips-gaphold"></div>
      </div>
      <div class="table-wrap" id="view-table-gaphold">
        <table id="table-gaphold" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Initial Gap</th>
              <th>Gap RVOL</th>
              <th>% From High</th>
              <th>1M</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{gap_and_hold_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-gaphold" style="display:none;">
        {gap_and_hold_cards}
      </div>
    </div>
  </div>

  <!-- Tab: IPO Gaps -->
  <div id="tab-ipogap" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--yellow); background:rgba(255,238,88,0.14);">11</span>
            <span class="section-title">IPO Power Gaps</span>
            <span class="count-pill" id="count-badge-ipogap">{ipo_gaps_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-ipogap')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('ipogap')}
        <div class="chips-band" id="chips-ipogap"></div>
      </div>
      <div class="table-wrap" id="view-table-ipogap">
        <table id="table-ipogap" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Age</th>
              <th>Gap %</th>
              <th>Gap RVOL</th>
              <th>% From High</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{ipo_gaps_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-ipogap" style="display:none;">
        {ipo_gaps_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Big Base & First Consolidation -->
  <div id="tab-firstconsol" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--cyan); background:rgba(56,189,248,0.14);">05</span>
            <span class="section-title">Big Base &amp; 1st Consolidation</span>
            <span class="count-pill" id="count-badge-firstconsol">{first_consol_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-firstconsol')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('firstconsol')}
        <div class="chips-band" id="chips-firstconsol"></div>
      </div>
      <div class="table-wrap" id="view-table-firstconsol">
        <table id="table-firstconsol" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>Flag Duration</th>
              <th>Breakout Gain</th>
              <th>Prior Base</th>
              <th>Vol Contraction</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{first_consol_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-firstconsol" style="display:none;">
        {first_consol_cards}
      </div>
    </div>
  </div>

  <!-- Tab: Power Base Reclaim (Within 5% of 10 SMA) -->
  <div id="tab-powerbase" class="tab-panel">
    <div class="section">
      <div class="panel-header-card">
        <div class="title-band">
          <div class="title-band-left">
            <span class="section-num" style="color:var(--amber); background:rgba(255,145,0,0.14);">12</span>
            <span class="section-title">Power Impulse → Base → Reclaim (≤5% from 10 SMA)</span>
            <span class="count-pill" id="count-badge-powerbase">{power_base_count}</span>
          </div>
          <button class="copy-all-btn" onclick="copyAllTickers(this, 'table-powerbase')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            Copy Filtered
          </button>
        </div>
        {_grid_toolbar_html('powerbase')}
        <div class="chips-band" id="chips-powerbase"></div>
      </div>
      <div class="table-wrap" id="view-table-powerbase">
        <table id="table-powerbase" class="sticky-first-two">
          <thead>
            <tr>
              <th>#</th>
              <th>Ticker</th>
              <th>Industry</th>
              <th>Sector</th>
              <th>Price</th>
              <th>vs 10 SMA</th>
              <th>Impulse Leg</th>
              <th>Power Bars</th>
              <th>Peak RVOL</th>
              <th>Base (Days / DD)</th>
              <th>Vol Dry-Up</th>
              <th>RS</th>
              <th>Avg Vol</th>
            </tr>
          </thead>
          <tbody>{power_base_rows}</tbody>
        </table>
      </div>
      <div class="chart-grid cols-3" id="view-grid-powerbase" style="display:none;">
        {power_base_cards}
      </div>
    </div>
  </div>

  <!-- Tab: TL Monthly (10R + 50R Inside-Base TL Reclaims Starting This Month) -->
{tl_monthly_panel_html}

  <!-- Tab: Model Book (Month-by-Month 2020-Present Breakouts) -->
{model_book_panel_html}

</div>

<!-- Fullscreen Chart Inspector Modal -->
<div id="chart-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-ticker-title" onclick="if (event.target === this) closeChartModal();">
  <div class="modal-panel">
    <div class="modal-header">
      <div class="modal-title" id="modal-ticker-title"></div>
      <div class="modal-actions">
        <button class="modal-btn" onclick="stepChartModal(-1)" aria-label="Previous chart">← Prev</button>
        <button class="modal-btn" onclick="stepChartModal(1)" aria-label="Next chart">Next →</button>
        <a id="modal-tv-link" class="modal-btn" href="#" target="_blank" rel="noopener">TradingView ↗</a>
        <button class="modal-btn" onclick="closeChartModal()" aria-label="Close modal">Esc · Close</button>
      </div>
    </div>
    <div id="modal-chart-canvas" class="modal-canvas"></div>
  </div>
</div>

<script>
  // ── Copy to Clipboard ──
  function copyTicker(btn, ticker) {{
    navigator.clipboard.writeText(ticker).then(() => {{
      const originalHtml = btn.innerHTML;
      btn.classList.add('copied');
      btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>';
      setTimeout(() => {{
        btn.classList.remove('copied');
        btn.innerHTML = originalHtml;
      }}, 1500);
    }});
  }}

  function copyAllTickers(btn, tableId) {{
    const table = document.getElementById(tableId);
    if (!table) return;
    const rows = table.querySelectorAll('tbody tr');
    const tickers = [];
    rows.forEach(row => {{
      if (row.style.display !== 'none') {{
        const tickerSpan = row.querySelector('.mono');
        if (tickerSpan) {{
          tickers.push('NSE:' + tickerSpan.textContent.trim());
        }}
      }}
    }});
    
    if (tickers.length === 0) return;
    
    const textToCopy = tickers.join(',');
    navigator.clipboard.writeText(textToCopy).then(() => {{
      const originalHtml = btn.innerHTML;
      btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg> Copied!';
      btn.style.color = 'var(--accent)';
      setTimeout(() => {{
        btn.innerHTML = originalHtml;
        btn.style.color = '';
      }}, 1500);
    }});
  }}

  // ── Master Copy All Tagged Lists for TradingView ──
  function copyAllTaggedLists(btn) {{
    const listDefs = [
      {{ id: 'table-powerbase', tag: '01. POWER BASE RECLAIM' }},
      {{ id: 'table-firstconsol', tag: '02. BIG BASE & 1ST CONSOLIDATION' }},
      {{ id: 'table-basing', tag: '03. BASING SETUPS' }},
      {{ id: 'table-launchpad', tag: '04. LAUNCH PADS' }},
      {{ id: 'table-reclaim50', tag: '05. 50 SMA RECLAIM' }},
      {{ id: 'table-rs200', tag: '06. AWAKENING MOVERS' }},
      {{ id: 'table-reclaim10', tag: '07. 10 SMA RECLAIM' }},
      {{ id: 'table-iporeclaim10', tag: '08. IPO 10 SMA RECLAIM' }},
      {{ id: 'table-breakaway', tag: '09. BREAKAWAY GAPS' }},
      {{ id: 'table-gaphold', tag: '10. GAP & HOLD' }},
      {{ id: 'table-ipogap', tag: '11. IPO GAPS' }},
      {{ id: 'table-leaders', tag: '12. LEADERS IN LEADING GROUPS' }},
      {{ id: 'table-tlreclaim', tag: '13. INSIDE-BASE TL RECLAIM' }}
    ];

    let fullOutput = [];
    let totalTickersCount = 0;
    let listsIncluded = 0;

    listDefs.forEach(item => {{
      const table = document.getElementById(item.id);
      if (!table) return;
      const rows = table.querySelectorAll('tbody tr');
      const tickers = [];
      rows.forEach(row => {{
        if (row.style.display !== 'none') {{
          const tickerSpan = row.querySelector('.mono');
          if (tickerSpan) {{
            const t = tickerSpan.textContent.trim();
            if (t && t !== '—') tickers.push('NSE:' + t);
          }}
        }}
      }});

      if (tickers.length > 0) {{
        fullOutput.push(`### ${{item.tag}},`);
        fullOutput.push(tickers.map(t => t + ',').join('\\n'));
        totalTickersCount += tickers.length;
        listsIncluded += 1;
      }}
    }});

    if (fullOutput.length === 0) return;

    const textToCopy = fullOutput.join('\\n');
    navigator.clipboard.writeText(textToCopy).then(() => {{
      const originalHtml = btn.innerHTML;
      btn.classList.add('copied');
      btn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg> Copied (${{totalTickersCount}} tickers across ${{listsIncluded}} lists)!`;
      setTimeout(() => {{
        btn.classList.remove('copied');
        btn.innerHTML = originalHtml;
      }}, 2500);
    }});
  }}

  // ── Tab switching (with persistence) ──
  function showTab(name, btnEl) {{
    const panel = document.getElementById('tab-' + name);
    if (!panel) return;
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    panel.classList.add('active');
    const targetBtn = btnEl || document.querySelector(`.tab-btn[data-tab="${{name}}"]`);
    if (targetBtn) {{
      targetBtn.classList.add('active');
      targetBtn.scrollIntoView({{ behavior: 'smooth', block: 'nearest', inline: 'center' }});
    }}
    try {{ localStorage.setItem('rs_active_tab', name); }} catch (e) {{}}
    if (name === 'modelbook' || name === 'tlmonthly') {{
      initMBBrowser(name);
      return;
    }}
    if (typeof allGridTabs !== 'undefined' && allGridTabs.includes(name)) {{
      const gridWrap = document.getElementById(`view-grid-${{name}}`);
      if (gridWrap && gridWrap.style.display === 'grid') {{
        resizeTabCharts(name);
      }}
    }}
  }}

  const activeIndustryFilter = {{}};
  const tabDepthSelectMap = {{
    basing: 'base-depth-filter',
    reclaim50: 'reclaim50-depth-filter',
    reclaim10: 'reclaim-depth-filter',
    iporeclaim10: 'ipo-reclaim-depth-filter'
  }};
  const tabCountElMap = {{
    basing: 'basing-count',
    reclaim50: 'reclaim50-count',
    reclaim10: 'reclaim-count',
    iporeclaim10: 'ipo-reclaim-count'
  }};

  function buildIndustryChips(tabKey) {{
    const chipsWrap = document.getElementById(`chips-${{tabKey}}`);
    const table = document.getElementById(`table-${{tabKey}}`);
    if (!chipsWrap || !table) return;

    const rows = Array.from(table.querySelectorAll('tbody tr'));
    const depthSelId = tabDepthSelectMap[tabKey];
    const maxDepth = depthSelId && document.getElementById(depthSelId)
      ? parseFloat(document.getElementById(depthSelId).value) * -1
      : null;

    const counts = {{}};
    let depthTotal = 0;
    rows.forEach(row => {{
      const baseDepth = parseFloat(row.getAttribute('data-base-depth'));
      if (maxDepth !== null && !isNaN(baseDepth) && baseDepth < maxDepth) return;
      depthTotal++;
      const ind = row.getAttribute('data-industry');
      if (ind && ind !== 'Unknown' && ind !== '—') {{
        counts[ind] = (counts[ind] || 0) + 1;
      }}
    }});

    const currentInd = activeIndustryFilter[tabKey] || 'ALL';
    const sorted = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 10);
    let html = `<button class="ind-chip ${{currentInd === 'ALL' ? 'active' : ''}}" onclick="setIndustryChip('${{tabKey}}', 'ALL')">All <span class="mono">${{depthTotal}}</span></button>`;
    sorted.forEach(([ind, cnt]) => {{
      const safeInd = ind.replace(/\\\\/g, '\\\\\\\\').replace(/'/g, "\\\\'");
      html += `<button class="ind-chip ${{currentInd === ind ? 'active' : ''}}" onclick="setIndustryChip('${{tabKey}}', '${{safeInd}}')">${{ind}} <span class="mono">${{cnt}}</span></button>`;
    }});
    chipsWrap.innerHTML = html;
  }}

  function setIndustryChip(tabKey, ind) {{
    activeIndustryFilter[tabKey] = ind;
    buildIndustryChips(tabKey);
    applyTabFilters(tabKey);
  }}

  function applyTabFilters(tabKey) {{
    const table = document.getElementById(`table-${{tabKey}}`);
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    if (!table) return;

    const depthSelId = tabDepthSelectMap[tabKey];
    const maxDepth = depthSelId && document.getElementById(depthSelId)
      ? parseFloat(document.getElementById(depthSelId).value) * -1
      : null;
    const selectedInd = activeIndustryFilter[tabKey] || 'ALL';
    const q = (document.getElementById(`search-${{tabKey}}`)?.value || '').trim().toLowerCase();

    const rows = Array.from(table.querySelectorAll('tbody tr'));
    let visibleCount = 0;
    rows.forEach(row => {{
      const baseDepth = parseFloat(row.getAttribute('data-base-depth'));
      const ind = (row.getAttribute('data-industry') || '');
      const ticker = (row.getAttribute('data-ticker') || '').toLowerCase().replace(/_/g, ' ');
      const depthOk = (maxDepth === null || isNaN(baseDepth) || baseDepth >= maxDepth);
      const indOk = (selectedInd === 'ALL' || ind === selectedInd);
      const qOk = (!q || ticker.includes(q) || ind.toLowerCase().includes(q));
      const show = depthOk && indOk && qOk;
      row.style.display = show ? '' : 'none';
      if (show) visibleCount++;
    }});

    if (gridWrap) {{
      const cards = Array.from(gridWrap.querySelectorAll('.chart-card'));
      cards.forEach(card => {{
        const baseDepth = parseFloat(card.getAttribute('data-base-depth'));
        const ind = (card.getAttribute('data-industry') || '');
        const ticker = (card.getAttribute('data-ticker') || '').toLowerCase().replace(/_/g, ' ');
        const depthOk = (maxDepth === null || isNaN(baseDepth) || baseDepth >= maxDepth);
        const indOk = (selectedInd === 'ALL' || ind === selectedInd);
        const qOk = (!q || ticker.includes(q) || ind.toLowerCase().includes(q));
        card.style.display = (depthOk && indOk && qOk) ? '' : 'none';
      }});
    }}

    const countEl = document.getElementById(tabCountElMap[tabKey] || `count-badge-${{tabKey}}`);
    if (countEl) {{
      countEl.textContent = (visibleCount === rows.length) ? `${{rows.length}}` : `${{visibleCount}} / ${{rows.length}}`;
    }}
  }}

  function filterBasing() {{ buildIndustryChips('basing'); applyTabFilters('basing'); }}
  function filterReclaim() {{ buildIndustryChips('reclaim10'); applyTabFilters('reclaim10'); }}
  function filterIPOReclaim() {{ buildIndustryChips('iporeclaim10'); applyTabFilters('iporeclaim10'); }}

  // Run on load (sync chips + filters + restore active tab)
  setTimeout(() => {{
    ['sectors', 'stocks', 'leaders', 'powerbase', 'firstconsol', 'basing', 'launchpad', 'reclaim50', 'tlreclaim', 'rs200', 'reclaim10', 'iporeclaim10', 'breakaway', 'gaphold', 'ipogap'].forEach(k => {{
      buildIndustryChips(k);
      applyTabFilters(k);
    }});
    try {{
      const savedTab = localStorage.getItem('rs_active_tab');
      if (savedTab && document.getElementById('tab-' + savedTab)) {{
        showTab(savedTab);
      }}
    }} catch (e) {{}}
  }}, 40);

  // ── Table sorting ──
  document.querySelectorAll('table').forEach(table => {{
    const headers = table.querySelectorAll('thead th');
    headers.forEach((th, colIdx) => {{
      th.addEventListener('click', () => {{
        const tbody = table.querySelector('tbody');
        const rows = Array.from(tbody.querySelectorAll('tr'));
        const isAsc = th.classList.contains('sorted-asc');

        headers.forEach(h => h.classList.remove('sorted-asc', 'sorted-desc'));

        rows.sort((a, b) => {{
          let aVal = a.cells[colIdx]?.textContent.replace(/[₹,%—\\s]/g, '').replace('NSE:', '').trim() || '';
          let bVal = b.cells[colIdx]?.textContent.replace(/[₹,%—\\s]/g, '').replace('NSE:', '').trim() || '';
          const aNum = parseFloat(aVal);
          const bNum = parseFloat(bVal);
          if (!isNaN(aNum) && !isNaN(bNum)) {{
            return isAsc ? bNum - aNum : aNum - bNum;
          }}
          return isAsc ? bVal.localeCompare(aVal) : aVal.localeCompare(bVal);
        }});

        th.classList.add(isAsc ? 'sorted-desc' : 'sorted-asc');
        rows.forEach(row => tbody.appendChild(row));
      }});
    }});
  }});
  
  // ── Chart.js Logic ──
  const historyData = {history_json};
  const sectorHistoryData = {sector_history_json};
  const industryBreadthData = {breadth_json};
  
  const chartColors = [
      '#00e676', '#ff4081', '#29b6f6', '#ffee58', '#ab47bc',
      '#ff7043', '#26a69a', '#ec407a', '#7e57c2', '#9ccc65',
      '#f06292', '#4dd0e1', '#aed581', '#ffb74d', '#ce93d8',
      '#80cbc4', '#fff176', '#e57373', '#64b5f6', '#81c784'
  ];
  
  // Shorten long industry names for chart legend
  function shortName(name) {{
      const map = {{
          'Electronic Production Equipment': 'Elec Prod Equip',
          'Electronics Distributors': 'Elec Distrib',
          'Electronic Components': 'Elec Components',
          'Electronic Equipment/Instruments': 'Elec Equip/Instr',
          'Oilfield Services/Equipment': 'Oilfield Svcs',
          'Chemicals: Specialty': 'Specialty Chem',
          'Chemicals: Major': 'Major Chem',
          'Pharmaceuticals: Major': 'Pharma Major',
          'Pharmaceuticals: Other': 'Pharma Other',
          'Wholesale Distributors': 'Wholesale Dist',
          'Other Consumer Specialties': 'Consumer Spec',
          'Investment Banks/Brokers': 'Inv Banks/Brkrs',
          'Trucks/Construction/Farm Machinery': 'Trucks/Farm Mach',
          'Oil Refining/Marketing': 'Oil Refining',
          'Aerospace & Defense': 'Aero & Defense',
          'Internet Software/Services': 'Internet SW/Svcs',
          'Medical/Nursing Services': 'Medical Svcs',
          'Nifty Financial Services': 'Fin Services',
          'Nifty Consumer Durables': 'Consumer Dur',
          'Nifty Private Bank': 'Private Bank',
          'Nifty PSU Bank': 'PSU Bank',
          'Nifty Oil & Gas': 'Oil & Gas',
          'Nifty Commodities': 'Commodities',
          'Nifty Consumption': 'Consumption',
          'Nifty Healthcare': 'Healthcare',
      }};
      return map[name] || name.replace('Nifty ', '');
  }}
  
  // Common chart config with interactive legend hover focus
  function getChartOptions(yLabel) {{
      return {{
          responsive: true,
          maintainAspectRatio: false,
          interaction: {{
              mode: 'index',
              intersect: false
          }},
          plugins: {{
              legend: {{
                  position: 'bottom',
                  onHover: function(e, legendItem, legend) {{
                      const ci = legend.chart;
                      ci.data.datasets.forEach((ds, idx) => {{
                          if (!ds._origColor) ds._origColor = ds.borderColor;
                          if (idx === legendItem.datasetIndex) {{
                              ds.borderColor = ds._origColor;
                              ds.borderWidth = 3;
                          }} else {{
                              ds.borderColor = 'rgba(148, 153, 173, 0.16)';
                              ds.borderWidth = 1;
                          }}
                      }});
                      ci.update('none');
                  }},
                  onLeave: function(e, legendItem, legend) {{
                      const ci = legend.chart;
                      ci.data.datasets.forEach(ds => {{
                          if (ds._origColor) ds.borderColor = ds._origColor;
                          ds.borderWidth = 2;
                      }});
                      ci.update('none');
                  }},
                  labels: {{
                      color: '#9499ad',
                      font: {{ family: "'JetBrains Mono', monospace", size: 11 }},
                      padding: 14,
                      usePointStyle: true,
                      pointStyle: 'circle'
                  }}
              }},
              tooltip: {{
                  backgroundColor: '#121722',
                  titleColor: '#f0f2f6',
                  bodyColor: '#c4c8d8',
                  borderColor: 'rgba(255,255,255,0.14)',
                  borderWidth: 1,
                  titleFont: {{ family: "'JetBrains Mono', monospace", size: 12 }},
                  bodyFont: {{ family: "'JetBrains Mono', monospace", size: 11 }},
                  padding: 12,
                  callbacks: {{
                      label: function(ctx) {{
                          return ctx.dataset.label + ': ' + (ctx.parsed.y !== null ? ctx.parsed.y.toFixed(1) : '—');
                      }}
                  }}
              }}
          }},
          scales: {{
              x: {{
                  grid: {{ color: 'rgba(255,255,255,0.04)' }},
                  ticks: {{
                      color: '#9499ad',
                      font: {{ family: "'JetBrains Mono', monospace", size: 11 }},
                      maxRotation: 45,
                      autoSkip: true,
                      maxTicksLimit: 15
                  }}
              }},
              y: {{
                  grid: {{ color: 'rgba(255,255,255,0.04)' }},
                  ticks: {{
                      color: '#9499ad',
                      font: {{ family: "'JetBrains Mono', monospace", size: 11 }}
                  }},
                  title: {{
                      display: !!yLabel,
                      text: yLabel || '',
                      color: '#9499ad',
                      font: {{ family: "'Inter', sans-serif", size: 11 }}
                  }}
              }}
          }}
      }};
  }}
  
  // ── Industry Chart (with Top 10/20 + Metric toggle) & % Above 10 MA Breadth Chart ──
  let industryChartInstance = null;
  let industryBreadthChartInstance = null;
  
  function rebuildIndustryChart() {{
      const count = parseInt(document.getElementById('industry-count-filter').value) || 10;
      const metric = (document.getElementById('industry-metric-filter')?.value) || 'rs';
      
      if (historyData.length > 0) {{
          const dates = [...new Set(historyData.map(d => d.Date))].sort();
          const latestDate = dates[dates.length - 1];
          
          const latestRanks = historyData.filter(d => d.Date === latestDate)
                                         .sort((a, b) => a.Rank - b.Rank)
                                         .map(d => d.Industry);
                                         
          const topN = latestRanks.slice(0, count);
          
          const datasets = topN.map((ind, i) => {{
              const indData = dates.map(date => {{
                  const row = historyData.find(d => d.Date === date && d.Industry === ind);
                  if (!row) return null;
                  return metric === '10ma'
                      ? (row.Pct_Above_10MA !== undefined && row.Pct_Above_10MA !== null ? row.Pct_Above_10MA : null)
                      : row.Median_RS;
              }});
              
              return {{
                  label: shortName(ind),
                  data: indData,
                  borderColor: chartColors[i % chartColors.length],
                  backgroundColor: 'transparent',
                  borderWidth: 2,
                  pointRadius: 3,
                  pointHoverRadius: 5,
                  spanGaps: true,
                  tension: 0.2
              }};
          }});
          
          if (industryChartInstance) {{
              industryChartInstance.destroy();
          }}
          
          const yAxisLabel = metric === '10ma' ? '% Stocks Above 10 MA' : 'Median RS Percentile';
          industryChartInstance = new Chart(document.getElementById('industryChart'), {{
              type: 'line',
              data: {{
                  labels: dates,
                  datasets: datasets
              }},
              options: getChartOptions(yAxisLabel)
          }});
      }}

      // Build Industry Breadth (% Stocks Above 10 MA) Line Chart over time
      const breadthCanvas = document.getElementById('industryBreadthChart');
      const breadthCount = parseInt(document.getElementById('industry-breadth-count-filter')?.value) || count;
      if (breadthCanvas && historyData.length > 0) {{
          const dates = [...new Set(historyData.map(d => d.Date))].sort();
          const latestDate = dates[dates.length - 1];
          const latestRanks = historyData.filter(d => d.Date === latestDate)
                                         .sort((a, b) => a.Rank - b.Rank)
                                         .map(d => d.Industry);
          const topBreadthN = latestRanks.slice(0, breadthCount);

          const breadthDatasets = topBreadthN.map((ind, i) => {{
              const indSeries = dates.map(date => {{
                  const row = historyData.find(d => d.Date === date && d.Industry === ind);
                  return (row && row.Pct_Above_10MA !== undefined && row.Pct_Above_10MA !== null)
                      ? Number(row.Pct_Above_10MA.toFixed(1))
                      : null;
              }});
              return {{
                  label: shortName(ind),
                  data: indSeries,
                  borderColor: chartColors[i % chartColors.length],
                  backgroundColor: 'transparent',
                  borderWidth: 2,
                  pointRadius: 2,
                  pointHoverRadius: 5,
                  spanGaps: true,
                  tension: 0.2
              }};
          }});

          if (industryBreadthChartInstance) {{
              industryBreadthChartInstance.destroy();
          }}

          const breadthOpts = getChartOptions('% Stocks > 10 MA');
          breadthOpts.scales.y.min = 0;
          breadthOpts.scales.y.max = 100;
          breadthOpts.scales.y.ticks = {{
              color: '#9499ad',
              font: {{ family: "'JetBrains Mono', monospace", size: 11 }},
              callback: (v) => v + '%'
          }};
          breadthOpts.plugins.tooltip.callbacks.label = (ctx) => {{
              return ctx.dataset.label + ': ' + (ctx.parsed.y !== null ? ctx.parsed.y.toFixed(1) + '%' : '—');
          }};

          industryBreadthChartInstance = new Chart(breadthCanvas, {{
              type: 'line',
              data: {{
                  labels: dates,
                  datasets: breadthDatasets
              }},
              options: breadthOpts
          }});
      }}
  }}
  
  // Build industry chart on load
  rebuildIndustryChart();
  
  // ── Sector Chart ──
  if (sectorHistoryData && sectorHistoryData.length > 0) {{
      const dates = [...new Set(sectorHistoryData.map(d => d.Date))].sort();
      const latestDate = dates[dates.length - 1];
      
      const latestRanks = sectorHistoryData.filter(d => d.Date === latestDate)
                                     .sort((a, b) => a.Rank - b.Rank)
                                     .map(d => d.Sector);
                                     
      const topSectors = latestRanks;
      
      const datasets = topSectors.map((sec, i) => {{
          const secData = dates.map(date => {{
              const row = sectorHistoryData.find(d => d.Date === date && d.Sector === sec);
              return row ? row.Composite_RS : null;
          }});
          
          return {{
              label: shortName(sec),
              data: secData,
              borderColor: chartColors[i % chartColors.length],
              backgroundColor: 'transparent',
              borderWidth: 2,
              pointRadius: 2,
              pointHoverRadius: 5,
              tension: 0.2
          }};
      }});
      
      new Chart(document.getElementById('sectorChart'), {{
          type: 'line',
          data: {{
              labels: dates,
              datasets: datasets
          }},
          options: getChartOptions('Composite RS Spread (%)')
      }});
  }}

  // ── Market-Cap & Factor Regime Chart (Normalized 6M) ──
  const regimeData = {regime_json};
  if (regimeData && regimeData.dates && regimeData.dates.length > 0 && document.getElementById('regimeChart')) {{
      const regimeColors = ['#9499ad', '#38bdf8', '#00e676', '#ff9100', '#ab47bc'];
      const regimeOpts = getChartOptions('Normalized (Start = 100)');
      new Chart(document.getElementById('regimeChart'), {{
          type: 'line',
          data: {{
              labels: regimeData.dates,
              datasets: regimeData.series.map((s, i) => ({{
                  label: s.label,
                  data: s.data,
                  borderColor: regimeColors[i % regimeColors.length],
                  backgroundColor: 'transparent',
                  borderWidth: s.label === 'Nifty 50' ? 2.5 : 2,
                  borderDash: s.label === 'Nifty 50' ? [5, 4] : [],
                  pointRadius: 0,
                  pointHoverRadius: 4,
                  spanGaps: true,
                  tension: 0.2
              }}))
          }},
          options: regimeOpts
      }});
  }}

  // ── Sectoral & Thematic Breadth (Advances vs Declines) ──
  const sectorBreadthData = {sector_breadth_json};
  if (sectorBreadthData && sectorBreadthData.length > 0 && document.getElementById('sectorBreadthChart')) {{
      const sbOpts = getChartOptions('Constituents');
      sbOpts.scales.x.stacked = true;
      sbOpts.scales.y.stacked = true;
      new Chart(document.getElementById('sectorBreadthChart'), {{
          type: 'bar',
          data: {{
              labels: sectorBreadthData.map(r => r.name),
              datasets: [
                  {{
                      label: 'Advances',
                      data: sectorBreadthData.map(r => r.adv),
                      backgroundColor: 'rgba(0, 230, 118, 0.75)',
                      borderRadius: 3
                  }},
                  {{
                      label: 'Declines',
                      data: sectorBreadthData.map(r => -r.dec),
                      backgroundColor: 'rgba(239, 83, 80, 0.72)',
                      borderRadius: 3
                  }}
              ]
          }},
          options: sbOpts
      }});
  }}

  // ── Candle & Indicator Data for Chart Grid ──
  const candlesData = {candles_json};
  const rsLineData = {rs_line_json};
  const tlReclaimMeta = {tl_reclaim_json};
  const chartsCreated = {{}};
  const allGridTabs = ['sectors', 'stocks', 'leaders', 'powerbase', 'firstconsol', 'basing', 'launchpad', 'reclaim50', 'tlreclaim', 'rs200', 'reclaim10', 'iporeclaim10', 'breakaway', 'gaphold', 'ipogap'];
  let currentMAMode = '10-50';
  let currentBarsCount = 120;
  let currentGridCols = 3;
  let currentSortMode = 'default';

  const cardResizeObserver = (typeof ResizeObserver !== 'undefined')
    ? new ResizeObserver(entries => {{
        for (const entry of entries) {{
          const container = entry.target;
          const cObj = chartsCreated[container.id];
          if (cObj && entry.contentRect.width > 0) {{
            const h = currentGridCols === 2 ? 340 : 265;
            cObj.chart.resize(Math.floor(entry.contentRect.width), h);
          }}
        }}
      }})
    : null;

  function switchView(tabKey, mode) {{
    const tblWrap = document.getElementById(`view-table-${{tabKey}}`);
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    const btnTable = document.getElementById(`btn-view-${{tabKey}}-table`);
    const btnGrid = document.getElementById(`btn-view-${{tabKey}}-grid`);
    const colSwitch = document.getElementById(`col-switch-${{tabKey}}`);

    if (mode === 'grid') {{
      tblWrap.style.display = 'none';
      gridWrap.style.display = 'grid';
      gridWrap.classList.toggle('cols-2', currentGridCols === 2);
      gridWrap.classList.toggle('cols-3', currentGridCols !== 2);
      btnTable.classList.remove('active');
      btnGrid.classList.add('active');
      if (colSwitch) colSwitch.style.display = 'inline-flex';
      applySortToGrid(tabKey, currentSortMode);
      renderGridCharts(tabKey);
      requestAnimationFrame(() => resizeTabCharts(tabKey));
    }} else {{
      tblWrap.style.display = 'block';
      gridWrap.style.display = 'none';
      btnTable.classList.add('active');
      btnGrid.classList.remove('active');
      if (colSwitch) colSwitch.style.display = 'none';
    }}
  }}

  function applySortToGrid(tabKey, mode) {{
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    if (!gridWrap) return;
    const cards = Array.from(gridWrap.querySelectorAll('.chart-card'));
    cards.sort((a, b) => {{
      if (mode === 'default') {{
        return (parseInt(a.getAttribute('data-orig-idx'), 10) || 0) - (parseInt(b.getAttribute('data-orig-idx'), 10) || 0);
      }} else if (mode === 'rs-desc') {{
        return (parseFloat(b.getAttribute('data-rs')) || 0) - (parseFloat(a.getAttribute('data-rs')) || 0);
      }} else if (mode === 'depth-tight') {{
        const da = parseFloat(a.getAttribute('data-base-depth'));
        const db = parseFloat(b.getAttribute('data-base-depth'));
        return (isNaN(db) ? -999 : db) - (isNaN(da) ? -999 : da);
      }} else if (mode === 'depth-deep') {{
        const da = parseFloat(a.getAttribute('data-base-depth'));
        const db = parseFloat(b.getAttribute('data-base-depth'));
        return (isNaN(da) ? 999 : da) - (isNaN(db) ? 999 : db);
      }} else if (mode === 'high-close') {{
        const ha = parseFloat(a.getAttribute('data-pct-from-high'));
        const hb = parseFloat(b.getAttribute('data-pct-from-high'));
        return (isNaN(hb) ? -999 : hb) - (isNaN(ha) ? -999 : ha);
      }}
      return 0;
    }});
    cards.forEach((card, idx) => {{
      card.style.order = idx;
    }});
  }}

  function updateGlobalSort(val) {{
    currentSortMode = val;
    allGridTabs.forEach(k => {{
      const sel = document.getElementById(`grid-sort-filter-${{k}}`);
      if (sel) sel.value = val;
      applySortToGrid(k, val);
    }});
  }}

  function updateGlobalCols(cols) {{
    currentGridCols = cols;
    allGridTabs.forEach(k => {{
      const grid = document.getElementById(`view-grid-${{k}}`);
      if (grid) {{
        grid.classList.toggle('cols-2', cols === 2);
        grid.classList.toggle('cols-3', cols !== 2);
      }}
      const b2 = document.getElementById(`btn-col-2-${{k}}`);
      const b3 = document.getElementById(`btn-col-3-${{k}}`);
      if (b2 && b3) {{
        b2.classList.toggle('active', cols === 2);
        b3.classList.toggle('active', cols !== 2);
      }}
    }});
    ['modelbook', 'tlmonthly'].forEach(bKey => {{
      const mbGrid = document.getElementById(`view-grid-${{bKey}}`);
      if (mbGrid) {{
        mbGrid.classList.toggle('cols-2', cols === 2);
        mbGrid.classList.toggle('cols-3', cols !== 2);
        const mb2 = document.getElementById(`btn-col-2-${{bKey}}`);
        const mb3 = document.getElementById(`btn-col-3-${{bKey}}`);
        if (mb2 && mb3) {{
          mb2.classList.toggle('active', cols === 2);
          mb3.classList.toggle('active', cols !== 2);
        }}
      }}
    }});

    setTimeout(() => {{
      Object.keys(chartsCreated).forEach(canvasId => {{
        const cObj = chartsCreated[canvasId];
        const container = document.getElementById(canvasId);
        if (cObj && container && container.clientWidth > 0) {{
          const targetHeight = cols === 2 ? 340 : 265;
          cObj.chart.resize(container.clientWidth, targetHeight);
          const bLen = cObj.bars.length;
          const fromIdx = Math.max(0, bLen - currentBarsCount);
          cObj.chart.timeScale().setVisibleRange({{
            from: cObj.bars[fromIdx].time,
            to: cObj.bars[bLen - 1].time
          }});
        }}
      }});
    }}, 40);
  }}

  function resizeTabCharts(tabKey) {{
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    if (!gridWrap) return;
    const cards = gridWrap.querySelectorAll('.chart-card');
    cards.forEach(card => {{
      const ticker = card.getAttribute('data-ticker');
      const canvasId = `chart-${{tabKey}}-${{ticker}}`;
      const cObj = chartsCreated[canvasId];
      const container = document.getElementById(canvasId);
      if (cObj && container && container.clientWidth > 0) {{
        const targetHeight = currentGridCols === 2 ? 340 : 265;
        cObj.chart.resize(container.clientWidth, targetHeight);
      }}
    }});
  }}

  function updateGlobalMA(val) {{
    currentMAMode = val;
    allGridTabs.forEach(k => {{
      const sel = document.getElementById(`grid-ma-filter-${{k}}`);
      if (sel) sel.value = val;
    }});
    ['modelbook', 'tlmonthly'].forEach(bKey => {{
      const sel = document.getElementById(`grid-ma-filter-${{bKey}}`);
      if (sel) sel.value = val;
    }});

    const applyVisible = (cObj) => {{
      if (!cObj) return;
      cObj.ema10.applyOptions({{ visible: (val === '10-50' || val === '10-20-50' || val === 'all') }});
      cObj.ema20.applyOptions({{ visible: (val === '10-20-50' || val === 'all') }});
      cObj.sma50.applyOptions({{ visible: (val === '10-50' || val === '10-20-50' || val === 'all') }});
      cObj.sma200.applyOptions({{ visible: (val === 'all') }});
    }};
    Object.keys(chartsCreated).forEach(canvasId => applyVisible(chartsCreated[canvasId]));
    Object.values(mbBrowsers).forEach(b => Object.values(b.charts).forEach(applyVisible));
    applyVisible(modalState.chartObj);
  }}

  function updateGlobalBars(val) {{
    const count = parseInt(val, 10);
    currentBarsCount = count;
    allGridTabs.forEach(k => {{
      const sel = document.getElementById(`grid-bars-filter-${{k}}`);
      if (sel) sel.value = val;
    }});

    Object.keys(chartsCreated).forEach(canvasId => {{
      const cObj = chartsCreated[canvasId];
      if (!cObj || !cObj.bars || cObj.bars.length === 0) return;
      const bLen = cObj.bars.length;
      const fromIdx = Math.max(0, bLen - count);
      cObj.chart.timeScale().setVisibleRange({{
        from: cObj.bars[fromIdx].time,
        to: cObj.bars[bLen - 1].time
      }});
    }});
    if (modalState.chartObj && modalState.chartObj.bars.length > 0) {{
      const bLen = modalState.chartObj.bars.length;
      const fromIdx = Math.max(0, bLen - count);
      modalState.chartObj.chart.timeScale().setVisibleRange({{
        from: modalState.chartObj.bars[fromIdx].time,
        to: modalState.chartObj.bars[bLen - 1].time
      }});
    }}
  }}

  function mountLightweightChart(container, ticker, targetHeight, tabKey) {{
    const bars = candlesData[ticker];
    if (!bars || bars.length === 0) {{
      container.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-muted);font-size:12px;font-family:var(--mono);">No chart data available</div>';
      return null;
    }}

    const rsInfo = (tabKey === 'rs200' && rsLineData && rsLineData[ticker] && rsLineData[ticker].points && rsLineData[ticker].points.length > 0) ? rsLineData[ticker] : null;
    const chart = LightweightCharts.createChart(container, {{
      width: container.clientWidth || 360,
      height: targetHeight,
      layout: {{
        background: {{ color: '#0d1119' }},
        textColor: '#9499ad',
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 10,
      }},
      grid: {{
        vertLines: {{ color: 'rgba(255,255,255,0.03)' }},
        horzLines: {{ color: 'rgba(255,255,255,0.03)' }},
      }},
      crosshair: {{
        mode: LightweightCharts.CrosshairMode.Normal,
      }},
      rightPriceScale: {{
        borderColor: 'rgba(255,255,255,0.08)',
        scaleMargins: rsInfo ? {{ top: 0.27, bottom: 0.22 }} : {{ top: 0.08, bottom: 0.24 }},
      }},
      timeScale: {{
        borderColor: 'rgba(255,255,255,0.08)',
        visible: true,
      }},
    }});

    const candleSeries = chart.addCandlestickSeries({{
      upColor: '#00e676',
      downColor: '#ef5350',
      borderVisible: false,
      wickUpColor: '#00e676',
      wickDownColor: '#ef5350',
      lastValueVisible: true,
      priceLineVisible: false,
    }});
    candleSeries.setData(bars.map(b => ({{
      time: b.time, open: b.open, high: b.high, low: b.low, close: b.close
    }})));

    // Hide volume badge on price axis so it never overlaps price labels
    const volumeSeries = chart.addHistogramSeries({{
      priceFormat: {{ type: 'volume' }},
      priceScaleId: '',
      lastValueVisible: false,
      priceLineVisible: false,
      scaleMargins: {{ top: 0.78, bottom: 0 }},
    }});
    volumeSeries.setData(bars.map(b => ({{
      time: b.time,
      value: b.volume,
      color: b.close >= b.open ? 'rgba(0, 230, 118, 0.36)' : 'rgba(239, 83, 80, 0.36)'
    }})));

    const ema10Series = chart.addLineSeries({{
      color: '#38bdf8',
      lineWidth: 1.5,
      lastValueVisible: false,
      priceLineVisible: false,
      visible: (currentMAMode === '10-50' || currentMAMode === '10-20-50' || currentMAMode === 'all')
    }});
    ema10Series.setData(bars.filter(b => b.ema10 !== null).map(b => ({{ time: b.time, value: b.ema10 }})));

    const ema20Series = chart.addLineSeries({{
      color: '#b388ff',
      lineWidth: 1.5,
      lastValueVisible: false,
      priceLineVisible: false,
      visible: (currentMAMode === '10-20-50' || currentMAMode === 'all')
    }});
    ema20Series.setData(bars.filter(b => b.ema20 !== null).map(b => ({{ time: b.time, value: b.ema20 }})));

    const sma50Series = chart.addLineSeries({{
      color: '#ff9100',
      lineWidth: 1.5,
      lastValueVisible: false,
      priceLineVisible: false,
      visible: (currentMAMode === '10-50' || currentMAMode === '10-20-50' || currentMAMode === 'all')
    }});
    sma50Series.setData(bars.filter(b => b.sma50 !== null).map(b => ({{ time: b.time, value: b.sma50 }})));

    const sma200Series = chart.addLineSeries({{
      color: '#f0f2f6',
      lineWidth: 1.5,
      lastValueVisible: false,
      priceLineVisible: false,
      visible: (currentMAMode === 'all')
    }});
    sma200Series.setData(bars.filter(b => b.sma200 !== null).map(b => ({{ time: b.time, value: b.sma200 }})));

    if (rsInfo) {{
      const rsSeries = chart.addLineSeries({{
        color: '#2962ff',
        lineWidth: 2,
        priceScaleId: 'dvrs',
        lastValueVisible: false,
        priceLineVisible: false,
      }});
      rsSeries.setData(rsInfo.points.map(p => ({{ time: p.time, value: p.rs }})));

      const rsMa1Series = chart.addLineSeries({{
        color: '#ff9100',
        lineWidth: 1,
        priceScaleId: 'dvrs',
        lastValueVisible: false,
        priceLineVisible: false,
      }});
      rsMa1Series.setData(rsInfo.points.filter(p => p.ma1 !== null).map(p => ({{ time: p.time, value: p.ma1 }})));

      const rsMa2Series = chart.addLineSeries({{
        color: '#ffee58',
        lineWidth: 1.5,
        priceScaleId: 'dvrs',
        lastValueVisible: false,
        priceLineVisible: false,
      }});
      rsMa2Series.setData(rsInfo.points.filter(p => p.ma2 !== null).map(p => ({{ time: p.time, value: p.ma2 }})));

      chart.priceScale('dvrs').applyOptions({{
        scaleMargins: {{ top: 0.02, bottom: 0.75 }},
        visible: false,
        borderVisible: false,
      }});

      if (rsInfo.crossDate) {{
        candleSeries.setMarkers([{{
          time: rsInfo.crossDate,
          position: 'belowBar',
          color: '#2962ff',
          shape: 'arrowUp',
          text: 'RS200',
        }}]);
      }}
    }} else if (tabKey === 'tlreclaim' && tlReclaimMeta && tlReclaimMeta[ticker] && tlReclaimMeta[ticker].date) {{
      const tlInfo = tlReclaimMeta[ticker];
      candleSeries.setMarkers([{{
        time: tlInfo.date,
        position: 'belowBar',
        color: tlInfo.type === '10R' ? '#ff9100' : '#38bdf8',
        shape: 'arrowUp',
        text: tlInfo.type || 'TL',
      }}]);
    }}

    const bLen = bars.length;
    const fromIdx = Math.max(0, bLen - currentBarsCount);
    chart.timeScale().setVisibleRange({{
      from: bars[fromIdx].time,
      to: bars[bLen - 1].time
    }});

    return {{
      chart,
      bars,
      candleSeries,
      volumeSeries,
      ema10: ema10Series,
      ema20: ema20Series,
      sma50: sma50Series,
      sma200: sma200Series
    }};
  }}

  const lazyChartObserver = (typeof IntersectionObserver !== 'undefined')
    ? new IntersectionObserver((entries) => {{
        entries.forEach(entry => {{
          if (!entry.isIntersecting) return;
          const container = entry.target;
          const tabKey = container.getAttribute('data-tab-key');
          const ticker = container.getAttribute('data-ticker');
          if (!chartsCreated[container.id] && tabKey && ticker) {{
            try {{
              const h = currentGridCols === 2 ? 340 : 265;
              const obj = mountLightweightChart(container, ticker, h, tabKey);
              if (obj) {{
                chartsCreated[container.id] = obj;
                if (cardResizeObserver) cardResizeObserver.observe(container);
              }}
            }} catch (err) {{
              console.error('Error lazy-rendering chart for ' + ticker, err);
            }}
          }}
          lazyChartObserver.unobserve(container);
        }});
      }}, {{ rootMargin: '320px 0px' }})
    : null;

  function renderGridCharts(tabKey) {{
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    if (!gridWrap || !window.LightweightCharts) return;

    const cards = gridWrap.querySelectorAll('.chart-card');
    cards.forEach(card => {{
      const ticker = card.getAttribute('data-ticker');
      const canvasId = `chart-${{tabKey}}-${{ticker}}`;
      const container = document.getElementById(canvasId);
      if (!container || chartsCreated[canvasId]) return;

      container.setAttribute('data-tab-key', tabKey);
      container.setAttribute('data-ticker', ticker);
      if (lazyChartObserver) {{
        lazyChartObserver.observe(container);
      }} else {{
        try {{
          const targetHeight = currentGridCols === 2 ? 340 : 265;
          const obj = mountLightweightChart(container, ticker, targetHeight, tabKey);
          if (obj) {{
            chartsCreated[canvasId] = obj;
            if (cardResizeObserver) cardResizeObserver.observe(container);
          }}
        }} catch (err) {{
          console.error('Error rendering chart for ' + ticker, err);
        }}
      }}
    }});
  }}

  // ── Fullscreen Chart Modal (Prev/Next + Arrow Keys) ──
  const modalState = {{ tabKey: null, ticker: null, chartObj: null, isMB: false, mbKey: null, mbBrowser: 'modelbook' }};

  // ── Shared Month-by-Month Browser Engine (Model Book + TL Monthly, Lazy JS Chunks) ──
  const MB_META = {model_book_json};
  const MB_YEARS = {model_book_years_json};
  const mbChartChunks = {{}};
  const mbChunkPromises = {{}};
  const _makeMBState = (rows, showTlCols) => ({{
    rows,
    showTlCols,
    charts: {{}},
    initialized: false,
    filtered: [],
    year: MB_YEARS.length ? String(MB_YEARS[0]) : 'ALL',
    month: 'ALL',
    type: 'ALL',
    minFT: -999,
    ind: 'ALL',
    sort: 'date-desc',
    view: 'table',
    gridLimit: 90,
  }});
  const mbBrowsers = {{
    modelbook: _makeMBState(MB_META, false),
    tlmonthly: _makeMBState(MB_META.filter(r => r.type === '10R' || r.type === '50R'), true),
  }};

  window.__registerMBYear = function(yr, data) {{
    mbChartChunks[String(yr)] = data || {{}};
  }};

  function ensureMBYearLoaded(yr) {{
    const y = String(yr);
    if (mbChartChunks[y]) return Promise.resolve(mbChartChunks[y]);
    if (mbChunkPromises[y]) return mbChunkPromises[y];
    mbChunkPromises[y] = new Promise((resolve) => {{
      const s = document.createElement('script');
      s.src = `data/mb_${{y}}.js`;
      s.async = true;
      s.onload = () => resolve(mbChartChunks[y] || {{}});
      s.onerror = () => resolve({{}});
      document.head.appendChild(s);
    }});
    return mbChunkPromises[y];
  }}

  function mbDefaultMonthForYear(b, yr) {{
    if (yr === 'ALL') return 'ALL';
    const months = [...new Set(b.rows.filter(r => String(r.year) === String(yr)).map(r => r.month))].sort().reverse();
    return (months.length && String(yr) === String(MB_YEARS[0])) ? months[0] : 'ALL';
  }}

  function initMBBrowser(bKey) {{
    const b = mbBrowsers[bKey];
    if (!b) return;
    if (!b.initialized) {{
      b.initialized = true;
      b.year = MB_YEARS.length ? String(MB_YEARS[0]) : 'ALL';
      b.month = mbDefaultMonthForYear(b, b.year);
      if (b.year !== 'ALL') ensureMBYearLoaded(b.year);
    }}
    mbRender(bKey);
  }}

  function mbSetYear(yr, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.year = String(yr);
    b.month = mbDefaultMonthForYear(b, b.year);
    b.ind = 'ALL';
    b.gridLimit = 90;
    if (b.year !== 'ALL') ensureMBYearLoaded(b.year);
    mbRender(bKey);
  }}

  function mbSetMonth(mo, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.month = mo;
    b.ind = 'ALL';
    b.gridLimit = 90;
    mbRender(bKey);
  }}

  function mbSetType(val, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.type = val;
    b.gridLimit = 90;
    mbRender(bKey);
  }}

  function mbSetMinFT(val, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.minFT = parseFloat(val);
    b.gridLimit = 90;
    mbRender(bKey);
  }}

  function mbSetSort(val, bKey = 'modelbook') {{
    mbBrowsers[bKey].sort = val;
    mbRender(bKey);
  }}

  function mbSetInd(ind, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.ind = ind;
    b.gridLimit = 90;
    mbRender(bKey);
  }}

  function mbLoadMoreCards(bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.gridLimit += 90;
    mbRenderGrid(b.filtered, bKey);
  }}

  function switchMBView(mode, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    b.view = mode;
    const tblWrap = document.getElementById(`view-table-${{bKey}}`);
    const gridWrap = document.getElementById(`view-grid-${{bKey}}`);
    const btnTable = document.getElementById(`btn-view-${{bKey}}-table`);
    const btnGrid = document.getElementById(`btn-view-${{bKey}}-grid`);
    const colSwitch = document.getElementById(`col-switch-${{bKey}}`);
    const moreWrap = document.getElementById(`${{bKey}}-grid-more-wrap`);
    if (mode === 'grid') {{
      if (tblWrap) tblWrap.style.display = 'none';
      if (gridWrap) {{
        gridWrap.style.display = 'grid';
        gridWrap.classList.toggle('cols-2', currentGridCols === 2);
        gridWrap.classList.toggle('cols-3', currentGridCols !== 2);
      }}
      btnTable?.classList.remove('active');
      btnGrid?.classList.add('active');
      if (colSwitch) colSwitch.style.display = 'inline-flex';
      mbRenderGrid(b.filtered, bKey);
    }} else {{
      if (tblWrap) tblWrap.style.display = 'block';
      if (gridWrap) gridWrap.style.display = 'none';
      if (moreWrap) moreWrap.style.display = 'none';
      btnTable?.classList.add('active');
      btnGrid?.classList.remove('active');
      if (colSwitch) colSwitch.style.display = 'none';
    }}
  }}

  function mbGetFiltered(bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    const q = (document.getElementById(`search-${{bKey}}`)?.value || '').trim().toLowerCase();
    const list = b.rows.filter(r => {{
      if (b.year !== 'ALL' && String(r.year) !== b.year) return false;
      if (b.month !== 'ALL' && r.month !== b.month) return false;
      if (b.type !== 'ALL' && r.type !== b.type) return false;
      if (r.ft < b.minFT) return false;
      if (b.ind !== 'ALL' && r.ind !== b.ind) return false;
      if (q && !r.sym.toLowerCase().includes(q) && !(r.ind || '').toLowerCase().includes(q)) return false;
      return true;
    }});
    list.sort((a, bRow) => {{
      if (b.sort === 'ft-desc') return bRow.ft - a.ft || bRow.score - a.score;
      if (b.sort === 'now-desc') return bRow.retNow - a.retNow || bRow.ft - a.ft;
      if (b.sort === 'prior-desc') return bRow.prior - a.prior || bRow.ft - a.ft;
      if (b.sort === 'rvol-desc') return bRow.rvol - a.rvol || bRow.ft - a.ft;
      if (b.sort === 'score-desc') return bRow.score - a.score || bRow.ft - a.ft;
      return bRow.date.localeCompare(a.date) || bRow.ft - a.ft;
    }});
    return list;
  }}

  function mbRenderChips(bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    const yrEl = document.getElementById(`${{bKey}}-year-chips`);
    const moEl = document.getElementById(`${{bKey}}-month-chips`);
    const indEl = document.getElementById(`chips-${{bKey}}`);
    if (!yrEl || !moEl || !indEl) return;

    const yrCounts = {{}};
    b.rows.forEach(r => {{ yrCounts[r.year] = (yrCounts[r.year] || 0) + 1; }});
    let yrHtml = `<button class="ind-chip ${{b.year === 'ALL' ? 'active' : ''}}" onclick="mbSetYear('ALL', '${{bKey}}')">All Years <span class="mono">${{b.rows.length}}</span></button>`;
    MB_YEARS.forEach(y => {{
      yrHtml += `<button class="ind-chip ${{b.year === String(y) ? 'active' : ''}}" onclick="mbSetYear('${{y}}', '${{bKey}}')">${{y}} <span class="mono">${{yrCounts[y] || 0}}</span></button>`;
    }});
    yrEl.innerHTML = yrHtml;

    const baseYearRows = b.rows.filter(r => b.year === 'ALL' || String(r.year) === b.year);
    const moCounts = {{}};
    baseYearRows.forEach(r => {{ moCounts[r.month] = (moCounts[r.month] || 0) + 1; }});
    const months = Object.keys(moCounts).sort().reverse();
    let moHtml = `<button class="ind-chip ${{b.month === 'ALL' ? 'active' : ''}}" onclick="mbSetMonth('ALL', '${{bKey}}')">All Months <span class="mono">${{baseYearRows.length}}</span></button>`;
    if (b.year !== 'ALL') {{
      months.forEach(m => {{
        moHtml += `<button class="ind-chip ${{b.month === m ? 'active' : ''}}" onclick="mbSetMonth('${{m}}', '${{bKey}}')">${{m}} <span class="mono">${{moCounts[m]}}</span></button>`;
      }});
    }}
    moEl.innerHTML = moHtml;

    const baseMoRows = baseYearRows.filter(r => (b.month === 'ALL' || r.month === b.month) && (b.type === 'ALL' || r.type === b.type) && r.ft >= b.minFT);
    const indCounts = {{}};
    baseMoRows.forEach(r => {{
      if (r.ind && r.ind !== 'Unknown' && r.ind !== '—') indCounts[r.ind] = (indCounts[r.ind] || 0) + 1;
    }});
    const topInds = Object.entries(indCounts).sort((x, y) => y[1] - x[1]).slice(0, 10);
    let indHtml = `<button class="ind-chip ${{b.ind === 'ALL' ? 'active' : ''}}" onclick="mbSetInd('ALL', '${{bKey}}')">All Industries <span class="mono">${{baseMoRows.length}}</span></button>`;
    topInds.forEach(([ind, cnt]) => {{
      const safe = ind.replace(/\\\\/g, '\\\\\\\\').replace(/'/g, "\\\\'");
      indHtml += `<button class="ind-chip ${{b.ind === ind ? 'active' : ''}}" onclick="mbSetInd('${{safe}}', '${{bKey}}')">${{ind}} <span class="mono">${{cnt}}</span></button>`;
    }});
    indEl.innerHTML = indHtml;
  }}

  function mbPctColor(v) {{
    if (v >= 30) return '#00e676';
    if (v >= 10) return '#66bb6a';
    if (v >= 0) return '#a5d6a7';
    if (v > -10) return '#ffcdd2';
    return '#ef5350';
  }}

  function mbRender(bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    mbRenderChips(bKey);
    const list = mbGetFiltered(bKey);
    b.filtered = list;
    const badge = document.getElementById(`count-badge-${{bKey}}`);
    if (badge) badge.textContent = (list.length === b.rows.length) ? `${{b.rows.length}}` : `${{list.length}} / ${{b.rows.length}}`;

    const tbody = document.getElementById(`${{bKey}}-table-body`);
    if (tbody) {{
      const rowsToShow = list.slice(0, 300);
      tbody.innerHTML = rowsToShow.map((r, i) => {{
        const tagBadge = r.type === '10R'
          ? '<span style="color:#ff9100;font-family:var(--mono);font-size:11px;font-weight:600;">10R</span>'
          : (r.type === '50R'
            ? '<span style="color:#38bdf8;font-family:var(--mono);font-size:11px;font-weight:600;">50R</span>'
            : '<span style="color:#00e676;font-family:var(--mono);font-size:11px;font-weight:600;">BO</span>');
        const rsTxt = r.rsLive >= 0 ? `<span class="rs-cell">${{r.rsLive}}</span>` : '<span style="color:var(--text-muted)">—</span>';
        const ftTxt = r.barsSince < 5 ? `<span style="color:var(--cyan);">New (${{r.barsSince}}d)</span>` : `<span style="color:${{mbPctColor(r.ft)}};font-weight:600;">+${{r.ft.toFixed(1)}}%</span> <span style="color:var(--text-muted);font-size:11px;">(${{r.ftDays}}d)</span>`;
        const nowSign = r.retNow >= 0 ? '+' : '';
        const tlCol = b.showTlCols ? `<td class="mono" style="font-size:11px;color:var(--text-muted);">${{r.tlDesc || '—'}}</td>` : '';
        const vs52Val = (r.vs52h !== undefined && r.vs52h !== null) ? `${{r.vs52h.toFixed(1)}}%` : '—';
        const vs52Col = b.showTlCols ? `<td class="mono" style="color:${{mbPctColor(r.vs52h || 0)}};">${{vs52Val}}</td>` : '';
        return `<tr>
          <td class="rank-cell">${{i + 1}}</td>
          <td class="sticky-col">
            <div class="ticker-cell">
              <span class="mono ticker-sym">${{r.sym}}</span>
              <button class="copy-btn" onclick="event.stopPropagation(); copyTicker(this, 'NSE:${{r.sym}}')" title="Copy NSE:${{r.sym}}"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg></button>
            </div>
          </td>
          <td>${{tagBadge}}</td>
          <td class="mono">${{r.date}}</td>
          ${{tlCol}}
          <td class="industry-cell">${{r.ind}}</td>
          <td>₹${{Number(r.close).toLocaleString('en-IN', {{maximumFractionDigits: 1}})}}</td>
          <td style="color:#00e676;font-weight:600;">+${{r.gain.toFixed(1)}}%</td>
          <td class="mono" style="color:#ffee58;">${{r.rvol.toFixed(1)}}x</td>
          <td style="color:#00e676;">+${{r.prior.toFixed(0)}}%</td>
          <td>${{r.baseDays}}d (<span style="color:#ffcdd2;">-${{r.dd.toFixed(1)}}%</span>)</td>
          ${{vs52Col}}
          <td>${{ftTxt}}</td>
          <td style="color:${{mbPctColor(r.retNow)}};font-weight:600;">${{nowSign}}${{r.retNow.toFixed(1)}}%</td>
          <td>${{rsTxt}}</td>
          <td><button class="icon-action-btn" onclick="openMBModal('${{r.key}}', '${{bKey}}')" title="Open chart">📊</button></td>
        </tr>`;
      }}).join('');
    }}

    if (b.view === 'grid') {{
      mbRenderGrid(list, bKey);
    }}
  }}

  function mountMBChart(container, key, year, targetHeight) {{
    const chunk = mbChartChunks[String(year)];
    const payload = chunk ? chunk[key] : null;
    if (!payload || !payload.bars || !payload.bars.length || !window.LightweightCharts) return null;
    const raw = payload.bars;
    const chart = LightweightCharts.createChart(container, {{
      width: container.clientWidth || 360,
      height: targetHeight,
      layout: {{ background: {{ color: '#0d1119' }}, textColor: '#9499ad', fontFamily: "'JetBrains Mono', monospace", fontSize: 10 }},
      grid: {{ vertLines: {{ color: 'rgba(255,255,255,0.03)' }}, horzLines: {{ color: 'rgba(255,255,255,0.03)' }} }},
      crosshair: {{ mode: LightweightCharts.CrosshairMode.Normal }},
      rightPriceScale: {{ borderColor: 'rgba(255,255,255,0.08)', scaleMargins: {{ top: 0.08, bottom: 0.24 }} }},
      timeScale: {{ borderColor: 'rgba(255,255,255,0.08)', visible: true }},
    }});
    const cs = chart.addCandlestickSeries({{
      upColor: '#00e676', downColor: '#ef5350', borderVisible: false, wickUpColor: '#00e676', wickDownColor: '#ef5350',
      lastValueVisible: true, priceLineVisible: false,
    }});
    cs.setData(raw.map(b => ({{ time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }})));
    cs.setMarkers([{{
      time: payload.marker,
      position: 'belowBar',
      color: payload.type === '10R' ? '#ff9100' : (payload.type === '50R' ? '#38bdf8' : '#00e676'),
      shape: 'arrowUp',
      text: payload.type || 'BO',
    }}]);
    const vs = chart.addHistogramSeries({{ priceFormat: {{ type: 'volume' }}, priceScaleId: '', lastValueVisible: false, priceLineVisible: false, scaleMargins: {{ top: 0.78, bottom: 0 }} }});
    vs.setData(raw.map(b => ({{ time: b[0], value: b[5], color: b[4] >= b[1] ? 'rgba(0,230,118,0.36)' : 'rgba(239,83,80,0.36)' }})));

    const addLine = (idx, color, vis) => {{
      const ls = chart.addLineSeries({{ color, lineWidth: 1.5, lastValueVisible: false, priceLineVisible: false, visible: vis }});
      ls.setData(raw.filter(b => b[idx] !== null).map(b => ({{ time: b[0], value: b[idx] }})));
      return ls;
    }};
    const ema10 = addLine(6, '#38bdf8', currentMAMode === '10-50' || currentMAMode === '10-20-50' || currentMAMode === 'all');
    const ema20 = addLine(7, '#b388ff', currentMAMode === '10-20-50' || currentMAMode === 'all');
    const sma50 = addLine(8, '#ff9100', currentMAMode === '10-50' || currentMAMode === '10-20-50' || currentMAMode === 'all');
    const sma200 = addLine(9, '#f0f2f6', currentMAMode === 'all');
    chart.timeScale().fitContent();
    return {{ chart, bars: raw, candleSeries: cs, volumeSeries: vs, ema10, ema20, sma50, sma200 }};
  }}

  function mbRenderGrid(list, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey];
    const gridWrap = document.getElementById(`view-grid-${{bKey}}`);
    const moreWrap = document.getElementById(`${{bKey}}-grid-more-wrap`);
    if (!gridWrap) return;
    Object.values(b.charts).forEach(c => {{ try {{ c.chart.remove(); }} catch (e) {{}} }});
    b.charts = {{}};

    const slice = list.slice(0, b.gridLimit);
    if (moreWrap) moreWrap.style.display = list.length > slice.length ? 'block' : 'none';

    gridWrap.innerHTML = slice.map(r => {{
      const tagColor = r.type === '10R' ? '#ff9100' : (r.type === '50R' ? '#38bdf8' : '#00e676');
      const nowSign = r.retNow >= 0 ? '+' : '';
      const tlSpan = r.tlDesc ? ` · ${{r.tlDesc}}` : '';
      return `<div class="chart-card" data-mb-key="${{r.key}}" data-mb-year="${{r.year}}" data-mb-browser="${{bKey}}">
        <div class="chart-card-header">
          <div class="chart-card-top">
            <div class="chart-card-title">
              <div class="ticker-cell">
                <span class="mono ticker-sym">${{r.sym}}</span>
                <button class="copy-btn" onclick="event.stopPropagation(); copyTicker(this, 'NSE:${{r.sym}}')" title="Copy NSE:${{r.sym}}"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg></button>
              </div>
              <span class="chart-card-rs" style="color:${{tagColor}};">${{r.type}} · ${{r.date}}</span>
            </div>
            <div class="card-header-actions">
              <a class="icon-action-btn" href="https://www.tradingview.com/chart/?symbol=NSE:${{r.sym}}" target="_blank" rel="noopener" onclick="event.stopPropagation();" title="TradingView">↗</a>
              <button class="icon-action-btn" onclick="event.stopPropagation(); openMBModal('${{r.key}}', '${{bKey}}')" title="Expand chart">⤢</button>
            </div>
          </div>
          <div class="chart-card-meta"><span>₹${{r.close}} (+${{r.gain}}%${{tlSpan}})</span><span>Prior +${{r.prior}}% · DD -${{r.dd}}%</span><span>FT <strong style="color:${{mbPctColor(r.ft)}};">+${{r.ft}}%</strong> · Now <strong style="color:${{mbPctColor(r.retNow)}};">${{nowSign}}${{r.retNow}}%</strong></span></div>
        </div>
        <div class="chart-card-canvas" id="mb-chart-${{bKey}}-${{r.key}}"></div>
      </div>`;
    }}).join('');

    const yearsNeeded = [...new Set(slice.map(r => r.year))];
    Promise.all(yearsNeeded.map(ensureMBYearLoaded)).then(() => {{
      const targetH = currentGridCols === 2 ? 340 : 265;
      const mountOne = (el) => {{
        if (!el || b.charts[el.id]) return;
        const card = el.closest('.chart-card');
        if (!card) return;
        const obj = mountMBChart(el, card.dataset.mbKey, card.dataset.mbYear, targetH);
        if (obj) b.charts[el.id] = obj;
      }};
      if (typeof IntersectionObserver !== 'undefined') {{
        const obs = new IntersectionObserver((entries) => {{
          entries.forEach(en => {{
            if (!en.isIntersecting) return;
            mountOne(en.target);
            obs.unobserve(en.target);
          }});
        }}, {{ rootMargin: '320px 0px' }});
        gridWrap.querySelectorAll('.chart-card-canvas').forEach(el => obs.observe(el));
      }} else {{
        gridWrap.querySelectorAll('.chart-card-canvas').forEach(mountOne);
      }}
    }});
  }}

  function openMBModal(key, bKey = 'modelbook') {{
    const b = mbBrowsers[bKey] || mbBrowsers.modelbook;
    const r = b.rows.find(x => x.key === key) || MB_META.find(x => x.key === key);
    if (!r) return;
    const modal = document.getElementById('chart-modal');
    const titleEl = document.getElementById('modal-ticker-title');
    const tvLink = document.getElementById('modal-tv-link');
    const container = document.getElementById('modal-chart-canvas');
    if (!modal || !container) return;

    modalState.isMB = true;
    modalState.mbKey = key;
    modalState.mbBrowser = bKey;
    modalState.tabKey = bKey;
    modalState.ticker = r.sym;
    const tagColor = r.type === '10R' ? '#ff9100' : (r.type === '50R' ? '#38bdf8' : '#00e676');
    const nowSign = r.retNow >= 0 ? '+' : '';
    const tlTxt = r.tlDesc ? ` · ${{r.tlDesc}}` : '';
    titleEl.innerHTML = `<span class="mono" style="font-size:16px;font-weight:700;">${{r.sym}}</span>` +
      `<span class="chart-card-rs" style="color:${{tagColor}};">${{r.type}} · ${{r.date}}${{tlTxt}}</span>` +
      `<span class="chart-card-meta"><span>₹${{r.close}} (+${{r.gain}}%, ${{r.rvol}}x)</span><span>Prior +${{r.prior}}% · Base ${{r.baseDays}}d (-${{r.dd}}%)</span><span>FT <strong style="color:${{mbPctColor(r.ft)}};">+${{r.ft}}%</strong> · Now <strong style="color:${{mbPctColor(r.retNow)}};">${{nowSign}}${{r.retNow}}%</strong></span></span>`;
    if (tvLink) {{
      tvLink.style.display = 'inline-flex';
      tvLink.href = `https://www.tradingview.com/chart/?symbol=NSE:${{r.sym}}`;
    }}
    modal.classList.add('open');
    if (modalState.chartObj) {{
      try {{ modalState.chartObj.chart.remove(); }} catch (e) {{}}
      modalState.chartObj = null;
    }}
    container.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-muted);font-family:var(--mono);font-size:12px;">Loading ' + r.year + ' chart...</div>';
    ensureMBYearLoaded(r.year).then(() => {{
      if (!modalState.isMB || modalState.mbKey !== key) return;
      container.innerHTML = '';
      const h = window.innerWidth <= 600 ? 320 : 480;
      modalState.chartObj = mountMBChart(container, key, r.year, h);
    }});
  }}

  function copyMBTickers(btn, byMonth, bKey = 'modelbook') {{
    const list = mbBrowsers[bKey]?.filtered || [];
    if (!list.length) return;
    let text = '';
    if (!byMonth) {{
      const seen = new Set();
      const syms = [];
      list.forEach(r => {{
        const tv = 'NSE:' + r.sym.replace(/[&-]/g, '_');
        if (!seen.has(tv)) {{ seen.add(tv); syms.push(tv); }}
      }});
      text = syms.join(',');
    }} else {{
      const groups = {{}};
      list.forEach(r => {{
        const tv = 'NSE:' + r.sym.replace(/[&-]/g, '_');
        (groups[r.month] = groups[r.month] || []).push(tv);
      }});
      const parts = [];
      Object.keys(groups).sort().reverse().forEach(mo => {{
        const uniq = [...new Set(groups[mo])];
        parts.push(`###${{mo}},`);
        parts.push(uniq.map(t => t + ',').join('\\n'));
      }});
      text = parts.join('\\n');
    }}
    navigator.clipboard.writeText(text).then(() => {{
      const orig = btn.innerHTML;
      btn.style.color = 'var(--accent)';
      btn.textContent = `Copied ${{list.length}}!`;
      setTimeout(() => {{ btn.innerHTML = orig; btn.style.color = ''; }}, 1600);
    }});
  }}

  function getVisibleTabTickers(tabKey) {{
    const gridWrap = document.getElementById(`view-grid-${{tabKey}}`);
    if (!gridWrap) return [];
    return Array.from(gridWrap.querySelectorAll('.chart-card'))
      .filter(c => c.style.display !== 'none')
      .sort((a, b) => (parseInt(a.style.order || '0', 10)) - (parseInt(b.style.order || '0', 10)))
      .map(c => ({{
        ticker: c.getAttribute('data-ticker'),
        label: c.querySelector('.ticker-sym')?.textContent?.trim() || c.getAttribute('data-ticker'),
        rs: c.getAttribute('data-rs') || '',
        metaHtml: c.querySelector('.chart-card-meta')?.innerHTML || ''
      }}));
  }}

  function openChartModal(tabKey, ticker) {{
    const modal = document.getElementById('chart-modal');
    const titleEl = document.getElementById('modal-ticker-title');
    const tvLink = document.getElementById('modal-tv-link');
    const container = document.getElementById('modal-chart-canvas');
    if (!modal || !container) return;

    modalState.isMB = false;
    modalState.mbKey = null;
    modalState.tabKey = tabKey;
    modalState.ticker = ticker;
    const item = getVisibleTabTickers(tabKey).find(x => x.ticker === ticker) || {{ ticker, label: ticker, rs: '', metaHtml: '' }};
    const badgeTxt = item.rs ? (tabKey === 'sectors' ? `${{parseFloat(item.rs) >= 0 ? '+' : ''}}${{parseFloat(item.rs).toFixed(1)}}%` : `RS ${{item.rs}}`) : '';

    titleEl.innerHTML = `<span class="mono" style="font-size:16px; font-weight:700;">${{item.label}}</span>` +
      (badgeTxt ? `<span class="chart-card-rs">${{badgeTxt}}</span>` : '') +
      `<span class="chart-card-meta">${{item.metaHtml}}</span>`;
    if (tvLink) {{
      tvLink.style.display = tabKey === 'sectors' ? 'none' : 'inline-flex';
      tvLink.href = `https://www.tradingview.com/chart/?symbol=NSE:${{ticker}}`;
    }}

    modal.classList.add('open');
    if (modalState.chartObj) {{
      try {{ modalState.chartObj.chart.remove(); }} catch (e) {{}}
      modalState.chartObj = null;
    }}
    container.innerHTML = '';
    requestAnimationFrame(() => {{
      const h = window.innerWidth <= 600 ? 320 : 480;
      modalState.chartObj = mountLightweightChart(container, ticker, h, tabKey);
    }});
  }}

  function closeChartModal() {{
    const modal = document.getElementById('chart-modal');
    if (modal) modal.classList.remove('open');
    if (modalState.chartObj) {{
      try {{ modalState.chartObj.chart.remove(); }} catch (e) {{}}
      modalState.chartObj = null;
    }}
    modalState.isMB = false;
    modalState.mbKey = null;
    modalState.tabKey = null;
    modalState.ticker = null;
  }}

  function stepChartModal(delta) {{
    if (modalState.isMB && modalState.mbKey) {{
      const bKey = modalState.mbBrowser || 'modelbook';
      const list = mbBrowsers[bKey]?.filtered || [];
      if (list.length) {{
        const idx = list.findIndex(x => x.key === modalState.mbKey);
        const nextIdx = idx < 0 ? 0 : (idx + delta + list.length) % list.length;
        openMBModal(list[nextIdx].key, bKey);
      }}
      return;
    }}
    if (!modalState.tabKey || !modalState.ticker) return;
    const items = getVisibleTabTickers(modalState.tabKey);
    if (!items.length) return;
    const idx = items.findIndex(x => x.ticker === modalState.ticker);
    const nextIdx = idx < 0 ? 0 : (idx + delta + items.length) % items.length;
    openChartModal(modalState.tabKey, items[nextIdx].ticker);
  }}

  document.addEventListener('keydown', (e) => {{
    if (!modalState.tabKey) return;
    if (e.key === 'Escape') closeChartModal();
    if (e.key === 'ArrowRight') stepChartModal(1);
    if (e.key === 'ArrowLeft') stepChartModal(-1);
  }});

  document.addEventListener('click', (e) => {{
    const hdr = e.target.closest('.chart-card-header');
    if (!hdr || e.target.closest('button, a')) return;
    const card = hdr.closest('.chart-card');
    const grid = card?.closest('.chart-grid');
    if (!card || !grid || !grid.id) return;
    if (grid.id === 'view-grid-modelbook' || grid.id === 'view-grid-tlmonthly') {{
      const mbKey = card.getAttribute('data-mb-key');
      const bKey = card.getAttribute('data-mb-browser') || grid.id.replace('view-grid-', '');
      if (mbKey) openMBModal(mbKey, bKey);
      return;
    }}
    const tabKey = grid.id.replace('view-grid-', '');
    const ticker = card.getAttribute('data-ticker');
    if (tabKey && ticker) openChartModal(tabKey, ticker);
  }});

  window.addEventListener('resize', () => {{
    if (modalState.chartObj) {{
      const c = document.getElementById('modal-chart-canvas');
      if (c && c.clientWidth > 0) {{
        modalState.chartObj.chart.resize(c.clientWidth, window.innerWidth <= 600 ? 320 : 480);
      }}
    }}
  }});
</script>
</body>
</html>"""

    with open(path, "w", encoding="utf-8") as f:
        f.write(html)

    # Save index.html to target site dir (docs/ for live, staging/ for staging)
    site_path = os.path.join(target_site_dir, "index.html")
    with open(site_path, "w", encoding="utf-8") as f:
        f.write(html)

    return path
