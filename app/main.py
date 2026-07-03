"""
app/main.py

FinSight Streamlit UI. Run: streamlit run app/main.py

Loads pre-built statements and FAISS indexes from data/. If a company has not
been built yet, the UI says so and points to the pipeline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

# Make the project root importable when Streamlit runs this file directly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
import analysis
from ingestion.fred import fetch_macro

st.set_page_config(page_title="FinSight", layout="wide")


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_statements(ticker: str) -> dict[int, dict]:
    path = config.STATEMENTS_DIR / f"{ticker}.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {int(k): v for k, v in raw.items()}


@st.cache_data(show_spinner=False)
def load_macro():
    return fetch_macro()


def money(x, digits=0):
    if x is None:
        return "n/a"
    try:
        return f"${x:,.{digits}f}M"
    except (TypeError, ValueError):
        return "n/a"


def ratio(x, digits=2):
    try:
        if x != x:  # nan
            return "n/a"
        return f"{x:.{digits}f}x"
    except (TypeError, ValueError):
        return "n/a"


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
st.sidebar.title("FinSight")
st.sidebar.caption("AI financial research and due diligence")
ticker = st.sidebar.selectbox(
    "Company",
    list(config.COMPANIES.keys()),
    format_func=lambda t: f"{t} - {config.COMPANIES[t]['name']}",
)
statements = load_statements(ticker)

if not statements:
    st.warning(
        f"No data built for {ticker} yet. Run `python pipeline.py {ticker}` "
        "to download filings and build the index, then reload."
    )
    st.stop()

years = sorted(statements.keys())
latest = statements[years[-1]]
snap = analysis.snapshot_for_year(latest)

tabs = st.tabs([
    "Overview", "Ask FinSight", "Leverage & Coverage",
    "Cash Flow", "Covenants", "DCF",
])

# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
with tabs[0]:
    st.header(f"{config.COMPANIES[ticker]['name']} ({ticker})")
    st.caption(f"Latest fiscal year: {years[-1]}. EBITDA = Operating Income + D&A.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Net Debt / EBITDA", ratio(snap["net_debt_to_ebitda"]))
    c2.metric("Interest Coverage", ratio(snap["ebitda_coverage"]))
    c3.metric("Current Ratio", ratio(snap["current_ratio"]))
    fcf = latest.get("operating_cash_flow", 0.0) - latest.get("capex", 0.0)
    c4.metric("Free Cash Flow", money(fcf))

    covs = analysis.covenant_view(latest)
    flagged = [c for c in covs if c.status in ("Watch", "Breach")]
    if flagged:
        st.subheader("Covenant flags")
        for c in flagged:
            st.write(f"{c.status}: {c.name} at {ratio(c.current_value)} "
                     f"vs {ratio(c.threshold)} threshold")
    else:
        st.success("No covenant flags at default thresholds.")

# ---------------------------------------------------------------------------
# Ask FinSight (RAG)
# ---------------------------------------------------------------------------
with tabs[1]:
    st.header("Ask FinSight")
    st.caption("Answers cite the filing, section, and date. Numbers come from the "
               "calculation engine, not the model.")
    section = st.selectbox(
        "Restrict to section (optional)",
        ["(any)", "Item 1A - Risk Factors", "Item 7 - MD&A",
         "Item 8 - Financial Statements", "Item 1 - Business"],
    )
    question = st.text_input("Question", placeholder="What are the main liquidity risks?")
    if st.button("Ask") and question:
        with st.spinner("Retrieving and answering..."):
            from rag.client import answer_question
            result = answer_question(
                ticker, question,
                section_filter=None if section == "(any)" else section,
            )
        st.markdown(result["answer"])
        with st.expander("Sources"):
            for n, label in result["sources"].items():
                st.write(f"[{n}] {label}")

# ---------------------------------------------------------------------------
# Leverage & Coverage
# ---------------------------------------------------------------------------
with tabs[2]:
    st.header("Leverage & Coverage")
    rows = []
    for fy in years:
        s = analysis.snapshot_for_year(statements[fy])
        rows.append({
            "FY": fy,
            "Total Debt": s["total_debt"],
            "Net Debt": s["net_debt"],
            "EBITDA": s["ebitda"],
            "Net Debt/EBITDA": s["net_debt_to_ebitda"],
            "Debt/Equity": s["debt_to_equity"],
            "Interest Coverage": s["ebitda_coverage"],
        })
    st.dataframe(rows, width="stretch")

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=years, y=[analysis.snapshot_for_year(statements[fy])["net_debt_to_ebitda"] for fy in years],
        mode="lines+markers", name="Net Debt/EBITDA"))
    fig.update_layout(title="Net Debt / EBITDA trend", height=380)
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------------------
# Cash Flow (with driver bridge)
# ---------------------------------------------------------------------------
with tabs[3]:
    st.header("Cash Flow")
    series = analysis.cashflow_series(statements)
    fig = go.Figure()
    fig.add_trace(go.Bar(x=series["years"], y=series["ocf"], name="OCF"))
    fig.add_trace(go.Bar(x=series["years"], y=series["fcf"], name="FCF"))
    fig.update_layout(barmode="group", title="Operating and free cash flow", height=380)
    st.plotly_chart(fig, width="stretch")

    for flag in analysis.cashflow_flags(series):
        st.warning(flag)

    st.subheader("EBITDA driver bridge (latest year)")
    bridge = analysis.ebitda_bridge_latest(statements)
    if bridge:
        comp = bridge["ebitda_components"]
        labels = list(comp.keys()) + ["Net change"]
        values = list(comp.values()) + [bridge["ebitda_change"]]
        measures = ["relative"] * len(comp) + ["total"]
        wf = go.Figure(go.Waterfall(
            x=labels, y=values, measure=measures,
            connector={"line": {"color": "gray"}},
        ))
        wf.update_layout(title="Year-over-year EBITDA change by driver", height=400)
        st.plotly_chart(wf, width="stretch")
        st.caption("Bars reconcile exactly to the net change.")

# ---------------------------------------------------------------------------
# Covenants (with breach forecast)
# ---------------------------------------------------------------------------
with tabs[4]:
    st.header("Covenants")
    st.caption("Thresholds are illustrative defaults, not the credit agreement. "
               "Adjust in config.py per company.")
    covs = analysis.covenant_view(latest)
    st.dataframe([{
        "Covenant": c.name,
        "Current": round(c.current_value, 2) if c.current_value == c.current_value else None,
        "Threshold": c.threshold,
        "Headroom": round(c.headroom_abs, 2) if c.headroom_abs == c.headroom_abs else None,
        "Status": c.status,
    } for c in covs], width="stretch")

    st.subheader("Net Debt / EBITDA breach forecast")
    fc = analysis.breach_forecast(statements)
    if fc:
        st.info(fc["note"])
        hist_years = years
        hist_ratio = [analysis.snapshot_for_year(statements[fy])["net_debt_to_ebitda"]
                      for fy in hist_years]
        proj_years = [hist_years[-1] + i for i in range(1, len(fc["projected_ratio"]) + 1)]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hist_years, y=hist_ratio, mode="lines+markers", name="Actual"))
        fig.add_trace(go.Scatter(x=proj_years, y=fc["projected_ratio"],
                                 mode="lines+markers", name="Projected (trend)"))
        fig.add_hline(y=fc["threshold"], line_dash="dash",
                      annotation_text="Covenant threshold")
        fig.update_layout(title="Leverage trajectory vs covenant", height=400)
        st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------------------
# DCF
# ---------------------------------------------------------------------------
with tabs[5]:
    st.header("DCF Sensitivity")
    base_rev = latest.get("revenue", 0.0)
    base_ebit = latest.get("operating_income", 0.0)
    base_margin = (base_ebit / base_rev) if base_rev else 0.15

    col = st.columns(5)
    g = col[0].number_input("Revenue growth", value=0.05, step=0.01, format="%.3f")
    m = col[1].number_input("EBIT margin", value=round(base_margin, 3), step=0.01, format="%.3f")
    tax = col[2].number_input("Tax rate", value=0.21, step=0.01, format="%.3f")
    wacc = col[3].number_input("WACC", value=0.09, step=0.005, format="%.3f")
    tg = col[4].number_input("Terminal growth", value=0.025, step=0.005, format="%.3f")

    dcf = analysis.run_dcf(statements, g, m, tax, wacc, tg)
    a, b = st.columns(2)
    a.metric("Enterprise value", money(dcf["enterprise_value"]))
    b.metric("Implied share price", f"${dcf['implied_price']:,.2f}"
             if dcf["implied_price"] == dcf["implied_price"] else "n/a")

    if dcf["sensitivity"]:
        wg, gg = dcf["wacc_grid"], dcf["growth_grid"]
        z = [[dcf["sensitivity"][w][gr] for gr in gg] for w in wg]
        heat = go.Figure(go.Heatmap(
            z=z, x=[f"{x:.1%}" for x in gg], y=[f"{y:.1%}" for y in wg],
            colorbar={"title": "Price"}))
        heat.update_layout(title="Implied share price: WACC (y) vs terminal growth (x)",
                           height=420)
        st.plotly_chart(heat, width="stretch")

# ---------------------------------------------------------------------------
# Macro footer
# ---------------------------------------------------------------------------
macro = load_macro()
if macro:
    st.sidebar.subheader("Macro (FRED)")
    for _sid, d in macro.items():
        st.sidebar.write(f"{d['label']}: {d['latest']:.2f} ({d['date']})")
