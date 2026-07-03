"""
finance/bridges.py

Variance-style driver bridges that decompose a year-over-year change into its
components, the way an FP&A analyst builds a waterfall. Every bridge is exact:
the components sum to the total change, and each function asserts that
reconciliation so a bridge can never silently fail to tie out.

Three bridges:
  1. ebitda_margin_bridge   - two-factor revenue vs margin split (needs only
                              revenue and EBITDA; robust when line items are messy)
  2. ebit_line_item_bridge  - line-by-line P&L decomposition of the EBIT change,
                              plus a D&A term to reach the EBITDA change
  3. fcf_bridge             - net income vs (non-cash + working capital) vs capex

Sign convention for waterfall rendering: each component is signed by its effect
on the metric. A positive number pushes the metric up, a negative number pushes
it down. Summing all components plus the starting value gives the ending value.
"""

from __future__ import annotations

_TOL = 1e-6


def _check_reconciles(components: dict, total: float) -> None:
    s = sum(components.values())
    if abs(s - total) > _TOL:
        raise AssertionError(
            f"Bridge does not reconcile: components sum to {s}, expected {total}"
        )


def ebitda_margin_bridge(
    revenue_prior: float,
    ebitda_prior: float,
    revenue_current: float,
    ebitda_current: float,
) -> dict:
    """
    Exact two-factor split of the EBITDA change:
        revenue_effect = (Rev_1 - Rev_0) * margin_0
        margin_effect  = (margin_1 - margin_0) * Rev_1
    These sum exactly to (EBITDA_1 - EBITDA_0).
    """
    if revenue_prior == 0 or revenue_current == 0:
        raise ValueError("revenue cannot be zero for a margin bridge")

    margin_prior = ebitda_prior / revenue_prior
    margin_current = ebitda_current / revenue_current

    revenue_effect = (revenue_current - revenue_prior) * margin_prior
    margin_effect = (margin_current - margin_prior) * revenue_current

    total = ebitda_current - ebitda_prior
    components = {"revenue_effect": revenue_effect, "margin_effect": margin_effect}
    _check_reconciles(components, total)

    return {
        "start": ebitda_prior,
        "end": ebitda_current,
        "total_change": total,
        "components": components,
        "margin_prior": margin_prior,
        "margin_current": margin_current,
    }


def ebit_line_item_bridge(prior: dict, current: dict) -> dict:
    """
    Decompose the change in EBIT across P&L lines, then add the D&A change to
    reach the EBITDA change. Each dict expects: revenue, cogs, sga, rnd,
    other_opex, depreciation_amortization (missing keys default to 0).

    EBIT identity: EBIT = revenue - cogs - sga - rnd - other_opex
    So the signed components of dEBIT are:
        +d(revenue), -d(cogs), -d(sga), -d(rnd), -d(other_opex)
    EBITDA = EBIT + D&A, so we append +d(D&A) to reach dEBITDA.
    """
    g = lambda d, k: d.get(k, 0.0)

    def ebit(d):
        return g(d, "revenue") - g(d, "cogs") - g(d, "sga") - g(d, "rnd") - g(d, "other_opex")

    ebit_prior, ebit_current = ebit(prior), ebit(current)
    d_ebit = ebit_current - ebit_prior

    ebit_components = {
        "revenue": g(current, "revenue") - g(prior, "revenue"),
        "cogs": -(g(current, "cogs") - g(prior, "cogs")),
        "sga": -(g(current, "sga") - g(prior, "sga")),
        "rnd": -(g(current, "rnd") - g(prior, "rnd")),
        "other_opex": -(g(current, "other_opex") - g(prior, "other_opex")),
    }
    _check_reconciles(ebit_components, d_ebit)

    d_da = g(current, "depreciation_amortization") - g(prior, "depreciation_amortization")
    ebitda_prior = ebit_prior + g(prior, "depreciation_amortization")
    ebitda_current = ebit_current + g(current, "depreciation_amortization")

    ebitda_components = {**ebit_components, "depreciation_amortization": d_da}
    _check_reconciles(ebitda_components, ebitda_current - ebitda_prior)

    return {
        "ebit_start": ebit_prior,
        "ebit_end": ebit_current,
        "ebit_change": d_ebit,
        "ebit_components": ebit_components,
        "ebitda_start": ebitda_prior,
        "ebitda_end": ebitda_current,
        "ebitda_change": ebitda_current - ebitda_prior,
        "ebitda_components": ebitda_components,
    }


def fcf_bridge(prior: dict, current: dict) -> dict:
    """
    Decompose the change in Free Cash Flow. Each dict expects: net_income,
    operating_cash_flow, capex (missing keys default to 0).

    FCF = OCF - Capex, and OCF = NetIncome + (OCF - NetIncome), where the second
    term lumps D&A, other non-cash items, and the working-capital swing. That
    lump can be split further if the underlying cash-flow tags are available.

        d(FCF) = d(NetIncome) + d(OCF - NetIncome) - d(Capex)
    """
    g = lambda d, k: d.get(k, 0.0)

    fcf_prior = g(prior, "operating_cash_flow") - g(prior, "capex")
    fcf_current = g(current, "operating_cash_flow") - g(current, "capex")
    d_fcf = fcf_current - fcf_prior

    noncash_wc_prior = g(prior, "operating_cash_flow") - g(prior, "net_income")
    noncash_wc_current = g(current, "operating_cash_flow") - g(current, "net_income")

    components = {
        "net_income": g(current, "net_income") - g(prior, "net_income"),
        "non_cash_and_working_capital": noncash_wc_current - noncash_wc_prior,
        "capex": -(g(current, "capex") - g(prior, "capex")),
    }
    _check_reconciles(components, d_fcf)

    return {
        "start": fcf_prior,
        "end": fcf_current,
        "total_change": d_fcf,
        "components": components,
    }
