"""
tests/test_xbrl.py

Validate the companyfacts parser logic against a hand-built fixture, so the
load-bearing extraction is tested without hitting the SEC network.
"""

from parsing import xbrl


def _fact(val, fy, start=None, end=None, filed="2024-02-01", form="10-K"):
    f = {"val": val, "fy": fy, "fp": "FY", "form": form, "filed": filed, "end": end}
    if start:
        f["start"] = start
    return f


FIXTURE = {
    "facts": {
        "us-gaap": {
            # duration item, two fiscal years, full-year periods
            "Revenues": {"units": {"USD": [
                _fact(1000, 2022, "2022-01-01", "2022-12-31"),
                _fact(1200, 2023, "2023-01-01", "2023-12-31"),
                # a quarterly stub that must be ignored (short duration)
                _fact(300, 2023, "2023-10-01", "2023-12-31"),
            ]}},
            "OperatingIncomeLoss": {"units": {"USD": [
                _fact(150, 2022, "2022-01-01", "2022-12-31"),
                _fact(210, 2023, "2023-01-01", "2023-12-31"),
            ]}},
            # restatement: same fy filed later should win
            "NetIncomeLoss": {"units": {"USD": [
                _fact(90, 2023, "2023-01-01", "2023-12-31", filed="2024-02-01"),
                _fact(100, 2023, "2023-01-01", "2023-12-31", filed="2025-02-01"),
            ]}},
            # instant (balance sheet) item
            "StockholdersEquity": {"units": {"USD": [
                _fact(500, 2022, end="2022-12-31"),
                _fact(560, 2023, end="2023-12-31"),
            ]}},
            # only a fallback tag is present for cash
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": {"units": {"USD": [
                _fact(80, 2023, end="2023-12-31"),
            ]}},
        }
    }
}


def test_annual_duration_filters_quarterly():
    vals = xbrl._annual_values(FIXTURE, "Revenues", "duration", "USD")
    assert vals == {2022: 1000, 2023: 1200}  # quarterly stub dropped


def test_restatement_latest_filed_wins():
    vals = xbrl._annual_values(FIXTURE, "NetIncomeLoss", "duration", "USD")
    assert vals[2023] == 100  # the 2025-filed restatement


def test_instant_item():
    vals = xbrl._annual_values(FIXTURE, "StockholdersEquity", "instant", "USD")
    assert vals == {2022: 500, 2023: 560}


def test_fallback_tag_resolution():
    spec = xbrl.TAG_MAP["cash"]
    vals = xbrl._resolve_field(FIXTURE, "cash", spec)
    assert vals == {2023: 80}


def test_build_statements_shape():
    stmts = xbrl.build_statements.__wrapped__ if hasattr(xbrl.build_statements, "__wrapped__") else None
    # build_statements fetches from network; here we assemble directly from the
    # resolved fields to test the assembly logic in isolation.
    by_field = {f: xbrl._resolve_field(FIXTURE, f, s) for f, s in xbrl.TAG_MAP.items()}
    ys = sorted({y for v in by_field.values() for y in v})
    assert ys == [2022, 2023]
    row2023 = {f: by_field[f].get(2023) for f in xbrl.TAG_MAP}
    row2023 = {k: v for k, v in row2023.items() if v is not None}
    assert row2023["revenue"] == 1200
    assert row2023["net_income"] == 100
    assert row2023["cash"] == 80


def test_to_millions():
    scaled = xbrl.to_millions({2023: {"revenue": 1_200_000_000, "diluted_shares": 5000}})
    assert scaled[2023]["revenue"] == 1200
    assert scaled[2023]["diluted_shares"] == 5000  # shares not scaled
