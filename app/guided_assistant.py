from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Callable


@dataclass(frozen=True)
class GuidedMatch:
    question: str | None
    score: float


def best_match(user_input: str, questions: list[str]) -> GuidedMatch:
    """
    Simple fuzzy match for guided mode. Returns best question + score.
    Score is in [0,1].
    """
    if not user_input:
        return GuidedMatch(None, 0.0)

    clean = user_input.strip().lower()
    best_q: str | None = None
    best_s = 0.0
    for q in questions:
        s = SequenceMatcher(None, clean, q.lower()).ratio()
        if s > best_s:
            best_s = s
            best_q = q
    return GuidedMatch(best_q, best_s)


def build_question_to_sql_loader(load_sql: Callable[[str], str]) -> dict[str, str]:
    """
    Map a subset of high-signal questions to existing query files.
    Keeping this small + high quality makes the demo feel deliberate.
    """
    return {
        # Margin & profitability
        "Show me the full margin waterfall for our top 10 customers by revenue.": load_sql(
            "margin_waterfall_by_customer.sql"
        ),
        "Which categories are running below a 20% gross margin?": """
SELECT
  category,
  ROUND(AVG((invoice_price - unit_cost) / NULLIF(invoice_price, 0)) * 100, 1) AS avg_gross_margin_pct,
  ROUND(SUM(invoice_price * quantity), 0) AS revenue
FROM fact_orders o
JOIN dim_sku s ON o.sku_id = s.sku_id
WHERE o.order_date >= DATE('now', '-90 days')
GROUP BY 1
HAVING avg_gross_margin_pct < 20
ORDER BY revenue DESC;
""",
        # Price realization
        "Which region is giving up the most on price realization?": """
SELECT
  r.region_name AS region,
  ROUND(AVG(o.invoice_price / NULLIF(o.list_price, 0)) * 100, 1) AS realization_pct,
  ROUND(SUM(o.invoice_price * o.quantity), 0) AS revenue
FROM fact_orders o
JOIN dim_region r ON o.region_id = r.region_id
WHERE o.order_date >= DATE('now', '-90 days')
GROUP BY 1
ORDER BY realization_pct ASC;
""",
        # Competitive
        "Which categories have the most revenue at risk from competitor pricing?": load_sql(
            "competitive_gap_analysis.sql"
        ),
        # Quoting
        "Which segments have the worst quote win rate in the last 6 months?": load_sql(
            "quote_win_rate_by_segment.sql"
        ),
        # Governance
        "Show me all pending discount exceptions sorted by margin at risk.": load_sql(
            "discount_exception_monitor.sql"
        ),
        # Elasticity
        "Which categories had cost increases that were not passed through to price?": load_sql(
            "cost_inflation_passthrough_and_mix_shift.sql"
        ),
        "Which categories can absorb a price increase vs which are price-sensitive?": load_sql(
            "price_elasticity_by_category.sql"
        ),
        # Realization by sku
        "Which SKUs have the biggest gap between list price and what we actually collect?": load_sql(
            "price_realization_by_sku.sql"
        ),
    }

