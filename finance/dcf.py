"""
finance/dcf.py

Unlevered DCF with a Gordon-growth terminal value and a 2-D sensitivity table.

Definitions:
    UFCF = EBIT*(1 - tax) + D&A - Capex - change in net working capital
    TV   = UFCF_n * (1 + g) / (WACC - g)          [Gordon growth]
    EV   = sum PV(UFCF_t) + PV(TV)
    Equity value = EV - Net Debt
    Implied share price = Equity value / diluted shares
"""

from __future__ import annotations


def unlevered_fcf(
    ebit: float,
    tax_rate: float,
    depreciation_amortization: float,
    capex: float,
    change_in_nwc: float,
) -> float:
    """A positive change_in_nwc is a cash use (working capital grew)."""
    return (
        ebit * (1 - tax_rate)
        + depreciation_amortization
        - capex
        - change_in_nwc
    )


def gordon_terminal_value(ufcf_final: float, terminal_growth: float, wacc: float) -> float:
    if wacc <= terminal_growth:
        raise ValueError("WACC must exceed terminal growth for Gordon TV")
    return ufcf_final * (1 + terminal_growth) / (wacc - terminal_growth)


def present_value(cash_flows: list[float], wacc: float) -> float:
    """PV of a list of cash flows occurring at t = 1, 2, ..., n."""
    return sum(cf / (1 + wacc) ** (t + 1) for t, cf in enumerate(cash_flows))


def enterprise_value(
    ufcf_forecast: list[float],
    wacc: float,
    terminal_growth: float,
) -> float:
    """EV = PV of explicit UFCF + PV of terminal value."""
    if not ufcf_forecast:
        raise ValueError("ufcf_forecast must be non-empty")
    n = len(ufcf_forecast)
    pv_explicit = present_value(ufcf_forecast, wacc)
    tv = gordon_terminal_value(ufcf_forecast[-1], terminal_growth, wacc)
    pv_tv = tv / (1 + wacc) ** n
    return pv_explicit + pv_tv


def implied_share_price(
    ev: float,
    net_debt: float,
    diluted_shares: float,
) -> float:
    if diluted_shares == 0:
        return float("nan")
    return (ev - net_debt) / diluted_shares


def sensitivity_table(
    ufcf_forecast: list[float],
    net_debt: float,
    diluted_shares: float,
    wacc_grid: list[float],
    growth_grid: list[float],
) -> dict:
    """
    Return a nested dict keyed [wacc][g] -> implied share price. Skips the
    invalid region where WACC <= g. Ready to render as a Plotly heatmap.
    """
    out: dict[float, dict[float, float]] = {}
    for wacc in wacc_grid:
        out[wacc] = {}
        for g in growth_grid:
            if wacc <= g:
                out[wacc][g] = float("nan")
                continue
            ev = enterprise_value(ufcf_forecast, wacc, g)
            out[wacc][g] = implied_share_price(ev, net_debt, diluted_shares)
    return out
