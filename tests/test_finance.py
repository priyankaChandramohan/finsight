"""
tests/test_finance.py

Every finance function is checked against a hand-worked example. Run: pytest -q
The numbers here are the "golden" values; if a refactor changes them, that is a
signal to re-verify the math by hand, not to update the test blindly.
"""

import math

import pytest

from finance import ratios, covenants, dcf


# ---------------------------------------------------------------------------
# Ratios
# ---------------------------------------------------------------------------

def test_debt_aggregation():
    debt = ratios.total_debt(long_term_debt=4500, current_debt=400, short_term_borrowings=100)
    assert debt == 5000
    assert ratios.net_debt(5000, cash_and_equivalents=800, short_term_investments=200) == 4000


def test_ebitda():
    assert ratios.ebitda(operating_income=1000, depreciation_amortization=200) == 1200


def test_leverage_ratios():
    assert ratios.debt_to_equity(5000, 2500) == 2.0
    assert ratios.debt_to_ebitda(5000, 1200) == pytest.approx(4.1667, abs=1e-3)
    assert ratios.net_debt_to_ebitda(4000, 1200) == pytest.approx(3.3333, abs=1e-3)


def test_coverage():
    assert ratios.interest_coverage(ebit=1000, interest_expense=250) == 4.0
    assert ratios.ebitda_coverage(1200, 250) == 4.8
    assert ratios.interest_coverage(1000, 0) == float("inf")


def test_liquidity():
    assert ratios.current_ratio(3000, 1500) == 2.0
    assert ratios.quick_ratio(3000, inventory=900, current_liabilities=1500) == pytest.approx(1.4)
    assert ratios.cash_ratio(800, 200, 1500) == pytest.approx(0.6667, abs=1e-3)


def test_safe_div_nan():
    assert math.isnan(ratios.debt_to_equity(5000, 0))


def test_leverage_snapshot():
    fin = {
        "operating_income": 1000,
        "depreciation_amortization": 200,
        "interest_expense": 250,
        "long_term_debt": 4500,
        "current_debt": 400,
        "short_term_borrowings": 100,
        "cash": 800,
        "short_term_investments": 200,
        "stockholders_equity": 2500,
        "current_assets": 3000,
        "current_liabilities": 1500,
        "inventory": 900,
    }
    snap = ratios.leverage_snapshot(fin)
    assert snap["total_debt"] == 5000
    assert snap["net_debt"] == 4000
    assert snap["ebitda"] == 1200
    assert snap["net_debt_to_ebitda"] == pytest.approx(3.3333, abs=1e-3)
    assert snap["interest_coverage"] == 4.0


# ---------------------------------------------------------------------------
# Covenants
# ---------------------------------------------------------------------------

def test_covenant_pass():
    r = covenants.evaluate_covenant("lev", 3.0, 4.0, "max", watch_band=0.15)
    assert r.status == "Pass"
    assert r.headroom_abs == 1.0
    assert r.headroom_pct == pytest.approx(0.25)


def test_covenant_watch():
    # threshold 4.0, band = 0.6, so current 3.5 is within cushion -> Watch
    r = covenants.evaluate_covenant("lev", 3.5, 4.0, "max", watch_band=0.15)
    assert r.status == "Watch"


def test_covenant_breach():
    r = covenants.evaluate_covenant("lev", 4.5, 4.0, "max", watch_band=0.15)
    assert r.status == "Breach"
    assert r.headroom_abs == pytest.approx(-0.5)


def test_covenant_min_direction():
    r = covenants.evaluate_covenant("cov", 4.0, 3.0, "min", watch_band=0.15)
    assert r.status == "Pass"
    r2 = covenants.evaluate_covenant("cov", 2.5, 3.0, "min", watch_band=0.15)
    assert r2.status == "Breach"


def test_fixed_charge_coverage():
    # (1200 - 150) / (250 + 50) = 1050 / 300 = 3.5
    assert covenants.fixed_charge_coverage(1200, 150, 250, 50) == pytest.approx(3.5)


def test_covenant_package_sorted():
    results = covenants.evaluate_covenant_package(
        net_debt_to_ebitda=4.5,     # Breach (max 4.0)
        ebitda_interest_coverage=4.8,
        fixed_charge_coverage=3.5,
        liquidity=600,
    )
    assert results[0].status == "Breach"  # breaches sort to the top


# ---------------------------------------------------------------------------
# DCF
# ---------------------------------------------------------------------------

def test_unlevered_fcf():
    # 1000*0.79 + 200 - 150 - 50 = 790
    assert dcf.unlevered_fcf(1000, 0.21, 200, 150, 50) == pytest.approx(790.0)


def test_terminal_value():
    # 100 * 1.02 / (0.10 - 0.02) = 1275
    assert dcf.gordon_terminal_value(100, 0.02, 0.10) == pytest.approx(1275.0)


def test_terminal_value_guard():
    with pytest.raises(ValueError):
        dcf.gordon_terminal_value(100, 0.10, 0.10)


def test_full_dcf_price():
    # 5 years of flat UFCF = 100, wacc 10%, g 2%, net debt 170.75, 100 shares
    # PV explicit ~= 379.079, PV TV ~= 791.674, EV ~= 1170.75
    # equity 1000, price 10.00
    ufcf = [100, 100, 100, 100, 100]
    ev = dcf.enterprise_value(ufcf, wacc=0.10, terminal_growth=0.02)
    assert ev == pytest.approx(1170.75, abs=0.5)
    price = dcf.implied_share_price(ev, net_debt=170.75, diluted_shares=100)
    assert price == pytest.approx(10.0, abs=0.01)


def test_sensitivity_table_shape_and_nan():
    table = dcf.sensitivity_table(
        ufcf_forecast=[100, 100, 100, 100, 100],
        net_debt=170.75,
        diluted_shares=100,
        wacc_grid=[0.08, 0.10],
        growth_grid=[0.02, 0.09],
    )
    # WACC 0.08 with g 0.09 is invalid (wacc <= g) -> nan
    assert math.isnan(table[0.08][0.09])
    assert table[0.10][0.02] == pytest.approx(10.0, abs=0.5)
