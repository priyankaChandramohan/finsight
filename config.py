"""
config.py

Central configuration. Edit COMPANIES, SEC_USER_AGENT, and model names here.
Everything else reads from this module so there is a single source of truth.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Keys (loaded from .env; never hard-code)
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
FRED_API_KEY = os.getenv("FRED_API_KEY", "")

# SEC requires a descriptive User-Agent with a contact. EDIT THIS.
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "FinSight Research contact@example.com")

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")

# Embeddings backend: "sentence_transformers" (local, no key, heavier) or
# "voyage" (API, light, needs VOYAGE_API_KEY).
EMBEDDINGS_BACKEND = os.getenv("EMBEDDINGS_BACKEND", "sentence_transformers")
ST_EMBED_MODEL = os.getenv("ST_EMBED_MODEL", "all-MiniLM-L6-v2")
VOYAGE_API_KEY = os.getenv("VOYAGE_API_KEY", "")
VOYAGE_EMBED_MODEL = os.getenv("VOYAGE_EMBED_MODEL", "voyage-3-lite")

# ---------------------------------------------------------------------------
# Company set (ticker -> CIK). CIKs are the SEC EDGAR central index keys.
# Pick names spanning capital structures so the leverage and covenant
# modules have range: cash-rich, retailer, high-debt telecom, industrial
# cyclical, levered consumer staples.
# ---------------------------------------------------------------------------
COMPANIES = {
    "AAPL": {"cik": 320193, "name": "Apple Inc."},
    "COST": {"cik": 909832, "name": "Costco Wholesale Corp."},
    "VZ":   {"cik": 732712, "name": "Verizon Communications Inc."},
    "CAT":  {"cik": 18230,  "name": "Caterpillar Inc."},
    "KHC":  {"cik": 1637459, "name": "The Kraft Heinz Company"},
}

# ---------------------------------------------------------------------------
# Covenant thresholds (illustrative defaults; real ones come from the credit
# agreement). Override per company here if you have the actual terms.
# ---------------------------------------------------------------------------
COVENANT_THRESHOLDS = {
    "max_total_net_leverage": 4.0,
    "min_interest_coverage": 3.0,
    "min_fixed_charge_coverage": 1.25,
    "min_liquidity": 500.0,   # USD millions
}
COVENANT_WATCH_BAND = 0.15    # within 15% of the line -> "Watch"

# ---------------------------------------------------------------------------
# FRED macro series
# ---------------------------------------------------------------------------
FRED_SERIES = {
    "DGS10": "10-Year Treasury Yield",
    "DFF": "Effective Federal Funds Rate",
    "CPIAUCSL": "CPI (All Urban Consumers)",
}

# ---------------------------------------------------------------------------
# Retrieval / chunking
# ---------------------------------------------------------------------------
CHUNK_TOKENS = 800
CHUNK_OVERLAP = 120
RETRIEVAL_TOP_K = 6

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
FILINGS_DIR = DATA_DIR / "filings"
FACTS_DIR = DATA_DIR / "companyfacts"
INDEX_DIR = DATA_DIR / "indexes"
STATEMENTS_DIR = DATA_DIR / "statements"

for _d in (DATA_DIR, FILINGS_DIR, FACTS_DIR, INDEX_DIR, STATEMENTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
