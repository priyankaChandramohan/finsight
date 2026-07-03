"""
embeddings/store.py

Chunk filing sections, embed them, and build a persisted FAISS index per
company. Retrieval logic is kept explicit rather than hidden behind LangChain
so the mechanics are inspectable.

Embeddings backend is pluggable via config.EMBEDDINGS_BACKEND:
  - "sentence_transformers": local, no API key, heavier (pulls torch)
  - "voyage": Voyage AI API, light, needs VOYAGE_API_KEY

Both return L2-normalized float32 vectors so an inner-product FAISS index is a
cosine-similarity search.
"""

from __future__ import annotations

import json
import pickle

import numpy as np

import config
from parsing.sections import split_sections


# ---------------------------------------------------------------------------
# Chunking (approximate token counting by whitespace words; good enough here)
# ---------------------------------------------------------------------------
def chunk_text(text: str, chunk_tokens: int, overlap: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    step = max(1, chunk_tokens - overlap)
    chunks = []
    for start in range(0, len(words), step):
        piece = words[start : start + chunk_tokens]
        if piece:
            chunks.append(" ".join(piece))
        if start + chunk_tokens >= len(words):
            break
    return chunks


def build_chunks_for_filing(meta: dict, ticker: str) -> list[dict]:
    """Split a filing into sections, chunk each, and attach citation metadata."""
    sections = split_sections(meta["text"])
    out = []
    for section, body in sections.items():
        for i, piece in enumerate(chunk_text(body, config.CHUNK_TOKENS, config.CHUNK_OVERLAP)):
            out.append({
                "ticker": ticker,
                "form_type": meta["form_type"],
                "fiscal_period": meta.get("report_date", ""),
                "filing_date": meta.get("filing_date", ""),
                "accession_no": meta["accession_no"],
                "section": section,
                "chunk_id": f"{meta['accession_no']}::{section}::{i}",
                "text": piece,
            })
    return out


# ---------------------------------------------------------------------------
# Embedding backends
# ---------------------------------------------------------------------------
_st_model = None


def _embed_sentence_transformers(texts: list[str]) -> np.ndarray:
    global _st_model
    if _st_model is None:
        from sentence_transformers import SentenceTransformer
        _st_model = SentenceTransformer(config.ST_EMBED_MODEL)
    vecs = _st_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return np.asarray(vecs, dtype="float32")


def _embed_voyage(texts: list[str]) -> np.ndarray:
    import voyageai
    client = voyageai.Client(api_key=config.VOYAGE_API_KEY)
    resp = client.embed(texts, model=config.VOYAGE_EMBED_MODEL, input_type="document")
    arr = np.asarray(resp.embeddings, dtype="float32")
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


def embed(texts: list[str]) -> np.ndarray:
    if config.EMBEDDINGS_BACKEND == "voyage":
        return _embed_voyage(texts)
    return _embed_sentence_transformers(texts)


# ---------------------------------------------------------------------------
# Index build / persist / load
# ---------------------------------------------------------------------------
def build_index(ticker: str, chunks: list[dict]) -> None:
    """Embed chunks, build a FAISS inner-product index, and persist it."""
    import faiss

    if not chunks:
        return
    vectors = embed([c["text"] for c in chunks])
    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(vectors)

    faiss.write_index(index, str(config.INDEX_DIR / f"{ticker}.faiss"))
    with open(config.INDEX_DIR / f"{ticker}.meta.pkl", "wb") as fh:
        pickle.dump(chunks, fh)


def load_index(ticker: str):
    """Return (faiss_index, chunk_metadata_list) or (None, None) if not built."""
    import faiss

    index_path = config.INDEX_DIR / f"{ticker}.faiss"
    meta_path = config.INDEX_DIR / f"{ticker}.meta.pkl"
    if not index_path.exists() or not meta_path.exists():
        return None, None
    index = faiss.read_index(str(index_path))
    with open(meta_path, "rb") as fh:
        chunks = pickle.load(fh)
    return index, chunks
