# src/sector_aggregator.py - Final Updated Version with FutureWarning Fix

import pandas as pd
import yfinance as yf
import numpy as np
import os
import time 
# Removed unused import: random
from src.utils.data_processing import fetch_oi_data, fetch_delivery_data, calculate_vwap_gap
from config.config import INDICES_MAP, FILE_PATHS 


# --- Configuration & File Paths (NOW DYNAMIC) ---
SECTOR_DATA_DIR = FILE_PATHS['SECTOR_DATA_DIR']
EXPORT_DATA_DIR = FILE_PATHS['EXPORT_DATA_DIR']


# --- HELPER FUNCTION: CALCULATE MOVING AVERAGES ---
def calculate_moving_averages(historical_prices):
    """
    Calculates the 20-day, 50-day, and 200-day Simple Moving Averages (SMAs).
    Assumes 'Close' column is available in the DataFrame.
    """
    if historical_prices is None or historical_prices.empty or len(historical_prices) < 200:
        return np.nan, np.nan, np.nan

    # FIX: Use rolling().mean().iloc[-1] for true SMA value on the last day
    ma_20 = historical_prices['Close'].rolling(window=20).mean().iloc[-1]
    ma_50 = historical_prices['Close'].rolling(window=50).mean().iloc[-1]
    ma_200 = historical_prices['Close'].rolling(window=200).mean().iloc[-1]
    
    return ma_20, ma_50, ma_200    
# --- END MA HELPER FUNCTION ---


# --- HELPER FUNCTION: CALCULATE PRICE LEVELS (ATR, S/R, Target) ---
def calculate_price_levels(historical_prices):
    """
    Calculates 14-day ATR, S1, R1, and simple Target 1 based on 1x and 2x ATR distance.
    Requires 'High', 'Low', and 'Close' columns.
    """
    # Requires at least 14 days for ATR calculation
    if historical_prices is None or historical_prices.empty or len(historical_prices) < 14:
        return np.nan, np.nan, np.nan, np.nan

    # Use recent data for reactivity, ensure 'High', 'Low', 'Close' exist
    df = historical_prices.tail(30).copy() 
    if not all(col in df.columns for col in ['High', 'Low', 'Close']):
        return np.nan, np.nan, np.nan, np.nan

    # --- 1. Calculate True Range (TR) ---
    df['PrevClose'] = df['Close'].shift(1)
    df['TR1'] = df['High'] - df['Low']
    df['TR2'] = abs(df['High'] - df['PrevClose'])
    df['TR3'] = abs(df['Low'] - df['PrevClose'])
    df['TR'] = df[['TR1', 'TR2', 'TR3']].max(axis=1)

    # --- 2. Calculate ATR (Exponential Moving Average of TR) ---
    df['ATR'] = df['TR'].ewm(span=14, adjust=False).mean()
    atr_value = df['ATR'].iloc[-1]
    
    # --- 3. Calculate Levels based on ATR ---
    current_price = df['Close'].iloc[-1]
    
    R1 = current_price + (1.0 * atr_value)
    S1 = current_price - (1.0 * atr_value)
    T1 = current_price + (2.0 * atr_value)
    
    return atr_value, S1, R1, T1
# --- END PRICE LEVELS HELPER FUNCTION ---


def load_symbols(scope):
    """
    Loads symbols from the specific file defined in config.py based on the scope.
    """
    scope_key = str(scope)
    
    if scope_key not in INDICES_MAP:
        print(f"ERROR: Scope '{scope_key}' not defined in config/config.py. Cannot load tickers.")
        return []
    
    input_file_path = INDICES_MAP[scope_key]['input_filename']
    
    if not os.path.exists(input_file_path):
        print(f"ERROR: Ticker file not found at {input_file_path}.")
        return []
        
    try:
        df = pd.read_csv(input_file_path)
        
        symbol_column = None
        for col in ['Symbol', 'SYMBOL', 'symbol']:
            if col in df.columns:
                symbol_column = col
                break
        
        if symbol_column is None:
            print("ERROR: Could not find 'Symbol' column in the ticker file. Using first column (unreliable).")
            symbol_column = df.columns[0]

        symbols = df[symbol_column].astype(str).str.strip().tolist()
        
        sanitized_symbols = []
        for s in symbols:
            s_clean = s.strip()
            
            if len(s_clean) > 1 and s_clean.upper() != 'SYMBOL':
                sanitized_symbols.append(s_clean)
        
        return sanitized_symbols
        
    except Exception as e:
        print(f"ERROR: Failed to read tickers from {input_file_path}. {e}")
        return []


def ensure_sector_data(scope=None, output_path=None):
    """
    Fetches data, aggregates metrics for individual stocks, calculates sector averages,
    and saves the sector summary to the data/sectors folder.
    """
        
    # 1. Load Symbols dynamically based on scope
    SYMBOLS = load_symbols(scope)
    if not SYMBOLS:
        print("FATAL ERROR: No symbols loaded. Aborting data aggregation.")
        return pd.DataFrame(), pd.DataFrame() 
        
    SYMBOLS_NS = [s + '.NS' if not s.endswith('.NS') else s for s in SYMBOLS]
    
    print(f"Fetching historical data ({len(SYMBOLS_NS)} tickers) via yfinance...")

    # 2. Fetch Historical Price Data (1 year period for MA_200)
    hist_data = yf.download(SYMBOLS_NS, period='1y', progress=False)

    aggregated_data = []

    print("\nFetching remaining metrics and Ticker Info...")
    
    # 3. Loop through symbols
    for symbol in SYMBOLS:
        
        # Default values for aggregation
        current_price = np.nan
        market_cap = np.nan
        adv = np.nan
        momentum_30 = np.nan
        obv_trend = np.nan
        latest_oi_change = np.nan
        latest_delivery_pct = np.nan
        vwap_gap = np.nan
        sector = 'Unknown'
        
        # DEFAULTS FOR MA/ATR/LEVELS (NEW)
        ma_20 = np.nan
        ma_50 = np.nan
        ma_200 = np.nan
        atr_value = np.nan
        s1 = np.nan
        r1 = np.nan
        t1 = np.nan
        
        try:
            yf_symbol = symbol + '.NS' if not symbol.endswith('.NS') else symbol
            
            # --- YF Ticker Object for fundamental data & Sector ---
            ticker = yf.Ticker(yf_symbol)
            info = ticker.info 
            
            # --- DYNAMIC SECTOR FETCH ---
            sector = info.get('sector', 'Unknown')

            # --- Fetch OI/Delivery (Still returns np.nan from placeholder) ---
            latest_oi_change = fetch_oi_data(symbol)
            latest_delivery_pct = fetch_delivery_data(symbol)
            
            # --- Extract Basic Data ---
            current_price = info.get('regularMarketPrice', np.nan)
            market_cap = info.get('marketCap', np.nan)
            
            # --- Prepare Historical Prices ---
            symbol_prices = pd.DataFrame()
            if yf_symbol in hist_data.columns.get_level_values(1):
                symbol_prices = hist_data.loc[:, pd.IndexSlice[:, yf_symbol]].droplevel(1, axis=1)
                symbol_prices = symbol_prices.dropna(subset=['Close', 'Volume'])
            
            # --- Calculate VWAP Gap ---
            vwap_gap = calculate_vwap_gap(symbol_prices)
            
            # --- Calculate Moving Averages ---
            ma_20, ma_50, ma_200 = calculate_moving_averages(symbol_prices)
            
            # --- Calculate Price Levels (ATR, S/R, Target) ---
            atr_value, s1, r1, t1 = calculate_price_levels(symbol_prices)

            # --- Calculate ADV (Average Daily Volume) ---
            adv = symbol_prices['Volume'].mean() if not symbol_prices.empty and 'Volume' in symbol_prices.columns else np.nan

            # --- Calculate Momentum30 (30-day Price Change) ---
            momentum_30 = np.nan
            if not symbol_prices.empty and len(symbol_prices) >= 30:
                start_price = symbol_prices['Close'].iloc[-30]
                if start_price > 0 and current_price > 0:
                    momentum_30 = ((current_price / start_price) - 1) * 100
            
            # --- Calculate OBV Trend (Slope over 3 months) ---
            obv_trend = np.nan
            if not symbol_prices.empty:
                symbol_prices['OBV'] = (np.sign(symbol_prices['Close'].diff()) * symbol_prices['Volume']).fillna(0).cumsum()
                # Calculate simple linear regression slope for the last 60 days
                obv_series = symbol_prices['OBV'].tail(60).reset_index(drop=True)
                
                # FIX: Replace deprecated fillna(method='...') with .ffill() and .bfill()
                obv_series = obv_series.ffill().bfill()
                
                if len(obv_series) >= 2:
                    X = np.arange(len(obv_series))
                    y = obv_series.values
                    
                    if np.std(y) > 0:
                        slope = (np.cov(X, y)[0, 1]) / (np.var(X))
                        obv_trend = np.clip(slope / 1e6, -5.0, 5.0) 

            # --- Aggregate Result ---
            aggregated_data.append({
                'Symbol': symbol,
                'Sector': sector,
                'Price': current_price,
                'MarketCap': market_cap,
                'ADV': adv,
                'Momentum30': momentum_30,
                'OBVTrend': obv_trend,
                'OIChangePct': latest_oi_change,
                'DeliveryPct': latest_delivery_pct,
                'VWAPGap': vwap_gap,
                'MA_20': ma_20,
                'MA_50': ma_50,
                'MA_200': ma_200,
                'ATR': atr_value,
                'S1': s1,
                'R1': r1,
                'Target1': t1,
            })
            
            print(f"  -> Processed {symbol} ({sector})")
            
            time.sleep(0.5) # API Rate Limit protection

        except Exception as e:
            print(f"  -> ERROR processing {symbol}: {e}")
            continue

    individual_df = pd.DataFrame(aggregated_data)
    
    if individual_df.empty:
        print("Aggregation resulted in an empty DataFrame.")
        return pd.DataFrame(), pd.DataFrame()
        
    # ... (Rest of sector aggregation logic remains unchanged) ...
    # Placeholder logic for Sector Score calculation:
    sector_df = individual_df.groupby('Sector').agg(
        TotalSymbols=('Symbol', 'size'),
        AvgMomentum30=('Momentum30', 'mean'),
        TotalMarketCap=('MarketCap', 'sum'),
        Placeholder_Inst_Score=('Momentum30', 'mean'),
        Placeholder_MTF_Score=('Momentum30', 'mean'),
    ).reset_index()

    sector_df.rename(columns={
        'AvgMomentum30': 'Avg Momentum30 %',
        'TotalSymbols': 'Stock Count',
        'TotalMarketCap': 'Total Mkt Cap',
        'Placeholder_Inst_Score': 'Avg Institutional Score',
        'Placeholder_MTF_Score': 'Avg MTF Score',
    }, inplace=True)
    
    sector_df['Inst Score Rank'] = sector_df['Avg Institutional Score'].rank(ascending=False).astype(int)
    sector_df['MTF Score Rank'] = sector_df['Avg MTF Score'].rank(ascending=False).astype(int)

    def generate_sector_signal(avg_momentum):
        if avg_momentum >= 5:
            return 'Strong Long Flow'
        elif avg_momentum >= 0:
            return 'Neutral Flow'
        else:
            return 'Strong Short Flow'
            
    sector_df['Sector Flow Signal'] = sector_df['Avg Momentum30 %'].apply(generate_sector_signal)
    
    print(f"\nIndividual Stock Data Aggregated: {len(individual_df)} rows.")
    print(f"Sector Summary Aggregated: {len(sector_df)} sectors.")

    # 7. Save the Sector Summary
    scope_str = str(scope).lower().replace(' ', '_') if scope else 'all'
    sector_export_filename = os.path.join(SECTOR_DATA_DIR, f"nifty{scope_str}_sectors.csv")
    sector_df.to_csv(sector_export_filename, index=False)
    print(f"Sector Summary successfully archived to: {sector_export_filename}")


    # 8. Handle Exporting the Aggregated Report
    if output_path:
        print(f"\n--- Generating Full Aggregated Report to: {output_path} ---")
        
        with pd.ExcelWriter(output_path, engine='xlsxwriter') as writer:
            individual_df.to_excel(writer, sheet_name='Individual_Stocks', index=False)
            sector_df.to_excel(writer, sheet_name='Sector_Summary', index=False)
        print("Export complete (Individual_Stocks and Sector_Summary sheets created).")
    
    return individual_df, sector_df


if __name__ == '__main__':
    # Ensure all data directories exist
    os.makedirs(FILE_PATHS['SECTOR_DATA_DIR'], exist_ok=True)
    os.makedirs(FILE_PATHS['EXPORT_DATA_DIR'], exist_ok=True)
    
    # Example call for local execution 
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    export_filename = os.path.join(EXPORT_DATA_DIR, f"nifty50_INSTITUTIONAL_REPORT_{timestamp}.xlsx")
    
    individual_results, sector_results = ensure_sector_data(scope=50, output_path=export_filename) 
    
    print("\n--- Aggregation Summary...")