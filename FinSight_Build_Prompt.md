# FinSight — Build Prompt

Hand this whole file to a coding agent (Claude Code or Cursor). Build in the phase order given. Do not skip the finance-logic specs; they are the point of the project.

---

## Role and objective

You are a senior engineer building **FinSight**, an AI financial research and due-diligence assistant. It ingests SEC filings and macro data, indexes them in a vector store, and answers analyst-grade questions with citations back to the source filing. On top of retrieval, it runs a set of quantitative finance modules: leverage and coverage analysis, cash flow trend detection, debt-covenant risk flagging, and a DCF sensitivity engine.

The build target is a live, deployable Streamlit app with a clean GitHub repo. Optimize for correctness of the financial calculations and for source-cited, non-hallucinated answers. A wrong debt/EBITDA number is a failed build.

Scope: 5 S&P 500 companies pre-loaded at launch (make the set configurable). Suggested starter set spanning capital structures: Apple (AAPL), Costco (COST), Verizon (VZ), Caterpillar (CAT), Kraft Heinz (KHC). This mix gives you a cash-rich low-leverage name, a retailer, a high-debt telecom, an industrial cyclical, and a levered consumer-staples name, so the leverage and covenant modules have range to show.

---

## Tech stack

- Python 3.11+
- Claude API (Anthropic) for RAG answers and structured extraction. Use `claude-sonnet-4-6` for extraction/analysis and keep model name in config.
- FAISS for the vector store
- LangChain for chunking and retrieval orchestration (keep it thin; do not let it hide the retrieval logic)
- `sec-edgar-downloader` or direct SEC EDGAR REST API for filings, plus the SEC XBRL `companyfacts` API for structured financials
- FRED API (`fredapi`) for macro series
- pandas / numpy for the finance engine
- Streamlit for the UI, Plotly for charts
- pytest for the finance-calc test suite

Store all keys in a `.env`, never in source. Ship a `.env.example`.

---

## Architecture

```
ingestion/        EDGAR + FRED pull, raw filing store
parsing/          10-K/10-Q section splitter, XBRL financials -> tidy DataFrames
embeddings/       chunk -> embed -> FAISS index build
rag/              retriever + Claude answer synthesis with citations
finance/          ratios, cashflow, covenants, dcf  (pure functions, fully tested)
app/              Streamlit UI, Plotly charts
data/             cached filings, indexes, companyfacts json
tests/            pytest suite, finance calcs first
```

Design rule: the `finance/` package must be pure Python functions that take numbers or DataFrames and return numbers or DataFrames. No API calls, no Streamlit, no LLM inside `finance/`. That is what makes it testable and what makes it credible.

---

## Data layer

**Filings.** Pull the latest 10-K and the last 4 10-Qs per company from EDGAR. Store raw HTML plus a cleaned text version. Preserve the filing accession number, form type, period of report, and filing date as metadata on every chunk (needed for citations).

**Structured financials.** Do not scrape numbers out of prose for the ratio engine. Pull them from the SEC XBRL `companyfacts` API (`https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json`). Map the US-GAAP tags you need into a tidy income statement, balance sheet, and cash flow statement per period. Minimum tags:

- Income: `Revenues` / `RevenueFromContractWithCustomerExcludingAssessedTax`, `OperatingIncomeLoss`, `InterestExpense`, `IncomeTaxExpenseBenefit`, `NetIncomeLoss`
- D&A: `DepreciationDepletionAndAmortization` (fall back to cash-flow D&A tags)
- Balance sheet: `AssetsCurrent`, `LiabilitiesCurrent`, `CashAndCashEquivalentsAtCarryingValue`, `ShortTermInvestments`, `LongTermDebtNoncurrent`, `LongTermDebtCurrent` (or `DebtCurrent`), `StockholdersEquity`, `InventoryNet`, `AccountsReceivableNetCurrent`, `AccountsPayableCurrent`
- Cash flow: `NetCashProvidedByUsedInOperatingActivities`, `PaymentsToAcquirePropertyPlantAndEquipment`

Build a small tag-resolver that tries the primary tag then documented fallbacks, and logs when a tag is missing rather than silently returning zero. Cache the parsed statements to `data/` so you are not hitting SEC on every run. Respect SEC rate limits and set a proper `User-Agent` header with a contact email.

**Macro.** From FRED, pull at minimum the 10Y Treasury (`DGS10`), effective fed funds (`DFF`), and CPI (`CPIAUCSL`). Used for the DCF discount-rate context panel and macro commentary.

---

## Finance engine (finance/)  — the core of the project

Implement each as a pure function with a unit test that checks it against a hand-worked example. Use trailing-twelve-month (TTM) figures where a flow item meets a point-in-time balance; document the convention.

### 1. Leverage and coverage
- Total Debt = long-term debt + current portion of long-term debt + short-term borrowings
- Net Debt = Total Debt − (cash and equivalents + short-term investments)
- Debt / Equity = Total Debt / Stockholders Equity
- Total Debt / EBITDA
- Net Debt / EBITDA
- Interest Coverage = EBIT / Interest Expense
- EBITDA Coverage = EBITDA / Interest Expense
- Define EBITDA = Operating Income + D&A, and state that definition in the UI (do not silently use a different one)

Return a tidy DataFrame: metric x period, plus a most-recent snapshot.

### 2. Liquidity
- Current Ratio = Current Assets / Current Liabilities
- Quick Ratio = (Current Assets − Inventory) / Current Liabilities
- Cash Ratio = (Cash + Short-term Investments) / Current Liabilities

### 3. Cash flow trend detection
- Operating Cash Flow (OCF) series
- Free Cash Flow = OCF − Capex
- FCF Margin = FCF / Revenue
- FCF Conversion = FCF / Net Income
- Capex Intensity = Capex / Revenue
- Cash Conversion Cycle = DSO + DIO − DPO, where DSO = AR/Revenue x 365, DIO = Inventory/COGS x 365, DPO = AP/COGS x 365 (approximate COGS from Revenue − Operating Income + opex if COGS tag missing; flag the approximation)

Trend logic: compute the multi-period slope and the year-over-year delta for OCF, FCF, and FCF margin. Emit a plain-language flag when FCF is negative, when FCF margin is deteriorating across 2+ consecutive periods, or when capex intensity jumps beyond a configurable threshold.

### 4. Covenant risk flagging
Model the standard leveraged-loan / high-yield maintenance covenants and test the company against typical thresholds (make thresholds configurable per company because real covenants come from the credit agreement, not the 10-K):
- Maximum Total Net Leverage: Net Debt / EBITDA <= threshold (default 4.0x)
- Minimum Interest Coverage: EBITDA / Interest >= threshold (default 3.0x)
- Minimum Fixed Charge Coverage: (EBITDA − Capex) / (Interest + scheduled debt amort) >= threshold (default 1.25x)
- Minimum Liquidity: cash + undrawn revolver >= threshold

For each covenant return: current value, threshold, headroom (current − threshold, and as a percentage), and a status of Pass / Watch / Breach. Watch = within a configurable cushion band (default 15%) of the threshold. Surface the "Watch" and "Breach" items at the top of the UI. Additionally, use RAG to pull any covenant language the company actually discloses in the debt footnote or MD&A and show it beside the computed metric.

### 5. DCF sensitivity
- Project unlevered free cash flow: UFCF = EBIT x (1 − tax rate) + D&A − Capex − change in net working capital
- Discount at WACC; terminal value via Gordon growth: TV = UFCF_n x (1 + g) / (WACC − g); also offer an exit-multiple TV as an alternative
- Enterprise Value = PV of explicit UFCF + PV of TV; Equity Value = EV − Net Debt; implied share price = Equity Value / diluted shares
- Sensitivity: produce a 2-D table of implied share price (and EV) across a WACC axis and a terminal-growth axis (e.g. WACC 7-11% by 0.5%, g 1.5-3.5% by 0.5%). Also allow a revenue-growth sensitivity.

Let the user override every assumption (growth, margin, tax rate, WACC, g, forecast horizon) in the UI and recompute live. Seed defaults from the historical financials so it is usable out of the box.

---

## RAG layer with citations

- Chunk the section-split filing text (target ~800 tokens, ~120 overlap). Attach metadata: ticker, form type, period, filing date, accession number, section header, and a stable chunk id.
- Embed and store in FAISS. Persist the index to `data/`.
- Retrieval: top-k (default 6) with the option to filter by company and by section (MD&A, Risk Factors, debt footnote, liquidity).
- Answer synthesis: pass retrieved chunks to Claude with a system prompt that forbids answering beyond the provided context and requires inline citations of the form `[TICKER 10-K FY2024, Item 7]` mapped to the chunk metadata. If the context does not support an answer, the model must say so rather than guess.
- Every answer in the UI shows an expandable "Sources" panel listing the exact chunks used, with filing date and section.

Non-negotiable: no fabricated numbers in RAG answers. When a user asks for a figure that lives in the structured financials, route it to the `finance/` engine and label it as a computed value, not a retrieved one.

---

## Streamlit UI

Tabs or a left nav:
1. Company overview: snapshot of leverage, liquidity, FCF, and any Watch/Breach covenant flags up top.
2. Ask FinSight: the RAG chat, with company/section filters and the Sources panel.
3. Leverage & coverage: ratio tables and Plotly trend charts.
4. Cash flow: OCF/FCF/margin trend charts with the auto-generated trend flags.
5. Covenants: the covenant table with headroom bars and disclosed covenant language pulled via RAG.
6. DCF: assumption inputs plus the live sensitivity heatmap.

Keep the visual style clean and analyst-plain. Format currency in millions, ratios to one or two decimals, and always show the period and the EBITDA definition in use.

---

## Deliverables

- Working Streamlit app, runnable with `streamlit run app/main.py` after `pip install -r requirements.txt` and setting keys.
- Deployed live (Streamlit Community Cloud is fine); put the URL in the README.
- Clean repo with the package structure above, `.env.example`, and a data-caching layer so it runs without hammering SEC/FRED.
- pytest suite. At minimum, every function in `finance/` has a test against a hand-computed example, and there is one golden-file test asserting the computed leverage snapshot for one company matches a manually verified value.
- README written the way a bank analytics team would review it: what the tool does, the architecture diagram, the exact EBITDA and covenant definitions used, the data sources and their limitations, and a "known approximations" section (e.g. covenant thresholds are illustrative defaults, not the actual credit agreement; COGS approximated when the tag is absent). This honesty section is a feature, not a weakness; it shows you know where the numbers come from.

---

## Build order

1. Ingestion + XBRL parsing into tidy statements for one company. Verify the numbers against the actual 10-K by eye.
2. `finance/` engine with full pytest coverage. Get the math right before touching AI.
3. FAISS index + RAG with citations for that one company.
4. Streamlit UI wiring the above.
5. Generalize to all 5 companies and the config-driven company set.
6. DCF sensitivity engine and heatmap.
7. Deploy, write the README, polish.

---

## Acceptance criteria

- Leverage, liquidity, cash flow, and covenant numbers reconcile to the source 10-K for all 5 companies.
- RAG answers cite real filing sections and refuse to answer outside context.
- DCF sensitivity table recomputes live on assumption changes and ties out to a spreadsheet check for one company.
- Repo installs clean from a fresh clone; live URL works.

---

## Signature modules (build these; they are what make FinSight yours)

These two modules turn FinSight from "AI reads filings" into an analyst's own workflow automated. Build them to the same standard as the ratio engine: pure functions, exact reconciliation, full tests.

### 6. Driver bridge (variance waterfall)

Decompose the year-over-year change in EBITDA and in Free Cash Flow into the drivers behind it, rendered as a Plotly waterfall. This is standard FP&A variance analysis applied to public companies. The hard requirement is that every bridge reconciles exactly: the components must sum to the total change, and the code must assert it.

Provide three decompositions:

- EBITDA margin bridge (two-factor). Split the EBITDA change into a revenue effect and a margin effect: revenue_effect = change-in-revenue x prior EBITDA margin, margin_effect = change-in-margin x current revenue. These sum exactly to the EBITDA change and need only revenue and EBITDA, so they work even when line-item tags are messy.
- EBIT line-item bridge. Decompose the EBIT change across P&L lines (revenue, COGS, SG&A, R&D, other opex), each signed by its effect, then add the D&A change to reach the EBITDA change. Additive by construction.
- FCF bridge. Split the FCF change into net income, a combined non-cash and working-capital term, and capex. Expand the middle term into D&A vs working capital vs other only when the cash-flow tags support it.

UI: a waterfall per bridge with a starting bar, signed driver bars, and an ending bar, plus a one-line auto-summary ("EBITDA rose 70; revenue growth added 200, margin compression cost 30"). Wire it to the RAG layer so a user can ask "why did margin compress" and get the disclosed explanation next to the quantified bar.

### 7. Covenant breach forecaster

Extend the covenant module from "current headroom" to "when does headroom run out." Project the covenant metric's numerator and denominator forward on their own recent trends, recompute the ratio each future period, and find the first period it crosses the threshold.

Requirements:

- Project numerator and denominator separately (for example Net Debt and EBITDA), not the ratio directly, so the output shows which side is driving the erosion.
- Offer a linear (least-squares slope) and a geometric (CAGR) projection; default to linear and expose the choice.
- Return the projected ratio path, the first breach period, current headroom, and a plain-language note.
- Label it honestly in the UI as an indicative early-warning signal on a stated trend assumption, not a forecast. Show the assumption on the chart.

UI: overlay the projected ratio path on the historical path with the covenant threshold as a horizontal line and the breach point marked. Pair it with a two-scenario toggle (trend continues vs EBITDA flat) so the user sees how sensitive the breach timing is.

Scope note: build these two before the accounting-quality scanner, macro stress engine, or filing-diff. They carry the most weight per hour and are the clearest signal of credit and FP&A judgment.

---

## Ownership and repo

This is a solo project, authored and owned by the developer. Write the README, code comments, and commit history in the first person and do not reference any AI assistant as a co-author or as the builder. Repo lives under https://github.com/priyankaChandramohan. Put the live app URL and the GitHub URL at the top of the README, and keep the commit history clean and incremental so the build reads as a deliberate, staged effort.
