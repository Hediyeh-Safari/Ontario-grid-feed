"""Known-answer tests: customer loaders and baseline against values verified in the assignment."""

from datetime import date
from pathlib import Path

import pytest

from settlement.baseline import baseline_days, settle
from settlement.loaders import load_hourly_customers

DATA = Path(__file__).resolve().parents[1] / "data" / "customers"
EVENT = date(2026, 6, 3)


@pytest.fixture(scope="module")
def hourly():
    frame = load_hourly_customers(DATA)
    frame["date"] = frame["date"].dt.date
    frame["RES"] = frame[["A", "B", "C", "D"]].sum(axis=1, min_count=4)
    return frame


def test_event_hours_match_verified_customer_actuals(hourly):
    ev = hourly[hourly["date"] == EVENT].set_index("he")
    assert ev.loc[13, "A"] == pytest.approx(180.955, abs=1e-3)
    assert ev.loc[15, "B"] == pytest.approx(547.96, abs=1e-2)
    assert ev.loc[13, "D"] == pytest.approx(444.64, abs=1e-2)


def test_baseline_days_skip_weekends_and_holidays():
    dates = [date(2026, 5, 15), date(2026, 5, 16), date(2026, 5, 18),
             date(2026, 5, 19), date(2026, 5, 20), date(2026, 6, 3)]
    assert baseline_days(dates, EVENT, n=3) == [date(2026, 5, 15), date(2026, 5, 19), date(2026, 5, 20)]


def test_resource_idaf_and_curtailment_match_verified_values(hourly):
    res = settle(hourly, "RES", EVENT)
    assert res.raw_idaf == pytest.approx(1.1115, abs=1e-4)
    assert res.applied_idaf == pytest.approx(1.1115, abs=1e-4)
    curt = res.table.set_index("he")["curtailment_kw"]
    assert curt[13] == pytest.approx(7224.0, abs=1.0)
    assert curt[16] == pytest.approx(7254.3, abs=1.0)


@pytest.mark.parametrize("col,idaf", [("A", 1.1345), ("B", 1.1125), ("C", 0.9764), ("D", 0.9483)])
def test_customer_idaf_matches_verified_values(hourly, col, idaf):
    assert settle(hourly, col, EVENT).raw_idaf == pytest.approx(idaf, abs=1e-4)
