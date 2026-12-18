"""Load customer meter files (A-D) into hourly kWh by settlement hour.

A and B: wide files, one row per day, 288 five-minute columns (labels like 0:05, 24:00 as 0:00).
C: same wide layout after 3 metadata lines.
D: UTF-16 tab-separated hourly trending report with a 12-line preamble; each
   row is the energy of the hour ending at the timestamp (Excel serial dates, 24:00 notation).
Hour ending (HE) n covers (n-1):00 to n:00 EST.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

CUSTOMERS = ["A", "B", "C", "D"]


def _interval_end_minutes(label: str) -> int:
    text = str(label).strip()
    hours, minutes = (int(x) for x in text.split(":")[:2])
    total = hours * 60 + minutes
    return 1440 if total == 0 else total


def _wide_to_hourly(frame: pd.DataFrame) -> pd.DataFrame:
    time_cols = [c for c in frame.columns if ":" in str(c)]
    date_col = frame.columns[0]
    long = frame.melt(id_vars=[date_col], value_vars=time_cols,
                      var_name="label", value_name="kwh")
    long["date"] = pd.to_datetime(
        long[date_col].astype(str).str.split(".").str[0], format="%Y%m%d")
    long["end"] = long["label"].map(_interval_end_minutes)
    long["he"] = np.ceil(long["end"] / 60).astype(int)
    long["kwh"] = pd.to_numeric(long["kwh"], errors="coerce")
    hourly = long.groupby(["date", "he"], as_index=False)["kwh"].sum()
    return hourly


def load_wide(path: Path, skiprows: int = 0) -> pd.DataFrame:
    frame = pd.read_csv(path, skiprows=skiprows, encoding="utf-8-sig")
    frame = frame.drop(columns=["Total"], errors="ignore")
    return _wide_to_hourly(frame)


def _parse_d_timestamp(value: str) -> pd.Timestamp:
    text = str(value).strip()
    if re.match(r"^\d{5}(\.\d+)?$", text):
        return pd.Timestamp("1899-12-30") + pd.to_timedelta(float(text), unit="D")
    if "24:00" in text:
        return pd.to_datetime(text.replace("24:00", "00:00")) + pd.Timedelta(days=1)
    return pd.to_datetime(text)


def load_d(path: Path) -> pd.DataFrame:
    raw = path.read_bytes().decode("utf-16")
    lines = [line for line in raw.splitlines() if line.strip()]
    start = next(i for i, line in enumerate(lines) if "Period" in line or "Timestamp" in line)
    table = pd.read_csv(io.StringIO("\n".join(lines[start:])), sep="\t", engine="python")
    table = table.dropna(how="all", axis=1).iloc[:, :2]
    table.columns = ["Timestamp", "kWh"]
    table = table.dropna(subset=["Timestamp", "kWh"])
    table["kwh"] = pd.to_numeric(
        table["kWh"].astype(str).str.replace('"', "", regex=False).str.replace(",", "", regex=False),
        errors="coerce")
    stamps = table["Timestamp"].map(_parse_d_timestamp)
    # An hour-ending timestamp belongs to the hour ending at that time.
    end = stamps.dt.hour * 60 + stamps.dt.minute
    frame = pd.DataFrame({
        "date": (stamps - pd.to_timedelta(np.where(end == 0, 1, 0), unit="D")).dt.normalize(),
        "he": np.where(end == 0, 24, np.ceil(end / 60)).astype(int),
        "kwh": table["kwh"].values,
    })
    return frame.dropna().drop_duplicates(["date", "he"], keep="last")


def load_hourly_customers(data_dir: Path) -> pd.DataFrame:
    """Return one row per date and hour, with kWh columns A, B, C, D."""
    sources = {
        "A": load_wide(data_dir / "customer_a.csv"),
        "B": load_wide(data_dir / "customer_b.csv"),
        "C": load_wide(data_dir / "customer_c.csv", skiprows=3),
        "D": load_d(data_dir / "customer_d.csv"),
    }
    merged = None
    for name, frame in sources.items():
        frame = frame.rename(columns={"kwh": name})
        merged = frame if merged is None else merged.merge(frame, on=["date", "he"], how="outer")
    return merged.sort_values(["date", "he"]).reset_index(drop=True)
