/*
  cost_inflation_passthrough.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Analyzes how effectively cost increases have been passed through to
    customers via price adjustments. Identifies categories and vendors
    where cost rose but price didn't follow — eroding margin silently.

  TECHNIQUES:
    - LAG for quarter-over-quarter cost and price trend comparison
    - Window aggregate for vendor-level cost change analysis
    - CTE chain for period-over-period delta computation

  BUSINESS USE:
    Finance/Pricing quarterly review — cost inflation visibility
    to support price increase justification in RFPs and negotiations.
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Quarterly average cost and invoice price per SKU
quarterly_metrics AS (
    SELECT
        s.sku_id,
        s.part_number,
        s.category,
        s.vendor,
        STRFTIME('%Y', o.order_date) || '-Q' ||
            ((CAST(STRFTIME('%m', o.order_date) AS INT) - 1) / 3 + 1) AS quarter,
        AVG(o.unit_cost)            AS avg_cost,
        AVG(o.invoice_price)        AS avg_invoice_price,
        SUM(o.quantity)             AS total_units,
        AVG((o.invoice_price - o.unit_cost)
            / NULLIF(o.invoice_price, 0))   AS avg_gross_margin_pct
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
    GROUP BY s.sku_id, s.part_number, s.category, s.vendor,
             STRFTIME('%Y', o.order_date) || '-Q' ||
             ((CAST(STRFTIME('%m', o.order_date) AS INT) - 1) / 3 + 1)
),

-- Step 2: Quarter-over-quarter deltas via LAG
qoq_deltas AS (
    SELECT
        *,
        LAG(avg_cost)           OVER (PARTITION BY sku_id ORDER BY quarter) AS prior_avg_cost,
        LAG(avg_invoice_price)  OVER (PARTITION BY sku_id ORDER BY quarter) AS prior_avg_price,
        LAG(avg_gross_margin_pct) OVER (PARTITION BY sku_id ORDER BY quarter) AS prior_margin_pct
    FROM quarterly_metrics
),

passthrough_analysis AS (
    SELECT
        *,
        -- Cost change
        ROUND((avg_cost - prior_avg_cost) / NULLIF(prior_avg_cost, 0) * 100, 2)
                                            AS cost_chg_pct,
        -- Price change
        ROUND((avg_invoice_price - prior_avg_price) / NULLIF(prior_avg_price, 0) * 100, 2)
                                            AS price_chg_pct,
        -- Margin delta
        ROUND(avg_gross_margin_pct - prior_margin_pct, 4)
                                            AS margin_delta_pts,
        -- Passthrough rate: how much of cost increase was recovered in price
        CASE
            WHEN (avg_cost - prior_avg_cost) > 0
            THEN ROUND(
                (avg_invoice_price - prior_avg_price)
                / NULLIF(avg_cost - prior_avg_cost, 0) * 100, 2)
            ELSE NULL
        END                                 AS passthrough_rate_pct
    FROM qoq_deltas
    WHERE prior_avg_cost IS NOT NULL
)

SELECT
    category,
    vendor,
    quarter,
    ROUND(avg_cost, 2)              AS avg_unit_cost,
    ROUND(prior_avg_cost, 2)        AS prior_avg_cost,
    cost_chg_pct,
    ROUND(avg_invoice_price, 2)     AS avg_invoice_price,
    price_chg_pct,
    ROUND(avg_gross_margin_pct * 100, 2)    AS gross_margin_pct,
    ROUND(prior_margin_pct * 100, 2)        AS prior_gross_margin_pct,
    ROUND(margin_delta_pts * 100, 2)        AS margin_delta_pts,
    passthrough_rate_pct,
    SUM(total_units)                AS units,

    CASE
        WHEN cost_chg_pct > 2 AND passthrough_rate_pct < 50
            THEN 'Under-Recovered — Price Increase Needed'
        WHEN cost_chg_pct > 2 AND passthrough_rate_pct BETWEEN 50 AND 90
            THEN 'Partial Recovery — Monitor'
        WHEN cost_chg_pct > 2 AND passthrough_rate_pct >= 90
            THEN 'Well Recovered'
        WHEN cost_chg_pct <= 0
            THEN 'Cost Stable or Declining'
        ELSE 'Minimal Cost Movement'
    END AS passthrough_status

FROM passthrough_analysis
GROUP BY category, vendor, quarter, avg_cost, prior_avg_cost, cost_chg_pct,
         avg_invoice_price, price_chg_pct, avg_gross_margin_pct,
         prior_margin_pct, margin_delta_pts, passthrough_rate_pct
ORDER BY quarter DESC, cost_chg_pct DESC;


/*
  ═══════════════════════════════════════════════════════════════════════════
  mix_shift_impact.sql (appended — companion analysis)
  ───────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Decomposes margin change between two periods into three drivers:
      1. Volume effect   — more/less units sold
      2. Mix effect      — shift toward higher/lower margin SKUs
      3. Price effect    — actual price changes on same SKUs

  TECHNIQUES:
    - Period comparison CTEs
    - Decomposition arithmetic (standard bridge methodology)
    - Window functions for contribution ranking

  BUSINESS USE:
    QBR/board deck — explains WHY margin changed, not just that it did.
  ═══════════════════════════════════════════════════════════════════════════
*/

WITH

-- Current period: last 90 days
current_p AS (
    SELECT
        s.category,
        SUM(o.quantity)                                             AS units,
        SUM(o.invoice_price * o.quantity)                          AS revenue,
        SUM((o.invoice_price - o.unit_cost) * o.quantity)         AS margin_dollars,
        AVG(o.invoice_price)                                       AS avg_price,
        AVG((o.invoice_price - o.unit_cost) / NULLIF(o.invoice_price, 0))  AS avg_margin_pct
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
    WHERE o.order_date >= DATE('now', '-90 days')
    GROUP BY s.category
),

-- Prior period: 91-180 days ago
prior_p AS (
    SELECT
        s.category,
        SUM(o.quantity)                                             AS units,
        SUM(o.invoice_price * o.quantity)                          AS revenue,
        SUM((o.invoice_price - o.unit_cost) * o.quantity)         AS margin_dollars,
        AVG(o.invoice_price)                                       AS avg_price,
        AVG((o.invoice_price - o.unit_cost) / NULLIF(o.invoice_price, 0))  AS avg_margin_pct
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
    WHERE o.order_date BETWEEN DATE('now', '-180 days') AND DATE('now', '-91 days')
    GROUP BY s.category
),

-- Portfolio totals for mix calculation
totals AS (
    SELECT
        SUM(c.units)    AS curr_total_units,
        SUM(p.units)    AS prior_total_units,
        SUM(c.revenue)  AS curr_total_revenue,
        SUM(p.revenue)  AS prior_total_revenue,
        AVG(c.avg_margin_pct) AS curr_portfolio_margin,
        AVG(p.avg_margin_pct) AS prior_portfolio_margin
    FROM current_p c
    LEFT JOIN prior_p p ON c.category = p.category
)

SELECT
    c.category,

    -- Period metrics
    ROUND(c.units, 0)               AS current_units,
    ROUND(p.units, 0)               AS prior_units,
    ROUND(c.revenue, 2)             AS current_revenue,
    ROUND(p.revenue, 2)             AS prior_revenue,
    ROUND(c.margin_dollars, 2)      AS current_margin,
    ROUND(p.margin_dollars, 2)      AS prior_margin,
    ROUND(c.avg_margin_pct * 100, 2)    AS current_margin_pct,
    ROUND(p.avg_margin_pct * 100, 2)    AS prior_margin_pct,

    -- Bridge components
    -- Volume effect: same mix & price, just more/less volume
    ROUND((c.units - p.units) * p.avg_price * p.avg_margin_pct, 2)
                                    AS volume_effect_dollars,

    -- Mix effect: same price, different category weights
    ROUND(c.units * p.avg_price * (
        c.units / NULLIF((SELECT curr_total_units FROM totals), 0)
        - p.units / NULLIF((SELECT prior_total_units FROM totals), 0)
    ) * (p.avg_margin_pct - (SELECT prior_portfolio_margin FROM totals)), 2)
                                    AS mix_effect_dollars,

    -- Price effect: same volume, different price
    ROUND(c.units * (c.avg_price - p.avg_price) * c.avg_margin_pct, 2)
                                    AS price_effect_dollars,

    -- Total margin change
    ROUND(c.margin_dollars - COALESCE(p.margin_dollars, 0), 2)
                                    AS total_margin_change,

    -- Share of total portfolio margin
    ROUND(c.margin_dollars / NULLIF((SELECT SUM(margin_dollars) FROM current_p), 0) * 100, 2)
                                    AS pct_of_portfolio_margin,

    -- Margin rank
    RANK() OVER (ORDER BY c.margin_dollars DESC)    AS margin_rank

FROM current_p c
LEFT JOIN prior_p p ON c.category = p.category
ORDER BY c.margin_dollars DESC;
