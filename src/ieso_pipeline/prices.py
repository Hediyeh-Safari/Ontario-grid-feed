"""Day-Ahead Hourly Ontario Zonal Price report (IESO public reports).

URL pattern (from IESO public reports):
  https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice/PUB_DAHourlyOntarioZonalPrice_YYYYMMDD.xml
Each file has one DeliveryDate and HourlyPriceComponents with PricingHour (1-24,
hour ending, EST) and ZonalPrice ($/MWh). Some hours carry flagged outlier values.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pandas as pd
import requests

BASE_URL = "https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice"
COLUMNS = ["date", "he", "price"]


def zonal_price_url(day: date) -> str:
    return f"{BASE_URL}/PUB_DAHourlyOntarioZonalPrice_{day:%Y%m%d}.xml"


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1]


def parse_zonal_price_xml(text: str) -> pd.DataFrame:
    """Parse one day's report into rows: date, he (1-24), price ($/MWh)."""
    root = ET.fromstring(text.encode("utf-8"))
    delivery = None
    hours = []
    for el in root.iter():
        name = _local(el.tag)
        if name == "DeliveryDate" and el.text:
            delivery = el.text.strip()
        elif name == "HourlyPriceComponents":
            values = {_local(c.tag): (c.text or "").strip() for c in el}
            hours.append((int(values["PricingHour"]), float(values["ZonalPrice"])))
    if delivery is None:
        raise ValueError("DeliveryDate not found in zonal price report")
    rows = [{"date": delivery, "he": he, "price": price} for he, price in hours]
    frame = pd.DataFrame(rows, columns=COLUMNS)
    if frame.empty:
        raise ValueError(f"no hourly prices in report for {delivery}")
    return frame.sort_values("he").reset_index(drop=True)


def fetch_zonal_prices(days: list[date], timeout_s: float = 30.0) -> pd.DataFrame:
    """Download each day. Days that fail are skipped and reported in the log."""
    frames = []
    for day in days:
        try:
            response = requests.get(zonal_price_url(day), timeout=timeout_s)
            response.raise_for_status()
            frames.append(parse_zonal_price_xml(response.text))
        except (requests.RequestException, ValueError, ET.ParseError) as err:
            print(f"skip {day}: {err}")
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True)


def update_price_file(path, today: date, lookback_days: int = 7) -> pd.DataFrame:
    """Fetch the last `lookback_days` days and merge them into the CSV at `path`."""
    days = [today - timedelta(days=k) for k in range(lookback_days, 0, -1)]
    fresh = fetch_zonal_prices(days)
    try:
        existing = pd.read_csv(path)
    except FileNotFoundError:
        existing = pd.DataFrame(columns=COLUMNS)
    merged = pd.concat([existing, fresh], ignore_index=True)
    merged = merged.drop_duplicates(subset=["date", "he"], keep="last")
    merged = merged.sort_values(["date", "he"]).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, index=False)
    return merged
