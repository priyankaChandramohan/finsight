# FinSight

AI-powered financial research and due-diligence assistant. It reads SEC filings, answers questions with citations back to the source filing, and runs the quantitative analysis I would otherwise do by hand: leverage and coverage, cash flow trends, debt-covenant risk, driver bridges, and a DCF sensitivity engine.

Live app: `ADD_STREAMLIT_URL`
Repo: https://github.com/priyankaChandramohan

## What it does

I built FinSight to answer the questions I actually ask when I pick apart a company. It works across a configurable set of S&P 500 names and covers:

- Retrieval Q&A over 10-K and 10-Q filings, with every answer citing the exact filing, section, and date. If the filing does not support an answer, it says so rather than guessing.
- Leverage and coverage: total and net debt, Debt/EBITDA, Net Debt/EBITDA, Debt/Equity, interest and EBITDA coverage.
- Liquidity: current, quick, and cash ratios.
- Cash flow trends: OCF, free cash flow, FCF margin and conversion, capex intensity, and cash conversion cycle, with automatic flags when the trend deteriorates.
- Covenant risk: the standard leveraged-loan maintenance covenants tested against configurable thresholds, with headroom and a Pass / Watch / Breach status, plus the disclosed covenant language pulled from the filing.
- Covenant breach forecaster: projects the numerator and denominator forward on their recent trend and estimates when headroom runs out. Indicative early warning, not a forecast.
- Driver bridges: variance-style waterfalls that decompose the year-over-year change in EBITDA and FCF into their drivers, with every bridge reconciling exactly to the total change.
- DCF sensitivity: an unlevered DCF with a live 2-D sensitivity table across WACC and terminal growth, seeded from the historical financials and fully adjustable.

## Architecture

```
ingestion/   EDGAR filings + FRED macro pull, raw store
parsing/     10-K/10-Q section splitter, XBRL financials -> tidy statements
embeddings/  chunk -> embed -> FAISS index
rag/         retriever + Claude answer synthesis with citations
finance/     ratios, covenants, dcf, bridges, forecast  (pure, fully tested)
app/         Streamlit UI, Plotly charts
tests/       pytest suite, finance calcs first
```

The `finance/` package is deliberately pure: every function takes numbers and returns numbers, with no API calls, no Streamlit, and no LLM inside. That is what lets me unit-test every calculation against a hand-worked value and trust the output.

## Data sources

- Filings come from SEC EDGAR (10-K and the last four 10-Qs per company).
- Structured financials come from the SEC XBRL `companyfacts` API, not from scraping numbers out of the filing prose. Every ratio traces back to a tagged US-GAAP line item.
- Macro series (10Y Treasury, fed funds, CPI) come from FRED and feed the DCF discount-rate context.

## Definitions I use

So the numbers are unambiguous:

- EBITDA is Operating Income plus Depreciation and Amortization. The app shows this definition wherever EBITDA appears.
- Net Debt is total debt minus cash, equivalents, and short-term investments.
- Total Debt is long-term debt plus its current portion plus short-term borrowings.
- Covenant thresholds are illustrative defaults, not the actual credit agreement (see below).

## Known approximations

I would rather state these plainly than pretend the tool is more precise than it is:

- Covenant thresholds are illustrative defaults. Real covenants and their exact definitions live in the credit agreement, so every threshold is user-configurable per company.
- When a company does not tag COGS separately, the cash conversion cycle approximates it, and the app flags where that happens.
- The breach forecaster extrapolates a few periods of trend. It is an early-warning signal to prompt a proper projection, not a forecast, and the UI labels it that way.
- The margin bridge uses the convention of revenue effect at the prior margin and margin effect at the current revenue. Both this and the reverse convention reconcile exactly; they allocate the interaction term differently.

## Running it

```bash
git clone https://github.com/priyankaChandramohan/finsight.git
cd finsight
pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY and FRED_API_KEY
streamlit run app/main.py
```

## Tests

The finance engine is tested first. Every function is checked against a hand-computed value, and the bridges assert that their components reconcile to the total change.

```bash
pytest -q
```
