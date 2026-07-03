"""
finance/__init__.py

Public API for the finance engine. Everything here is a pure function with no
I/O and no LLM calls, so it can be unit-tested in isolation and reused outside
the app.
"""

from finance.ratios import (
    total_debt,
    net_debt,
    ebitda,
    debt_to_equity,
    debt_to_ebitda,
    net_debt_to_ebitda,
    interest_coverage,
    ebitda_coverage,
    current_ratio,
    quick_ratio,
    cash_ratio,
    leverage_snapshot,
)
from finance.covenants import (
    CovenantResult,
    evaluate_covenant,
    evaluate_covenant_package,
    fixed_charge_coverage,
    DEFAULT_THRESHOLDS,
)
from finance.dcf import (
    unlevered_fcf,
    gordon_terminal_value,
    present_value,
    enterprise_value,
    implied_share_price,
    sensitivity_table,
)
from finance.bridges import (
    ebitda_margin_bridge,
    ebit_line_item_bridge,
    fcf_bridge,
)
from finance.forecast import (
    linear_slope,
    cagr,
    forecast_covenant_breach,
)

__all__ = [
    # ratios
    "total_debt", "net_debt", "ebitda", "debt_to_equity", "debt_to_ebitda",
    "net_debt_to_ebitda", "interest_coverage", "ebitda_coverage",
    "current_ratio", "quick_ratio", "cash_ratio", "leverage_snapshot",
    # covenants
    "CovenantResult", "evaluate_covenant", "evaluate_covenant_package",
    "fixed_charge_coverage", "DEFAULT_THRESHOLDS",
    # dcf
    "unlevered_fcf", "gordon_terminal_value", "present_value",
    "enterprise_value", "implied_share_price", "sensitivity_table",
    # bridges
    "ebitda_margin_bridge", "ebit_line_item_bridge", "fcf_bridge",
    # forecast
    "linear_slope", "cagr", "forecast_covenant_breach",
]
