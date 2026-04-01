/*
  quote_win_rate_by_segment.sql
  ─────────────────────────────────────────────────────────────────────────────
  PURPOSE:
    Analyzes RFP/quote outcomes by customer segment and category.
    Shows win rate, average discount at win vs. loss, and where we're
    leaving money on the table by discounting too deep without winning.

  TECHNIQUES:
    - Conditional aggregation (CASE inside SUM/AVG)
    - Window functions for running win rate trend
    - CTE for monthly cohort analysis

  BUSINESS USE:
    RFP strategy — tells Sales what discount level actually wins,
    and which segments need competitive pricing action vs. value messaging.
  ─────────────────────────────────────────────────────────────────────────────
*/

WITH

-- Step 1: Tag each quote with outcome metrics
quote_detail AS (
    SELECT
        q.quote_id,
        q.quote_date,
        q.status,
        q.discount_pct,
        q.quoted_price,
        q.list_price,
        q.quantity_requested,
        q.lost_reason,
        q.competitor_price,
        c.segment,
        c.region,
        c.channel,
        s.category,

        -- Revenue if won
        q.quoted_price * q.quantity_requested   AS potential_revenue,

        -- Gap to competitor
        CASE
            WHEN q.competitor_price IS NOT NULL
            THEN ROUND((q.quoted_price - q.competitor_price)
                       / NULLIF(q.competitor_price, 0) * 100, 2)
            ELSE NULL
        END                                     AS price_gap_to_competitor_pct,

        -- Month bucket for trend
        STRFTIME('%Y-%m', q.quote_date)         AS quote_month

    FROM fact_quotes q
    JOIN dim_customer c ON q.customer_id = c.customer_id
    JOIN dim_sku      s ON q.sku_id      = s.sku_id
    WHERE q.status IN ('Won', 'Lost', 'Expired')   -- exclude Pending from rate calc
),

-- Step 2: Segment + category win rate summary
segment_summary AS (
    SELECT
        segment,
        category,
        region,

        COUNT(*)                                                AS total_quotes,
        SUM(CASE WHEN status = 'Won'  THEN 1 ELSE 0 END)      AS won_count,
        SUM(CASE WHEN status = 'Lost' THEN 1 ELSE 0 END)      AS lost_count,
        SUM(CASE WHEN status = 'Expired' THEN 1 ELSE 0 END)   AS expired_count,

        -- Win rate
        ROUND(
            SUM(CASE WHEN status = 'Won' THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(*), 0) * 100, 2
        )                                                       AS win_rate_pct,

        -- Average discount at each outcome
        ROUND(AVG(CASE WHEN status = 'Won'  THEN discount_pct END) * 100, 2)
                                                                AS avg_discount_at_win_pct,
        ROUND(AVG(CASE WHEN status = 'Lost' THEN discount_pct END) * 100, 2)
                                                                AS avg_discount_at_loss_pct,

        -- Revenue opportunity (won + lost)
        ROUND(SUM(CASE WHEN status = 'Won'  THEN potential_revenue ELSE 0 END), 2)
                                                                AS won_revenue,
        ROUND(SUM(CASE WHEN status = 'Lost' THEN potential_revenue ELSE 0 END), 2)
                                                                AS lost_revenue,

        -- Price gap vs. competitor on lost quotes
        ROUND(AVG(CASE WHEN status = 'Lost'
                       THEN price_gap_to_competitor_pct END), 2)
                                                                AS avg_price_gap_on_losses_pct,

        -- Most common loss reason
        (
            SELECT lost_reason
            FROM quote_detail qd2
            WHERE qd2.segment = quote_detail.segment
              AND qd2.category = quote_detail.category
              AND qd2.status = 'Lost'
              AND qd2.lost_reason IS NOT NULL
            GROUP BY lost_reason
            ORDER BY COUNT(*) DESC
            LIMIT 1
        )                                                       AS top_loss_reason

    FROM quote_detail
    GROUP BY segment, category, region
),

-- Step 3: Add window-level context — win rate vs. portfolio average
with_benchmarks AS (
    SELECT
        *,
        -- Portfolio-wide win rate for comparison
        AVG(win_rate_pct) OVER ()                               AS portfolio_avg_win_rate,

        -- Win rate rank within segment
        RANK() OVER (
            PARTITION BY segment
            ORDER BY win_rate_pct DESC
        )                                                       AS win_rate_rank_in_segment,

        -- Revenue win rate (% of contested revenue we capture)
        ROUND(won_revenue / NULLIF(won_revenue + lost_revenue, 0) * 100, 2)
                                                                AS revenue_win_rate_pct,

        -- Discount efficiency: are we discounting appropriately vs. outcome?
        ROUND(avg_discount_at_win_pct - avg_discount_at_loss_pct, 2)
                                                                AS discount_gap_win_vs_loss_pts
    FROM segment_summary
),

-- Step 4: Monthly win rate trend (rolling 6-month for sparkline)
monthly_trend AS (
    SELECT
        segment,
        quote_month,
        COUNT(*)                                                AS monthly_quotes,
        ROUND(
            SUM(CASE WHEN status = 'Won' THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(*), 0) * 100, 2
        )                                                       AS monthly_win_rate,
        -- 3-month rolling average
        ROUND(AVG(
            SUM(CASE WHEN status = 'Won' THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(*), 0) * 100
        ) OVER (
            PARTITION BY segment
            ORDER BY quote_month
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ), 2)                                                   AS rolling_3mo_win_rate
    FROM quote_detail
    GROUP BY segment, quote_month
)

-- Final output: segment × category win rate scorecard
SELECT
    b.segment,
    b.category,
    b.region,
    b.total_quotes,
    b.won_count,
    b.lost_count,
    b.win_rate_pct,
    b.portfolio_avg_win_rate,
    ROUND(b.win_rate_pct - b.portfolio_avg_win_rate, 2)    AS win_rate_vs_portfolio_avg,
    b.revenue_win_rate_pct,
    b.avg_discount_at_win_pct,
    b.avg_discount_at_loss_pct,
    b.discount_gap_win_vs_loss_pts,
    b.avg_price_gap_on_losses_pct,
    b.won_revenue,
    b.lost_revenue,
    b.top_loss_reason,
    b.win_rate_rank_in_segment,

    -- Strategy recommendation
    CASE
        WHEN b.win_rate_pct < 30
         AND b.avg_price_gap_on_losses_pct > 5  THEN 'Price Action Needed'
        WHEN b.win_rate_pct < 30
         AND b.avg_price_gap_on_losses_pct <= 5 THEN 'Value Messaging Needed'
        WHEN b.win_rate_pct >= 50
         AND b.avg_discount_at_win_pct > 20     THEN 'Discount Too Deep — Protect Margin'
        WHEN b.win_rate_pct >= 50               THEN 'Performing Well'
        ELSE 'Monitor'
    END AS pricing_action

FROM with_benchmarks b
ORDER BY b.lost_revenue DESC;
