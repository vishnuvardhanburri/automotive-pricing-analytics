import unittest

from sql_safety import ensure_limit, extract_sql, is_safe_sql


class SqlSafetyTests(unittest.TestCase):
    def test_extract_sql_finds_fence(self):
        text = "hello\n```sql\nSELECT 1;\n```\nbye"
        self.assertEqual(extract_sql(text), "SELECT 1;")

    def test_extract_sql_none_when_missing(self):
        self.assertIsNone(extract_sql("no sql here"))

    def test_is_safe_allows_select(self):
        ok, _ = is_safe_sql("SELECT 1;")
        self.assertTrue(ok)

    def test_is_safe_allows_with(self):
        ok, _ = is_safe_sql("WITH x AS (SELECT 1) SELECT * FROM x;")
        self.assertTrue(ok)

    def test_is_safe_denies_drop(self):
        ok, msg = is_safe_sql("DROP TABLE foo;")
        self.assertFalse(ok)
        self.assertIn("SELECT/WITH", msg) or self.assertIn("Unsafe", msg)

    def test_is_safe_denies_update(self):
        ok, _ = is_safe_sql("UPDATE fact_orders SET quantity=0;")
        self.assertFalse(ok)

    def test_ensure_limit_appends_when_missing(self):
        out = ensure_limit("SELECT * FROM fact_orders")
        self.assertIn("LIMIT 50", out.upper())

    def test_ensure_limit_noop_when_present(self):
        out = ensure_limit("SELECT * FROM fact_orders LIMIT 10;")
        self.assertIn("LIMIT 10", out.upper())


if __name__ == "__main__":
    unittest.main()

