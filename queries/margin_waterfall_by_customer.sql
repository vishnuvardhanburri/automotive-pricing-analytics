/*
  margin_waterfall_by_customer.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Decomposes revenue from list price down to pocket margin for each customer,
    walking through every value-eroding step: invoice discount, promotions,
    rebates, freight, and payment term discounts.

  TECHNIQUES:
    - Multi-step CTE chain (each CTE builds on the prior)
    - Aggregate window function for % contribution per customer
    - CASE-based margin health classification

  BUSINESS USE:
    Monday morning pricing review — identify which customers are most margin-
    dilutive after all concessions are factored in (not just headline discount).
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Raw order economics at line level
order_economics AS (
    SELECT
        o.order_id,
        o.customer_id,
        c.customer_name,
        c.segment,
        c.region,
        s.category,
        o.quantity,

        -- Revenue waterfall components
        o.list_price   * o.quantity                         AS gross_list_revenue,
        o.invoice_price * o.quantity                        AS invoice_revenue,
        o.discount_pct  * o.list_price * o.quantity         AS invoice_discount_dollars,
        o.promo_discount * o.quantity                       AS promo_discount_dollars,
        o.rebate_amount                                     AS rebate_dollars,
        o.freight_cost                                      AS freight_dollars,
        o.payment_term_discount * o.quantity                AS pt_discount_dollars,
        o.unit_cost    * o.quantity                         AS cogs

    FROM fact_orders o
    JOIN dim_customer c ON o.customer_id = c.customer_id
    JOIN dim_sku      s ON o.sku_id      = s.sku_id
),

-- Step 2: Roll up to customer level, compute waterfall stages
customer_waterfall AS (
    SELECT
        customer_id,
        customer_name,
        segment,
        region,

        SUM(gross_list_revenue)         AS list_revenue,
        SUM(invoice_discount_dollars)   AS less_invoice_discounts,
        SUM(invoice_revenue)            AS net_invoice_revenue,
        SUM(promo_discount_dollars)     AS less_promos,
        SUM(rebate_dollars)             AS less_rebates,
        SUM(freight_dollars)            AS less_freight,
        SUM(pt_discount_dollars)        AS less_payment_term_discounts,

        -- Pocket revenue = what we actually collect after ALL concessions
        SUM(invoice_revenue)
            - SUM(promo_discount_dollars)
            - SUM(rebate_dollars)
            - SUM(freight_dollars)
            - SUM(pt_discount_dollars)  AS pocket_revenue,

        SUM(cogs)                       AS total_cogs

    FROM order_economics
    GROUP BY customer_id, customer_name, segment, region
),

-- Step 3: Derive margin metrics and health classification
waterfall_with_margins AS (
    SELECT
        *,
        pocket_revenue - total_cogs                         AS pocket_margin_dollars,

        ROUND((pocket_revenue - total_cogs)
              / NULLIF(pocket_revenue, 0) * 100, 2)         AS pocket_margin_pct,

        ROUND((net_invoice_revenue - total_cogs)
              / NULLIF(net_invoice_revenue, 0) * 100, 2)    AS gross_margin_pct,

        ROUND(less_invoice_discounts
              / NULLIF(list_revenue, 0) * 100, 2)           AS avg_invoice_discount_pct,

        ROUND((less_promos + less_rebates + less_freight + less_payment_term_discounts)
              / NULLIF(net_invoice_revenue, 0) * 100, 2)    AS below_the_line_erosion_pct

    FROM customer_waterfall
),

-- Step 4: Rank customers by pocket margin within segment
ranked AS (
    SELECT
        *,
        RANK() OVER (PARTITION BY segment ORDER BY pocket_margin_pct DESC) AS margin_rank_in_segment,
        SUM(pocket_margin_dollars) OVER ()                                 AS total_portfolio_pocket_margin
    FROM waterfall_with_margins
)

SELECT
    customer_name,
    segment,
    region,

    -- Waterfall stages (formatted as dollars)
    ROUND(list_revenue, 2)                  AS list_revenue,
    ROUND(less_invoice_discounts, 2)        AS less_invoice_discounts,
    ROUND(net_invoice_revenue, 2)           AS net_invoice_revenue,
    ROUND(less_promos, 2)                   AS less_promos,
    ROUND(less_rebates, 2)                  AS less_rebates,
    ROUND(less_freight, 2)                  AS less_freight,
    ROUND(less_payment_term_discounts, 2)   AS less_payment_terms,
    ROUND(pocket_revenue, 2)               AS pocket_revenue,
    ROUND(total_cogs, 2)                   AS cogs,
    ROUND(pocket_margin_dollars, 2)        AS pocket_margin_dollars,

    -- Margin metrics
    pocket_margin_pct,
    gross_margin_pct,
    avg_invoice_discount_pct,
    below_the_line_erosion_pct,

    -- Portfolio contribution
    ROUND(pocket_margin_dollars
          / NULLIF(total_portfolio_pocket_margin, 0) * 100, 2) AS pct_of_total_portfolio_margin,

    margin_rank_in_segment,

    -- Health flag
    CASE
        WHEN pocket_margin_pct >= 25 THEN 'Healthy'
        WHEN pocket_margin_pct >= 15 THEN 'Watch'
        WHEN pocket_margin_pct >= 5  THEN 'At Risk'
        ELSE 'Critical'
    END AS margin_health

FROM ranked
ORDER BY pocket_margin_dollars DESC;
