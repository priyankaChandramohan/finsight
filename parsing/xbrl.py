"""
parsing/xbrl.py

Turn the SEC XBRL companyfacts JSON into tidy per-fiscal-year statement dicts
that the finance engine consumes. This is the load-bearing bridge between raw
filings and the calculations, so it is written defensively:

- Each logical field maps to a primary US-GAAP tag plus documented fallbacks.
- Duration facts (income, cash flow) are kept only when the reported period is
  roughly a full year, so quarterly and comparative stubs do not leak in.
- When the same fiscal year appears more than once (original filing plus later
  comparatives or restatements), the most recently filed value wins.
- A missing tag is logged and left as None rather than silently defaulting to
  zero, so a gap is visible instead of quietly wrong.

Real-world XBRL is messy. Treat this as a solid v1 mapping and spot-check the
extracted numbers against the actual 10-K for each company, which the README
tells the user to do.
"""

from __future__ import annotations

import json
import logging
from datetime import date

import requests

import config

logger = logging.getLogger("finsight.xbrl")

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# field -> (kind, [primary tag, fallback tags...], unit)
TAG_MAP: dict[str, dict] = {
    "revenue": {"kind": "duration", "unit": "USD", "tags": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues", "SalesRevenueNet"]},
    "cogs": {"kind": "duration", "unit": "USD", "tags": [
        "CostOfGoodsAndServicesSold", "CostOfRevenue"]},
    "operating_income": {"kind": "duration", "unit": "USD", "tags": [
        "OperatingIncomeLoss"]},
    "interest_expense": {"kind": "duration", "unit": "USD", "tags": [
        "InterestExpense", "InterestExpenseNonoperating", "InterestAndDebtExpense"]},
    "income_tax": {"kind": "duration", "unit": "USD", "tags": [
        "IncomeTaxExpenseBenefit"]},
    "net_income": {"kind": "duration", "unit": "USD", "tags": [
        "NetIncomeLoss"]},
    "sga": {"kind": "duration", "unit": "USD", "tags": [
        "SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"]},
    "rnd": {"kind": "duration", "unit": "USD", "tags": [
        "ResearchAndDevelopmentExpense"]},
    "depreciation_amortization": {"kind": "duration", "unit": "USD", "tags": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization"]},
    "operating_cash_flow": {"kind": "duration", "unit": "USD", "tags": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]},
    "capex": {"kind": "duration", "unit": "USD", "tags": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets"]},
    "current_assets": {"kind": "instant", "unit": "USD", "tags": ["AssetsCurrent"]},
    "current_liabilities": {"kind": "instant", "unit": "USD", "tags": ["LiabilitiesCurrent"]},
    "cash": {"kind": "instant", "unit": "USD", "tags": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]},
    "short_term_investments": {"kind": "instant", "unit": "USD", "tags": [
        "ShortTermInvestments"]},
    "long_term_debt": {"kind": "instant", "unit": "USD", "tags": [
        "LongTermDebtNoncurrent", "LongTermDebt"]},
    "current_debt": {"kind": "instant", "unit": "USD", "tags": [
        "LongTermDebtCurrent", "DebtCurrent"]},
    "short_term_borrowings": {"kind": "instant", "unit": "USD", "tags": [
        "ShortTermBorrowings"]},
    "stockholders_equity": {"kind": "instant", "unit": "USD", "tags": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]},
    "inventory": {"kind": "instant", "unit": "USD", "tags": ["InventoryNet"]},
    "accounts_receivable": {"kind": "instant", "unit": "USD", "tags": [
        "AccountsReceivableNetCurrent"]},
    "accounts_payable": {"kind": "instant", "unit": "USD", "tags": [
        "AccountsPayableCurrent"]},
    "diluted_shares": {"kind": "duration", "unit": "shares", "tags": [
        "WeightedAverageNumberOfDilutedSharesOutstanding"]},
}


def _days_between(start: str, end: str) -> int:
    y0, m0, d0 = (int(x) for x in start.split("-"))
    y1, m1, d1 = (int(x) for x in end.split("-"))
    return (date(y1, m1, d1) - date(y0, m0, d0)).days


def fetch_companyfacts(cik: int, cache: bool = True) -> dict:
    """Fetch (and cache) the companyfacts JSON for a CIK."""
    path = config.FACTS_DIR / f"CIK{cik:010d}.json"
    if cache and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    url = COMPANYFACTS_URL.format(cik=cik)
    resp = requests.get(url, headers={"User-Agent": config.SEC_USER_AGENT}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if cache:
        path.write_text(json.dumps(data), encoding="utf-8")
    return data


def _annual_values(facts: dict, tag: str, kind: str, unit: str) -> dict[int, float]:
    """Extract {fiscal_year: value} for one tag from the us-gaap fact block."""
    node = facts.get("facts", {}).get("us-gaap", {}).get(tag)
    if not node:
        return {}
    series = node.get("units", {}).get(unit)
    if not series:
        return {}

    best: dict[int, dict] = {}   # fy -> chosen fact (latest filed)
    for f in series:
        form = f.get("form", "")
        if not form.startswith("10-K"):
            continue
        if f.get("fp") != "FY":
            continue
        fy = f.get("fy")
        if fy is None:
            continue
        if kind == "duration":
            start, end = f.get("start"), f.get("end")
            if not start or not end:
                continue
            if _days_between(start, end) < 300:   # drop non-annual periods
                continue
        chosen = best.get(fy)
        if chosen is None or f.get("filed", "") >= chosen.get("filed", ""):
            best[fy] = f
    return {fy: f.get("val") for fy, f in best.items()}


def _resolve_field(facts: dict, field: str, spec: dict) -> dict[int, float]:
    """Try the primary tag then fallbacks; return {fy: value}."""
    for tag in spec["tags"]:
        values = _annual_values(facts, tag, spec["kind"], spec["unit"])
        if values:
            if tag != spec["tags"][0]:
                logger.info("field %s resolved via fallback tag %s", field, tag)
            return values
    logger.warning("field %s: no value found among tags %s", field, spec["tags"])
    return {}


def build_statements(cik: int, cache: bool = True) -> dict[int, dict]:
    """
    Build {fiscal_year: {field: value}} for a company. Values are raw USD
    (dollars), not millions. Downstream display should scale to millions.
    Missing fields are omitted for that year and logged.
    """
    facts = fetch_companyfacts(cik, cache=cache)
    by_field = {field: _resolve_field(facts, field, spec) for field, spec in TAG_MAP.items()}

    years = sorted({fy for values in by_field.values() for fy in values})
    statements: dict[int, dict] = {}
    for fy in years:
        row = {field: by_field[field].get(fy) for field in TAG_MAP}
        statements[fy] = {k: v for k, v in row.items() if v is not None}
    return statements


def latest_years(statements: dict[int, dict], n: int = 5) -> list[int]:
    return sorted(statements.keys())[-n:]


def to_millions(statements: dict[int, dict]) -> dict[int, dict]:
    """Scale all USD fields to millions; leave share counts as-is."""
    out: dict[int, dict] = {}
    for fy, row in statements.items():
        scaled = {}
        for k, v in row.items():
            if k == "diluted_shares":
                scaled[k] = v
            else:
                scaled[k] = v / 1_000_000 if v is not None else None
        out[fy] = scaled
    return out
