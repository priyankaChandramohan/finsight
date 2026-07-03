"""
finance/ratios.py

Pure functions for leverage, coverage, and liquidity ratios.

Conventions:
- All inputs are in the same currency unit (use USD millions everywhere).
- EBITDA is defined as Operating Income + Depreciation & Amortization.
  This is stated explicitly so it can be shown in the UI. Do not silently
  swap in a different EBITDA definition somewhere else in the codebase.
- A zero denominator returns float('nan') rather than raising, so a single
  bad line item does not crash a whole company's analysis. Callers should
  check math.isnan() before display.
- Coverage against zero interest returns float('inf'), which is meaningful
  (no interest burden), not an error.

No pandas, no I/O, no LLM. This module is meant to be trivially unit-tested.
"""

from __future__ import annotations

import math


def _safe_div(numerator: float, denominator: float) -> float:
    """Divide, returning nan on a zero denominator and inf where sensible."""
    if denominator == 0:
        # inf only makes sense when the numerator is a positive burden being
        # covered; for a generic ratio, nan is the honest answer.
        return float("nan")
    return numerator / denominator


# ---------------------------------------------------------------------------
# Debt aggregation
# ---------------------------------------------------------------------------

def total_debt(
    long_term_debt: float,
    current_debt: float = 0.0,
    short_term_borrowings: float = 0.0,
) -> float:
    """Total gross debt = LT debt + current portion of LT debt + ST borrowings."""
    return long_term_debt + current_debt + short_term_borrowings


def net_debt(
    gross_total_debt: float,
    cash_and_equivalents: float,
    short_term_investments: float = 0.0,
) -> float:
    """Net debt = gross debt - (cash & equivalents + short-term investments)."""
    return gross_total_debt - (cash_and_equivalents + short_term_investments)


def ebitda(operating_income: float, depreciation_amortization: float) -> float:
    """EBITDA = Operating Income (EBIT) + D&A. See module docstring."""
    return operating_income + depreciation_amortization


# ---------------------------------------------------------------------------
# Leverage
# ---------------------------------------------------------------------------

def debt_to_equity(gross_total_debt: float, stockholders_equity: float) -> float:
    """D/E. Negative equity yields a negative ratio, which is real (flag it upstream)."""
    return _safe_div(gross_total_debt, stockholders_equity)


def debt_to_ebitda(gross_total_debt: float, ebitda_value: float) -> float:
    return _safe_div(gross_total_debt, ebitda_value)


def net_debt_to_ebitda(net_debt_value: float, ebitda_value: float) -> float:
    return _safe_div(net_debt_value, ebitda_value)


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------

def interest_coverage(ebit: float, interest_expense: float) -> float:
    """EBIT / Interest. Zero interest -> inf (no interest burden)."""
    if interest_expense == 0:
        return float("inf")
    return ebit / interest_expense


def ebitda_coverage(ebitda_value: float, interest_expense: float) -> float:
    """EBITDA / Interest. Zero interest -> inf."""
    if interest_expense == 0:
        return float("inf")
    return ebitda_value / interest_expense


# ---------------------------------------------------------------------------
# Liquidity
# ---------------------------------------------------------------------------

def current_ratio(current_assets: float, current_liabilities: float) -> float:
    return _safe_div(current_assets, current_liabilities)


def quick_ratio(
    current_assets: float,
    inventory: float,
    current_liabilities: float,
) -> float:
    """(Current Assets - Inventory) / Current Liabilities."""
    return _safe_div(current_assets - inventory, current_liabilities)


def cash_ratio(
    cash_and_equivalents: float,
    short_term_investments: float,
    current_liabilities: float,
) -> float:
    return _safe_div(
        cash_and_equivalents + short_term_investments, current_liabilities
    )


# ---------------------------------------------------------------------------
# Convenience: full snapshot from raw line items
# ---------------------------------------------------------------------------

def leverage_snapshot(fin: dict) -> dict:
    """
    Build a full leverage/coverage/liquidity snapshot from a dict of raw line
    items. Missing optional items default to 0. Keys expected:

        operating_income, depreciation_amortization, interest_expense,
        long_term_debt, current_debt, short_term_borrowings,
        cash, short_term_investments, stockholders_equity,
        current_assets, current_liabilities, inventory

    Returns a flat dict of computed metrics.
    """
    g = fin.get
    debt = total_debt(
        g("long_term_debt", 0.0),
        g("current_debt", 0.0),
        g("short_term_borrowings", 0.0),
    )
    nd = net_debt(debt, g("cash", 0.0), g("short_term_investments", 0.0))
    eb = ebitda(g("operating_income", 0.0), g("depreciation_amortization", 0.0))
    ebit = g("operating_income", 0.0)

    return {
        "total_debt": debt,
        "net_debt": nd,
        "ebitda": eb,
        "debt_to_equity": debt_to_equity(debt, g("stockholders_equity", 0.0)),
        "debt_to_ebitda": debt_to_ebitda(debt, eb),
        "net_debt_to_ebitda": net_debt_to_ebitda(nd, eb),
        "interest_coverage": interest_coverage(ebit, g("interest_expense", 0.0)),
        "ebitda_coverage": ebitda_coverage(eb, g("interest_expense", 0.0)),
        "current_ratio": current_ratio(
            g("current_assets", 0.0), g("current_liabilities", 0.0)
        ),
        "quick_ratio": quick_ratio(
            g("current_assets", 0.0),
            g("inventory", 0.0),
            g("current_liabilities", 0.0),
        ),
        "cash_ratio": cash_ratio(
            g("cash", 0.0),
            g("short_term_investments", 0.0),
            g("current_liabilities", 0.0),
        ),
    }
