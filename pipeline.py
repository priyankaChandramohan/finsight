"""
pipeline.py

One-shot build: for each company in config.COMPANIES, download filings and
company facts, parse statements, chunk and embed filings, and persist a FAISS
index. Run this once (and after cache resets) before launching the app.

    python pipeline.py            # all companies
    python pipeline.py AAPL VZ    # a subset
"""

from __future__ import annotations

import json
import logging
import sys

import config
from ingestion.edgar import load_company_filings
from parsing.xbrl import build_statements, to_millions
from embeddings.store import build_chunks_for_filing, build_index

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("finsight.pipeline")


def build_company(ticker: str) -> None:
    info = config.COMPANIES[ticker]
    cik = info["cik"]
    log.info("=== %s (%s) ===", ticker, info["name"])

    # 1. Structured financials from XBRL companyfacts.
    statements = build_statements(cik)
    statements_m = to_millions(statements)
    out_path = config.STATEMENTS_DIR / f"{ticker}.json"
    out_path.write_text(
        json.dumps({str(k): v for k, v in statements_m.items()}, indent=2),
        encoding="utf-8",
    )
    log.info("parsed %d fiscal years of statements", len(statements_m))

    # 2. Filings text for RAG.
    filings = load_company_filings(cik)
    log.info("downloaded %d filings", len(filings))

    # 3. Chunk, embed, index.
    chunks = []
    for meta in filings:
        chunks.extend(build_chunks_for_filing(meta, ticker))
    log.info("built %d chunks; embedding and indexing...", len(chunks))
    build_index(ticker, chunks)
    log.info("index written for %s", ticker)


def main(tickers: list[str]) -> None:
    for t in tickers:
        if t not in config.COMPANIES:
            log.warning("skipping unknown ticker %s", t)
            continue
        try:
            build_company(t)
        except Exception as exc:  # keep going on one company's failure
            log.exception("failed to build %s: %s", t, exc)


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args if args else list(config.COMPANIES.keys()))
