"""Day-Ahead Hourly Ontario Zonal Price report (IESO public reports).

Files live in https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice/
named PUB_DAHourlyOntarioZonalPrice_YYYYMMDD[_vN].xml. The version suffix can change,
so we read the directory listing and take the highest version for each day (the same
approach as find_latest_file in build_feed). Each file has one DeliveryDate and HourlyPriceComponents with PricingHour (1-24,
hour ending, EST) and ZonalPrice ($/MWh). Some hours carry flagged outlier values.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import re
from datetime import date, timedelta

import pandas as pd
import requests

BASE_URL = "https://reports-public.ieso.ca/public/DAHourlyOntarioZonalPrice"
COLUMNS = ["date", "he", "price"]


def find_price_file(listing_html: str, day: date) -> str:
    """Return the highest-version file name for `day` in a directory listing."""
    pattern = re.compile(
        rf"PUB_DAHourlyOntarioZonalPrice_{day:%Y%m%d}(?:_v(\d+))?\.xml")
    candidates = {}
    for match in pattern.finditer(listing_html):
        candidates[int(match.group(1) or 0)] = match.group(0)
    if not candidates:
        raise FileNotFoundError(f"no zonal price report for {day} in the listing")
    return candidates[max(candidates)]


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
    """Download each day from the directory listing. Failed days are skipped and logged."""
    listing = requests.get(BASE_URL + "/", timeout=timeout_s)
    listing.raise_for_status()
    frames = []
    for day in days:
        try:
            name = find_price_file(listing.text, day)
            response = requests.get(f"{BASE_URL}/{name}", timeout=timeout_s)
            response.raise_for_status()
            frames.append(parse_zonal_price_xml(response.text))
        except (requests.RequestException, ValueError, ET.ParseError, FileNotFoundError) as err:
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
