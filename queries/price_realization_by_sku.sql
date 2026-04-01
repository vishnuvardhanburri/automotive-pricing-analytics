/*
  price_realization_by_sku.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Measures how much of the list price we actually collect on each SKU,
    by region. Surfaces which parts are being systematically under-priced
    and which regions are giving the most ground.

  TECHNIQUES:
    - Window functions: AVG, RANK, NTILE, LAG (period-over-period)
    - NTILE for quartile classification
    - LAG to compare current vs. prior 90-day realization

  BUSINESS USE:
    Price realization dashboard — rank SKUs by realization gap so the
    pricing team knows where to tighten guardrails first.
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Current period (last 90 days) realization per SKU + region
current_period AS (
    SELECT
        s.sku_id,
        s.part_number,
        s.description,
        s.category,
        s.list_price,
        c.region,
        COUNT(o.order_id)                                       AS order_count,
        SUM(o.quantity)                                         AS units_sold,
        AVG(o.invoice_price)                                    AS avg_invoice_price,
        AVG(o.discount_pct)                                     AS avg_discount_pct,
        AVG(o.invoice_price / NULLIF(s.list_price, 0))         AS avg_realization_rate,
        SUM(o.invoice_price * o.quantity)                       AS total_invoice_revenue,
        SUM(s.list_price    * o.quantity)                       AS total_list_revenue
    FROM fact_orders o
    JOIN dim_sku      s ON o.sku_id      = s.sku_id
    JOIN dim_customer c ON o.customer_id = c.customer_id
    WHERE o.order_date >= DATE('now', '-90 days')
    GROUP BY s.sku_id, s.part_number, s.description, s.category, s.list_price, c.region
),

-- Step 2: Prior period (91-180 days ago) for trend comparison
prior_period AS (
    SELECT
        s.sku_id,
        c.region,
        AVG(o.invoice_price / NULLIF(s.list_price, 0)) AS prior_realization_rate
    FROM fact_orders o
    JOIN dim_sku      s ON o.sku_id      = s.sku_id
    JOIN dim_customer c ON o.customer_id = c.customer_id
    WHERE o.order_date BETWEEN DATE('now', '-180 days') AND DATE('now', '-91 days')
    GROUP BY s.sku_id, c.region
),

-- Step 3: Join periods, compute realization gap vs. list
realization_combined AS (
    SELECT
        cp.*,
        pp.prior_realization_rate,
        ROUND(cp.avg_realization_rate - COALESCE(pp.prior_realization_rate, cp.avg_realization_rate), 4)
                                                                AS realization_trend,

        -- Revenue left on the table (vs. full list price)
        ROUND(cp.total_list_revenue - cp.total_invoice_revenue, 2)
                                                                AS revenue_gap_dollars
    FROM current_period cp
    LEFT JOIN prior_period pp
        ON cp.sku_id = pp.sku_id AND cp.region = pp.region
),

-- Step 4: Window functions — rank and quartile within category
ranked AS (
    SELECT
        *,
        -- Rank within category by realization rate (1 = worst)
        RANK() OVER (
            PARTITION BY category
            ORDER BY avg_realization_rate ASC
        )                                                       AS realization_rank_in_category,

        -- Quartile bucket across all SKUs
        NTILE(4) OVER (
            ORDER BY avg_realization_rate DESC
        )                                                       AS realization_quartile,

        -- Realization vs. category average
        AVG(avg_realization_rate) OVER (
            PARTITION BY category
        )                                                       AS category_avg_realization,

        -- Realization vs. region average
        AVG(avg_realization_rate) OVER (
            PARTITION BY region
        )                                                       AS region_avg_realization,

        -- Cumulative revenue gap within category (for Pareto view)
        SUM(revenue_gap_dollars) OVER (
            PARTITION BY category
            ORDER BY revenue_gap_dollars DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )                                                       AS cumulative_gap_in_category

    FROM realization_combined
)

SELECT
    part_number,
    description,
    category,
    region,
    ROUND(list_price, 2)                                AS list_price,
    ROUND(avg_invoice_price, 2)                         AS avg_invoice_price,
    ROUND(avg_realization_rate * 100, 2)                AS realization_pct,
    ROUND(category_avg_realization * 100, 2)            AS category_avg_realization_pct,
    ROUND(region_avg_realization * 100, 2)              AS region_avg_realization_pct,
    ROUND(avg_discount_pct * 100, 2)                    AS avg_discount_pct,
    ROUND(prior_realization_rate * 100, 2)              AS prior_period_realization_pct,
    ROUND(realization_trend * 100, 2)                   AS realization_trend_pts,   -- +/- vs. prior 90d
    revenue_gap_dollars,
    order_count,
    units_sold,
    realization_rank_in_category,
    realization_quartile,                               -- 1=top, 4=bottom
    ROUND(cumulative_gap_in_category, 2)                AS cumulative_gap_in_category,

    -- Alert flag
    CASE
        WHEN avg_realization_rate < 0.70  THEN '🔴 Critical Underperformer'
        WHEN avg_realization_rate < 0.80  THEN '🟡 Below Target'
        WHEN realization_trend    < -0.03 THEN '🟠 Declining'
        ELSE '🟢 On Track'
    END AS realization_flag

FROM ranked
ORDER BY revenue_gap_dollars DESC;
