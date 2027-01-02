"""Build the hourly backcast dataset for the Price Mechanism Lab.

Window: day-ahead Ontario zonal prices that IESO still publishes (about the last 90 days).
Joins them with Ontario demand and generator output by fuel for the same hours.
Writes data/mechanism/hourly_backcast_window.csv. Raw files are cached outside the repo.
"""
from __future__ import annotations

import io
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

BASE = "https://reports-public.ieso.ca/public"
CACHE = Path.home() / ".cache" / "ieso_pipeline"
OUT = Path(__file__).resolve().parents[1] / "data" / "mechanism" / "hourly_backcast_window.csv"


def _fetch(url: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / url.rsplit("/", 1)[-1]
    if not path.exists():
        path.write_bytes(urllib.request.urlopen(url, timeout=120).read())
    return path.read_bytes()


def _listing(folder: str) -> str:
    return urllib.request.urlopen(f"{BASE}/{folder}/", timeout=120).read().decode("utf8", "ignore")


def _latest(names: list[str], pattern: str) -> dict[str, str]:
    best: dict[str, tuple[int, str]] = {}
    for n in names:
        m = re.fullmatch(pattern + r"(?:_v(\d+))?\.(xml|csv)", n)
        if m:
            key, ver = m.group(1), int(m.group(2) or 0)
            if key not in best or ver > best[key][0]:
                best[key] = (ver, n)
    return {k: v[1] for k, v in best.items()}


def _ln(tag: str) -> str:
    return tag.split("}")[-1]


def daily_prices() -> pd.DataFrame:
    names = re.findall(r"PUB_DAHourlyOntarioZonalPrice_\d{8}(?:_v\d+)?\.xml", _listing("DAHourlyOntarioZonalPrice"))
    rows = []
    for day, name in sorted(_latest(names, r"PUB_DAHourlyOntarioZonalPrice_(\d{8})").items()):
        root = ET.fromstring(_fetch(f"{BASE}/DAHourlyOntarioZonalPrice/{name}"))
        for comp in root.iter():
            if _ln(comp.tag) != "HourlyPriceComponents":
                continue
            vals = {_ln(c.tag): c.text for c in comp}
            rows.append((pd.Timestamp(day), int(vals["PricingHour"]), float(vals["ZonalPrice"])))
    return pd.DataFrame(rows, columns=["date", "hour", "da_zonal_price_cad"])


def demand() -> pd.DataFrame:
    names = re.findall(r"PUB_Demand_\d{4}(?:_v\d+)?\.csv", _listing("Demand"))
    frames = []
    for year, name in _latest(names, r"PUB_Demand_(\d{4})").items():
        if year not in ("2025", "2026"):
            continue
        df = pd.read_csv(io.BytesIO(_fetch(f"{BASE}/Demand/{name}")), skiprows=3)
        frames.append(df.dropna(subset=["Date"]))
    d = pd.concat(frames)
    d["date"] = pd.to_datetime(d["Date"])
    return d.rename(columns={"Hour": "hour", "Market Demand": "market_demand_mw",
                             "Ontario Demand": "ontario_demand_mw"})[["date", "hour", "market_demand_mw", "ontario_demand_mw"]]


def fuel_output() -> pd.DataFrame:
    names = re.findall(r"PUB_GenOutputbyFuelHourly_\d{4}(?:_v\d+)?\.xml", _listing("GenOutputbyFuelHourly"))
    rows = []
    for year, name in _latest(names, r"PUB_GenOutputbyFuelHourly_(\d{4})").items():
        if year not in ("2026",):
            continue
        root = ET.fromstring(_fetch(f"{BASE}/GenOutputbyFuelHourly/{name}"))
        for day in root.iter():
            if _ln(day.tag) != "DailyData":
                continue
            dd = next(c.text for c in day if _ln(c.tag) == "Day")
            for h in day:
                if _ln(h.tag) != "HourlyData":
                    continue
                hr = int(next(c.text for c in h if _ln(c.tag) == "Hour"))
                for ft in h:
                    if _ln(ft.tag) != "FuelTotal":
                        continue
                    fuel = next(c.text for c in ft if _ln(c.tag) == "Fuel")
                    out = next((e.text for e in ft.iter() if _ln(e.tag) == "Output"), None)
                    rows.append((pd.Timestamp(dd), hr, fuel, float(out or 0)))
    long = pd.DataFrame(rows, columns=["date", "hour", "fuel", "mw"])
    return long.pivot_table(index=["date", "hour"], columns="fuel", values="mw", aggfunc="sum").reset_index()


def main() -> None:
    prices = daily_prices()
    start, end = prices["date"].min(), prices["date"].max()
    df = prices.merge(demand(), on=["date", "hour"], how="left")
    df = df.merge(fuel_output(), on=["date", "hour"], how="left")
    # Fuel output is published per calendar year, so keep only days with complete fuel data.
    df = df[(df["date"] >= start) & (df["date"] <= end)].dropna(subset=["GAS"]).sort_values(["date", "hour"])
    df = df.drop(columns=[c for c in df.columns if df[c].isna().all()])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"wrote {len(df)} hours {start.date()} to {end.date()} -> {OUT}")


if __name__ == "__main__":
    main()
