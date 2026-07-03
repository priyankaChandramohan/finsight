"""
parsing/sections.py

Split a cleaned 10-K / 10-Q into named sections so retrieval can be filtered by
section (Risk Factors, MD&A, the debt footnote, etc.) and citations can name
the section they came from.

The splitter is regex-based on the standard SEC "Item N." headers. It is a
best-effort parser: filings vary, so unmatched text falls into an "Other"
bucket rather than being dropped.
"""

from __future__ import annotations

import re

# Canonical items we care about, in filing order. Keys are display names.
ITEM_PATTERNS = [
    ("Item 1 - Business", r"item\s*1\.?\s*business"),
    ("Item 1A - Risk Factors", r"item\s*1a\.?\s*risk\s*factors"),
    ("Item 3 - Legal Proceedings", r"item\s*3\.?\s*legal\s*proceedings"),
    ("Item 7 - MD&A", r"item\s*7\.?\s*management.s\s*discussion"),
    ("Item 7A - Market Risk", r"item\s*7a\.?\s*quantitative\s*and\s*qualitative"),
    ("Item 8 - Financial Statements", r"item\s*8\.?\s*financial\s*statements"),
]


def _clean(text: str) -> str:
    text = re.sub(r"\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sections(text: str) -> dict[str, str]:
    """
    Return {section_name: section_text}. Anything before the first matched item
    or between unmatched regions is collected under 'Other'.
    """
    text = _clean(text)
    lower = text.lower()

    # Find the start offset of each item header.
    hits = []
    for name, pat in ITEM_PATTERNS:
        m = re.search(pat, lower)
        if m:
            hits.append((m.start(), name))
    hits.sort()

    sections: dict[str, str] = {}
    if not hits:
        return {"Other": text}

    # Text before the first header.
    if hits[0][0] > 0:
        sections["Other"] = text[: hits[0][0]].strip()

    for i, (start, name) in enumerate(hits):
        end = hits[i + 1][0] if i + 1 < len(hits) else len(text)
        body = text[start:end].strip()
        if body:
            sections[name] = body
    return sections


DEBT_HINTS = re.compile(r"(covenant|indenture|revolving credit|term loan|leverage ratio|notes? payable|long-term debt)", re.I)


def find_debt_passages(text: str, window: int = 1500) -> list[str]:
    """
    Pull passages likely to discuss debt and covenants, for the covenant tab's
    'disclosed language' feature. Returns text windows around each hint.
    """
    text = _clean(text)
    passages, seen = [], set()
    for m in DEBT_HINTS.finditer(text):
        start = max(0, m.start() - window // 2)
        end = min(len(text), m.start() + window // 2)
        key = (start // window)
        if key in seen:
            continue
        seen.add(key)
        passages.append(text[start:end].strip())
    return passages[:10]
