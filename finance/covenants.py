"""
finance/covenants.py

Evaluate a company against standard leveraged-loan / high-yield maintenance
covenants. Thresholds are ILLUSTRATIVE DEFAULTS, not the real credit agreement.
Real covenants and their exact definitions come from the debt indenture; the
build should let a user override every threshold per company.

Status logic:
    Pass   - comfortably on the right side of the threshold
    Watch  - on the right side but within the cushion band (default 15%)
    Breach - on the wrong side of the threshold
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class CovenantResult:
    name: str
    current_value: float
    threshold: float
    direction: str          # "max" (current must be <= threshold) or "min"
    headroom_abs: float      # positive = safe, negative = breach
    headroom_pct: float      # headroom relative to the threshold
    status: str              # "Pass" | "Watch" | "Breach"


def evaluate_covenant(
    name: str,
    current_value: float,
    threshold: float,
    direction: str,
    watch_band: float = 0.15,
) -> CovenantResult:
    """
    direction="max": covenant satisfied when current_value <= threshold
                     (e.g. Net Debt/EBITDA must stay below a ceiling).
    direction="min": covenant satisfied when current_value >= threshold
                     (e.g. interest coverage must stay above a floor).

    watch_band is a fraction of the threshold. If the metric is on the safe
    side but within that band of the line, status is "Watch".
    """
    if direction not in ("max", "min"):
        raise ValueError("direction must be 'max' or 'min'")

    if math.isnan(current_value):
        return CovenantResult(
            name, current_value, threshold, direction,
            float("nan"), float("nan"), "Unknown",
        )

    band = abs(threshold) * watch_band

    if direction == "max":
        headroom_abs = threshold - current_value        # >0 safe
        breached = current_value > threshold
        watch = (not breached) and (headroom_abs <= band)
    else:  # min
        headroom_abs = current_value - threshold        # >0 safe
        breached = current_value < threshold
        watch = (not breached) and (headroom_abs <= band)

    headroom_pct = headroom_abs / threshold if threshold != 0 else float("nan")

    if breached:
        status = "Breach"
    elif watch:
        status = "Watch"
    else:
        status = "Pass"

    return CovenantResult(
        name, current_value, threshold, direction,
        headroom_abs, headroom_pct, status,
    )


# Default covenant package. Override per company from the credit agreement.
DEFAULT_THRESHOLDS = {
    "max_total_net_leverage": 4.0,   # Net Debt / EBITDA
    "min_interest_coverage": 3.0,    # EBITDA / Interest
    "min_fixed_charge_coverage": 1.25,
    "min_liquidity": 500.0,          # cash + undrawn revolver, USD millions
}


def evaluate_covenant_package(
    net_debt_to_ebitda: float,
    ebitda_interest_coverage: float,
    fixed_charge_coverage: float,
    liquidity: float,
    thresholds: dict | None = None,
    watch_band: float = 0.15,
) -> list[CovenantResult]:
    """Run the standard four-covenant package and return results sorted so that
    Breach and Watch items surface first (that is what the UI leads with)."""
    t = {**DEFAULT_THRESHOLDS, **(thresholds or {})}

    results = [
        evaluate_covenant(
            "Max Total Net Leverage (Net Debt/EBITDA)",
            net_debt_to_ebitda, t["max_total_net_leverage"], "max", watch_band,
        ),
        evaluate_covenant(
            "Min Interest Coverage (EBITDA/Interest)",
            ebitda_interest_coverage, t["min_interest_coverage"], "min", watch_band,
        ),
        evaluate_covenant(
            "Min Fixed Charge Coverage",
            fixed_charge_coverage, t["min_fixed_charge_coverage"], "min", watch_band,
        ),
        evaluate_covenant(
            "Min Liquidity",
            liquidity, t["min_liquidity"], "min", watch_band,
        ),
    ]

    order = {"Breach": 0, "Watch": 1, "Pass": 2, "Unknown": 3}
    return sorted(results, key=lambda r: order[r.status])


def fixed_charge_coverage(
    ebitda_value: float,
    capex: float,
    interest_expense: float,
    scheduled_debt_amortization: float = 0.0,
) -> float:
    """(EBITDA - Capex) / (Interest + scheduled debt amortization)."""
    denom = interest_expense + scheduled_debt_amortization
    if denom == 0:
        return float("inf")
    return (ebitda_value - capex) / denom
