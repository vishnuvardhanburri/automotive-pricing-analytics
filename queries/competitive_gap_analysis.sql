/*
  competitive_gap_analysis.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Compares our invoice prices against competitor reference prices by SKU
    and category. Identifies where we're over- or under-priced vs. market,
    and flags opportunities to either raise price or defend against loss risk.

  TECHNIQUES:
    - Multi-source JOIN (orders + competitor price table)
    - Window functions for category-level gap benchmarking
    - Conditional aggregation for competitive position segmentation

  BUSINESS USE:
    Weekly competitive review — prioritize SKUs for price action
    based on margin impact and competitive exposure.
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Our average selling price by SKU (last 90 days)
our_pricing AS (
    SELECT
        s.sku_id,
        s.part_number,
        s.description,
        s.category,
        s.list_price,
        s.unit_cost,
        AVG(o.invoice_price)                        AS our_avg_selling_price,
        SUM(o.quantity)                             AS units_sold_90d,
        SUM(o.invoice_price * o.quantity)           AS revenue_90d,
        COUNT(DISTINCT o.customer_id)               AS active_customers
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
    WHERE o.order_date >= DATE('now', '-90 days')
    GROUP BY s.sku_id, s.part_number, s.description, s.category, s.list_price, s.unit_cost
),

-- Step 2: Competitor pricing — most recent price per competitor per SKU
latest_comp_prices AS (
    SELECT
        cp.sku_id,
        cp.competitor_name,
        cp.competitor_price,
        cp.captured_date,
        ROW_NUMBER() OVER (
            PARTITION BY cp.sku_id, cp.competitor_name
            ORDER BY cp.captured_date DESC
        ) AS rn
    FROM dim_competitor_price cp
),

-- Step 3: Lowest competitor price per SKU (most aggressive market reference)
comp_summary AS (
    SELECT
        sku_id,
        MIN(competitor_price)                       AS lowest_comp_price,
        MAX(competitor_price)                       AS highest_comp_price,
        AVG(competitor_price)                       AS avg_comp_price,
        COUNT(DISTINCT competitor_name)             AS num_competitors_tracked,

        -- Lowest-price competitor name
        MIN(CASE WHEN competitor_price = (
            SELECT MIN(cp2.competitor_price)
            FROM dim_competitor_price cp2
            WHERE cp2.sku_id = latest_comp_prices.sku_id
        ) THEN competitor_name END)                 AS lowest_price_competitor

    FROM latest_comp_prices
    WHERE rn = 1
    GROUP BY sku_id
),

-- Step 4: Join and compute gaps
gap_analysis AS (
    SELECT
        op.sku_id,
        op.part_number,
        op.description,
        op.category,
        op.list_price,
        op.unit_cost,
        op.our_avg_selling_price,
        op.units_sold_90d,
        op.revenue_90d,
        op.active_customers,
        cs.lowest_comp_price,
        cs.avg_comp_price,
        cs.highest_comp_price,
        cs.num_competitors_tracked,
        cs.lowest_price_competitor,

        -- Gap metrics (our price vs. lowest competitor)
        ROUND(op.our_avg_selling_price - cs.lowest_comp_price, 2)
                                                    AS abs_gap_vs_lowest_comp,
        ROUND((op.our_avg_selling_price - cs.lowest_comp_price)
              / NULLIF(cs.lowest_comp_price, 0) * 100, 2)
                                                    AS gap_pct_vs_lowest_comp,

        -- Gap vs. average market
        ROUND((op.our_avg_selling_price - cs.avg_comp_price)
              / NULLIF(cs.avg_comp_price, 0) * 100, 2)
                                                    AS gap_pct_vs_market_avg,

        -- Current margin at our selling price
        ROUND((op.our_avg_selling_price - op.unit_cost)
              / NULLIF(op.our_avg_selling_price, 0) * 100, 2)
                                                    AS current_margin_pct,

        -- Margin at lowest comp price (if we had to match)
        ROUND((cs.lowest_comp_price - op.unit_cost)
              / NULLIF(cs.lowest_comp_price, 0) * 100, 2)
                                                    AS margin_at_comp_price_pct,

        -- Revenue at risk if we had to match lowest comp price
        ROUND((op.our_avg_selling_price - cs.lowest_comp_price) * op.units_sold_90d, 2)
                                                    AS revenue_at_risk_90d

    FROM our_pricing op
    JOIN comp_summary cs ON op.sku_id = cs.sku_id
),

-- Step 5: Window-level category benchmarking
with_category_context AS (
    SELECT
        *,
        -- Category average gap
        ROUND(AVG(gap_pct_vs_lowest_comp) OVER (PARTITION BY category), 2)
                                                    AS category_avg_gap_pct,

        -- Rank by revenue at risk within category
        RANK() OVER (
            PARTITION BY category
            ORDER BY revenue_at_risk_90d DESC
        )                                           AS revenue_risk_rank_in_category,

        -- SKUs where we're priced above highest competitor (premium outliers)
        ROUND(AVG(CASE
            WHEN our_avg_selling_price > highest_comp_price
            THEN our_avg_selling_price END
        ) OVER (PARTITION BY category), 2)          AS category_avg_premium_outlier_price

    FROM gap_analysis
)

SELECT
    part_number,
    description,
    category,
    ROUND(list_price, 2)                        AS list_price,
    ROUND(our_avg_selling_price, 2)             AS our_avg_price,
    ROUND(lowest_comp_price, 2)                 AS lowest_comp_price,
    ROUND(avg_comp_price, 2)                    AS market_avg_price,
    lowest_price_competitor,
    num_competitors_tracked,
    gap_pct_vs_lowest_comp                      AS gap_vs_lowest_comp_pct,
    gap_pct_vs_market_avg                       AS gap_vs_market_avg_pct,
    category_avg_gap_pct,
    current_margin_pct,
    margin_at_comp_price_pct,
    revenue_at_risk_90d,
    revenue_risk_rank_in_category,
    units_sold_90d,
    active_customers,

    -- Competitive position
    CASE
        WHEN gap_pct_vs_lowest_comp > 10  THEN 'Significantly Above Market'
        WHEN gap_pct_vs_lowest_comp > 3   THEN 'Above Market'
        WHEN gap_pct_vs_lowest_comp BETWEEN -3 AND 3 THEN 'At Market'
        WHEN gap_pct_vs_lowest_comp < -3  THEN 'Below Market'
        ELSE 'No Comp Data'
    END AS competitive_position,

    -- Recommended action
    CASE
        WHEN gap_pct_vs_lowest_comp > 10
         AND revenue_at_risk_90d > 5000          THEN 'Review Price — High Risk Volume Loss'
        WHEN gap_pct_vs_lowest_comp > 10
         AND revenue_at_risk_90d <= 5000         THEN 'Monitor — Low Volume Exposure'
        WHEN gap_pct_vs_lowest_comp BETWEEN 3 AND 10 THEN 'Hold — Slight Premium Acceptable'
        WHEN gap_pct_vs_lowest_comp BETWEEN -3 AND 3 THEN 'Competitive — No Action'
        WHEN gap_pct_vs_lowest_comp < -3
         AND margin_at_comp_price_pct > 15       THEN 'Opportunity — Raise Price to Market'
        WHEN gap_pct_vs_lowest_comp < -3         THEN 'Priced Low — Check Cost Structure'
        ELSE 'Insufficient Data'
    END AS recommended_action

FROM with_category_context
ORDER BY revenue_at_risk_90d DESC;
