"""
Automotive Pricing Analytics Suite
────────────────────────────────────────────────────────────────────────────
Tab 1: Pricing Dashboard  — live charts from the SQL query library
Tab 2: Pricing Assistant — Guided mode + optional OpenRouter NL-to-SQL

Author: Vishnu Vardhan Burri (Xavira Tech Labs)
"""

import os
import re
import sqlite3
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

from app.guided_assistant import best_match, build_question_to_sql_loader
from app.openrouter_client import chat_completion
from app.sql_safety import ensure_limit, extract_sql, is_safe_sql

# ── Environment ───────────────────────────────────────────────────────────────
# Local dev: load from .env file if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not required — falls back to env vars or Streamlit secrets

# Streamlit Cloud: pull from st.secrets if env var not already set
if not os.getenv("OPENROUTER_API_KEY"):
    try:
        os.environ["OPENROUTER_API_KEY"] = st.secrets["OPENROUTER_API_KEY"]
    except (KeyError, FileNotFoundError):
        pass  # guided mode still works without any keys

# ── Config ────────────────────────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(__file__), "../database/pricing_analytics.db")
QUERY_DIR = os.path.join(os.path.dirname(__file__), "../queries")

st.set_page_config(
    page_title="Automotive Pricing Analytics",
    page_icon="🔧",
    layout="wide",
    initial_sidebar_state="auto",
)

# Auto-generate database if it doesn't exist (e.g. on Streamlit Cloud)
if not os.path.exists(DB_PATH):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../data"))
    with st.spinner("Setting up database for first run — this takes about 10 seconds..."):
        from generate_data import build_database
        build_database()
    st.rerun()

# ── Styles ────────────────────────────────────────────────────────────────────

st.markdown("""
<style>
    .main-header {
        font-size: 2rem; font-weight: 700;
        color: #1a1a2e; margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 0.95rem; color: #6c757d; margin-bottom: 1.5rem;
    }
    .metric-card {
        background: #f8f9fa; border-radius: 10px;
        padding: 1rem 1.2rem; border-left: 4px solid #2563eb;
    }
    .metric-value {
        font-size: 1.8rem; font-weight: 700; color: #1a1a2e;
    }
    .metric-label {
        font-size: 0.8rem; color: #6c757d; text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .flag-critical { color: #dc2626; font-weight: 600; }
    .flag-warning  { color: #d97706; font-weight: 600; }
    .flag-good     { color: #16a34a; font-weight: 600; }
    .sql-box {
        background: #1e1e2e; color: #cdd6f4; border-radius: 8px;
        padding: 1rem; font-family: monospace; font-size: 0.82rem;
        white-space: pre-wrap; max-height: 400px; overflow-y: auto;
    }
    div[data-testid="stTab"] button { font-size: 1rem; font-weight: 600; }
</style>
""", unsafe_allow_html=True)

# ── DB Helper ─────────────────────────────────────────────────────────────────

@st.cache_resource
def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def q(sql: str, params=()) -> pd.DataFrame:
    return pd.read_sql_query(sql, get_conn(), params=params)

def load_sql(filename: str) -> str:
    path = os.path.join(QUERY_DIR, filename)
    return open(path).read()

def split_queries(sql: str) -> list[str]:
    """
    Split a .sql file that may contain multiple WITH...SELECT queries.
    Splits on any block comment that separates queries (handles unicode dividers).
    """
    # Remove single-line comments to avoid false matches
    # Split on /* ... */ comment blocks that contain 'sql' or 'mix_shift' markers
    blocks = re.split(r'/\*[^*]*(?:\*(?!/)[^*]*)*\*/', sql)

    # Collect all WITH ... ; or standalone SELECT ... ; blocks
    queries = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        # Find all WITH or SELECT statements in this block
        for m in re.finditer(r'(WITH\b[\s\S]+?;)', block, re.IGNORECASE):
            candidate = m.group(0).strip()
            if len(candidate) > 50:  # skip trivial matches
                queries.append(candidate)

    # Deduplicate while preserving order
    seen, unique = set(), []
    for q in queries:
        key = q[:80]
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique

# ── Header ────────────────────────────────────────────────────────────────────

st.markdown('<div class="main-header">🔧 Automotive Pricing Analytics Suite</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">Xavira Tech Labs (Demo) · Pricing Intelligence · ERP · WMS · Quoting · e-Commerce</div>',
    unsafe_allow_html=True,
)

tab1, tab2 = st.tabs(["📊 Pricing Dashboard", "🤖 Pricing Assistant"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1: PRICING DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════

with tab1:

    # ── KPI Row ───────────────────────────────────────────────────────────────
    kpi = q("""
        SELECT
            ROUND(SUM(invoice_price * quantity), 0)             AS total_revenue,
            ROUND(AVG((invoice_price - unit_cost)
                      / NULLIF(invoice_price,0)) * 100, 1)     AS avg_gross_margin_pct,
            ROUND(AVG(discount_pct) * 100, 1)                  AS avg_discount_pct,
            COUNT(DISTINCT customer_id)                         AS active_customers,
            SUM(quantity)                                       AS total_units
        FROM fact_orders
        WHERE order_date >= DATE('now', '-90 days')
    """)

    exc = q("SELECT COUNT(*) AS cnt FROM fact_discount_exceptions WHERE status='Pending'")
    pending_exc = int(exc["cnt"].iloc[0])

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        st.metric("Revenue (90d)", f"${kpi['total_revenue'].iloc[0]:,.0f}")
    with col2:
        st.metric("Avg Gross Margin", f"{kpi['avg_gross_margin_pct'].iloc[0]:.1f}%")
    with col3:
        st.metric("Avg Discount", f"{kpi['avg_discount_pct'].iloc[0]:.1f}%")
    with col4:
        st.metric("Active Customers", f"{kpi['active_customers'].iloc[0]:,}")
    with col5:
        st.metric("Units Sold (90d)", f"{kpi['total_units'].iloc[0]:,}")
    with col6:
        st.metric("⚠️ Pending Exceptions", str(pending_exc),
                  delta=f"Need review", delta_color="inverse")

    st.divider()

    # ── Section 1: Margin Waterfall ───────────────────────────────────────────
    st.subheader("📉 Margin Waterfall — Top 15 Customers by List Revenue")

    wf_sql = load_sql("margin_waterfall_by_customer.sql")
    wf = q(wf_sql).head(15)

    fig_wf = go.Figure()
    stages = [
        ("list_revenue",                "List Revenue",         "#2563eb"),
        ("less_invoice_discounts",      "− Invoice Discounts",  "#dc2626"),
        ("less_promos",                 "− Promotions",         "#f97316"),
        ("less_rebates",                "− Rebates",            "#a855f7"),
        ("less_freight",                "− Freight",            "#6b7280"),
        ("less_payment_terms",          "− Payment Terms",      "#0891b2"),
        ("pocket_margin_dollars",       "Pocket Margin",        "#16a34a"),
    ]

    customer = wf["customer_name"].str[:18]
    for col, label, color in stages:
        if col in wf.columns:
            fig_wf.add_trace(go.Bar(
                name=label, x=customer,
                y=wf[col], marker_color=color,
            ))

    fig_wf.update_layout(
        barmode="overlay", height=440,
        xaxis_tickangle=-35,
        xaxis_tickfont_size=11,
        legend=dict(orientation="h", y=1.15, font_size=11),
        margin=dict(t=60, b=90),
        yaxis_title="USD",
        hovermode="x unified",
    )
    st.plotly_chart(fig_wf, use_container_width=True)

    with st.expander("View SQL — margin_waterfall_by_customer.sql"):
        st.code(wf_sql, language="sql")

    # ── Section 2: Price Realization Heatmap ─────────────────────────────────
    st.subheader("🎯 Price Realization by Category & Region")

    pr_sql = load_sql("price_realization_by_sku.sql")
    pr = q(pr_sql)

    pr_pivot = pr.groupby(["category", "region"])["realization_pct"].mean().reset_index()
    pr_matrix = pr_pivot.pivot(index="category", columns="region", values="realization_pct")

    fig_heat = px.imshow(
        pr_matrix,
        color_continuous_scale="RdYlGn",
        zmin=65, zmax=100,
        text_auto=".1f",
        aspect="auto",
        labels={"color": "Realization %"},
    )
    fig_heat.update_layout(height=320, margin=dict(t=30, b=20))
    st.plotly_chart(fig_heat, use_container_width=True)

    with st.expander("View SQL — price_realization_by_sku.sql"):
        st.code(pr_sql, language="sql")

    # ── Section 3: Quote Win Rate ─────────────────────────────────────────────
    st.subheader("🏆 Quote Win Rate by Segment")

    wr_sql = load_sql("quote_win_rate_by_segment.sql")
    wr = q(wr_sql)

    seg_wr = (wr.groupby("segment")
                .agg(
                    win_rate_pct=("win_rate_pct", "mean"),
                    avg_discount_at_win=("avg_discount_at_win_pct", "mean"),
                    avg_discount_at_loss=("avg_discount_at_loss_pct", "mean"),
                    lost_revenue=("lost_revenue", "sum"),
                )
                .reset_index()
                .sort_values("win_rate_pct", ascending=False))

    col_a, col_b = st.columns([3, 2])
    with col_a:
        fig_wr = go.Figure()
        fig_wr.add_trace(go.Bar(
            x=seg_wr["segment"], y=seg_wr["win_rate_pct"],
            marker_color="#2563eb", name="Win Rate %",
            text=seg_wr["win_rate_pct"].apply(lambda v: f"{v:.1f}%"),
            textposition="outside",
        ))
        fig_wr.add_hline(y=seg_wr["win_rate_pct"].mean(),
                         line_dash="dash", line_color="gray",
                         annotation_text="Portfolio Avg")
        fig_wr.update_layout(height=340, yaxis_title="Win Rate %",
                              margin=dict(t=20, b=60), xaxis_tickangle=-20)
        st.plotly_chart(fig_wr, use_container_width=True)

    with col_b:
        fig_disc = go.Figure()
        fig_disc.add_trace(go.Bar(
            name="Discount at Win", x=seg_wr["segment"],
            y=seg_wr["avg_discount_at_win"], marker_color="#16a34a",
        ))
        fig_disc.add_trace(go.Bar(
            name="Discount at Loss", x=seg_wr["segment"],
            y=seg_wr["avg_discount_at_loss"], marker_color="#dc2626",
        ))
        fig_disc.update_layout(
            barmode="group", height=340,
            yaxis_title="Avg Discount %",
            legend=dict(orientation="h", y=1.1),
            margin=dict(t=20, b=60), xaxis_tickangle=-20,
        )
        st.plotly_chart(fig_disc, use_container_width=True)

    with st.expander("View SQL — quote_win_rate_by_segment.sql"):
        st.code(wr_sql, language="sql")

    # ── Section 4: Price Elasticity ───────────────────────────────────────────
    st.subheader("📐 Price Elasticity by Category")

    el_sql = load_sql("price_elasticity_by_category.sql")
    el = q(el_sql)

    col_c, col_d = st.columns([3, 2])
    with col_c:
        colors = ["#16a34a" if v > -1 else "#d97706" if v > -2 else "#dc2626"
                  for v in el["avg_elasticity"]]
        fig_el = go.Figure(go.Bar(
            x=el["category"], y=el["avg_elasticity"],
            marker_color=colors,
            text=el["avg_elasticity"].apply(lambda v: f"{v:.2f}"),
            textposition="outside",
        ))
        fig_el.add_hline(y=-1, line_dash="dash", line_color="#6b7280",
                         annotation_text="Elastic threshold (−1)")
        fig_el.update_layout(height=340, yaxis_title="Elasticity Coefficient",
                              margin=dict(t=20, b=60), xaxis_tickangle=-20)
        st.plotly_chart(fig_el, use_container_width=True)

    with col_d:
        el_display = el[["category", "elasticity_classification", "pricing_recommendation"]].copy()
        el_display.columns = ["Category", "Classification", "Recommendation"]
        st.dataframe(el_display, use_container_width=True, hide_index=True, height=320)

    with st.expander("View SQL — price_elasticity_by_category.sql"):
        st.code(el_sql, language="sql")

    # ── Section 5: Discount Exception Monitor ────────────────────────────────
    st.subheader("🚨 Discount Exception Monitor")

    ex_sql = load_sql("discount_exception_monitor.sql")
    exc_df = q(ex_sql)

    sev_counts = exc_df["severity"].value_counts()
    col_e, col_f, col_g = st.columns(3)
    for col, sev, color in zip(
        [col_e, col_f, col_g],
        ["Critical", "High", "Medium"],
        ["#dc2626", "#d97706", "#2563eb"]
    ):
        with col:
            cnt = int(sev_counts.get(sev, 0))
            st.markdown(f"""
            <div class="metric-card" style="border-left-color:{color}">
                <div class="metric-value" style="color:{color}">{cnt}</div>
                <div class="metric-label">{sev} Exceptions</div>
            </div>""", unsafe_allow_html=True)

    st.markdown("")
    pending = exc_df[exc_df["status"] == "Pending"].sort_values(
        "margin_at_risk_dollars", ascending=False).head(20)

    st.dataframe(
        pending[[
            "exception_date", "customer_name", "segment", "category",
            "approved_max_discount_pct", "actual_discount_pct",
            "overage_pts", "margin_at_risk_dollars", "severity",
            "status", "reason"
        ]],
        use_container_width=True,
        hide_index=True,
        column_config={
            "margin_at_risk_dollars": st.column_config.NumberColumn(format="$%.2f"),
        }
    )

    with st.expander("View SQL — discount_exception_monitor.sql"):
        st.code(ex_sql, language="sql")

    # ── Section 6: Competitive Gap ────────────────────────────────────────────
    st.subheader("⚔️ Competitive Gap Analysis")

    cg_sql = load_sql("competitive_gap_analysis.sql")
    cg = q(cg_sql)

    cg_cat = (cg.groupby("category")
                .agg(
                    avg_gap=("gap_vs_lowest_comp_pct", "mean"),
                    total_risk=("revenue_at_risk_90d", "sum"),
                    skus=("part_number", "count"),
                )
                .reset_index())

    col_h, col_i = st.columns(2)
    with col_h:
        fig_gap = px.scatter(
            cg_cat, x="avg_gap", y="total_risk",
            size="skus", color="category",
            labels={
                "avg_gap": "Avg Price Gap vs. Lowest Competitor (%)",
                "total_risk": "Revenue at Risk (90d $)",
            },
            title="Category Competitive Exposure",
        )
        fig_gap.add_vline(x=0, line_dash="dash", line_color="gray")
        fig_gap.update_layout(height=360, margin=dict(t=40))
        st.plotly_chart(fig_gap, use_container_width=True)

    with col_i:
        top_risk = cg.nlargest(10, "revenue_at_risk_90d")[[
            "part_number", "category", "gap_vs_lowest_comp_pct",
            "revenue_at_risk_90d", "recommended_action"
        ]]
        st.markdown("**Top 10 SKUs by Revenue at Risk**")
        st.dataframe(top_risk, use_container_width=True, hide_index=True,
                     column_config={
                         "revenue_at_risk_90d": st.column_config.NumberColumn(format="$%.0f"),
                         "gap_vs_lowest_comp_pct": st.column_config.NumberColumn(format="%.1f%%"),
                     })

    with st.expander("View SQL — competitive_gap_analysis.sql"):
        st.code(cg_sql, language="sql")

    # ── Section 7: Mix Shift & Cost Inflation ────────────────────────────────
    st.subheader("📦 Mix Shift & Cost Inflation Passthrough")

    combo_sql = load_sql("cost_inflation_passthrough_and_mix_shift.sql")
    queries = split_queries(combo_sql)

    col_j, col_k = st.columns(2)

    if len(queries) >= 1:
        with col_j:
            st.markdown("**Cost Inflation Passthrough by Category (Latest Quarter)**")
            try:
                inflation = q(queries[0])
                if not inflation.empty:
                    latest_q = inflation["quarter"].max()
                    inf_latest = inflation[inflation["quarter"] == latest_q]
                    fig_inf = go.Figure()
                    fig_inf.add_trace(go.Bar(
                        name="Cost Change %", x=inf_latest["category"],
                        y=inf_latest["cost_chg_pct"], marker_color="#dc2626"
                    ))
                    fig_inf.add_trace(go.Bar(
                        name="Price Change %", x=inf_latest["category"],
                        y=inf_latest["price_chg_pct"], marker_color="#2563eb"
                    ))
                    fig_inf.update_layout(
                        barmode="group", height=320,
                        yaxis_title="% Change QoQ",
                        legend=dict(orientation="h", y=1.1),
                        margin=dict(t=20, b=60), xaxis_tickangle=-20,
                    )
                    st.plotly_chart(fig_inf, use_container_width=True)
            except Exception as e:
                st.warning(f"Inflation query: {e}")

    if len(queries) >= 2:
        with col_k:
            st.markdown("**Margin Bridge — Volume / Mix / Price Effects**")
            try:
                mix = q(queries[1])
                if not mix.empty:
                    fig_bridge = go.Figure()
                    fig_bridge.add_trace(go.Bar(
                        name="Volume Effect", x=mix["category"],
                        y=mix["volume_effect_dollars"], marker_color="#2563eb"
                    ))
                    fig_bridge.add_trace(go.Bar(
                        name="Mix Effect", x=mix["category"],
                        y=mix["mix_effect_dollars"], marker_color="#a855f7"
                    ))
                    fig_bridge.add_trace(go.Bar(
                        name="Price Effect", x=mix["category"],
                        y=mix["price_effect_dollars"], marker_color="#16a34a"
                    ))
                    fig_bridge.update_layout(
                        barmode="relative", height=320,
                        yaxis_title="Margin Impact ($)",
                        legend=dict(orientation="h", y=1.1),
                        margin=dict(t=20, b=60), xaxis_tickangle=-20,
                    )
                    st.plotly_chart(fig_bridge, use_container_width=True)
            except Exception as e:
                st.warning(f"Mix shift query: {e}")

    with st.expander("View SQL — cost_inflation_passthrough_and_mix_shift.sql"):
        st.code(combo_sql, language="sql")


# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR — Question Library (visible when on AI Assistant tab)
# ══════════════════════════════════════════════════════════════════════════════

QUESTION_CATEGORIES = {
    "💰 Margin & Profitability": [
        "Which customers have the lowest pocket margin this quarter?",
        "Show me the full margin waterfall for our top 10 customers by revenue.",
        "Which segment is giving up the most margin below the invoice line — promos, rebates, or freight?",
        "Which categories are running below a 20% gross margin?",
        "How does our pocket margin compare across channels — wholesale vs fleet vs ecommerce?",
    ],
    "🎯 Price Realization": [
        "Which SKUs have the biggest gap between list price and what we actually collect?",
        "Which region is giving up the most on price realization?",
        "Show me CV Axle SKUs where average invoice price dropped more than 5% vs the prior period.",
        "Which vendor's parts have the worst price realization across the portfolio?",
        "What percentage of our orders are coming in below 80% of list price?",
    ],
    "⚔️ Competitive Intelligence": [
        "Which SKUs are priced more than 10% above the lowest competitor?",
        "Which categories have the most revenue at risk from competitor pricing?",
        "Show me Suspension parts where we are priced below market — potential price increase opportunity.",
        "Who is our most aggressive competitor by category?",
        "Which SKUs have competitor prices but no recent orders — possible lost business?",
    ],
    "📋 Quoting & Win Rate": [
        "What discount level wins most often for Tier 1 Distributors?",
        "Which segments have the worst quote win rate in the last 6 months?",
        "Show me lost quotes where our price was within 5% of the competitor — near misses.",
        "Which categories have the highest revenue sitting in lost quotes?",
        "Are we discounting deeper on losses than on wins — are we leaving money on the table?",
    ],
    "🚨 Discount Governance": [
        "Show me all pending discount exceptions sorted by margin at risk.",
        "Which customers have the most discount exceptions in the last 90 days?",
        "What are the most common reasons for discount exceptions being approved?",
        "Which sales reps are approving the most exceptions above the policy threshold?",
        "Show me exceptions that were approved but where we still lost the quote.",
    ],
    "📦 Cost & Inflation": [
        "Which categories had cost increases that were not passed through to price?",
        "Show me vendors where our cost went up but our invoice price stayed flat.",
        "Which category had the worst margin erosion from cost inflation last quarter?",
        "Are we recovering freight cost increases in our invoice prices?",
        "Show me the top 10 SKUs where cost inflation has most compressed our margin.",
    ],
    "🔄 Returns & Inventory": [
        "Which SKUs have the highest return rate and what are the top reasons?",
        "Show me customers with high return credit volume relative to their purchase volume.",
        "Which locations are carrying more than 12 weeks of supply?",
        "Are there SKUs with high inventory but also high return rates — overstock risk?",
        "Which return reasons are costing us the most in credit issued?",
    ],
    "📊 Executive Snapshot": [
        "Give me a Monday morning revenue and margin summary for the last 30 days.",
        "What are the top 5 things I should bring to the pricing committee this week?",
        "Which 3 customers represent the biggest margin improvement opportunity right now?",
        "Show me a quarter-over-quarter comparison of revenue, margin, and average discount.",
        "What is our overall quote win rate and how does it trend month over month?",
    ],
}

# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_input" not in st.session_state:
    st.session_state.pending_input = None

# ══════════════════════════════════════════════════════════════════════════════
# TAB 2: PRICING ASSISTANT (Hybrid)
# ══════════════════════════════════════════════════════════════════════════════

with tab2:

    # Two-column layout: question library left, chat right
    left_col, right_col = st.columns([1, 2.5])

    # ── Left column: Question Library ─────────────────────────────────────────
    with left_col:
        st.markdown("### 🔍 Question Library")
        st.divider()

        category_names = list(QUESTION_CATEGORIES.keys())
        selected_category = st.radio(
            "Category",
            options=category_names,
            key="selected_category",
            label_visibility="collapsed",
        )

        if selected_category:
            questions = QUESTION_CATEGORIES[selected_category]
            selected_question = st.radio(
                "Question",
                options=questions,
                key=f"q_{selected_category}",
                label_visibility="collapsed",
            )

            if st.button("▶ Run question", use_container_width=True, type="primary"):
                st.session_state.pending_input = selected_question

        st.divider()
        st.caption("Or type any question in the chat →")
        if st.button("🗑️ Clear conversation", use_container_width=True, key="clear"):
            st.session_state.messages = []
            st.session_state.pending_input = None
            st.rerun()

    # ── Right column: Chat Interface ──────────────────────────────────────────
    with right_col:
        st.markdown("### 🤖 Pricing Assistant")
        st.markdown(
            "Ask any pricing question in plain English. "
            "The assistant will write the SQL, run it, and explain the results. "
            "If no AI key is configured, guided mode runs curated questions."
        )

        # Schema context for optional AI mode
        SCHEMA_CONTEXT = """
You are an expert automotive pricing analyst assistant for Xavira Tech Labs (demo), an automotive aftermarket parts company.
You have access to a SQLite pricing analytics database with the following tables:

DIMENSION TABLES:
- dim_sku(sku_id, part_number, description, category, vendor, unit_cost, list_price, superseded_by, is_active)
  Categories: CV Axles, Drive Shafts, Window Regulators, Suspension, Driveline, Steering
- dim_customer(customer_id, customer_name, segment, channel, region, territory, payment_terms, credit_limit)
  Segments: Tier 1 Distributor, Regional Chain, Independent Shop, Online Retailer, Fleet Account
  Regions: West, Southwest, Midwest, Southeast, Northeast, Central
- dim_region(region_id, region_name, territory, sales_rep)
- dim_pricing_matrix(matrix_id, category, segment, min_price_pct, max_discount_pct, requires_approval, approval_threshold)
- dim_competitor_price(comp_price_id, sku_id, competitor_name, competitor_price, our_list_price, price_gap_pct, captured_date)

FACT TABLES:
- fact_orders(order_id, order_line_id, order_date, sku_id, customer_id, region_id, quantity, unit_cost,
             list_price, invoice_price, discount_pct, promo_discount, rebate_amount, freight_cost,
             payment_term_discount, channel)
- fact_returns(return_id, return_date, order_id, sku_id, customer_id, quantity_returned, return_reason, credit_issued, restocking_fee)
- fact_inventory(inventory_id, snapshot_date, sku_id, location, on_hand_qty, weeks_of_supply, unit_cost)
- fact_quotes(quote_id, quote_date, customer_id, sku_id, quoted_price, list_price, discount_pct,
             quantity_requested, status, lost_reason, competitor_price, closed_date)
  Status values: Won, Lost, Pending, Expired
- fact_contracts(contract_id, customer_id, sku_id, category, price_floor, max_discount_pct,
                rebate_threshold_qty, rebate_pct, contract_start, contract_end, is_active)
- fact_ecomm_orders(ecomm_order_id, order_date, sku_id, customer_id, quantity, list_price, selling_price,
                   promo_code, promo_discount, payment_terms, payment_term_discount, shipping_cost)
- fact_discount_exceptions(exception_id, order_id, sku_id, customer_id, exception_date,
                          approved_max_discount, actual_discount_pct, overage_pct, reason, approved_by, status)

KEY METRICS TO KNOW:
- Pocket margin = invoice_price - promo_discount - rebate_amount - freight_cost - payment_term_discount - unit_cost
- Price realization = invoice_price / list_price
- Gross margin = (invoice_price - unit_cost) / invoice_price
- Discount exception = when actual_discount_pct > dim_pricing_matrix.max_discount_pct

RULES:
1. Always write SQLite-compatible SQL
2. Use CTEs for multi-step logic
3. Always include ROUND() on financial metrics
4. Always include a LIMIT if returning raw rows (use LIMIT 20)
5. Respond with: (a) brief explanation, (b) the SQL query, (c) interpretation of results
6. Format your SQL between ```sql and ``` markers
7. NEVER use printf(), FORMAT(), or string concatenation with '$' in SQL — the query runs directly against SQLite and formatting will break execution. Use ROUND() only for numbers.
8. NEVER use ORDER BY inside a CTE — only in the final SELECT
9. Column names in fact_orders: order_id, order_line_id, order_date, sku_id, customer_id, region_id, quantity, unit_cost, list_price, invoice_price, discount_pct, promo_discount, rebate_amount, freight_cost, payment_term_discount, channel
"""

        openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        openrouter_model = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip() or "openrouter/free"
        llm_enabled = bool(openrouter_key)

        # Guided question->SQL mapping (works even without AI).
        question_to_sql = build_question_to_sql_loader(load_sql)
        all_questions = [q for qs in QUESTION_CATEGORIES.values() for q in qs]

        # Chat history display
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                if msg["role"] == "assistant":
                    parts = re.split(r'(```sql[\s\S]*?```)', msg["content"])
                    for part in parts:
                        if part.startswith("```sql"):
                            code = part.replace("```sql", "").replace("```", "").strip()
                            st.code(code, language="sql")
                        else:
                            st.markdown(part)
                    if "df" in msg:
                        st.dataframe(msg["df"], use_container_width=True, hide_index=True)
                else:
                    st.markdown(msg["content"])

        # Chat input — picks up sidebar clicks or typed input
        user_input = st.chat_input("Ask a pricing question...")
        if not user_input and st.session_state.get("pending_input"):
            user_input = st.session_state.pop("pending_input")

        if user_input:
            if not st.session_state.messages or st.session_state.messages[-1]["content"] != user_input:
                st.session_state.messages.append({"role": "user", "content": user_input})

            with st.chat_message("user"):
                st.markdown(user_input)

            with st.chat_message("assistant"):
                with st.spinner("Analyzing..."):
                    try:
                        assistant_text = ""
                        result_df = None

                        if llm_enabled:
                            api_messages = [
                                {"role": m["role"], "content": m["content"]}
                                for m in st.session_state.messages
                            ]

                            assistant_text = chat_completion(
                                system=SCHEMA_CONTEXT,
                                messages=api_messages,
                                api_key=openrouter_key,
                                model=openrouter_model,
                            )

                            sql = extract_sql(assistant_text) or ""
                            ok, _reason = is_safe_sql(sql)
                            if not ok:
                                assistant_text += (
                                    "\n\n⚠️ I can only run safe, read-only SQL (SELECT/WITH). "
                                    "Please rephrase your question with the exact metric/time window you want."
                                )
                                sql = ""

                            if sql:
                                sql = ensure_limit(sql, default_limit=50)
                                try:
                                    result_df = q(sql)
                                except Exception as sql_err:
                                    result_df = None
                                    assistant_text += f"\n\n⚠️ *SQL execution error: {sql_err}*"
                        else:
                            # Guided mode: run from library or fuzzy match the closest one.
                            match = best_match(user_input, all_questions)
                            if match.question and match.score >= 0.62:
                                sql = question_to_sql.get(match.question)
                                if sql:
                                    try:
                                        result_df = q(sql)
                                        assistant_text = (
                                            f"Guided mode matched your question to:\n\n**{match.question}**\n\n"
                                            "```sql\n" + sql.strip() + "\n```"
                                        )
                                    except Exception as sql_err:
                                        assistant_text = (
                                            f"⚠️ Guided SQL failed to run.\n\n```sql\n{sql.strip()}\n```\n\n"
                                            f"Error: `{sql_err}`"
                                        )
                                else:
                                    assistant_text = (
                                        "Guided mode supports the question library, but this question isn't mapped yet.\n\n"
                                        "To enable full natural-language → SQL, set `OPENROUTER_API_KEY`."
                                    )
                            else:
                                assistant_text = (
                                    "Guided mode supports the question library on the left.\n\n"
                                    "To enable full natural-language → SQL, set `OPENROUTER_API_KEY` (OpenRouter free routing)."
                                )

                        # Render response
                        parts = re.split(r'(```sql[\s\S]*?```)', assistant_text)
                        for part in parts:
                            if part.startswith("```sql"):
                                code = part.replace("```sql", "").replace("```", "").strip()
                                st.code(code, language="sql")
                            else:
                                st.markdown(part)

                        if result_df is not None and not result_df.empty:
                            st.dataframe(result_df, use_container_width=True, hide_index=True)

                        msg_record = {"role": "assistant", "content": assistant_text}
                        if result_df is not None:
                            msg_record["df"] = result_df
                        st.session_state.messages.append(msg_record)

                    except Exception as e:
                        err_msg = (
                            f"⚠️ Error generating an answer: {e}\n\n"
                            "If you want natural-language mode, set `OPENROUTER_API_KEY`.\n"
                            "Guided mode should work without any keys."
                        )
                        st.error(err_msg)
                        st.session_state.messages.append({"role": "assistant", "content": err_msg})
