"""Fetch recent day-ahead zonal prices and merge them into data/market/zonal_prices.csv."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ieso_pipeline.prices import update_price_file  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "market" / "zonal_prices.csv"

if __name__ == "__main__":
    merged = update_price_file(OUT, today=date.today())
    print(f"{OUT}: {len(merged)} rows, {merged['date'].nunique()} days")
