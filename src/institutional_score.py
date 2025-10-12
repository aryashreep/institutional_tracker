# src/institutional_score.py
import pandas as pd
import numpy as np

def normalize_to_100(series, min_val, max_val):
    """Min-Max normalizes a series to a 0-100 range based on defined boundaries. 
    Returns NaN for NaN input."""
    series = series.clip(lower=min_val, upper=max_val)
    if max_val == min_val:
        return pd.Series(50.0, index=series.index)
        
    normalized = 100 * (series - min_val) / (max_val - min_val)
    return normalized.clip(0, 100)

def generate_bias_signal(score):
    """
    Generates the long-term sentiment signal based on the Institutional Score (Flow).
    """
    if score >= 80:
        return 'Strong Accumulation' 
    elif score >= 60:
        return 'Neutral / Positive Flow' 
    elif score < 60:
        return 'Weak / Caution' 
    return 'Data Inadequate'

def generate_mtf_bias_signal(score):
    """
    Generates a clear Multi-Timeframe (MTF) sentiment signal based on the blended score.
    """
    if score >= 80:
        return 'Strong Buy'
    elif score >= 65:
        return 'Buy'
    elif score <= 20:
        return 'Strong Sell'
    elif score <= 35:
        return 'Sell'
    else:
        return 'Neutral'

def compute_institutional_score(df, mtf_weight=0.25):
    """
    Computes the Institutional Score (0-100) and the Multi-Timeframe Score (MTF)
    by blending the Inst. Score with normalized 30-day momentum.
    """
    
    # --- 1. Normalization (Scaling inputs to a 0-100 score) ---
    df['N_Momentum'] = normalize_to_100(df['Momentum30'], -10, 20)
    
    # **FIXED:** Adjusted OBVTrend normalization range to -5.0 to 5.0 for better score distribution
    df['N_OBV'] = normalize_to_100(df['OBVTrend'], -5.0, 5.0) 
    
    # VWAPGap: Scoring higher when close to zero. Max allowed gap for full score reduction is 2%
    df['N_VWAP'] = 100 * (1 - (np.abs(df['VWAPGap']) / 2).clip(0, 1))

    # Delivery & OI 
    df['N_Delivery'] = normalize_to_100(df['DeliveryPct'], 40, 80)
    df['N_OI'] = normalize_to_100(df['OIChangePct'], -10, 20)
    
    # --- 2. Weighted Sum for Institutional Score ---
    weights = {
        'N_OBV': 0.4,       
        'N_VWAP': 0.2,      
        'N_Delivery': 0.2,  
        'N_OI': 0.2         
    }
    
    score_cols = list(weights.keys())
    score_df = df[score_cols].copy() 

    # Calculate the Total available weight for each row
    total_available_weight = pd.Series(0.0, index=df.index)
    
    for col, weight in weights.items():
        total_available_weight += np.where(score_df[col].notna(), weight, 0)
        score_df[col] = score_df[col].fillna(0) * weight

    numerator = score_df.sum(axis=1)
    
    # Calculate the final Institutional Score
    df['InstitutionalScore'] = np.where(
        total_available_weight > 0,
        (numerator / total_available_weight).clip(0, 100).round(4),
        0.0 
    )
    
    # --- 3. Add Institutional Bias Signal ---
    df['BiasSignal'] = df['InstitutionalScore'].apply(generate_bias_signal)
    
    # --- 4. Multi-Timeframe Score Calculation ---
    df['MTFScore'] = (
        df['InstitutionalScore'] * (1 - mtf_weight) + 
        df['N_Momentum'].fillna(50) * mtf_weight 
    ).clip(0, 100).round(4)

    # --- 5. Add MTF Bias Signal ---
    df['MTFBiasSignal'] = df['MTFScore'].apply(generate_mtf_bias_signal)

    # --- CLEANUP: Remove intermediate normalized columns ---
    df.drop(columns=['N_Momentum', 'N_OBV', 'N_VWAP', 'N_Delivery', 'N_OI'], inplace=True, errors='ignore')

    return df