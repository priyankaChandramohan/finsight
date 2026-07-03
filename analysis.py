"""
analysis.py

Orchestration layer that turns parsed statements (from parsing.xbrl) into the
finance-engine outputs the UI renders. Keeps the Streamlit app thin: the app
calls these functions and plots the results.

All figures are in USD millions (statements are scaled with xbrl.to_millions
before reaching here). The finance engine itself stays pure and unit-agnostic.
"""

from __future__ import annotations

import config
from finance import (
    leverage_snapshot,
    evaluate_covenant_package,
    fixed_charge_coverage,
    unlevered_fcf,
    enterprise_value,
    implied_share_price,
    sensitivity_table,
    ebitda_margin_bridge,
    ebit_line_item_bridge,
    fcf_bridge,
    forecast_covenant_breach,
)


def snapshot_for_year(row: dict) -> dict:
    return leverage_snapshot(row)


def covenant_view(row: dict) -> list:
    snap = leverage_snapshot(row)
    fcc = fixed_charge_coverage(
        snap["ebitda"], row.get("capex", 0.0),
        row.get("interest_expense", 0.0),
    )
    liquidity = row.get("cash", 0.0) + row.get("short_term_investments", 0.0)
    return evaluate_covenant_package(
        net_debt_to_ebitda=snap["net_debt_to_ebitda"],
        ebitda_interest_coverage=snap["ebitda_coverage"],
        fixed_charge_coverage=fcc,
        liquidity=liquidity,
        thresholds=config.COVENANT_THRESHOLDS,
        watch_band=config.COVENANT_WATCH_BAND,
    )


def cashflow_series(statements_m: dict[int, dict]) -> dict:
    years = sorted(statements_m.keys())
    ocf, fcf, fcf_margin, capex_intensity = [], [], [], []
    for fy in years:
        r = statements_m[fy]
        o = r.get("operating_cash_flow", 0.0)
        cx = r.get("capex", 0.0)
        rev = r.get("revenue", 0.0)
        f = o - cx
        ocf.append(o)
        fcf.append(f)
        fcf_margin.append(f / rev if rev else float("nan"))
        capex_intensity.append(cx / rev if rev else float("nan"))
    return {
        "years": years, "ocf": ocf, "fcf": fcf,
        "fcf_margin": fcf_margin, "capex_intensity": capex_intensity,
    }


def cashflow_flags(series: dict) -> list[str]:
    flags = []
    fcf = series["fcf"]
    margin = series["fcf_margin"]
    if fcf and fcf[-1] < 0:
        flags.append("Latest free cash flow is negative.")
    if len(margin) >= 3 and margin[-1] < margin[-2] < margin[-3]:
        flags.append("FCF margin has declined three periods running.")
    return flags


def ebitda_bridge_latest(statements_m: dict[int, dict]) -> dict | None:
    years = sorted(statements_m.keys())
    if len(years) < 2:
        return None
    prior, current = statements_m[years[-2]], statements_m[years[-1]]
    return ebit_line_item_bridge(prior, current)


def margin_bridge_latest(statements_m: dict[int, dict]) -> dict | None:
    years = sorted(statements_m.keys())
    if len(years) < 2:
        return None
    p, c = statements_m[years[-2]], statements_m[years[-1]]
    ep = p.get("operating_income", 0.0) + p.get("depreciation_amortization", 0.0)
    ec = c.get("operating_income", 0.0) + c.get("depreciation_amortization", 0.0)
    if not p.get("revenue") or not c.get("revenue"):
        return None
    return ebitda_margin_bridge(p["revenue"], ep, c["revenue"], ec)


def fcf_bridge_latest(statements_m: dict[int, dict]) -> dict | None:
    years = sorted(statements_m.keys())
    if len(years) < 2:
        return None
    return fcf_bridge(statements_m[years[-2]], statements_m[years[-1]])


def breach_forecast(statements_m: dict[int, dict]) -> dict | None:
    """Forecast the Net Debt / EBITDA covenant using the annual history."""
    years = sorted(statements_m.keys())
    if len(years) < 3:
        return None
    net_debt_hist, ebitda_hist = [], []
    for fy in years:
        r = statements_m[fy]
        debt = (r.get("long_term_debt", 0.0) + r.get("current_debt", 0.0)
                + r.get("short_term_borrowings", 0.0))
        nd = debt - (r.get("cash", 0.0) + r.get("short_term_investments", 0.0))
        eb = r.get("operating_income", 0.0) + r.get("depreciation_amortization", 0.0)
        net_debt_hist.append(nd)
        ebitda_hist.append(eb)
    return forecast_covenant_breach(
        numerator_hist=net_debt_hist,
        denominator_hist=ebitda_hist,
        threshold=config.COVENANT_THRESHOLDS["max_total_net_leverage"],
        direction="max",
        horizon=5,
        method="linear",
    )


def run_dcf(
    statements_m: dict[int, dict],
    revenue_growth: float,
    ebit_margin: float,
    tax_rate: float,
    wacc: float,
    terminal_growth: float,
    horizon: int = 5,
) -> dict:
    """
    Build a simple UFCF forecast off the latest year and value it. Assumptions
    are user-driven from the UI; defaults are seeded by the caller.
    """
    years = sorted(statements_m.keys())
    base = statements_m[years[-1]]
    revenue = base.get("revenue", 0.0)
    da = base.get("depreciation_amortization", 0.0)
    capex = base.get("capex", 0.0)
    # EV and net debt are in USD millions, but diluted_shares is a raw count.
    # Convert shares to millions so EV(millions) / shares(millions) = $ per share.
    shares = base.get("diluted_shares", 0.0) / 1_000_000

    debt = (base.get("long_term_debt", 0.0) + base.get("current_debt", 0.0)
            + base.get("short_term_borrowings", 0.0))
    net_debt = debt - (base.get("cash", 0.0) + base.get("short_term_investments", 0.0))

    ufcf = []
    rev = revenue
    for _ in range(horizon):
        rev *= (1 + revenue_growth)
        ebit = rev * ebit_margin
        # hold D&A and capex proportional to revenue off the base year
        da_t = da * (rev / revenue) if revenue else da
        capex_t = capex * (rev / revenue) if revenue else capex
        ufcf.append(unlevered_fcf(ebit, tax_rate, da_t, capex_t, change_in_nwc=0.0))

    ev = enterprise_value(ufcf, wacc, terminal_growth)
    price = implied_share_price(ev, net_debt, shares) if shares else float("nan")

    wacc_grid = [round(wacc - 0.02 + 0.005 * i, 4) for i in range(9)]
    growth_grid = [round(terminal_growth - 0.01 + 0.005 * i, 4) for i in range(5)]
    table = sensitivity_table(ufcf, net_debt, shares, wacc_grid, growth_grid) if shares else {}

    return {
        "ufcf": ufcf, "enterprise_value": ev, "implied_price": price,
        "net_debt": net_debt, "shares": shares,
        "sensitivity": table, "wacc_grid": wacc_grid, "growth_grid": growth_grid,
    }
