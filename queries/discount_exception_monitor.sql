/*
  discount_exception_monitor.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Surfaces all orders where applied discounts exceeded the approved pricing
    matrix guardrails. Flags by severity, approval status, and repeat offender
    customers/reps.

  TECHNIQUES:
    - Multi-table JOIN (orders + exceptions + pricing matrix + contracts)
    - Window functions for repeat exception ranking
    - CASE severity scoring

  BUSINESS USE:
    Daily exception report — governance tool to catch discount policy
    violations before they become margin erosion patterns.
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

exception_detail AS (
    SELECT
        e.exception_id,
        e.exception_date,
        e.status,
        e.reason,
        e.approved_by,
        e.approved_max_discount,
        e.actual_discount_pct,
        e.overage_pct,
        c.customer_name,
        c.segment,
        c.region,
        s.part_number,
        s.category,
        o.invoice_price,
        o.quantity,
        o.invoice_price * o.quantity                            AS order_revenue,
        -- Dollar cost of the overage
        ROUND(o.list_price * e.overage_pct * o.quantity, 2)    AS margin_at_risk_dollars,

        -- Severity score
        CASE
            WHEN e.overage_pct > 0.15 THEN 'Critical'
            WHEN e.overage_pct > 0.08 THEN 'High'
            WHEN e.overage_pct > 0.03 THEN 'Medium'
            ELSE 'Low'
        END AS severity,

        -- Repeat offender count for this customer
        COUNT(*) OVER (
            PARTITION BY e.customer_id
        ) AS customer_exception_count,

        -- Running margin impact per customer
        SUM(o.list_price * e.overage_pct * o.quantity) OVER (
            PARTITION BY e.customer_id
            ORDER BY e.exception_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_margin_impact_customer

    FROM fact_discount_exceptions e
    JOIN fact_orders  o ON e.order_id    = o.order_id
    JOIN dim_customer c ON e.customer_id = c.customer_id
    JOIN dim_sku      s ON e.sku_id      = s.sku_id
)

SELECT
    exception_id,
    exception_date,
    customer_name,
    segment,
    region,
    part_number,
    category,
    ROUND(approved_max_discount * 100, 1)   AS approved_max_discount_pct,
    ROUND(actual_discount_pct * 100, 1)     AS actual_discount_pct,
    ROUND(overage_pct * 100, 1)             AS overage_pts,
    margin_at_risk_dollars,
    ROUND(cumulative_margin_impact_customer, 2) AS cumulative_cust_margin_impact,
    customer_exception_count,
    severity,
    status,
    COALESCE(approved_by, 'Not Approved')   AS approved_by,
    reason
FROM exception_detail
ORDER BY
    CASE severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
                  WHEN 'Medium' THEN 3 ELSE 4 END,
    margin_at_risk_dollars DESC;
