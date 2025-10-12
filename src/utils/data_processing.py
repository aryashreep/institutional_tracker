# src/utils/data_processing.py
import pandas as pd
import numpy as np
from nsepython import equity_history # Kept in case original intent was to re-implement

# --- Removed unused imports: os, datetime, time, FILE_PATHS from config.config ---

# -----------------------------------------------------------
# Functions related to OI and Delivery are REMOVED (returns np.nan)
# -----------------------------------------------------------

def fetch_delivery_data(symbol):
    """Placeholder for removed functionality."""
    return np.nan

def fetch_oi_data(symbol):
    """Placeholder for removed functionality."""
    return np.nan

# --- VWAP Function (Unchanged, relies on YFinance data) ---
def calculate_vwap_gap(historical_prices):
    """
    Calculates the Volume Weighted Average Price (VWAP) gap for the last 5 days.
    """
    if historical_prices is None or historical_prices.empty or len(historical_prices) < 5:
        return np.nan

    df = historical_prices.tail(5).copy()
    
    if 'Close' not in df.columns or 'Volume' not in df.columns:
        print("Warning: VWAP calculation missing 'Close' or 'Volume' column.")
        return np.nan
        
    df['PV'] = df['Close'] * df['Volume']
    
    total_volume = df['Volume'].sum()
    if total_volume == 0:
        return np.nan
        
    vwap = df['PV'].sum() / total_volume
    
    # Calculate the percentage gap between the last closing price and the VWAP
    last_close = df['Close'].iloc[-1]
    vwap_gap_pct = ((last_close - vwap) / vwap) * 100
    
    return vwap_gap_pct