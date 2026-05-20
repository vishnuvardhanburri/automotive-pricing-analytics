import re


_SQL_FENCE_RE = re.compile(r"```sql\s*([\s\S]*?)\s*```", re.IGNORECASE)

_DANGEROUS_SQL_RE = re.compile(
    r"\b("
    r"drop|delete|update|insert|alter|attach|detach|pragma|vacuum|reindex|truncate|"
    r"create|replace"
    r")\b",
    re.IGNORECASE,
)


def extract_sql(text: str) -> str | None:
    """Extract the first ```sql ... ``` fenced block if present."""
    if not text:
        return None
    m = _SQL_FENCE_RE.search(text)
    if not m:
        return None
    sql = (m.group(1) or "").strip()
    return sql or None


def is_safe_sql(sql: str) -> tuple[bool, str]:
    """Allow only read-only SELECT/WITH queries and reject dangerous keywords."""
    if not sql or not sql.strip():
        return False, "Empty SQL."

    stripped = sql.strip().lstrip("(").strip()
    lowered = stripped.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        return False, "Only SELECT/WITH queries are allowed."

    if _DANGEROUS_SQL_RE.search(lowered):
        return False, "Unsafe SQL keyword detected."

    return True, "ok"


def ensure_limit(sql: str, default_limit: int = 50) -> str:
    """
    If the query does not specify a LIMIT anywhere, append a conservative LIMIT.
    This is a simple guardrail for demo apps, not a SQL parser.
    """
    if not sql:
        return sql
    if re.search(r"\blimit\b\s+\d+", sql, flags=re.IGNORECASE):
        return sql
    return f"{sql.rstrip().rstrip(';')}\nLIMIT {int(default_limit)};"

