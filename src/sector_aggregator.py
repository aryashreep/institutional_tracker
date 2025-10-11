import pandas as pd
import yfinance as yf
import numpy as np
import os
import time 
import random 
# Import updated functions (which now return np.nan)
from src.utils.data_processing import fetch_oi_data, fetch_delivery_data, calculate_vwap_gap
from config.config import INDICES_MAP, FILE_PATHS 


# --- Configuration & File Paths (NOW DYNAMIC) ---
SECTOR_DATA_DIR = FILE_PATHS['SECTOR_DATA_DIR']
EXPORT_DATA_DIR = FILE_PATHS['EXPORT_DATA_DIR']
# OI_DATA_DIR and DELIVERY_DATA_DIR are no longer strictly needed in this file

def load_symbols(scope):
    """
    Loads symbols from the specific file defined in config.py based on the scope.
    (Function body remains unchanged)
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

    # 2. Fetch Historical Price Data (3 months period)
    hist_data = yf.download(SYMBOLS_NS, period='3mo', progress=False)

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
        
        try:
            yf_symbol = symbol + '.NS' if not symbol.endswith('.NS') else symbol
            
            # --- YF Ticker Object for fundamental data & Sector ---
            ticker = yf.Ticker(yf_symbol)
            info = ticker.info 
            
            # --- DYNAMIC SECTOR FETCH ---
            sector = info.get('sector', 'Unknown')

            # --- Fetch OI/Delivery (Now returns np.nan) ---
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
            
            # --- Calculate ADV (Average Daily Volume) ---
            adv = symbol_prices['Volume'].mean() if not symbol_prices.empty and 'Volume' in symbol_prices.columns else np.nan

            # --- Calculate Momentum30 (30-day Price Change) ---
            momentum_30 = np.nan
            if not symbol_prices.empty and len(symbol_prices) >= 30:
                start_price = symbol_prices['Close'].iloc[-30]
                if start_price > 0 and current_price > 0:
                    momentum_30 = ((current_price / start_price) - 1) * 100
            
            # --- Calculate OBVTrend (Placeholder) ---
            # NOTE: If you have an actual OBV calculation function, replace this.
            obv_trend = random.uniform(0.1, 0.9) 

            # 4. Aggregate Results (Individual Stock)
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
                'VWAPGap': vwap_gap
            })

        except Exception as e:
            # On exception, use the already set default/NaN values
            print(f"An unexpected error occurred for {symbol}: {e}")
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
                'VWAPGap': vwap_gap
            })
            
    # 5. Final Individual Stock DataFrame
    individual_df = pd.DataFrame(aggregated_data)
    
    # 6. Calculate Sector-level Aggregation (Note: OI/Delivery means will be np.nan)
    sector_df = individual_df.groupby('Sector').agg({
        'OIChangePct': 'mean',
        'DeliveryPct': 'mean',
        'VWAPGap': 'mean',
        'Momentum30': 'mean',
        'ADV': 'mean',
        'MarketCap': 'sum',
        'Symbol': 'size'
    }).rename(columns={'Symbol': 'Stock_Count'}).reset_index()
    
    # 7. Handle Exporting the Sector Summary to 'data/sectors'
    os.makedirs(SECTOR_DATA_DIR, exist_ok=True)
    scope_str = str(scope) if scope else 'generic'
    sector_export_filename = os.path.join(SECTOR_DATA_DIR, f"nifty{scope_str}_sectors.csv")
    sector_df.to_csv(sector_export_filename, index=False)
    print(f"Sector Summary successfully archived to: {sector_export_filename}")


    # 8. Handle Exporting the Aggregated Report (Main Export)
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
    
    print("\n--- Aggregation Summary (Individual Stocks) ---")
    print(individual_results.head(10))
    
    print("\n--- Sector Summary (Final Output) ---")
    print(sector_results)
    
    print(f"\nSuccessfully processed {len(individual_results)} symbols.")