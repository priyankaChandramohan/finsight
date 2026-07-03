"""
rag/client.py

Thin wrapper around the Anthropic Messages API for FinSight's cited answers.
Retrieval happens in rag.retriever; this module only synthesizes the answer
from the retrieved context using the citation-enforcing system prompt.
"""

from __future__ import annotations

import config
from rag.retriever import retrieve
from rag.system_prompt import build_messages, citation_map


def answer_question(
    ticker: str,
    question: str,
    section_filter: str | None = None,
) -> dict:
    """
    Retrieve context and ask Claude for a cited answer. Returns:
        {answer, sources (citation map), chunks (raw retrieved chunks)}
    """
    chunks = retrieve(ticker, question, section_filter=section_filter)
    if not chunks:
        return {
            "answer": "No index found for this company yet. Run the pipeline to "
                      "build it, then ask again.",
            "sources": {},
            "chunks": [],
        }

    system, messages = build_messages(question, chunks)

    from anthropic import Anthropic
    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    resp = client.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=1024,
        system=system,
        messages=messages,
    )
    answer = "".join(block.text for block in resp.content if block.type == "text")

    return {
        "answer": answer,
        "sources": citation_map(chunks),
        "chunks": chunks,
    }
