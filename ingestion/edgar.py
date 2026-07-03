"""
ingestion/edgar.py

Download 10-K and 10-Q filings from SEC EDGAR and return cleaned text plus the
metadata needed for citations (accession number, form type, filing date,
period of report).

Uses the SEC submissions API to locate filings and fetches the primary
document. HTML is stripped to text with BeautifulSoup.
"""

from __future__ import annotations

import json
import re

import warnings

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

import config

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"

HEADERS = {"User-Agent": config.SEC_USER_AGENT}


def _get_json(url: str) -> dict:
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def list_filings(cik: int, forms=("10-K", "10-Q"), limit_per_form=5) -> list[dict]:
    """Return recent filings metadata for the given form types."""
    data = _get_json(SUBMISSIONS_URL.format(cik=cik))
    recent = data["filings"]["recent"]
    rows = zip(
        recent["accessionNumber"], recent["form"], recent["filingDate"],
        recent["reportDate"], recent["primaryDocument"],
    )
    counts = {f: 0 for f in forms}
    out = []
    for acc, form, filed, report, doc in rows:
        if form not in forms:
            continue
        if counts[form] >= limit_per_form:
            continue
        counts[form] += 1
        out.append({
            "cik": cik, "accession_no": acc, "form_type": form,
            "filing_date": filed, "report_date": report, "primary_doc": doc,
        })
        if all(counts[f] >= limit_per_form for f in forms):
            break
    return out


def fetch_filing_text(meta: dict, cache: bool = True) -> str:
    """Download a filing's primary document and return cleaned text."""
    acc_nodash = meta["accession_no"].replace("-", "")
    cache_path = config.FILINGS_DIR / f"{meta['accession_no']}.txt"
    if cache and cache_path.exists():
        return cache_path.read_text(encoding="utf-8")

    url = ARCHIVE_URL.format(cik=meta["cik"], acc_nodash=acc_nodash, doc=meta["primary_doc"])
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if cache:
        cache_path.write_text(text, encoding="utf-8")
    return text


def load_company_filings(cik: int) -> list[dict]:
    """Fetch metadata + cleaned text for a company's recent 10-K and 10-Qs."""
    filings = list_filings(cik, forms=("10-K",), limit_per_form=1)
    filings += list_filings(cik, forms=("10-Q",), limit_per_form=4)
    for meta in filings:
        meta["text"] = fetch_filing_text(meta)
    return filings
