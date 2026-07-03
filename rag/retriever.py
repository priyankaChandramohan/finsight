"""
rag/retriever.py

Retrieve the most relevant filing chunks for a question. Embeds the query with
the same backend used to build the index, searches the company's FAISS index,
and optionally filters by section.
"""

from __future__ import annotations

import numpy as np

import config
from embeddings.store import embed, load_index


def retrieve(
    ticker: str,
    question: str,
    top_k: int = config.RETRIEVAL_TOP_K,
    section_filter: str | None = None,
) -> list[dict]:
    """Return up to top_k chunk dicts, most similar first."""
    index, chunks = load_index(ticker)
    if index is None:
        return []

    candidates = list(range(len(chunks)))
    if section_filter:
        candidates = [i for i in candidates if chunks[i]["section"] == section_filter]
        if not candidates:
            candidates = list(range(len(chunks)))  # fall back to all sections

    qvec = embed([question])
    # Search wide, then keep the top_k that pass the section filter.
    search_k = min(len(chunks), max(top_k * 4, top_k))
    scores, idx = index.search(np.asarray(qvec, dtype="float32"), search_k)

    allowed = set(candidates)
    results = []
    for score, i in zip(scores[0], idx[0]):
        if i == -1 or i not in allowed:
            continue
        hit = dict(chunks[i])
        hit["score"] = float(score)
        results.append(hit)
        if len(results) >= top_k:
            break
    return results
