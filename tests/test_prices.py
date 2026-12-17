"""Parser tests for the IESO day-ahead zonal price report (offline fixture)."""

from datetime import date

import pytest

from ieso_pipeline.prices import find_price_file, parse_zonal_price_xml

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<Document docID="DAHourlyOntarioZonalPrice" xmlns="http://www.ieso.ca/schema">
  <DocHeader><DocTitle>Day Ahead Hourly Ontario Zonal Energy Price Report</DocTitle></DocHeader>
  <DocBody>
    <DeliveryDate>2026-06-05</DeliveryDate>
    <HourlyPriceComponents>
      <PricingHour>2</PricingHour><ZonalPrice>58.85</ZonalPrice>
      <LossPriceCapped>-0.14</LossPriceCapped>
    </HourlyPriceComponents>
    <HourlyPriceComponents>
      <PricingHour>1</PricingHour><ZonalPrice>61.10</ZonalPrice>
    </HourlyPriceComponents>
  </DocBody>
</Document>
"""


LISTING = """
<a href="PUB_DAHourlyOntarioZonalPrice_20260605.xml">x</a>
<a href="PUB_DAHourlyOntarioZonalPrice_20260611_v1.xml">x</a>
<a href="PUB_DAHourlyOntarioZonalPrice_20260611_v3.xml">x</a>
<a href="PUB_DAHourlyOntarioZonalPrice_20260611_v2.xml">x</a>
"""


def test_listing_picks_highest_version_for_day():
    assert find_price_file(LISTING, date(2026, 6, 11)) == "PUB_DAHourlyOntarioZonalPrice_20260611_v3.xml"


def test_listing_accepts_unversioned_file():
    assert find_price_file(LISTING, date(2026, 6, 5)) == "PUB_DAHourlyOntarioZonalPrice_20260605.xml"


def test_listing_missing_day_raises():
    with pytest.raises(FileNotFoundError):
        find_price_file(LISTING, date(2026, 6, 1))


def test_parser_reads_date_hours_and_prices_sorted():
    frame = parse_zonal_price_xml(FIXTURE)
    assert list(frame["he"]) == [1, 2]
    assert list(frame["price"]) == [61.10, 58.85]
    assert set(frame["date"]) == {"2026-06-05"}


def test_parser_rejects_report_without_delivery_date():
    with pytest.raises(ValueError):
        parse_zonal_price_xml("<Document xmlns='http://www.ieso.ca/schema'></Document>")
