/*
  price_elasticity_by_category.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Estimates price elasticity of demand by category using observed
    price changes and corresponding volume responses over time.
    Buckets SKUs into price bands and measures volume shifts between bands.

  TECHNIQUES:
    - NTILE for price band bucketing
    - LAG for period-over-period price and volume deltas
    - Correlated subquery for weighted elasticity estimate
    - Window aggregate for category-level normalization

  BUSINESS USE:
    Prescriptive pricing — tells the analyst which categories can absorb
    a price increase with minimal volume loss, and which are highly
    elastic (raise price = lose significant volume).
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Monthly SKU-level price and volume (rolling average invoice price)
monthly_sku_metrics AS (
    SELECT
        s.sku_id,
        s.part_number,
        s.category,
        STRFTIME('%Y-%m', o.order_date)         AS sale_month,
        AVG(o.invoice_price)                    AS avg_price,
        SUM(o.quantity)                         AS total_units,
        COUNT(DISTINCT o.customer_id)           AS unique_buyers
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
    GROUP BY s.sku_id, s.part_number, s.category, STRFTIME('%Y-%m', o.order_date)
),

-- Step 2: Compute month-over-month price and volume changes via LAG
mom_deltas AS (
    SELECT
        sku_id,
        part_number,
        category,
        sale_month,
        avg_price,
        total_units,
        unique_buyers,

        LAG(avg_price)    OVER (PARTITION BY sku_id ORDER BY sale_month) AS prior_price,
        LAG(total_units)  OVER (PARTITION BY sku_id ORDER BY sale_month) AS prior_units,

        -- Percent changes
        ROUND(
            (avg_price - LAG(avg_price) OVER (PARTITION BY sku_id ORDER BY sale_month))
            / NULLIF(LAG(avg_price) OVER (PARTITION BY sku_id ORDER BY sale_month), 0) * 100
        , 4)                                    AS price_chg_pct,

        ROUND(
            (total_units - LAG(total_units) OVER (PARTITION BY sku_id ORDER BY sale_month))
            / NULLIF(LAG(total_units) OVER (PARTITION BY sku_id ORDER BY sale_month), 0) * 100
        , 4)                                    AS volume_chg_pct

    FROM monthly_sku_metrics
),

-- Step 3: Calculate point elasticity where meaningful price changes occurred
elasticity_points AS (
    SELECT
        sku_id,
        part_number,
        category,
        sale_month,
        avg_price,
        total_units,
        price_chg_pct,
        volume_chg_pct,

        -- Point elasticity = % change volume / % change price
        -- Only compute when price change is significant (>1%) to reduce noise
        CASE
            WHEN ABS(price_chg_pct) > 1
            THEN ROUND(volume_chg_pct / NULLIF(price_chg_pct, 0), 3)
            ELSE NULL
        END                                     AS point_elasticity

    FROM mom_deltas
    WHERE prior_price IS NOT NULL   -- exclude first observation per SKU
),

-- Step 4: Aggregate to category-level weighted elasticity
category_elasticity AS (
    SELECT
        category,

        -- Average elasticity across observed price changes
        ROUND(AVG(point_elasticity), 3)         AS avg_elasticity,

        -- Median approximation (use simple AVG as proxy)
        ROUND(AVG(point_elasticity), 3)         AS approx_median_elasticity,

        COUNT(point_elasticity)                 AS elasticity_observations,

        -- Price change direction breakdown
        SUM(CASE WHEN price_chg_pct > 1 THEN 1 ELSE 0 END)   AS price_increase_events,
        SUM(CASE WHEN price_chg_pct < -1 THEN 1 ELSE 0 END)  AS price_decrease_events,

        -- Average volume response to increases vs. decreases
        ROUND(AVG(CASE WHEN price_chg_pct > 1  THEN volume_chg_pct END), 2)
                                                AS avg_vol_chg_on_price_increase,
        ROUND(AVG(CASE WHEN price_chg_pct < -1 THEN volume_chg_pct END), 2)
                                                AS avg_vol_chg_on_price_decrease,

        -- Revenue impact potential (avg units * avg price as baseline)
        ROUND(AVG(total_units), 0)              AS avg_monthly_units,
        ROUND(AVG(avg_price), 2)                AS avg_selling_price

    FROM elasticity_points
    GROUP BY category
),

-- Step 5: Add price band distribution for each category
price_band_distribution AS (
    SELECT
        s.category,
        NTILE(4) OVER (PARTITION BY s.category ORDER BY o.invoice_price) AS price_quartile,
        o.invoice_price,
        o.quantity
    FROM fact_orders o
    JOIN dim_sku s ON o.sku_id = s.sku_id
),

band_summary AS (
    SELECT
        category,
        price_quartile,
        ROUND(MIN(invoice_price), 2)    AS band_floor,
        ROUND(MAX(invoice_price), 2)    AS band_ceiling,
        SUM(quantity)                   AS units_in_band
    FROM price_band_distribution
    GROUP BY category, price_quartile
)

-- Final: Category elasticity scorecard with pricing guidance
SELECT
    ce.category,
    ce.avg_elasticity,
    ce.approx_median_elasticity,
    ce.elasticity_observations,
    ce.price_increase_events,
    ce.price_decrease_events,
    ce.avg_vol_chg_on_price_increase    AS vol_impact_price_up_pct,
    ce.avg_vol_chg_on_price_decrease    AS vol_impact_price_down_pct,
    ce.avg_monthly_units,
    ce.avg_selling_price,

    -- Estimated revenue impact of a 5% price increase (elasticity-adjusted)
    ROUND(
        ce.avg_monthly_units * ce.avg_selling_price * 1.05   -- new price
        + (ce.avg_monthly_units * (ce.avg_elasticity * 0.05)) -- volume loss
        * (ce.avg_selling_price * 1.05)                       -- at new price
        - (ce.avg_monthly_units * ce.avg_selling_price)       -- vs. baseline
    , 2)                                                      AS est_monthly_rev_impact_5pct_increase,

    -- Elasticity classification
    CASE
        WHEN ce.avg_elasticity BETWEEN -0.5 AND 0   THEN 'Inelastic — Raise Price'
        WHEN ce.avg_elasticity BETWEEN -1.0 AND -0.5 THEN 'Moderately Elastic — Proceed with Caution'
        WHEN ce.avg_elasticity BETWEEN -2.0 AND -1.0 THEN 'Elastic — Maintain or Minor Adjustments'
        WHEN ce.avg_elasticity < -2.0               THEN 'Highly Elastic — Do Not Raise'
        ELSE 'Insufficient Data'
    END AS elasticity_classification,

    -- Pricing recommendation
    CASE
        WHEN ce.avg_elasticity BETWEEN -0.5 AND 0    THEN 'Strong candidate for 5-10% price increase'
        WHEN ce.avg_elasticity BETWEEN -1.0 AND -0.5 THEN 'Test 2-3% increase in low-competition regions'
        WHEN ce.avg_elasticity BETWEEN -2.0 AND -1.0 THEN 'Hold price — focus on mix and volume'
        WHEN ce.avg_elasticity < -2.0                THEN 'Price sensitive — compete on value, not price'
        ELSE 'Gather more data before action'
    END AS pricing_recommendation

FROM category_elasticity ce
ORDER BY ce.avg_elasticity DESC;
