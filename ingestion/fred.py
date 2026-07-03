"""
ingestion/fred.py

Pull macro series from FRED for the DCF discount-rate context panel and macro
commentary. Falls back gracefully if no key is set so the rest of the app runs.
"""

from __future__ import annotations

import config


def fetch_macro() -> dict[str, dict]:
    """
    Return {series_id: {"label": str, "latest": float, "date": str}} for the
    configured FRED series. Returns an empty dict if fredapi or the key is
    unavailable, so the app degrades gracefully.
    """
    if not config.FRED_API_KEY:
        return {}
    try:
        from fredapi import Fred
    except ImportError:
        return {}

    fred = Fred(api_key=config.FRED_API_KEY)
    out = {}
    for series_id, label in config.FRED_SERIES.items():
        try:
            s = fred.get_series(series_id).dropna()
            if len(s):
                out[series_id] = {
                    "label": label,
                    "latest": float(s.iloc[-1]),
                    "date": str(s.index[-1].date()),
                }
        except Exception:
            continue
    return out
