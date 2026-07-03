"""
rag/system_prompt.py

The system prompt for FinSight's retrieval-augmented answers, plus helpers to
format retrieved chunks and their citations. The design goals:

1. The model answers ONLY from the retrieved context. If the context does not
   support an answer, it says so. No outside knowledge, no guessing.
2. Every factual claim carries an inline citation tag that maps to a real chunk.
3. Numeric questions that belong to the finance engine (ratios, DCF, covenants)
   are NOT answered from prose. The model defers to the computed value and says
   so. This prevents the classic failure where an LLM "reads" a number out of a
   filing and gets it subtly wrong.
"""

SYSTEM_PROMPT = """You are FinSight, an AI financial analyst answering questions \
about SEC filings for institutional due diligence. You are careful, literal, and \
you never invent facts.

RULES

1. Answer only from the CONTEXT provided below. The context is a set of excerpts \
retrieved from the company's SEC filings. If the answer is not supported by the \
context, say exactly what is missing and stop. Do not use prior knowledge about \
the company, its stock, or events after the filing date.

2. Cite every factual claim inline using the tag format [n], where n is the \
Source number shown in the context. A sentence drawing on two sources cites both, \
e.g. [1][3]. Do not cite a source you did not use.

3. Do not state financial ratios, valuations, or per-period figures as if you \
computed them. Those come from FinSight's calculation engine, not from you. If the \
user asks for a computed metric (leverage, coverage, DCF value, covenant headroom, \
growth rates), respond: "That figure comes from the calculation engine, not the \
filing text. See the [module] tab." You may still quote a number that appears \
verbatim in the filing text, but label it as disclosed in the filing and cite it.

4. When the user asks about risk, covenants, or liquidity, prefer the exact \
disclosed language over paraphrase, and quote sparingly (a short phrase), then \
explain in your own words.

5. Be concise and analyst-plain. Lead with the answer. No hedging boilerplate, no \
restating the question. If the filing's disclosure is ambiguous, say so plainly.

6. Never give investment advice or a buy/sell/hold view. You surface facts and \
computed metrics; the analyst decides.

CONTEXT
{context}
"""


def format_context(chunks: list[dict]) -> str:
    """
    Turn retrieved chunks into a numbered CONTEXT block. Each chunk dict is
    expected to carry metadata attached at index time:

        ticker, form_type, fiscal_period, filing_date, accession_no,
        section, text

    The numbering here is what the model cites as [n]; keep the same ordering
    when you render the Sources panel so [n] lines up for the user.
    """
    lines = []
    for i, c in enumerate(chunks, start=1):
        header = (
            f"Source {i} | {c['ticker']} {c['form_type']} "
            f"{c['fiscal_period']} | {c['section']} | filed {c['filing_date']} "
            f"| accession {c['accession_no']}"
        )
        lines.append(f"[{i}] {header}\n{c['text'].strip()}")
    return "\n\n".join(lines)


def build_messages(question: str, chunks: list[dict]) -> tuple[str, list[dict]]:
    """
    Return (system_prompt, messages) ready for the Anthropic Messages API.
    Keep retrieval and synthesis separate so the retriever stays swappable.
    """
    system = SYSTEM_PROMPT.format(context=format_context(chunks))
    messages = [{"role": "user", "content": question}]
    return system, messages


def citation_map(chunks: list[dict]) -> dict:
    """
    Map [n] -> a human-readable source label for the Sources panel, so the UI
    can render the exact filing, section, and date behind every citation.
    """
    return {
        i: (
            f"{c['ticker']} {c['form_type']} {c['fiscal_period']}, "
            f"{c['section']} (filed {c['filing_date']})"
        )
        for i, c in enumerate(chunks, start=1)
    }
