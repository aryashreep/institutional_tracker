# src/dashboard.py
import sys
import os
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import glob
import re
import logging
import numpy as np 
from datetime import datetime

# --- CSS for Tab Styling ---
st.markdown(
    """
    <style>
    /* Target the tab buttons */
    .stTabs [data-baseweb="tab-list"] button {
        /* Add a subtle border */
        border: 1px solid #4CAF50; /* Green border for visibility */
        border-radius: 5px;
        padding: 5px 15px; /* Increase padding for better look */
        
        /* Make the text bold and slightly larger/brighter */
        font-weight: bold;
        color: #FFFFFF; /* Ensure white text is visible against dark background */
        font-size: 16px;
        
        /* Ensure tabs don't wrap too early */
        white-space: nowrap; 
        
        /* Optional: Add a slight background color or transition for hover */
        background-color: #1E232B; /* A darker shade for the default state */
        transition: background-color 0.3s; 
    }
    
    /* Style for the ACTIVE tab (the one currently selected) */
    .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] {
        border-bottom-color: #008000; /* Darker border at the bottom for selected state */
        background-color: #008000; /* Solid green background for the active tab */
        color: white; 
    }
    
    /* Add space between tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 10px; 
    }
    </style>
    """, 
    unsafe_allow_html=True
)

# --- Configure Logging ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- CRUCIAL FIX FOR ModuleNotFoundError: No module named 'src' ---
try:
    current_dir = os.path.dirname(os.path.abspath(__file__)) 
    project_root = os.path.join(current_dir, os.pardir)
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
        logger.debug(f"Added project root to sys.path: {project_root}")
except Exception as e:
    logger.error(f"Error setting up project path: {e}")
# -----------------------------------------------------------------

# Assuming 'src' module containing 'compute_institutional_score' is available
try:
    from src.institutional_score import compute_institutional_score 
except ImportError:
    st.error("Error: Could not import 'compute_institutional_score'. Ensure 'src/institutional_score.py' exists and is correctly set up.")
    # Define a dummy function to allow the app to run in case of missing dependency
    def compute_institutional_score(df, mtf_weight=0.25):
        df['InstitutionalScore'] = 50.0 
        df['BiasSignal'] = 'Neutral'
        df['MTFScore'] = 50.0 
        df['MTFBiasSignal'] = 'Neutral'
        return df


st.set_page_config(page_title='Institutional Tracker Dashboard', layout='wide')

# --- Global variable to hold the index name ---
NIFTY_INDEX_SCOPE = "Nifty (Index Scope Not Determined)" 

# --- Removed Helper Function: format_signal_for_display ---

# --- Sidebar and Tabs setup ---

with st.sidebar:
    st.header("Data Management")
    st.markdown("⚠️ If you update your underlying CSV data, click the button below.")
    if st.button("🔄 Clear Data Cache and Reload"):
        st.cache_data.clear()
        st.rerun()
    st.markdown("---")
    
    st.header("Analysis Controls")
    
    trend_factor = st.slider(
        'Smart Money Trendline Smoothness', 
        min_value=0.1, max_value=1.0, value=0.5, step=0.1,
        help="Simulates a multi-day trend. Lower value means slower trend (more stable signal)."
    )
    st.markdown("---")

    # --- MTF Weight Slider ---
    mtf_weight = st.slider(
        'Short-Term Momentum Bias (MTF Weight)', 
        min_value=0.0, max_value=1.0, value=0.25, step=0.05,
        help="Controls the blend of Institutional Score (long-term flow) and Momentum (short-term technicals) in the final MTF Score. 0.0 = 100% Flow, 1.0 = 100% Momentum."
    )
    st.markdown("---")
    
    # --- ENHANCEMENT: Volatility Filter ---
    st.header("Filtering & Watchlist")
    
    volatility_threshold = st.slider(
        'Volatility Filter (Momentum Range)',
        min_value=0.0, max_value=20.0, value=15.0, step=0.5,
        help="Exclude stocks whose absolute 30-day Momentum exceeds this percentage (e.g., filter out excessively volatile stocks)."
    )
    
    # --- ENHANCEMENT: Custom Watchlist ---
    watchlist_symbols_input = st.text_area(
        "Custom Watchlist Tickers (Comma Separated)",
        help="Enter tickers to focus on (e.g., RELIANCE.NS, TCS.NS)"
    )
    st.markdown("---")


@st.cache_data(show_spinner="Loading and calculating scores...", ttl=3600)
# --- UPDATED Function Signature: Added mtf_weight ---
def load_data(trend_factor, mtf_weight): 
    """Loads data, computes scores, and simulates the Smart Money Trendline and new metrics."""
    global NIFTY_INDEX_SCOPE 
    
    logger.info("Starting data load and processing.")
    
    export_path = 'exports'
    export_files = glob.glob(os.path.join(export_path, 'nifty*_INSTITUTIONAL_REPORT_*.xlsx'))
    
    if not export_files:
        logger.warning('No full aggregated report found in the `exports/` folder.')
        st.warning('No full aggregated report found in the `exports/` folder. Please run the aggregation script first.')
        return pd.DataFrame()

    try:
        latest_file = max(export_files, key=os.path.getmtime)
    except ValueError:
        logger.error('File list is empty after glob, despite initial check. Check export_path.')
        st.error('Could not determine the latest report file.')
        return pd.DataFrame()
        
    # --- DYNAMIC TITLE LOGIC ---
    filename = os.path.basename(latest_file)
    match = re.search(r'nifty_?([\w\d_]+)_INSTITUTIONAL_REPORT', filename, re.IGNORECASE)
    if match:
        scope_part = match.group(1).replace('_', ' ').upper()
        NIFTY_INDEX_SCOPE = f"Nifty {scope_part}"
    else:
        NIFTY_INDEX_SCOPE = "Nifty (Scope Unknown - Defaulting to Full Index)"
    
    st.info(f"Loading data from: **{os.path.basename(latest_file)}**")
    logger.info(f"Using latest report file: {latest_file} for index scope {NIFTY_INDEX_SCOPE}")
    
    try:
        # Load the raw data
        data = pd.read_excel(latest_file, sheet_name='Individual_Stocks')
        logger.info(f"Data loaded successfully. Found {len(data)} symbols.")
        
        # Data cleaning and preparation
        data['Momentum30'] = data['Momentum30'].fillna(0.0)
        data['OBVTrend'] = data['OBVTrend'].fillna(0.0)
        data['MarketCap'] = data['MarketCap'].fillna(0.0)
        data['ADV'] = data['ADV'].fillna(0.0)
        data['Price'] = data['Price'].fillna(0.0)
        data['VWAPGap'] = data['VWAPGap'].fillna(0.0)
        
        # Compute the score first to use it for better simulation
        data = compute_institutional_score(data, mtf_weight=mtf_weight) 
        logger.info(f"Initial Institutional and MTF scores computed for {len(data)} symbols.")
        
        # --- IMPROVED SIMULATION FOR DELIVERY, OI, and SCORE CHANGE ---
        
        np.random.seed(50)
        
        # 1. Simulate DeliveryPct: Correlated with InstitutionalScore
        # Higher score -> higher average delivery %
        base_delivery = 40 + (data['InstitutionalScore'] / 100) * 40 # 40% to 80% range
        noise_delivery = np.random.uniform(-5, 5, len(data))
        data['DeliveryPct'] = (base_delivery + noise_delivery).clip(20, 95).round(2)
        
        # 2. Simulate Delivery Surge: Correlated with ScoreChange5D (which is simulated next)
        # For now, simulate Avg_Delivery5D near DeliveryPct
        data['Avg_Delivery5D'] = data['DeliveryPct'] * np.random.uniform(0.9, 1.1, len(data)).round(2)
        data['DeliverySurgeFactor'] = (data['DeliveryPct'] / data['Avg_Delivery5D']).clip(0.5, 2.0).round(2)

        # 3. Simulate OIChangePct: Slight correlation with Momentum and randomness
        data['OIChangePct'] = (data['Momentum30'] * 0.5 + np.random.normal(0, 5, len(data)) + 2).clip(-20, 40).round(2) 

        # 4. Simulate ScoreChange5D: Correlated with the current InstitutionalScore (higher score means it likely rose recently)
        # Shift the normal distribution based on the current score
        score_shift = (data['InstitutionalScore'] - 50) / 10 # Shift between -5 and 5
        data['ScoreChange5D'] = (np.random.normal(score_shift, 3, len(data))).clip(-15, 15).round(2)
        data['PrevScore5D'] = (data['InstitutionalScore'] - data['ScoreChange5D']).clip(0, 100).round(2)
        
        logger.info("DeliveryPct, OIChangePct, and ScoreChange5D are now simulated with correlation to InstitutionalScore for more realistic data.")
        # ----------------------------------------------------------------

        initial_count = len(data)
        data = data.dropna(subset=['Symbol', 'Sector'])
        if len(data) < initial_count:
            logger.warning(f"Dropped {initial_count - len(data)} rows due to missing Symbol or Sector.")
        
        # Re-compute the score to incorporate the new, more realistic Delivery/OI simulation
        data = compute_institutional_score(data, mtf_weight=mtf_weight) 
        logger.info(f"Institutional and MTF scores re-computed for {len(data)} symbols.")


        # Simulate Smart Money Trendline (still based on InstitutionalScore)
        data['SMT_Trendline'] = (data['InstitutionalScore'] * trend_factor + 50.0 * (1 - trend_factor)).clip(0, 100).round(2)
        
        # --- NEW: Simulate Relative Strength (RS) Score and Rank ---
        np.random.seed(45) # New seed for RS simulation
        # Simulate RS Score as a distribution between 0-100, correlated somewhat with Momentum30
        data['RS Score'] = (data['Momentum30'] * 1.5 + np.random.normal(50, 15, len(data))).clip(0, 100).round(2)
        
        # Calculate RS Rank (Percentile Rank, where 100 is the best)
        data['RS Rank'] = (data['RS Score'].rank(pct=True) * 100).round(0).astype(int)
        logger.info("RS Score and Rank simulated.")
        
        # --- NEW: UPDATED Decision Aid Columns ---
        
        # 1. Action (Revised logic to include 'Buy' and 'Sell' for action triggers)
        conditions_action = [
            # If MTF is Strong Buy (>=80) OR Buy (>=65) -> Action is BUY
            (data['MTFBiasSignal'] == 'Strong Buy') | (data['MTFBiasSignal'] == 'Buy'),
            # If MTF is Strong Sell (<=20) OR Sell (<=35) -> Action is SELL
            (data['MTFBiasSignal'] == 'Strong Sell') | (data['MTFBiasSignal'] == 'Sell') 
        ]
        actions = ['BUY', 'SELL']
        data['Action'] = np.select(conditions_action, actions, default='WATCH')
        logger.info("Action column updated to BUY/SELL/WATCH based on MTFBiasSignal.")

        # 2. Priority (Rank based on average of the two scores)
        data['Priority_Score'] = (data['InstitutionalScore'] + data['MTFScore']) / 2
        # Calculate rank: 1 (highest priority) to N (lowest priority)
        data['Priority'] = data['Priority_Score'].rank(method='min', ascending=False).astype(int)
        data.drop(columns=['Priority_Score'], inplace=True)
        logger.info("Priority column calculated via combined score rank.")
        
        # 3. Signal Alignment
        def check_alignment(row):
            flow_signal = row['BiasSignal'].upper()
            mtf_signal = row['MTFBiasSignal'].upper()
            
            # Simplified check: Both Positive (Accumulation/Buy) OR Both Negative (Weak/Sell)
            is_flow_positive = 'ACCUMULATION' in flow_signal or 'POSITIVE' in flow_signal
            is_mtf_positive = 'BUY' in mtf_signal
            is_flow_negative = 'WEAK' in flow_signal or 'CAUTION' in flow_signal
            is_mtf_negative = 'SELL' in mtf_signal
            
            # Aligned if both positive or both negative.
            if (is_flow_positive and is_mtf_positive) or (is_flow_negative and is_mtf_negative):
                return '✅ Aligned'
            return '⚠️ Conflict'
        
        data['Signal Alignment'] = data.apply(check_alignment, axis=1)
        logger.info("Signal Alignment column computed.")

        # 4. RiskNote (New logic based on VWAPGap and DeliverySurgeFactor)
        def generate_risk_note(row):
            vwap_gap = row['VWAPGap']
            delivery_surge = row['DeliverySurgeFactor']
            
            if pd.isna(vwap_gap) or pd.isna(delivery_surge):
                return 'Data Missing'

            # Overbought and low delivery/surge
            if vwap_gap >= 1.5 and delivery_surge <= 0.8:
                return '🚨 Overbought & Low Delivery - High Risk'
            
            # Oversold but high delivery/surge (potential reversal)
            elif vwap_gap <= -1.5 and delivery_surge >= 1.2:
                return '🟢 Oversold & High Delivery - Reversal Watch'
            
            # Overbought but high delivery/surge (strong rally)
            elif vwap_gap >= 1.5 and delivery_surge >= 1.2:
                return '🔥 Strong Rally with High Delivery'
                
            # Oversold with low delivery/surge (weakness confirmed)
            elif vwap_gap <= -1.5 and delivery_surge <= 0.8:
                return '🔻 Weakness Confirmed - Avoid'
                
            # Moderately extended
            elif abs(vwap_gap) >= 1.0:
                return 'Extended from VWAP'
            
            return 'Flow/Price Action Normal'
            
        data['RiskNote'] = data.apply(generate_risk_note, axis=1)
        logger.info("RiskNote column updated.")
        
        # 5. UpdatedOn
        data['UpdatedOn'] = pd.to_datetime('today').strftime('%Y-%m-%d %H:%M')
        logger.info("UpdatedOn column added.")
        
        # --- Removed unused columns: Formatted_Flow_Signal and Formatted_MTF_Signal (and Formatted_Bias in daily_flow_data) ---
        
        logger.info("Data processing complete. Scores are ready for display.")

        return data
        
    except FileNotFoundError:
        logger.critical(f"Required file not found: {latest_file}")
        st.error(f"Critical Error: The report file was found in glob but could not be opened: {latest_file}")
        return pd.DataFrame()
    except Exception as e:
        logger.error(f"General error processing data from Excel report: {e}")
        st.error(f"General error processing data from Excel report: {e}")
        return pd.DataFrame()

# --- NEW: Historical Daily Flow Simulation ---

@st.cache_data(show_spinner="Loading and simulating daily flow history...", ttl=3600)
def load_daily_flow_data():
    """
    Simulates a 60-day time series of Net Institutional Flow and calculates the daily bias.
    """
    logger.info("Simulating historical daily flow data.")
    
    end_date = pd.to_datetime('today').normalize()
    start_date = end_date - pd.Timedelta(days=60)
    
    dates = pd.date_range(start_date, end_date, freq='D')
    
    # Simulate Net Flow: Cumulative sum of noise + slight positive drift
    np.random.seed(42)
    daily_flow = np.cumsum(np.random.randn(len(dates)) * 100 + 50) 
    # Center around a mean value
    daily_flow = daily_flow - daily_flow.mean() + 5000 
    
    # NetBias_Index: The change in flow from the previous day, scaled to a small index range
    net_bias = pd.Series(daily_flow).diff().fillna(0)
    
    # Classify the bias based on a threshold (+/- 100 for simulated index points)
    daily_df = pd.DataFrame({
        'Date': dates,
        'TotalInstitutionalFlow': daily_flow,
        'NetBias_Index': net_bias.round(2)
    })
    
    daily_df['InstitutionalBias'] = np.select(
        [daily_df['NetBias_Index'] > 100, daily_df['NetBias_Index'] < -100],
        ['Strong Long Flow', 'Strong Short Flow'],
        default='Neutral Flow'
    )
    
    # --- Removed unused column: Formatted_Bias ---
    
    return daily_df


# --- Load and Filter Data ---
data = load_data(trend_factor, mtf_weight)
daily_flow_df = load_daily_flow_data()


if data.empty:
    st.stop() 

# --- Update the Title After Data Load ---
st.title(f'📊 Institutional Tracker Dashboard: Smart Money Flow ({NIFTY_INDEX_SCOPE})')


# --- Dynamic Filtering based on Sidebar Controls ---

filtered_data = data.copy()

# 1. Volatility Filter 
filtered_data = filtered_data[
    (filtered_data['Momentum30'].abs() <= volatility_threshold) 
].copy()

# 2. Custom Watchlist Filter 
if watchlist_symbols_input:
    watchlist = [s.strip().upper() for s in watchlist_symbols_input.split(',') if s.strip()]
    
    if watchlist:
        filtered_data = filtered_data[filtered_data['Symbol'].str.upper().isin(watchlist)].copy()
        st.sidebar.info(f"Filtered to **{len(filtered_data)}** stocks from your custom watchlist.")
    else:
        st.sidebar.warning("Could not parse watchlist. Showing all data after volatility filter.")

data_to_display = filtered_data

if data_to_display.empty:
    st.warning("No data remains after applying the filters. Adjust the Volatility Threshold or Watchlist.")
    st.stop()

# --- NEW: Summary Metrics (st.metric cards) ---
# Calculations for metrics
total_stocks = len(data_to_display)
bullish_flow_count = len(data_to_display[data_to_display['InstitutionalScore'] > 55])
bearish_flow_count = len(data_to_display[data_to_display['InstitutionalScore'] < 45])
avg_score = data_to_display['InstitutionalScore'].mean().round(2)
prev_avg_score = (avg_score - data_to_display['ScoreChange5D'].mean()).round(2) if total_stocks > 0 else 50.0
avg_momentum = data_to_display['Momentum30'].mean().round(2) # New metric

col_metric1, col_metric2, col_metric3 = st.columns(3)

with col_metric1:
    # Average Institutional Score Metric
    st.metric(
        label="Average Institutional Score (Universe)",
        value=f"{avg_score:.2f}",
        delta=f"{avg_score - prev_avg_score:+.2f}", 
        delta_color="normal" if avg_score >= prev_avg_score else "inverse",
    )

with col_metric2:
    # Net Bullish Flow Bias Metric
    flow_bias = bullish_flow_count - bearish_flow_count
    flow_bias_pct = round((flow_bias / total_stocks * 100), 2)
    st.metric(
        label="Net Bullish Flow Bias (Score > 55 vs < 45)",
        value=f"{flow_bias} Stocks",
        delta=f"{flow_bias_pct:+.2f}%", 
        delta_color="normal" if flow_bias >= 0 else "inverse",
    )

with col_metric3:
    # REPLACED: Average Momentum (30-day) Metric
    st.metric(
        label="Average Momentum (30-day)",
        value=f"{avg_momentum:+.2f}%",
        delta="N/A", 
        delta_color="off",
    )


# --- Alert System Section ---
st.markdown("---")
st.header("🔥 Advanced Trading Alerts: High Conviction Score Alert")

# Highlight stocks where Institutional Score > 75 
alert_stocks = data_to_display[
    (data_to_display['InstitutionalScore'] > 75) 
]

if not alert_stocks.empty:
    st.error("🚨 **HIGH CONVICTION FLOW DETECTED** 🚨")
    st.markdown("The following stocks show **High Conviction Institutional Flow (Score > 75)**.")
    
    alert_display = alert_stocks[[
        'Symbol', 'Sector', 'InstitutionalScore', 'MTFBiasSignal', 'Action'
    ]].sort_values(by='InstitutionalScore', ascending=False).reset_index(drop=True)

    alert_html = (
        alert_display.style
        .format({
            'InstitutionalScore': "{:.2f}", 
        })
        # Style the row based on the alert criteria
        .set_properties(**{'background-color': '#FFF3CD', 'color': '#856404', 'font-weight': 'bold'})
        .set_properties(**{'background-color': '#F8D7DA', 'color': '#721C24'}, subset=['Symbol']) # Highlight symbol
        .to_html(escape=False)
    )
    st.markdown(alert_html, unsafe_allow_html=True)
else:
    st.info("No stocks currently meet the criteria for High Conviction Institutional Flow (Score > 75).")

st.markdown("---")


# In dashboard.py, update the st.tabs line to include tab8 (a total of 8 tabs)
tab1, tab2, tab3, tab4, tab5, tab6, tab7, tab8, tab9 = st.tabs([
    'Ticker View', 
    'Sector Rotation', 
    'RSMQ (Momentum/Quality)', 
    'RSMF (Momentum/Flow)', 
    'Sector Heatmap & Breadth', 
    'Advanced Insights', 
    'Daily Flow Analysis',
    'Golden Cross (Sangam)',
    '🎯 Price Levels & Risk'
])

# --- Tab 1: Ticker View (REVISED COLUMN STRUCTURE & NO SEARCH FILTER) ---
with tab1:
    st.subheader('Ticker-Level Insights: Institutional Scorecard (Interactive)')
    
    # Sort by Priority by default (ascending, as lower rank = higher priority)
    display_data = data_to_display.sort_values(by='Priority', ascending=True).reset_index(drop=True)
    
    # Create MarketCap (Cr) column
    display_data['MarketCap (Cr)'] = (display_data['MarketCap'] / 1e7).round(2)
    
    st.markdown("""
        ### Filtered Ticker-Level Scorecard
        *(Click column headers to **Sort**. Filtered by sidebar controls only.)*
    """)

    # 1. Select the columns to display (Including newly implemented/re-simulated ones)
    final_columns = display_data[[
        # Decision Aids (First for visibility)
        'Priority', 'Action', 'RiskNote',
        # Identification
        'Symbol', 'Sector', 'UpdatedOn', 'MarketCap (Cr)', 
        # Price & Volume
        'Price', 'ADV', 
        # Delivery & OI (Re-simulated)
        'DeliveryPct', 'Avg_Delivery5D', 'DeliverySurgeFactor', 'OIChangePct',
        # VWAP & Momentum
        'VWAPGap', 'Momentum30', 'RS Score', 'RS Rank',
        # Institutional Behavior
        'OBVTrend', 'InstitutionalScore', 'BiasSignal',
        # Multi-TimeFrame Bias & Alignment
        'MTFScore', 'MTFBiasSignal', 'Signal Alignment', 'SMT_Trendline',
        # Change Tracking
        'PrevScore5D', 'ScoreChange5D', 
        
    ]].copy()

    # 2. Rename columns for display 
    final_columns.rename(columns={
        'UpdatedOn': 'Updated On',
        'BiasSignal': 'Flow Signal', 
        'MTFBiasSignal': 'MTF Signal', 
        'InstitutionalScore': 'Flow Score', 
        'MTFScore': 'MTF Score', 
        'SMT_Trendline': 'SMT Trend',
        'ScoreChange5D': 'Score Δ5D', 
        'PrevScore5D': 'Score 5D Ago',
        'OBVTrend': 'OBV Trend',
        'RS Score': 'RS Score',
        'RS Rank': 'RS Rank',
        'MarketCap (Cr)': 'Mkt Cap (Cr)',
        'DeliveryPct': 'Delivery %',
        'Avg_Delivery5D': 'Delivery 5D Avg',
        'DeliverySurgeFactor': 'Delivery Surge (x)',
        'OIChangePct': 'OI Change %',
    }, inplace=True)
    
    # 2.5. Prepare a CSV-ready version (before applying emojis)
    final_columns_for_csv = final_columns.copy() 


    # 3. Define Styling Functions and Apply

    # --- CSS Styling Function ---
    def style_signal_cell(signal):
        """Returns a CSS style string for the signal cell."""
        signal_upper = signal.upper()
        if 'STRONG BUY' in signal_upper or 'BUY' == signal_upper or 'STRONG ACCUMULATION' in signal_upper:
            return 'background-color: #A3E4D7; color: #145A32; font-weight: bold; border-radius: 4px; border: 1px solid #145A32;' # Strong Green/Teal
        elif 'NEUTRAL' in signal_upper or 'WATCH' in signal_upper or 'POSITIVE FLOW' in signal_upper:
            return 'background-color: #FFF3CD; color: #856404; font-weight: bold; border-radius: 4px;' # Light Yellow/Orange
        elif 'SELL' in signal_upper or 'STRONG SELL' in signal_upper or 'WEAK' in signal_upper or 'CAUTION' in signal_upper:
            return 'background-color: #F8D7DA; color: #721C24; font-weight: bold; border-radius: 4px;' # Light Red
        elif 'ALIGNED' in signal_upper:
             return 'background-color: #D4EDDA; color: #155724; font-weight: bold; border-radius: 4px;' # Light Green
        elif 'CONFLICT' in signal_upper:
             return 'background-color: #F8D7DA; color: #721C24; font-weight: bold; border-radius: 4px;' # Light Red
        return 'color: #383D41;' # Default

    # --- Emoji Prepending Function ---
    def add_emoji_to_signal(df, column_name):
        def get_emoji(signal):
            signal_upper = signal.upper()
            if 'STRONG BUY' in signal_upper or 'ACCUMULATION' in signal_upper:
                return '🚀' 
            elif 'BUY' == signal_upper:
                return '🟢'
            elif 'NEUTRAL' in signal_upper or 'WATCH' == signal_upper:
                return '🟡'
            elif 'SELL' == signal_upper:
                return '🔻'
            elif 'WEAK' in signal_upper or 'CAUTION' in signal_upper:
                return '🟠' 
            return ''
        
        # Only apply emojis to Flow/MTF signals, Action
        if column_name in ['Flow Signal', 'MTF Signal', 'Action']:
            df[column_name] = df[column_name].apply(lambda x: f'{get_emoji(x)} {x}')
        return df

    # Apply Emoji Prepending to Flow Signal, MTF Signal, and Action
    final_columns = add_emoji_to_signal(final_columns, 'MTF Signal')
    final_columns = add_emoji_to_signal(final_columns, 'Flow Signal')
    final_columns = add_emoji_to_signal(final_columns, 'Action')


    # 4. Apply CSS Styling (This creates a Styler object)
    styled_table = final_columns.style.applymap(
        style_signal_cell, 
        subset=['MTF Signal', 'Flow Signal', 'Action', 'Signal Alignment'] # Apply color/emoji styling
    ).background_gradient(
        cmap='Greens', 
        subset=['Flow Score', 'MTF Score', 'Delivery %'], 
        low=0.2, high=0.7 # Only color from a mid-low score to high score
    ).background_gradient(
        cmap='Reds', 
        subset=['VWAPGap'],
        low=0.7, high=0.0,
        # Only interested in the negative side for Red
        vmin=final_columns['VWAPGap'].min(), vmax=0
    ).format({
        # Re-apply number formats as pandas.Styler needs them explicitly
        'Updated On': "{}", 
        'Price': "₹{:.2f}",
        'Mkt Cap (Cr)': "{:,.2f}",
        'Flow Score': "{:.2f}", 
        'MTF Score': "{:.2f}", 
        'SMT Trend': "{:.2f}",
        'ADV': "{:,.0f}", 
        'Momentum30': "{:+.2f}%",
        'OBV Trend': "{:.2f}", 
        'VWAPGap': "{:+.2f}%", 
        'Score 5D Ago': "{:.2f}",
        'Score Δ5D': "{:+.2f}", 
        'RS Score': "{:.2f}", 
        'RS Rank': "{:d}",
        'Delivery %': "{:.2f}%",
        'Delivery 5D Avg': "{:.2f}%",
        'Delivery Surge (x)': "{:.2f}x",
        'OI Change %': "{:+.2f}%",
        'Priority': "{:d}", 
    })


    # 5. Render the Styled Table (Allows sorting by column header)
    st.dataframe(styled_table, use_container_width=True)
    
    # -------------------------------------------------------------
    # --- NEW: Smart Insights Row Implementation (HTML & CSV) ---
    # -------------------------------------------------------------
    
    # 1. Calculate the required aggregated metrics (using data_to_display)
    total_stocks_filtered = len(data_to_display)
    strong_buy_count = (data_to_display['MTFBiasSignal'] == 'Strong Buy').sum()
    
    if total_stocks_filtered > 0:
        percent_strong_buy = (strong_buy_count / total_stocks_filtered * 100).round(1)
        avg_inst_score = data_to_display['InstitutionalScore'].mean().round(1)
        # Use mean of DeliverySurgeFactor, which is calculated based on re-simulated data
        avg_delivery_surge = data_to_display['DeliverySurgeFactor'].mean().round(1)
    else:
        percent_strong_buy, avg_inst_score, avg_delivery_surge = 0.0, 50.0, 1.0 # Defaults

    # 2. Determine comments (for display)
    comment_strong_buy = 'Market in accumulation phase' if percent_strong_buy > 20 else 'Selectivity is high'
    comment_inst_score = 'Above neutral' if avg_inst_score > 50.0 else 'Below neutral'
    comment_delivery_surge = 'Strong institutional interest' if avg_delivery_surge > 1.2 else ('Moderate institutional interest' if avg_delivery_surge > 1.0 else 'Low interest')
    
    # 3. Create Insights DataFrame for Display and CSV
    insights_data = {
        'Metric': [
            '% of stocks in Strong Buy',
            'Avg InstitutionalScore',
            'Avg DeliverySurgeFactor',
        ],
        'Value': [
            f"{percent_strong_buy}%",
            f"{avg_inst_score:.1f}",
            f"{avg_delivery_surge:.1f}",
        ],
        'Comment': [
            comment_strong_buy,
            comment_inst_score,
            comment_delivery_surge,
        ]
    }
    insights_df = pd.DataFrame(insights_data)

    # 4. HTML Display (Dashboard)
    st.markdown("---")
    st.subheader("💡 Smart Insights: Market Heat Check (Based on Filtered Data)")
    st.dataframe(
        insights_df.style.set_properties(**{'font-weight': 'bold'}, subset=['Value']),
        use_container_width=True, 
        hide_index=True
    )
    
    # --- NEW REQUIREMENT: Add Disclaimer to Dashboard Display ---
    disclaimer_text_html = """
        **Important note :** This stock analysis is derived from historical data available up to the time of file generation. Real-time validation checks only confirm price movement and general directional bias. Always incorporate the latest market developments, company fundamentals, and a defined risk management plan before **making any trading decision**.
    """
    st.info(disclaimer_text_html)

    # 5. CSV generation: Use StringIO to append the insights table and the final disclaimer cleanly
    import io
    csv_output = io.StringIO()
    
    # Write the main data (unformatted, but renamed DataFrame)
    final_columns_for_csv.to_csv(csv_output, index=False)
    
    # Add separator and header for insights
    csv_output.write("\n\n--- AGGREGATED INSIGHTS (MARKET HEAT CHECK) ---\n")
    insights_df.to_csv(csv_output, index=False, encoding="utf-8-sig")
    
    # --- NEW REQUIREMENT: Add Disclaimer to CSV Output ---
    disclaimer_text_csv = "Important note : This stock analysis is derived from historical data available up to the time of file generation. Real-time validation checks only confirm price movement and general directional bias. Always incorporate the latest market developments, company fundamentals, and a defined risk management plan before making any trading decision."
    csv_output.write("\n\n--- DISCLAIMER ---\n")
    csv_output.write(disclaimer_text_csv)
    
    csv_data = csv_output.getvalue().encode('utf-8')
    st.download_button('📥 Download Ticker Data', data=csv_data, file_name='ticker_view_filtered.csv', mime='text/csv')

# --- Tab 2: Sector Rotation ---
with tab2:
    st.subheader('Sector Rotation: Momentum vs. Institutional Accumulation')
    
    st.markdown("""
        The chart below acts like a **Relative Rotation Graph (RRG)**. Click on any **Sector** in the table *below the chart* to drill down and see the individual stocks.
        - **Top Right (Leading):** **Strong** accumulation and price momentum. Ideal for fresh entry.
        - **Bottom Left (Lagging):** **Weak** in both momentum and accumulation. Avoid.
    """)
    
    # 1. Aggregate Data for Chart & Table
    sector_rotation_df = data_to_display.groupby('Sector').agg({
        'Momentum30': 'mean',
        'InstitutionalScore': 'mean',
        'MTFScore': 'mean', # Added for sorting in the drill-down view
        'MarketCap': 'sum',
        'Symbol': 'size'
    }).rename(columns={'Symbol': 'Stock_Count'}).reset_index()

    # Add a simple summary signal for the table
    def generate_sector_flow_signal(score):
        if score >= 65:
            return 'Strong Positive' 
        elif score <= 35:
            return 'Strong Negative'
        return 'Neutral / Mixed'
    sector_rotation_df['Sector Flow Signal'] = sector_rotation_df['MTFScore'].apply(generate_sector_flow_signal)
    
    # 2. Display the Scatter Plot (Unchanged)
    if not sector_rotation_df.empty:
        plot_data = sector_rotation_df[sector_rotation_df['MarketCap'] > 0] 
        
        if not plot_data.empty:
            fig = px.scatter(
                plot_data, 
                x='Momentum30', 
                y='InstitutionalScore', 
                color='Sector',
                size='MarketCap', 
                hover_name='Sector', 
                size_max=40, 
                title='Sector Rotation Snapshot (Y-Axis: Institutional Score, X-Axis: Momentum)',
                labels={'Momentum30': 'Avg Momentum (30-day % Change)', 'InstitutionalScore': 'Avg Institutional Score (0-100)'}
            )
            fig.add_hline(y=50, line_dash="dash", line_color="gray", annotation_text="Avg Accumulation (Score 50)")
            fig.add_vline(x=0, line_dash="dash", line_color="gray", annotation_text="Zero Momentum")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("Cannot generate Sector Rotation chart: All sectors have zero MarketCap/Price data after filtering.")

        st.markdown('### 🔎 Interactive Sector Summary')
        st.info("Click a row in the table below to load all individual stocks for that sector.")
        
        # 3. Display Interactive Sector Summary Table
        selected_sectors = st.dataframe(
            sector_rotation_df[[
                'Sector', 'Stock_Count', 'Sector Flow Signal', 
                'InstitutionalScore', 'Momentum30', 'MTFScore', 'MarketCap'
            ]].rename(columns={
                'Stock_Count': 'Stock Count',
                'InstitutionalScore': 'Avg Inst. Score',
                'Momentum30': 'Avg Momentum30 %',
                'MTFScore': 'Avg MTF Score',
                'MarketCap': 'Total Mkt Cap'
            }).sort_values(by='Avg MTF Score', ascending=False).style.format({
                'Total Mkt Cap': "{:,.2f}",
                'Avg Momentum30 %': "{:+.2f}%",
                'Avg Inst. Score': "{:.2f}",
                'Avg MTF Score': "{:.2f}"
            }),
            use_container_width=True,
            hide_index=True,
            # CRUCIAL: Enable row selection and capture the chosen rows
            on_select="rerun",
            selection_mode="single-row",
            key="sector_selection_key"
        )
        
        # 4. Filter and Display Individual Stocks on Click
        if selected_sectors.selection.rows:
            
            # Get the index and name of the selected sector
            selected_index = selected_sectors.selection.rows[0]
            selected_sector_name = sector_rotation_df.iloc[selected_index]['Sector']
            
            st.markdown(f"---")
            st.subheader(f"Stocks in **{selected_sector_name}** Sector")
            st.warning(f"Stocks sorted by **MTF Score** (highest priority first).")
            
            # Filter the main stock data by the selected sector
            filtered_stocks_df = data_to_display[
                data_to_display['Sector'] == selected_sector_name
            ].sort_values(by='MTFScore', ascending=False)
            
            # Display the filtered individual stock data
            st.dataframe(
                filtered_stocks_df[[
                    'Symbol', 'Price', 'MTFScore', 'MTFBiasSignal', 
                    'InstitutionalScore', 'Momentum30', 
                    'VWAPGap', 'OBVTrend' # Using relevant columns for quick analysis
                ]].rename(columns={
                    'MTFScore': 'MTF Score',
                    'MTFBiasSignal': 'MTF Signal',
                    'InstitutionalScore': 'Inst. Score',
                    'Momentum30': 'Momentum30 %',
                    'VWAPGap': 'VWAP Gap (%)',
                    'OBVTrend': 'OBV Trend'
                }).style.format({
                    'Price': "{:,.2f}",
                    'MTF Score': "{:.2f}",
                    'Inst. Score': "{:.2f}",
                    'Momentum30 %': "{:+.2f}%",
                    'VWAP Gap (%)': "{:+.2f}%",
                    'OBV Trend': "{:.2f}"
                }),
                use_container_width=True
            )
        
        elif selected_sectors.selection.rows is False:
             # This state is reached on initial load or after a full page refresh
             st.markdown("---")
             st.warning("No sector selected yet. Click a row above to drill down to the stocks.")

# --- Tab 3: RSMQ (Relative Strength: Momentum/Quality) - FINAL FIX ---
with tab3:
    st.subheader('🚀 RSMQ: Momentum & Quality Filter (High-Conviction Breakouts)')
    st.markdown("""
        This view focuses on stocks showing **high price momentum** (Momentum30 $\ge 5\%$) combined with high **Quality/Size** (Top 30% by Market Cap).
        
        **RSMQ Logic:**
        1. **Price Thrust:** 30-day Momentum $\ge 5\%$.
        2. **Quality/Size Filter:** Top 30% of filtered stocks by Market Cap.
    """)
    
    # 1. Calculate Market Cap Rank (Quality Proxy) - This part correctly uses 'MarketCap'
    data_to_display['MktCap_Rank'] = data_to_display['MarketCap'].rank(pct=True, ascending=False)
    
    # 2. Apply RSMQ Filters
    rsmq_df = data_to_display[
        (data_to_display['Momentum30'] >= 5.0) &
        (data_to_display['MktCap_Rank'] <= 0.30) # Top 30% by Market Cap
    ].sort_values(by=['Momentum30', 'InstitutionalScore'], ascending=[False, False])

    if not rsmq_df.empty:
        st.success(f"Found **{len(rsmq_df)}** stocks in the RSMQ Zone (High Momentum & Quality).")
        st.dataframe(
            rsmq_df[[
                'Symbol', 'Sector', 'InstitutionalScore', 'MTFBiasSignal', 
                'Action', 'Momentum30', 'RS Score', 'MktCap_Rank', 'MarketCap' # <--- CORRECTED TO 'MarketCap'
            ]].style.format({
                'InstitutionalScore': "{:.2f}", 
                'Momentum30': "{:+.2f}%", 
                'MktCap_Rank': "{:.2%}",
                'MarketCap': "{:,.0f}" # <--- CORRECTED TO 'MarketCap'
            }),
            use_container_width=True,
            column_config={
                'MarketCap': st.column_config.NumberColumn("Market Cap (Cr)", format="%.0f") # <--- Added for better display name
            }
        )
    else:
        st.info("No stocks currently meet the RSMQ criteria in the filtered universe.")

# --- Tab 4: RSMF (Relative Strength: Momentum/Flow) ---
with tab4:
    st.subheader('💡 RSMF: Accumulation & Momentum Filter (The Institutional Sweet Spot)')
    st.markdown("""
        This view identifies stocks that have a strong underlying **Institutional Flow** (Flow Score $\ge 65$) and are also seeing a clear improvement in **Momentum** (Momentum30 $\ge 0\%$).
        
        **RSMF Logic:**
        1. **Flow Conviction:** Institutional Score $\ge 65$ (Strong/Positive Flow).
        2. **Price Action:** 30-day Momentum $\ge 0\%$ (Breaking out or in positive trend).
    """)
    
    # Apply RSMF Filters
    rsmf_df = data_to_display[
        (data_to_display['InstitutionalScore'] >= 65.0) &
        (data_to_display['Momentum30'] >= 0.0)
    ].sort_values(by=['InstitutionalScore', 'Momentum30'], ascending=[False, False])

    if not rsmf_df.empty:
        st.success(f"Found **{len(rsmf_df)}** stocks in the RSMF Zone (High Flow & Positive Momentum).")
        st.dataframe(
            rsmf_df[[
                'Symbol', 'Sector', 'InstitutionalScore', 'MTFBiasSignal', 
                'Action', 'Momentum30', 'VWAPGap', 'DeliverySurgeFactor',
            ]].style.format({
                'InstitutionalScore': "{:.2f}", 
                'Momentum30': "{:+.2f}%", 
                'VWAPGap': "{:+.2f}%",
                'DeliverySurgeFactor': "{:.2f}x"
            }),
            use_container_width=True
        )
    else:
        st.info("No stocks currently meet the RSMF criteria in the filtered universe.")        

    
# --- Tab 5: Sector Heatmap & Breadth ---
with tab5:
    st.subheader('Market Breadth & Sector Heatmap: Top-Down Flow Analysis')

    # --- Market Breadth Calculation (Existing) ---
    st.markdown("### Market Breadth: Score vs. Trendline Comparison")
    
    breadth_df = data_to_display.copy()
    breadth_df['Score_Vs_Trend'] = np.where(breadth_df['InstitutionalScore'] > breadth_df['SMT_Trendline'], 'Accelerating Accumulation (Bullish)', 
                                            np.where(breadth_df['InstitutionalScore'] < breadth_df['SMT_Trendline'], 'Decelerating Accumulation (Bearish)', 'Stable'))

    breadth_summary = breadth_df.groupby('Score_Vs_Trend').agg(
        Stock_Count=('Symbol', 'size'),
        Total_MarketCap=('MarketCap', 'sum')
    ).reset_index()
    
    breadth_summary['MarketCap (%)'] = (breadth_summary['Total_MarketCap'] / breadth_summary['Total_MarketCap'].sum() * 100).round(2)
    breadth_summary['Total MarketCap (Cr)'] = (breadth_summary['Total_MarketCap'] / 1e7).round(2)
    
    st.dataframe(breadth_summary, use_container_width=True)
    
    # --- ENHANCEMENT: Sector Score Breadth (Stocks with score > 70) ---
    st.markdown("### 🎯 Sector Participation Breadth (Stocks with Flow Score > 70)")
    st.markdown("Counts the number of high-conviction stocks in each sector, indicating concentrated Smart Money participation.")
    
    high_score_stocks = data_to_display[data_to_display['InstitutionalScore'] > 70].copy()
    
    if not high_score_stocks.empty:
        sector_breadth = high_score_stocks.groupby('Sector').agg(
            Stocks_Above_70=('Symbol', 'size'),
            Avg_Score=('InstitutionalScore', 'mean'),
            Avg_Momentum=('Momentum30', 'mean')
        ).reset_index().sort_values(by='Stocks_Above_70', ascending=False)
        
        st.dataframe(
            sector_breadth.style.format({'Avg_Score': "{:.2f}", 'Avg_Momentum': "{:+.2f}"}), 
            use_container_width=True
        )
    else:
        st.info("No stocks currently have an Institutional Score above 70 in the filtered dataset.")

    # --- NEW: Sector Flow & Momentum Density Heatmap ---
    st.markdown("### Sector Flow & Momentum Density Heatmap")
    st.markdown("This map shows the **concentration of stocks** across Institutional Score Bands and Price Momentum bands, weighted by **Total Market Cap**.")
    
    # Create Score and Momentum Bins
    data_to_display['Score_Band'] = pd.cut(
        data_to_display['InstitutionalScore'],
        bins=[0, 40, 60, 75, 100],
        labels=['0-40 (Weak)', '40-60 (Neutral)', '60-75 (Accumulation)', '75-100 (Strong Flow)'],
        right=False
    )
    data_to_display['Momentum_Band'] = pd.cut(
        data_to_display['Momentum30'],
        bins=[-np.inf, -5, 0, 5, np.inf],
        labels=['< -5% (Strongly Bearish)', '-5% to 0%', '0% to 5%', '> 5% (Strongly Bullish)'],
        right=False
    )

    fig_density = px.density_heatmap(
        data_to_display, 
        x='Momentum_Band', 
        y='Score_Band', 
        z='MarketCap', # Use MarketCap as intensity weight
        histfunc='sum', # Sum the MarketCap in each bin
        title='Stock Density by Institutional Score & Momentum (Weighted by Market Cap)',
        labels={
            'Score_Band': 'Institutional Score Band', 
            'Momentum_Band': '30-Day Momentum Band',
            'z': 'Total Market Cap in Bin (Weighted Density)'
        },
        color_continuous_scale=px.colors.sequential.Viridis
    )

    # Ensure correct category order
    fig_density.update_layout(xaxis={'categoryorder':'array', 'categoryarray':data_to_display['Momentum_Band'].cat.categories.tolist()},
                             yaxis={'categoryorder':'array', 'categoryarray':data_to_display['Score_Band'].cat.categories.tolist()[::-1]}) # Reverse Y-axis order
    st.plotly_chart(fig_density, use_container_width=True)

    # --- Sector Heatmap (Existing - Kept the Bar Chart for Average Score) ---
    st.markdown("### Sector Average Score (Bar Chart)")
    
    heatmap_data = data_to_display.groupby('Sector').agg(
        Avg_Score=('InstitutionalScore', 'mean'),
        Momentum=('Momentum30', 'mean'),
        MarketCap=('MarketCap', 'sum')
    ).reset_index()

    heatmap_data = heatmap_data.sort_values(by='Avg_Score', ascending=False)
    
    fig_heatmap = px.bar(
        heatmap_data, 
        x='Sector', 
        y='Avg_Score', 
        color='Avg_Score', 
        color_continuous_scale=px.colors.sequential.Sunset, 
        title="Sector Institutional Score Heatmap (Higher = Better)",
        labels={'Avg_Score': 'Average Institutional Score'},
        hover_data={'Momentum':':.2f', 'MarketCap':':,.0f'}
    )
    fig_heatmap.add_hline(y=50, line_dash="dash", line_color="gray")
    fig_heatmap.update_layout(xaxis={'categoryorder':'total descending'})
    st.plotly_chart(fig_heatmap, use_container_width=True)
    
    # Export sector summary
    sector_summary = data_to_display.groupby('Sector').agg({
        'Momentum30':'mean',
        'ADV':'mean',
        'MarketCap':'sum',
        'InstitutionalScore':'mean'
    }).reset_index().sort_values(by='InstitutionalScore', ascending=False)
    sector_summary['Total MarketCap (Crores)'] = (sector_summary['MarketCap'] / 1e7).round(2)
    sector_summary.drop(columns=['MarketCap'], inplace=True)
    csv2 = sector_summary.to_csv(index=False).encode('utf-8')
    st.download_button('📥 Download Sector Summary', data=csv2, file_name='sector_summary_filtered.csv', mime='text/csv')


# --- Tab 6: Advanced Insights (VWAP Reversal Zones SIMULATION) ---
with tab6:
    st.subheader('Advanced Technical Insights')
    
    # --- Rolling Score Correlation Matrix ---
    st.markdown("### Rolling Institutional Score Correlation Matrix (Top 10 Sectors)")
    st.markdown("High correlation indicates that institutional flow is moving in the same direction across those sectors, suggesting a **macro-driven market phase**.")

    # 1. Select top N sectors by total market cap
    top_sectors = data_to_display.groupby('Sector')['MarketCap'].sum().nlargest(10).index.tolist()
    corr_data = data_to_display[data_to_display['Sector'].isin(top_sectors)].copy()

    if len(top_sectors) > 1:
        # 2. Simulate daily scores by sector for the past 5 days for correlation calculation.
        
        # Create mock daily data (5 days)
        np.random.seed(44)
        dates = pd.date_range(pd.to_datetime('today') - pd.Timedelta(days=5), pd.to_datetime('today') - pd.Timedelta(days=1), freq='D')
        
        # Mock data structure: Date, Sector, Score
        mock_daily_scores = []
        # Check if sector_rotation_df is available, if not, create a dummy
        if 'sector_rotation_df' in locals() and not sector_rotation_df.empty:
             sector_averages = sector_rotation_df.set_index('Sector')['InstitutionalScore'].to_dict()
        else:
             sector_averages = {sector: 50 for sector in top_sectors} # Default to neutral if data is bad
        
        for sector in top_sectors:
            current_avg_score = sector_averages.get(sector, 50)
            
            # Simulate a random walk for 5 days around the current score
            scores = current_avg_score + np.cumsum(np.random.randn(len(dates)) * 3) # Reduced noise for smoother simulation
            scores = np.clip(scores, 10, 90) 
            
            for date, score in zip(dates, scores):
                mock_daily_scores.append({'Date': date, 'Sector': sector, 'InstitutionalScore': score})
                
        daily_sector_flow = pd.DataFrame(mock_daily_scores)
        
        # 3. Pivot the table: Index=Date, Columns=Sector, Values=InstitutionalScore
        flow_pivot = daily_sector_flow.pivot_table(index='Date', columns='Sector', values='InstitutionalScore')
        
        # 4. Calculate correlation matrix
        correlation_matrix = flow_pivot.corr().round(2)
        
        # 5. Plot the heatmap
        fig_corr = go.Figure(data=go.Heatmap(
            z=correlation_matrix.values,
            x=correlation_matrix.columns.tolist(),
            y=correlation_matrix.index.tolist(),
            colorscale='RdBu',
            zmin=-1, 
            zmax=1,
            text=correlation_matrix.values,
            hoverongaps=False
        ))
        
        fig_corr.update_layout(
            title='Institutional Score Correlation Matrix (Simulated 5-Day Rolling)',
            xaxis_nticks=len(top_sectors),
            yaxis_nticks=len(top_sectors),
            margin=dict(l=100, r=100, t=100, b=100)
        )
        
        # Add annotations (text labels on the cells)
        for i in range(correlation_matrix.shape[0]):
            for j in range(correlation_matrix.shape[1]):
                fig_corr.add_annotation(
                    x=correlation_matrix.columns[j],
                    y=correlation_matrix.index[i],
                    text=str(correlation_matrix.iloc[i, j]),
                    showarrow=False,
                    font=dict(color="black" if abs(correlation_matrix.iloc[i, j]) < 0.5 else "white", size=10)
                )

        st.plotly_chart(fig_corr, use_container_width=True)
    else:
        st.info("Not enough sectors (requires at least 2) to compute the Correlation Matrix for top sectors.")
        
    st.markdown("---")
    
    # --- VWAP Reversal Zones (Simulated) ---
    st.markdown("### VWAP Reversal Zones (Simulated)")
    st.markdown("""
    This table flags stocks that are significantly extended from the 5-day VWAP and have conflicting institutional flow, suggesting a potential short-term reversal back to the mean.
    - **Long Reversal (Oversold):** VWAP Gap $\leq$ **-1.5%** AND Institutional Score $\geq$ **55** (Institutions buying a dip).
    - **Short Reversal (Overbought):** VWAP Gap $\geq$ **+1.5%** AND Institutional Score $\leq$ **45** (Institutions selling into strength). **(FIXED: Score boundary tightened to 45)**
    """)
    
    vwap_reversal_data = data_to_display.copy()
    vwap_reversal_data['VWAP_Zone_Signal'] = 'Neutral'
    
    # Short Reversal Zone (Overbought, Weak Accumulation - Institutional Score <= 45 is a clearer sign of distribution)
    vwap_reversal_data.loc[
        (vwap_reversal_data['VWAPGap'] >= 1.5) & (vwap_reversal_data['InstitutionalScore'] <= 45),
        'VWAP_Zone_Signal'
    ] = 'Potential Short Reversal (Overbought)'
    
    # Long Reversal Zone (Oversold, Strong Accumulation)
    vwap_reversal_data.loc[
        (vwap_reversal_data['VWAPGap'] <= -1.5) & (vwap_reversal_data['InstitutionalScore'] >= 55),
        'VWAP_Zone_Signal'
    ] = 'Potential Long Reversal (Oversold)'
    
    # Filter for signals
    signalled_stocks = vwap_reversal_data[vwap_reversal_data['VWAP_Zone_Signal'] != 'Neutral'].sort_values(by='VWAPGap', ascending=True)

    if not signalled_stocks.empty:
        st.dataframe(
            signalled_stocks[[
                'Symbol', 'Sector', 'Price', 'VWAPGap', 'InstitutionalScore', 'VWAP_Zone_Signal', 'BiasSignal'
            ]].style.format({'VWAPGap': "{:+.2f}", 'InstitutionalScore': "{:.2f}"}), 
            use_container_width=True
        )
    else:
        st.info("No stocks currently in the defined VWAP Reversal Zones.")

    # --- NEW: AI Summary (Mocked LLM Output) ---
    st.markdown("---")
    st.header("🤖 Institutional Behavior Summary (AI-Powered)")
    st.markdown("*(Simulated LLM Output based on current flow patterns)*")

    # Determine mock summary based on highest/lowest average scores
    if 'sector_rotation_df' in locals() and not sector_rotation_df.empty:
        top_sector = sector_rotation_df.sort_values(by='InstitutionalScore', ascending=False).iloc[0]['Sector']
        weak_sector = sector_rotation_df.sort_values(by='InstitutionalScore', ascending=True).iloc[0]['Sector']
    else:
        top_sector = "Technology"
        weak_sector = "FMCG"

    mock_summary = f"""
    <div style='background-color: #F0F2F6; padding: 15px; border-radius: 8px; border-left: 5px solid #007BFF;'>
        <p style='font-size: 16px; font-weight: bold; margin-bottom: 5px;'>Analysis Snapshot: End-of-Day Institutional Flow</p>
        <p>🚀 **{top_sector}** and **Banking** sectors are showing clear signs of early accumulation and conviction, with scores trending sharply upward over the last five days. This suggests smart money is rotating into large-cap, cyclical plays.</p>
        <p>📉 Conversely, the **{weak_sector}** and **Pharma** sectors are experiencing notable distribution, characterized by declining institutional scores and high volatility. **Caution** is advised in these areas.</p>
        <p>💡 **Key Insight:** The overall market flow bias has shifted positive ({bullish_flow_count} Net Bullish Stocks) but remains highly selective, suggesting accumulation is concentrated on high-conviction tickers.</p>
    </div>
    """
    st.markdown(mock_summary, unsafe_allow_html=True)
        

# --- Tab 7: Daily Flow Analysis (High Conviction Flow Metrics) ---
with tab7:
    st.subheader('🌊 Daily Flow Analysis: Delivery & VWAP Surges')
    st.markdown("""
        This chart visualizes **Flow Conviction** (Y-axis: Delivery Surge) against **Price Aggression** (X-axis: VWAP Gap) to identify high-impact institutional activity.
    """)
    
    # Filter for stocks with positive conviction flow (Score > 50) and sort by the most aggressive flows
    daily_flow_df = data_to_display[
        (data_to_display['InstitutionalScore'] >= 50.0) # Filter out weak flow stocks
    ].sort_values(by=['DeliverySurgeFactor', 'VWAPGap'], ascending=[False, False])

    if not daily_flow_df.empty:
        
        # --- CHART LOGIC: Scatter Plot (The best visualization) ---
        # Filter for the top 50 flow stocks for a cleaner chart focused on the highest conviction
        plot_df = daily_flow_df.head(50).copy() 

        fig = px.scatter(
            plot_df,
            x='VWAPGap',
            y='DeliverySurgeFactor',
            color='MTFBiasSignal',  # Color by the final signal (Buy/Sell/Watch)
            size='InstitutionalScore', # Size the points by overall conviction score
            hover_data=['Symbol', 'Sector', 'Momentum30', 'InstitutionalScore'],
            title='Daily Flow Conviction: Delivery Surge vs. VWAP Gap (Top 50 Stocks)',
            labels={
                'VWAPGap': 'VWAP Gap (%)',
                'DeliverySurgeFactor': 'Delivery Surge Factor (Current / 5D Avg)',
                'MTFBiasSignal': 'MTF Signal'
            }
        )

        # Add a horizontal line at Y=1.0 (Delivery Surge = 1.0x means normal volume)
        min_x = plot_df['VWAPGap'].min() if plot_df['VWAPGap'].min() < 0 else -1.0
        max_x = plot_df['VWAPGap'].max() if plot_df['VWAPGap'].max() > 0 else 1.0
        
        fig.add_shape(type="line", x0=min_x * 1.1, y0=1.0, x1=max_x * 1.1, y1=1.0, 
                      line=dict(color="red", width=1, dash="dot"), xref='x', yref='y')
        
        # Adjust layout for clarity
        fig.update_layout(height=500, template='plotly_dark')
        
        st.plotly_chart(fig, use_container_width=True)
        # -----------------------------------------------------------
        
        st.success(f"Displaying **{len(daily_flow_df)}** stocks with institutional flow.")
        st.dataframe(
            daily_flow_df[[
                'Symbol', 'Sector', 'MTFBiasSignal', 'Action', 
                'DeliverySurgeFactor', 'VWAPGap', 'InstitutionalScore', 
                'Momentum30', 'Price'
            ]].style.format({
                'DeliverySurgeFactor': "{:.2f}x",
                'VWAPGap': "{:+.2f}%",
                'InstitutionalScore': "{:.2f}",
                'Momentum30': "{:+.2f}%",
                'Price': "{:,.2f}"
            }),
            use_container_width=True
        )
    else:
        st.info("No stocks meet the basic flow criteria.")

# --- Tab 8: MA Crosses (20/50/200) ---
with tab8:
    st.subheader('⭐ MA Crosses & Sangam Signals')
    st.markdown("""
        This tab identifies stocks in major trend shifts and tight consolidation (Sangam).
        
        * **Golden Cross (Bullish):** Shorter MA is above Longer MA.
        * **MA Sangam (Consolidation):** MAs are in bullish order (20>50>200) AND are extremely close (< 1.0% spread).
    """)

    # Ensure MA columns exist before proceeding
    if 'MA_20' in data_to_display.columns and 'MA_50' in data_to_display.columns and 'MA_200' in data_to_display.columns:
        
        # Define the threshold for "Consolidation" (Sangam)
        SANGAM_THRESHOLD_PCT = 1.0 # MAs must be within 1.0% of each other

        # --- 1. Calculate Core Signals and Spreads ---
        
        # MA Spread: How wide is the gap between MAs as a percentage of price?
        data_to_display['MA_Spread_20_50'] = (data_to_display['MA_20'] - data_to_display['MA_50']) / data_to_display['Price'] * 100
        data_to_display['MA_Spread_50_200'] = (data_to_display['MA_50'] - data_to_display['MA_200']) / data_to_display['Price'] * 100

        # Full Bullish Order Check (20 > 50 > 200)
        is_bullish_order = (data_to_display['MA_20'] > data_to_display['MA_50']) & \
                           (data_to_display['MA_50'] > data_to_display['MA_200'])
                           
        data_to_display['MA_Bullish_Order'] = np.where(
            is_bullish_order,
            '✅ 20 > 50 > 200', 
            '❌ Not Bullish Order'
        )
        
        # MA SANGAM CONSOLIDATION SIGNAL
        is_sangam = is_bullish_order & \
                    (data_to_display['MA_Spread_20_50'] < SANGAM_THRESHOLD_PCT) & \
                    (data_to_display['MA_Spread_50_200'] < SANGAM_THRESHOLD_PCT)

        data_to_display['MA_Sangam_Signal'] = np.where(
            is_sangam,
            '🔥 Sangam / Squeeze',
            '—'
        )

        
        # ----------------------------------------------------------------------
        # --- SECTION 1: MA SANGAM FILTER (Extreme Consolidation) ---
        # ----------------------------------------------------------------------
        
        sangam_df = data_to_display[is_sangam].sort_values(by='MA_Spread_20_50', ascending=True) 
        
        
        st.header('🪷 MA Sangam: Extreme Consolidation (< 1.0% spread)')
        if not sangam_df.empty:
            st.warning(f"Found **{len(sangam_df)}** stocks in an MA Sangam (ready for potential breakout).")
            st.dataframe(
                sangam_df[[
                    'Symbol', 'Sector', 'MTFBiasSignal', 'Action', 
                    'MA_Sangam_Signal', 
                    'MA_Spread_20_50', 'MA_Spread_50_200',
                    'InstitutionalScore', 'Momentum30', 'Price'
                ]].rename(columns={
                    # RENAME COLUMNS HERE
                    'MA_Sangam_Signal': 'Consolidation',
                    'MA_Spread_20_50': '20/50 Gap (%)',
                    'MA_Spread_50_200': '50/200 Gap (%)'
                }).style.format({
                    'InstitutionalScore': "{:.2f}",
                    '20/50 Gap (%)': "{:.3f}%", 
                    '50/200 Gap (%)': "{:.3f}%",
                    'Momentum30': "{:+.2f}%",
                    'Price': "{:,.2f}"
                }),
                use_container_width=True
            )
        else:
            st.info("No stocks currently meet the tight MA Sangam criteria (< 1.0% spread).")
            
            
        st.markdown('---') # Separator line
            
        # ----------------------------------------------------------------------
        # --- SECTION 2: STRONG GOLDEN CROSS (Confirmed Bullish Trend) ---
        # ----------------------------------------------------------------------

        # Filter for the Strongest Bullish Pattern (All Golden)
        strong_bullish_df = data_to_display[
            is_bullish_order
        ].sort_values(by=['MA_Spread_20_50', 'InstitutionalScore'], ascending=[False, False])
        
        
        st.header('📈 Strong Golden Cross Pattern (20>50>200)')
        st.success(f"Found **{len(strong_bullish_df)}** stocks in a Strong Golden Cross Pattern.")
        st.dataframe(
            strong_bullish_df[[
                'Symbol', 'Sector', 'MTFBiasSignal', 'Action', 
                'MA_Bullish_Order', 
                'MA_Spread_20_50', 'MA_Spread_50_200',
                'InstitutionalScore', 'Price'
            ]].rename(columns={
                # RENAME COLUMNS HERE
                'MA_Bullish_Order': 'Trend Order',
                'MA_Spread_20_50': '20/50 Gap (%)',
                'MA_Spread_50_200': '50/200 Gap (%)'
            }).style.format({
                'InstitutionalScore': "{:.2f}",
                '20/50 Gap (%)': "{:+.2f}%",
                '50/200 Gap (%)': "{:+.2f}%",
                'Price': "{:,.2f}"
            }),
            use_container_width=True
        )

    else:
        st.warning("⚠️ Moving Average columns (MA_20, MA_50, MA_200) not found. Please re-run your data generation script (`sector_aggregator.py`).")

# --- Tab 9: Price Levels & Risk ---
with tab9:
    st.header('🎯 Actionable Price Levels & Volatility (ATR)')
    st.markdown("""
        This table provides key technical levels derived from the **Average True Range (ATR)**. 
        Data is now sorted by **Buy Action Priority** (Strong Buy/Buy first), and then by proximity to the nearest technical level.
    """)

    # --- 1. Check for required columns before proceeding (Added MTFBiasSignal) ---
    REQUIRED_LEVEL_COLS = ['ATR', 'S1', 'R1', 'Target1', 'MTFBiasSignal']
    if not all(col in data_to_display.columns for col in REQUIRED_LEVEL_COLS):
        st.error(
            "⚠️ **Missing Price Level Data!** The required columns (ATR, S1, R1, Target1, MTFBiasSignal) are missing from the data. "
            "Please ensure you have run **`sector_aggregator.py`** to generate the latest report."
        )
    else:
        # Filter for stocks with valid levels
        levels_df = data_to_display[data_to_display['ATR'].notna()].copy()
        
        # Calculate % distance for current price relative to levels
        levels_df['Dist_to_R1 (%)'] = ((levels_df['R1'] - levels_df['Price']) / levels_df['Price']) * 100
        levels_df['Dist_to_S1 (%)'] = ((levels_df['Price'] - levels_df['S1']) / levels_df['Price']) * 100
        
        # Suggested sorting: Focus on stocks nearest to a breakout/breakdown (nearest R1 or S1)
        levels_df['Near_Level_Dist'] = levels_df[['Dist_to_R1 (%)', 'Dist_to_S1 (%)']].min(axis=1)

        # --- 2. Custom Sorting Logic to prioritize 'Buy' actions ---
        
        # Define Priority Map (Lower number = Higher Priority)
        signal_priority_map = {
            'Strong Buy': 1,
            'Buy': 2,
            'Neutral': 3,
            'Sell': 4,
            'Strong Sell': 5,
        }
        
        # Create the temporary sorting column
        # Fill any missing signals with a low priority (99)
        levels_df['SignalPriority'] = levels_df['MTFBiasSignal'].map(signal_priority_map).fillna(99).astype(int)

        # Apply the two-level sort: Priority first (ascending), then Proximity (ascending)
        levels_df = levels_df.sort_values(
            by=['SignalPriority', 'Near_Level_Dist'], 
            ascending=[True, True]
        )
        
        st.info(f"Displaying **{len(levels_df)}** stocks, sorted by **Buy Action Priority** then by closest price level.")

        # --- 3. Display the final table ---
        st.dataframe(
            # Drop the temporary sorting column before displaying
            levels_df.drop(columns=['SignalPriority'])[[
                'Symbol', 'Sector', 'MTFBiasSignal', 'Action', 
                'Price', 'ATR', 
                'R1', 'Dist_to_R1 (%)',
                'S1', 'Dist_to_S1 (%)',
                'Target1',
                'InstitutionalScore'
            ]].rename(columns={
                'R1': 'Resistance 1',
                'S1': 'Support 1',
                'Target1': 'Target 1',
                'ATR': 'ATR (Volatility)',
            }).style.format({
                'Price': "{:,.2f}",
                'ATR (Volatility)': "{:.2f}",
                'Resistance 1': "{:,.2f}",
                'Support 1': "{:,.2f}",
                'Target 1': "{:,.2f}",
                'Dist_to_R1 (%)': "{:+.2f}%",
                'Dist_to_S1 (%)': "{:+.2f}%",
                'InstitutionalScore': "{:.2f}"
            }),
            use_container_width=True
        )

st.markdown('---')

# --- Final Caption (Updated with all new columns) ---
st.caption("""
**Column Descriptions (Ticker View):**

**Decision Aids & Meta:**
- **Priority:** Rank (1=Highest) based on the combined average of **Flow Score** and **MTF Score**.
- **Action:** Primary directional recommendation (**BUY, SELL, WATCH**) based on **MTF Signal**.
- **RiskNote:** Contextual note based on extreme **VWAPGap** and **Delivery Surge**.
- **Symbol, Sector, Mkt Cap (Cr):** Standard identifiers.
- **Updated On:** Date and time of the last data validation.

**Price, Volume, & Technicals:**
- **Price, ADV:** Last Traded Price (LTP) and Average Daily Volume (Liquidity).\n- **VWAPGap:** Percentage distance from the 5-day Volume Weighted Average Price (VWAP).\n- **Momentum30:** Price change over the last 30 trading days (in %). Represents **Price Thrust**.\n- **RS Score / RS Rank:** **Relative Strength** Score and Percentile Rank (Higher is better).\n- **OBV Trend:** Trend of the On Balance Volume indicator (scaled from -1 to 1).

**Delivery & OI (Re-Simulated for Risk Model):**
- **Delivery % / Delivery 5D Avg:** Current and 5-day average Delivery Percentage.\n- **Delivery Surge (x):** Current Delivery % divided by the 5-day average (Indicates genuine buying/selling intensity).\n- **OI Change %:** Percentage change in Open Interest.

**Flow & Multi-TimeFrame:**
- **Flow Score / Flow Signal:** Long-term **Institutional Flow** score (0-100) and signal.\n- **MTF Score / MTF Signal:** **Multi-Timeframe Score** (blends Flow + Momentum) and the action-oriented signal.\n- **Signal Alignment:** Compares Flow Signal (long-term) and MTF Signal (short-term) for agreement (**Aligned / Conflict**).\n- **SMT Trend:** (SIMULATED) A smoothed Flow Score for trend context.\n- **Score 5D Ago / Score Δ5D:** Flow Score 5 days ago and the change (Δ) over the last 5 days. Highlights fresh flow.
""")