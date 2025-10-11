# config/config.py
BASE_URL = "https://www1.nseindia.com/content/indices/"
INDICES_MAP = {
    "50": {"input_filename": "data/tickers/ind_nifty50list.csv", "url": BASE_URL + "ind_nifty50list.csv"},
    "100": {"input_filename": "data/tickers/ind_nifty100list.csv", "url": BASE_URL + "ind_nifty100list.csv"},
    "200": {"input_filename": "data/tickers/ind_nifty200list.csv", "url": BASE_URL + "ind_nifty200list.csv"},
    "500": {"input_filename": "data/tickers/ind_nifty500list.csv", "url": BASE_URL + "ind_nifty500list.csv"},
}


# --- Directory Paths ---
FILE_PATHS = {
    'SECTOR_DATA_DIR': 'data/sectors',
    'OI_DATA_DIR': 'data/oi',
    'DELIVERY_DATA_DIR': 'data/delivery',
    'EXPORT_DATA_DIR': 'exports',
}