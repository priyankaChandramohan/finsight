"""
tests/test_bridges_forecast.py

Hand-verified golden values for the driver bridges and the breach forecaster.
Run: pytest -q
"""

import math

import pytest

from finance import bridges, forecast


# ---------------------------------------------------------------------------
# Bridges
# ---------------------------------------------------------------------------

def test_ebitda_margin_bridge():
    # Rev 1000 -> 1200, EBITDA 200 -> 252 (margin 20% -> 21%), dEBITDA = 52
    # revenue_effect = 200 * 0.20 = 40 ; margin_effect = 0.01 * 1200 = 12
    r = bridges.ebitda_margin_bridge(1000, 200, 1200, 252)
    assert r["total_change"] == pytest.approx(52.0)
    assert r["components"]["revenue_effect"] == pytest.approx(40.0)
    assert r["components"]["margin_effect"] == pytest.approx(12.0)
    assert sum(r["components"].values()) == pytest.approx(r["total_change"])


def test_ebit_line_item_bridge():
    prior = {"revenue": 1000, "cogs": 600, "sga": 200, "rnd": 50,
             "depreciation_amortization": 80}
    current = {"revenue": 1200, "cogs": 700, "sga": 230, "rnd": 60,
               "depreciation_amortization": 90}
    r = bridges.ebit_line_item_bridge(prior, current)
    # EBIT 150 -> 210, dEBIT = 60
    assert r["ebit_change"] == pytest.approx(60.0)
    assert r["ebit_components"]["revenue"] == pytest.approx(200.0)
    assert r["ebit_components"]["cogs"] == pytest.approx(-100.0)
    # EBITDA 230 -> 300, dEBITDA = 70 (includes +10 D&A)
    assert r["ebitda_change"] == pytest.approx(70.0)
    assert r["ebitda_components"]["depreciation_amortization"] == pytest.approx(10.0)
    assert sum(r["ebitda_components"].values()) == pytest.approx(r["ebitda_change"])


def test_fcf_bridge_reconciles():
    prior = {"net_income": 100, "operating_cash_flow": 180, "capex": 60}    # FCF 120
    current = {"net_income": 130, "operating_cash_flow": 210, "capex": 90}  # FCF 120
    r = bridges.fcf_bridge(prior, current)
    assert r["total_change"] == pytest.approx(0.0)
    assert r["components"]["net_income"] == pytest.approx(30.0)
    assert r["components"]["capex"] == pytest.approx(-30.0)
    assert r["components"]["non_cash_and_working_capital"] == pytest.approx(0.0)


def test_bridge_reconciliation_guard():
    # sanity: a bridge always ties out, so the internal assert never fires here
    r = bridges.ebitda_margin_bridge(500, 100, 600, 138)
    assert abs(sum(r["components"].values()) - r["total_change"]) < 1e-6


# ---------------------------------------------------------------------------
# Forecast
# ---------------------------------------------------------------------------

def test_linear_slope():
    assert forecast.linear_slope([1200, 1150, 1100, 1050]) == pytest.approx(-50.0)


def test_breach_forecast_max_direction():
    # EBITDA declining -50/qtr, Net Debt rising +50/qtr. Last ratio = 3950/1050 = 3.76
    # t=1: 4000/1000 = 4.00 (not > 4.0)  ; t=2: 4050/950 = 4.26 -> breach at t=2
    ebitda_hist = [1200, 1150, 1100, 1050]
    net_debt_hist = [3800, 3850, 3900, 3950]
    r = forecast.forecast_covenant_breach(
        numerator_hist=net_debt_hist,
        denominator_hist=ebitda_hist,
        threshold=4.0,
        direction="max",
        horizon=8,
        method="linear",
    )
    assert r["breach_period"] == 2
    assert r["current_ratio"] == pytest.approx(3.7619, abs=1e-3)


def test_no_breach_when_improving():
    # EBITDA rising, Net Debt falling -> ratio improves, no breach
    ebitda_hist = [1000, 1050, 1100, 1150]
    net_debt_hist = [4000, 3950, 3900, 3850]
    r = forecast.forecast_covenant_breach(
        numerator_hist=net_debt_hist,
        denominator_hist=ebitda_hist,
        threshold=4.0,
        direction="max",
        horizon=8,
    )
    assert r["breach_period"] is None


def test_breach_forecast_min_direction():
    # Coverage falling toward a 3.0x floor. EBITDA/Interest.
    # ebitda 300->270->240->210 (slope -30), interest flat 60 -> ratios 5,4.5,4,3.5
    # project: t1 -> 180/60=3.0 (not < 3.0); t2 -> 150/60=2.5 -> breach at t2
    ebitda_hist = [300, 270, 240, 210]
    interest_hist = [60, 60, 60, 60]
    r = forecast.forecast_covenant_breach(
        numerator_hist=ebitda_hist,
        denominator_hist=interest_hist,
        threshold=3.0,
        direction="min",
        horizon=8,
    )
    assert r["breach_period"] == 2
