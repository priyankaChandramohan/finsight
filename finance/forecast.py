"""
finance/forecast.py

Covenant breach forecaster. Given the recent history of a covenant metric's
numerator and denominator (for example Net Debt and EBITDA), project each
forward on its own trend and find the first future period where the recomputed
ratio crosses the covenant threshold.

This is an early-warning indicator, not a forecast. Linear or geometric
extrapolation of a few periods is deliberately simple; its job is to answer
"if recent trends hold, roughly when does headroom run out?" Treat the output
as a flag that invites a real projection, and always show the assumption.

Projects numerator and denominator SEPARATELY rather than extrapolating the
ratio directly, because a ratio's path is driven by two moving parts and
projecting the ratio alone hides which one is doing the damage.
"""

from __future__ import annotations

import math


def linear_slope(values: list[float]) -> float:
    """Ordinary least squares slope of values against index 0..n-1."""
    n = len(values)
    if n < 2:
        raise ValueError("need at least two points for a slope")
    xs = list(range(n))
    sx = sum(xs)
    sy = sum(values)
    sxy = sum(x * y for x, y in zip(xs, values))
    sxx = sum(x * x for x in xs)
    denom = n * sxx - sx * sx
    if denom == 0:
        return 0.0
    return (n * sxy - sx * sy) / denom


def cagr(values: list[float]) -> float:
    """Compound growth per period from first to last. Requires positive endpoints."""
    n = len(values)
    if n < 2:
        raise ValueError("need at least two points for a growth rate")
    first, last = values[0], values[-1]
    if first <= 0 or last <= 0:
        raise ValueError("cagr requires positive first and last values")
    return (last / first) ** (1 / (n - 1)) - 1


def _project(values: list[float], periods: int, method: str) -> list[float]:
    """Project `periods` steps ahead from the last observed value."""
    last = values[-1]
    if method == "linear":
        slope = linear_slope(values)
        return [last + slope * t for t in range(1, periods + 1)]
    if method == "cagr":
        g = cagr(values)
        return [last * (1 + g) ** t for t in range(1, periods + 1)]
    raise ValueError("method must be 'linear' or 'cagr'")


def forecast_covenant_breach(
    numerator_hist: list[float],
    denominator_hist: list[float],
    threshold: float,
    direction: str = "max",
    horizon: int = 8,
    method: str = "linear",
) -> dict:
    """
    direction="max": breach when projected ratio > threshold (e.g. Net Debt/EBITDA ceiling)
    direction="min": breach when projected ratio < threshold (e.g. coverage floor)

    Returns projected ratios, the first breach period (1-indexed periods ahead)
    or None, the current ratio and headroom, and a plain-language note.
    """
    if direction not in ("max", "min"):
        raise ValueError("direction must be 'max' or 'min'")

    num_proj = _project(numerator_hist, horizon, method)
    den_proj = _project(denominator_hist, horizon, method)

    projected_ratio: list[float] = []
    breach_period = None
    for t, (num, den) in enumerate(zip(num_proj, den_proj), start=1):
        ratio = num / den if den != 0 else float("nan")
        projected_ratio.append(ratio)
        if breach_period is None and not math.isnan(ratio):
            breached = ratio > threshold if direction == "max" else ratio < threshold
            if breached:
                breach_period = t

    current_ratio = (
        numerator_hist[-1] / denominator_hist[-1]
        if denominator_hist[-1] != 0
        else float("nan")
    )
    current_headroom = (
        threshold - current_ratio if direction == "max" else current_ratio - threshold
    )

    if breach_period is None:
        note = (
            f"No breach within {horizon} periods if the {method} trend holds. "
            f"Current headroom is {current_headroom:.2f}x."
        )
    else:
        note = (
            f"On the {method} trend, the ratio crosses the {threshold:.2f}x line "
            f"in about {breach_period} period(s). Indicative early warning, not a forecast."
        )

    return {
        "current_ratio": current_ratio,
        "current_headroom": current_headroom,
        "threshold": threshold,
        "direction": direction,
        "method": method,
        "horizon": horizon,
        "projected_ratio": projected_ratio,
        "breach_period": breach_period,
        "note": note,
    }
