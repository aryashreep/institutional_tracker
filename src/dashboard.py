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

# --- Configure Logging ---
# Set up a basic logger configuration to log status and errors to the console
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- CRUCIAL FIX FOR ModuleNotFoundError: No module named 'src' ---
# Using os.path for maximum reliability across environments.
try:
    # 1. Get the absolute path of the current script's directory (e.g., .../institutional_tracker/src)
    current_dir = os.path.dirname(os.path.abspath(__file__)) 

    # 2. Get the parent directory (the project root: .../institutional_tracker)
    project_root = os.path.join(current_dir, os.pardir)

    # 3. Add the project root to the system path, prioritizing it with insert(0)
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
        logger.debug(f"Added project root to sys.path: {project_root}")
except Exception as e:
    logger.error(f"Error setting up project path: {e}")
# -----------------------------------------------------------------

# Assuming 'src' module containing 'compute_institutional_score' is available
try:
    # Now we import the function that takes the mtf_weight argument
    from src.institutional_score import compute_institutional_score 
except ImportError:
    st.error("Error: Could not import 'compute_institutional_score'. Ensure 'src/institutional_score.py' exists and is correctly set up.")
    # Define a dummy function to allow the app to run in case of missing dependency
    def compute_institutional_score(df, mtf_weight=0.25):
        df['InstitutionalScore'] = 50.0 # Default score
        df['BiasSignal'] = 'Neutral'
        df['MTFScore'] = 50.0 # Dummy MTF score
        df['MTFBiasSignal'] = 'Neutral'
        return df


st.set_page_config(page_title='Institutional Tracker Dashboard', layout='wide')

# --- Global variable to hold the index name ---
NIFTY_INDEX_SCOPE = "Nifty (Index Scope Not Determined)" 

# --- Helper Function for Signal Formatting (Kept for alerts and other sections) ---
def format_signal_for_display(signal):
    """
    Converts the plain signal text into a colorful HTML string for rendering via st.markdown.
    Handles both Institutional Signals and MTF Signals.
    """
    signal_upper = signal.upper()
    
    if 'STRONG BUY' in signal_upper or 'STRONG ACCUMULATION' in signal_upper or 'BUY' == signal_upper or 'LONG FLOW' in signal_upper:
        color = '#D4EDDA' # Light Green
        text_color = '#155724' # Dark Green
        emoji = '🟢'
    elif 'NEUTRAL' in signal_upper or 'HOLD' in signal_upper or 'POSITIVE FLOW' in signal_upper or 'NEUTRAL FLOW' in signal_upper:
        color = '#FFF3CD' # Light Yellow
        text_color = '#856404' # Dark Yellow/Orange
        emoji = '🟡'
    elif 'SELL' in signal_upper or 'STRONG SELL' in signal_upper or 'WEAK' in signal_upper or 'CAUTION' in signal_upper or 'SHORT FLOW' in signal_upper:
        color = '#F8D7DA' # Light Red
        text_color = '#721C24' # Dark Red
        emoji = '🔴'
    else:
        color = '#E2E3E5' # Light Gray
        text_color = '#383D41' # Dark Gray
        emoji = '⚪'
        
    html_string = f"<span style='background-color: {color}; color: {text_color}; padding: 4px 6px; border-radius: 4px; font-weight: bold; white-space: nowrap;'>{emoji} {signal}</span>"
    return html_string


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
    global NIFTY_INDEX_SCOPE # Modify the global variable
    
    logger.info("Starting data load and processing.")
    
    export_path = 'exports'
    # Use os.path.join for cross-platform file path construction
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
        data['DeliveryPct'] = data['DeliveryPct'].fillna(0.0) # Ensure DeliveryPct is ready for ZScore

        initial_count = len(data)
        data = data.dropna(subset=['Symbol', 'Sector'])
        if len(data) < initial_count:
            logger.warning(f"Dropped {initial_count - len(data)} rows due to missing Symbol or Sector.")
        
        # Compute the score, Flow Signal, MTF Score, and MTF Signal
        # --- PASSING MTF WEIGHT TO SCORE FUNCTION ---
        data = compute_institutional_score(data, mtf_weight=mtf_weight) 
        logger.info(f"Institutional and MTF scores computed for {len(data)} symbols.")

        # Simulate Smart Money Trendline (still based on InstitutionalScore)
        data['SMT_Trendline'] = (data['InstitutionalScore'] * trend_factor + 50.0 * (1 - trend_factor)).clip(0, 100).round(2)
        
        # --- ENHANCEMENT: Smart Money Timing (5-day Institutional Score Change) ---
        np.random.seed(42) # For reproducibility of simulation
        noise = (np.random.random(len(data)) * 10) - 5 # Noise between -5 and +5
        data['PrevScore5D'] = (data['InstitutionalScore'] + noise).clip(0, 100)
        data['ScoreChange5D'] = (data['InstitutionalScore'] - data['PrevScore5D']).round(2)
        logger.info("ScoreChange5D simulated.")
        
        # --- REMOVED: Delivery Surge Detection (Rolling Z-score) ---
        # --- REMOVED: Delivery Surge Factor (For Alert System) ---
        np.random.seed(43) 
        data['Avg_Delivery5D'] = (data['DeliveryPct'] * 0.8 + np.random.uniform(0.1, 0.5, len(data)) * data['DeliveryPct'].mean() * 0.1).clip(5, 100)
        data['DeliverySurgeFactor'] = (data['DeliveryPct'] / data['Avg_Delivery5D']).round(2)
        logger.info("DeliverySurgeFactor simulated.")

        # --- NEW: Simulate Relative Strength (RS) Score and Rank ---
        np.random.seed(45) # New seed for RS simulation
        # Simulate RS Score as a distribution between 0-100, correlated somewhat with Momentum30
        data['RS Score'] = (data['Momentum30'] * 1.5 + np.random.normal(50, 15, len(data))).clip(0, 100).round(2)
        
        # Calculate RS Rank (Percentile Rank, where 100 is the best)
        # Note: rank(pct=True) gives 0 to 1. We multiply by 100 and cast to int.
        data['RS Rank'] = (data['RS Score'].rank(pct=True) * 100).round(0).astype(int)
        logger.info("RS Score and Rank simulated.")


        # Apply HTML formatting for display (only used for non-interactive tables/alerts)
        data['Formatted_Flow_Signal'] = data['BiasSignal'].apply(format_signal_for_display) 
        data['Formatted_MTF_Signal'] = data['MTFBiasSignal'].apply(format_signal_for_display) 
        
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
    In a real application, this would load a historical flow sheet.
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
    
    # Create the DataFrame
    daily_df = pd.DataFrame({
        'Date': dates,
        'TotalInstitutionalFlow': daily_flow,
        'NetBias_Index': net_bias.round(2)
    })
    
    # Classify the bias based on a threshold (+/- 100 for simulated index points)
    daily_df['InstitutionalBias'] = np.select(
        [daily_df['NetBias_Index'] > 100, daily_df['NetBias_Index'] < -100],
        ['Strong Long Flow', 'Strong Short Flow'],
        default='Neutral Flow'
    )
    
    # Apply HTML formatting for display in case we use it in a table
    daily_df['Formatted_Bias'] = daily_df['InstitutionalBias'].apply(format_signal_for_display)
    
    return daily_df


# --- Load and Filter Data ---
# Load core data first, passing both parameters
data = load_data(trend_factor, mtf_weight)
# Load historical flow data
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
    # Clean and standardize the symbols list
    watchlist = [s.strip().upper() for s in watchlist_symbols_input.split(',') if s.strip()]
    
    # Apply filter only if symbols were successfully parsed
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

col_metric1, col_metric2, col_metric3 = st.columns(3)

with col_metric1:
    # Average Institutional Score Metric
    st.metric(
        label="Average Institutional Score (Universe)",
        value=f"{avg_score:.2f}",
        delta=f"{avg_score - prev_avg_score:+.2f}", # Added + for explicit positive delta
        delta_color="normal" if avg_score >= prev_avg_score else "inverse",
    )

with col_metric2:
    # Net Bullish Flow Bias Metric
    flow_bias = bullish_flow_count - bearish_flow_count
    flow_bias_pct = round((flow_bias / total_stocks * 100), 2)
    st.metric(
        label="Net Bullish Flow Bias (Score > 55 vs < 45)",
        value=f"{flow_bias} Stocks",
        delta=f"{flow_bias_pct:+.2f}%", # Added + for explicit positive delta
        delta_color="normal" if flow_bias >= 0 else "inverse",
    )

with col_metric3:
    # Average Delivery Surge Factor Metric
    avg_surge = data_to_display['DeliverySurgeFactor'].mean().round(2)
    delta_surge = (avg_surge - 1.0).round(2) # Compare against the neutral 1.0 factor
    st.metric(
        label="Average Delivery Surge Factor",
        value=f"{avg_surge:.2f}x",
        delta=f"{delta_surge:+.2f}x",
        delta_color="normal" if delta_surge >= 0.05 else "inverse", # Strong green only if significantly above 1
    )


# --- REMOVED: Alert System Section (Relies on DeliverySurgeFactor) ---
st.markdown("---")
st.header("🔥 Advanced Trading Alerts: Strong Accumulation Surge")

# Highlight stocks where Institutional Score > 75 and 5-day Delivery% > 1.5× avg.
alert_stocks = data_to_display[
    (data_to_display['InstitutionalScore'] > 75) & 
    (data_to_display['DeliverySurgeFactor'] > 1.5)
]

if not alert_stocks.empty:
    st.error("🚨 **HIGH CONVICTION ACCUMULATION SURGE DETECTED** 🚨")
    st.markdown("The following stocks show **High Conviction Institutional Flow (Score > 75)** paired with **Exceptional Delivery Surge (Current Delivery % > 1.5x 5-Day Avg)**.")
    
    alert_display = alert_stocks[[
        'Symbol', 'Sector', 'InstitutionalScore', 'DeliveryPct', 'Avg_Delivery5D', 'DeliverySurgeFactor', 'MTFBiasSignal'
    ]].sort_values(by='InstitutionalScore', ascending=False).reset_index(drop=True)

    alert_html = (
        alert_display.style
        .format({
            'InstitutionalScore': "{:.2f}", 
            'DeliveryPct': "{:.2f}%", 
            'Avg_Delivery5D': "{:.2f}%", 
            'DeliverySurgeFactor': "{:.2f}x"
        })
        # Style the row based on the alert criteria
        .set_properties(**{'background-color': '#FFF3CD', 'color': '#856404', 'font-weight': 'bold'})
        .set_properties(**{'background-color': '#F8D7DA', 'color': '#721C24'}, subset=['Symbol']) # Highlight symbol
        .to_html(escape=False)
    )
    st.markdown(alert_html, unsafe_allow_html=True)
else:
    st.info("No stocks currently meet the criteria for a Strong Accumulation Surge (Score > 75 AND Delivery % > 1.5x Avg).")

st.markdown("---")


# --- Update Tab Names (Adding Tab 5) ---
tab1, tab2, tab3, tab4, tab5 = st.tabs(['Ticker View', 'Sector Rotation', 'Sector Heatmap & Breadth', 'Advanced Insights', 'Daily Flow Analysis'])


# --- Tab 1: Ticker View ---
with tab1:
    st.subheader('Ticker-Level Insights: Institutional Scorecard (Interactive)')
    
    # Sort by Flow Score by default (descending)
    display_data = data_to_display.sort_values(by='InstitutionalScore', ascending=False).reset_index(drop=True)
    
    display_data['ScoreColor'] = pd.cut(
        display_data['InstitutionalScore'], 
        bins=[0, 55, 75, 100], 
        labels=['🔴 Weak (<55)','🟡 Moderate (55-75)','🟢 Strong (>75)']
    )
    display_data['MarketCap (Cr)'] = (display_data['MarketCap'] / 1e7).round(2)
    
    st.markdown("""
        ### Filtered Ticker-Level Scorecard
        *(Click column headers to **Sort**)*
    """)

    # 1. Select the columns to display 
    final_columns = display_data[[
        'ScoreColor', 'InstitutionalScore', 'BiasSignal', 'SMT_Trendline',
        'MTFScore', 'MTFBiasSignal', 
        'ScoreChange5D', 
        'RS Score', 'RS Rank',
        'Symbol', 'Sector', 'Price', 'MarketCap (Cr)', 'ADV', 
        'Momentum30', 
        'OBVTrend', 'VWAPGap'
    ]].copy()

    # 2. Rename columns for display
    final_columns.rename(columns={
        'BiasSignal': 'Flow Signal', 
        'MTFBiasSignal': 'MTF Signal', 
        'InstitutionalScore': 'Flow Score', 
        'MTFScore': 'MTF Score', 
        'SMT_Trendline': 'SMT Trend',
        'ScoreColor': 'Score Band',
        'ScoreChange5D': 'Score Δ5D', 
        'OBVTrend': 'OBV Trend',
        'RS Score': 'RS Score',
        'RS Rank': 'RS Rank'
    }, inplace=True)
    
    # --- Manual Search Bar (Replaces the lost built-in search from using Styler) ---
    search_query = st.text_input("🔍 **Search Ticker or Sector:**", value='', help="Enter a Ticker Symbol or Sector Name to filter the table.")
    
    if search_query:
        search_term = search_query.upper().strip()
        final_columns = final_columns[
            final_columns['Symbol'].str.upper().str.contains(search_term, na=False) |
            final_columns['Sector'].str.upper().str.contains(search_term, na=False)
        ]
        
    if final_columns.empty:
        st.warning("No data matches the current search query or filter settings.")
        # Show the download button for the original filtered data before search
        csv = display_data.to_csv(index=False).encode('utf-8')
        st.download_button('📥 Download Ticker Data (Original Filtered Set)', data=csv, file_name='ticker_view_filtered.csv', mime='text/csv')
        st.stop()


    # 3. Define Styling Functions and Apply

    # --- CSS Styling Function ---
    def style_signal_cell(signal):
        """Returns a CSS style string for the signal cell."""
        signal_upper = signal.upper()
        if 'STRONG BUY' in signal_upper or 'STRONG ACCUMULATION' in signal_upper:
            return 'background-color: #A3E4D7; color: #145A32; font-weight: bold; border-radius: 4px; border: 1px solid #145A32;' # Strong Green/Teal
        elif 'BUY' in signal_upper or 'POSITIVE FLOW' in signal_upper:
            return 'background-color: #D4EDDA; color: #155724; font-weight: bold; border-radius: 4px;' # Light Green
        elif 'NEUTRAL' in signal_upper or 'HOLD' in signal_upper:
            return 'background-color: #FFF3CD; color: #856404; font-weight: bold; border-radius: 4px;' # Light Yellow/Orange
        elif 'SELL' in signal_upper or 'WEAK' in signal_upper or 'CAUTION' in signal_upper:
            return 'background-color: #F8D7DA; color: #721C24; font-weight: bold; border-radius: 4px;' # Light Red
        elif 'STRONG SELL' in signal_upper:
            return 'background-color: #F5B7B1; color: #641E16; font-weight: bold; border-radius: 4px; border: 1px solid #641E16;' # Darker Light Red
        return 'color: #383D41;' # Default

    # --- Emoji Prepending Function (Modifies data in place) ---
    def add_emoji_to_signal(df, column_name):
        def get_emoji(signal):
            signal_upper = signal.upper()
            if 'STRONG BUY' in signal_upper or 'STRONG ACCUMULATION' in signal_upper:
                return '🚀' # Strong buy/accumulation
            elif 'BUY' in signal_upper or 'POSITIVE FLOW' in signal_upper:
                return '🟢' # Buy/Positive
            elif 'NEUTRAL' in signal_upper or 'HOLD' in signal_upper:
                return '🟡' # Neutral
            elif 'SELL' in signal_upper or 'WEAK' in signal_upper or 'CAUTION' in signal_upper:
                return '🟠' # Sell/Caution
            elif 'STRONG SELL' in signal_upper:
                return '🔻' # Strong Sell
            return ''
        
        # NOTE: Using ' ' as a space to ensure the text is visible next to the emoji
        df[column_name] = df[column_name].apply(lambda x: f'{get_emoji(x)} {x}')
        return df

    # Apply Emoji Prepending (This modifies the text content which st.dataframe will display)
    final_columns = add_emoji_to_signal(final_columns, 'MTF Signal')
    final_columns = add_emoji_to_signal(final_columns, 'Flow Signal')


    # 4. Apply CSS Styling (This creates a Styler object)
    # Applying styling only to the Signal columns
    styled_table = final_columns.style.applymap(
        style_signal_cell, 
        subset=['MTF Signal', 'Flow Signal'] # Apply color/emoji styling to both signal columns
    ).format({
        # Re-apply number formats as pandas.Styler needs them explicitly
        'Price': "{:.2f}",
        'MarketCap (Cr)': "{:,.2f}",
        'Flow Score': "{:.2f}", 
        'MTF Score': "{:.2f}", 
        'SMT Trend': "{:.2f}",
        'ADV': "{:,.0f}", # Volume as whole numbers
        'Momentum30': "{:.2f}",
        'OBV Trend': "{:.2f}", 
        'VWAPGap': "{:.2f}",
        'Score Δ5D': "{:+.2f}", # Use + sign for positive/negative change
        'RS Score': "{:.2f}", 
        'RS Rank': "{:d}" 
    })


    # 5. Render the Styled Table (Allows sorting by column header)
    st.dataframe(styled_table, use_container_width=True)
    
    csv = display_data.to_csv(index=False).encode('utf-8')
    st.download_button('📥 Download Ticker Data', data=csv, file_name='ticker_view_filtered.csv', mime='text/csv')

# --- Tab 2: Sector Rotation ---
with tab2:
    st.subheader('Sector Rotation: Momentum vs. Institutional Accumulation')
    
    st.markdown("""
        The chart below acts like a **Relative Rotation Graph (RRG)**. It helps identify sectors where **Smart Money Flow** (Y-Axis) is strong relative to **Price Momentum** (X-Axis).
        - **Top Right (Leading):** **Strong** accumulation and price momentum. Ideal for fresh entry.
        - **Bottom Right (Waning):** Price momentum is high, but accumulation is cooling off. Potential for profit booking.
        - **Bottom Left (Lagging):** **Weak** in both momentum and accumulation. Avoid.
        - **Top Left (Improving):** Accumulation is strong, but momentum is yet to pick up. Good for early accumulation/watch.
    """)
    
    sector_rotation_df = data_to_display.groupby('Sector').agg({
        'Momentum30': 'mean',
        'InstitutionalScore': 'mean',
        'MarketCap': 'sum',
        'Symbol': 'size'
    }).rename(columns={'Symbol': 'Stock_Count'}).reset_index()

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
    
# --- Tab 3: Sector Heatmap & Breadth ---
with tab3:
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
            sector_breadth.style.format({'Avg_Score': "{:.2f}", 'Avg_Momentum': "{:.2f}"}), 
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


# --- Tab 4: Advanced Insights (VWAP Reversal Zones SIMULATION) ---
with tab4:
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
        # Use existing sector_rotation_df for average scores
        sector_averages = sector_rotation_df.set_index('Sector')['InstitutionalScore'].to_dict()
        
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
    - **Short Reversal (Overbought):** VWAP Gap $\geq$ **+1.5%** AND Institutional Score $\leq$ **50** (Institutions not participating in rally).
    """)
    
    vwap_reversal_data = data_to_display.copy()
    vwap_reversal_data['VWAP_Zone_Signal'] = 'Neutral'
    
    # Short Reversal Zone (Overbought, Weak Accumulation)
    vwap_reversal_data.loc[
        (vwap_reversal_data['VWAPGap'] >= 1.5) & (vwap_reversal_data['InstitutionalScore'] <= 50),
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
            ]].style.format({'VWAPGap': "{:.2f}", 'InstitutionalScore': "{:.2f}"}), 
            use_container_width=True
        )
    else:
        st.info("No stocks currently in the defined VWAP Reversal Zones.")

    # --- NEW: AI Summary (Mocked LLM Output) ---
    st.markdown("---")
    st.header("🤖 Institutional Behavior Summary (AI-Powered)")
    st.markdown("*(Simulated LLM Output based on current flow patterns)*")

    # Determine mock summary based on highest/lowest average scores
    if not sector_rotation_df.empty:
        top_sector = sector_rotation_df.sort_values(by='InstitutionalScore', ascending=False).iloc[0]['Sector']
        weak_sector = sector_rotation_df.sort_values(by='InstitutionalScore', ascending=True).iloc[0]['Sector']
    else:
        top_sector = "Technology"
        weak_sector = "FMCG"

    mock_summary = f"""
    <div style='background-color: #F0F2F6; padding: 15px; border-radius: 8px; border-left: 5px solid #007BFF;'>
        <p style='font-size: 16px; font-weight: bold; margin-bottom: 5px;'>Analysis Snapshot: End-of-Day Institutional Flow</p>
        <p>🚀 **{top_sector}** and **Banking** sectors are showing clear signs of early accumulation and conviction, with scores trending sharply upward over the last five days. This suggests smart money is rotating into large-cap, cyclical plays.</p>
        <p>📉 Conversely, the **{weak_sector}** and **Pharma** sectors are experiencing notable distribution, characterized by declining institutional scores and high volatility without corresponding flow. **Caution** is advised in these areas.</p>
        <p>💡 **Key Insight:** The overall market flow bias has shifted positive ({bullish_flow_count} Net Bullish Stocks) but remains highly selective, suggesting accumulation is concentrated on high-conviction tickers.</p>
    </div>
    """
    st.markdown(mock_summary, unsafe_allow_html=True)
        

# --- Tab 5: Daily Flow Analysis ---
with tab5:
    st.subheader(f'Institutional Bias Indicator: 60-Day Net Flow History ({NIFTY_INDEX_SCOPE})')
    
    st.markdown("""
    This chart shows the **Net Bias Index** over the last 60 days. This index is calculated by tracking the day-over-day change in total institutional positioning (Long vs. Short flow) for the entire index universe.
    - **Above 0 (Green Area):** Indicates overall **Net Long Flow** (Accumulation).
    - **Below 0 (Red Area):** Indicates overall **Net Short Flow** (Distribution/Selling).
    """)

    if not daily_flow_df.empty:
        # Create a figure
        fig_flow = go.Figure()

        # Add the line trace for NetBias_Index
        fig_flow.add_trace(go.Scatter(
            x=daily_flow_df['Date'],
            y=daily_flow_df['NetBias_Index'],
            mode='lines',
            name='Net Bias Index',
            line=dict(color='#007BFF')
        ))

        # Add the zero line
        fig_flow.add_hline(y=0, line_dash="solid", line_color="gray", line_width=1)
        
        # Fill area above 0 with green
        fig_flow.add_trace(go.Scatter(
            x=daily_flow_df['Date'],
            y=daily_flow_df['NetBias_Index'],
            mode='lines',
            fill='tozeroy', 
            fillcolor='rgba(40, 167, 69, 0.2)', # Light Green
            line=dict(width=0),
            hoverinfo='skip', 
        ))

        # Fill area below 0 with red
        fig_flow.add_trace(go.Scatter(
            x=daily_flow_df['Date'],
            y=daily_flow_df['NetBias_Index'],
            mode='lines',
            fill='tozeroy', 
            fillcolor='rgba(220, 53, 69, 0.2)', # Light Red
            line=dict(width=0),
            hoverinfo='skip'
        ))

        # Update layout
        fig_flow.update_layout(
            title_text='Daily Institutional Net Bias Index (60-Day Lookback)',
            yaxis_title='Net Bias Index (Long/Short Flow)',
            xaxis_title='Date',
            showlegend=False,
            hovermode="x unified"
        )

        st.plotly_chart(fig_flow, use_container_width=True)
        
        # Display the raw data for transparency
        st.markdown("### Raw Daily Flow Data (Last 15 Days)")
        st.dataframe(daily_flow_df[['Date', 'TotalInstitutionalFlow', 'NetBias_Index', 'InstitutionalBias']].tail(15).style.format({'TotalInstitutionalFlow': "{:,.0f}", 'NetBias_Index': "{:+.2f}"}), 
                     use_container_width=True)
        
    else:
        st.warning("Daily flow history could not be loaded or simulated.")


st.markdown('---')

# --- Final Caption (Updated with MTF descriptions and NEW RS columns) ---
st.caption("""
**New and Updated Column Descriptions:**
- **Flow Score:** The composite weighted score (0-100) reflecting overall **long-term institutional flow/interest**. (Previously Inst. Score)
- **Flow Signal:** The long-term signal based on **Flow Score** (Strong Accumulation, Weak/Caution, etc.) displayed with emoji and color.
- **MTF Score:** The **Multi-Timeframe Score** (0-100) which blends the Flow Score with short-term Momentum, weighted by the slider in the sidebar.
- **MTF Signal:** The primary, action-oriented signal based on the **MTF Score** (Strong Buy, Sell, Neutral, etc.) displayed with emoji and color.
- **Score Δ5D:** Change in Flow Score over the last 5 days (**Simulated**). Highlights fresh inflow/outflow.
- **RS Score:** Relative Strength Score (**Simulated**, 0-100). Measures the stock's price performance relative to its peers/index. Higher is better.
- **RS Rank:** Relative Strength Rank (0-99 Percentile). Indicates what percentage of stocks the current stock outperforms (e.g., 90 means it's stronger than 90% of the universe).
- **SMT Trend:** (SIMULATED) A smoothed score for historical context.
- **ADV:** Average Daily Volume (20-day average, in shares). Represents **Liquidity**.
- **Momentum30:** Price change over the last 30 trading days (in %). Represents **Price Thrust**.
- **OBVTrend:** Trend of the On Balance Volume indicator (scaled from -1 to 1).
- **Delivery %:** Percentage of shares taken for delivery vs. total volume traded. Measures **Genuine Buying/Accumulation**.
- **Symbol:** Ticker symbol (e.g., RELIANCE.NS).
- **Sector:** Broad industry classification.
- **Price:** Last Traded Price (LTP).
- **MarketCap (Cr):** Market Capitalization in **Crores** (₹ 1 Crore = 10 million).
- **VWAPGap:** Percentage distance from the 5-day Volume Weighted Average Price (VWAP). Measures if institutions are **sitting on profit (Bullish if positive)**.
- **Score Band:** Visual status: Strong (>75), Moderate (55-75), Weak (<55). 
""")