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

# --- Updated Function: generate_bias_signal (for Institutional Score) ---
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

# --- NEW Function: generate_mtf_bias_signal (for Multi-Timeframe Score) ---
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

# --- Updated Function Signature with MTF Weight ---
def compute_institutional_score(df, mtf_weight=0.25):
    """
    Computes the Institutional Score (0-100) based on weighted normalized metrics.
    Also computes the Multi-Timeframe Score (MTF) by blending the Inst. Score 
    with normalized 30-day momentum.
    """
    
    # --- 1. Normalization (Scaling inputs to a 0-100 score) ---
    
    # N_Momentum is the short-term component for the MTF Score
    df['N_Momentum'] = normalize_to_100(df['Momentum30'], -10, 20)
    df['N_OBV'] = normalize_to_100(df['OBVTrend'], -0.5, 0.5)
    
    # VWAPGap: Scoring higher when close to zero, dropping score if gap is large.
    # Max allowed gap for full score reduction is 2%
    df['N_VWAP'] = 100 * (1 - (np.abs(df['VWAPGap']) / 2).clip(0, 1))
    
    # --- 2. Weighted Sum for Institutional Score ---
    
    # Weights for the remaining components (normalized to 1.0)
    weights = {
        'N_Momentum': 0.33,
        'N_OBV': 0.33,
        'N_VWAP': 0.34
    }
    
    # Create DataFrame of normalized scores
    score_df = df[['N_Momentum', 'N_OBV', 'N_VWAP']].copy()
    
    # Calculate the Total available weight for each row
    total_available_weight = pd.Series(0.0, index=df.index)
    
    for col, weight in weights.items():
        # Add the weight only if the normalized score is NOT NaN
        total_available_weight += np.where(score_df[col].notna(), weight, 0)
        
        # Multiply score by its weight, replacing NaN scores with 0 for the numerator sum
        score_df[col] = score_df[col].fillna(0) * weight

    # Calculate the numerator (weighted sum of available scores)
    numerator = score_df.sum(axis=1)
    
    # Calculate the final Institutional Score
    df['InstitutionalScore'] = np.where(
        total_available_weight > 0,
        (numerator / total_available_weight).clip(0, 100).round(4),
        0.0 
    )
    
    # --- 3. Add Institutional Bias Signal ---
    df['BiasSignal'] = df['InstitutionalScore'].apply(generate_bias_signal)
    
    # --- 4. Multi-Timeframe Score Calculation (NEW) ---
    # Blends Institutional Score (Long-term Flow) with N_Momentum (Short-term Technicals)
    df['MTFScore'] = (
        df['InstitutionalScore'] * (1 - mtf_weight) + 
        df['N_Momentum'].fillna(50) * mtf_weight # Use 50 (neutral) if Momentum is missing
    ).clip(0, 100).round(4)

    # --- 5. Add MTF Bias Signal (NEW) ---
    df['MTFBiasSignal'] = df['MTFScore'].apply(generate_mtf_bias_signal)

    # --- 6. Cleanup ---
    df = df.drop(columns=[col for col in df.columns if col.startswith('N_')], errors='ignore')
    
    return df
