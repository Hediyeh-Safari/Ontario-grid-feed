"""Parser tests for the IESO day-ahead zonal price report (offline fixture)."""

from datetime import date

import pytest

from ieso_pipeline.prices import parse_zonal_price_xml, zonal_price_url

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


def test_url_uses_yyyymmdd_pattern():
    assert zonal_price_url(date(2026, 6, 5)).endswith(
        "/DAHourlyOntarioZonalPrice/PUB_DAHourlyOntarioZonalPrice_20260605.xml")


def test_parser_reads_date_hours_and_prices_sorted():
    frame = parse_zonal_price_xml(FIXTURE)
    assert list(frame["he"]) == [1, 2]
    assert list(frame["price"]) == [61.10, 58.85]
    assert set(frame["date"]) == {"2026-06-05"}


def test_parser_rejects_report_without_delivery_date():
    with pytest.raises(ValueError):
        parse_zonal_price_xml("<Document xmlns='http://www.ieso.ca/schema'></Document>")
