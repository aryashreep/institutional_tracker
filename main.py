# main.py
import os
import argparse
import pandas as pd
from datetime import datetime
from src.sector_aggregator import ensure_sector_data

# Set up argument parsing
parser = argparse.ArgumentParser(description='Run Institutional Tracker aggregation.')
parser.add_argument('--index-scope', type=int, default=500, help='Index scope (e.g., 500, 100)')
args = parser.parse_args()
scope = args.index_scope

# 1. Generate the core data file (in data/sectors)
print("--- Generating Core Data (for Dashboard) ---")
# Call with the correct scope
data = ensure_sector_data(scope=scope) 

# 2. Generate a copy for the exports folder
print("\n--- Generating Export Report ---")
timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
export_filename = f"exports/nifty{scope}_INSTITUTIONAL_REPORT_{timestamp}.xlsx"

# Call the function again, passing the specific export path
ensure_sector_data(scope, output_path=export_filename)

print(f"\n✅ Report successfully exported to: {export_filename}")