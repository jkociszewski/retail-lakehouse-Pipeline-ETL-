import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from retail_etl.pipeline import normalize, run
from retail_etl.sample import ORDER_FIELDS, generate, write_csv


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "source"
        self.output = Path(self.temp.name) / "output"
        generate(self.source)

    def orders(self):
        with (self.source / "orders.csv").open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def save(self, rows):
        write_csv(self.source / "orders.csv", ORDER_FIELDS, rows)

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.output / "warehouse.db")) as connection:
            return connection.execute(sql, params).fetchall()

    def test_quality_counts_and_revenue_reconcile(self):
        stats = run(self.source, self.output)
        self.assertEqual((stats["input_rows"], stats["rejected_rows"], stats["duplicate_rows"]), (1206, 4, 2))
        self.assertEqual(stats["inserted_orders"], 1200)
        self.assertEqual(self.query("SELECT SUM(revenue_cents) FROM fact_sales"), [(92197183,)])
        self.assertEqual(self.query("SELECT SUM(revenue_cents) FROM monthly_sales"), [(92197183,)])
        self.assertEqual(self.query("SELECT SUM(revenue_cents) FROM category_sales"), [(92197183,)])
        self.assertEqual(self.query("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.query("SELECT quantity FROM fact_sales WHERE order_id='O00002'"), [(6,)])

    def test_rerun_is_idempotent(self):
        first = run(self.source, self.output)
        second = run(self.source, self.output)
        self.assertEqual(second["total_orders"], 1200)
        self.assertEqual(second["inserted_orders"], 0)
        self.assertEqual(second["updated_orders"], 0)
        self.assertEqual(second["skipped_orders"], 1200)
        self.assertEqual(first["source_hash"], second["source_hash"])
        self.assertEqual(len(list((self.output / "bronze").iterdir())), 1)
        self.assertEqual(self.query("SELECT COUNT(*) FROM pipeline_runs"), [(2,)])

    def test_newer_correction_updates_existing_order(self):
        run(self.source, self.output)
        row = dict(self.orders()[0], quantity="9", updated_at="2025-08-01T12:00:00Z")
        self.save([row])
        stats = run(self.source, self.output)
        self.assertEqual((stats["inserted_orders"], stats["updated_orders"], stats["total_orders"]), (0, 1, 1200))
        self.assertEqual(self.query("SELECT quantity FROM fact_sales WHERE order_id='O00001'"), [(9,)])

    def test_older_event_cannot_overwrite_newer_order(self):
        run(self.source, self.output)
        self.save([dict(self.orders()[1], quantity="99")])
        stats = run(self.source, self.output)
        self.assertEqual(stats["skipped_orders"], 1)
        self.assertEqual(self.query("SELECT quantity FROM fact_sales WHERE order_id='O00002'"), [(6,)])

    def test_failed_load_rolls_back_facts_dimensions_and_audit(self):
        run(self.source, self.output)
        rows = self.orders()
        self.save([dict(rows[0], quantity="9", updated_at="2025-08-01T12:00:00Z"),
                   dict(rows[2], quantity="99")])  # Same timestamp, conflicting payload.
        customers_path = self.source / "customers.csv"
        customers_path.write_text(customers_path.read_text().replace("Demo Customer 1,", "Changed Name,"))
        previous = self.query("SELECT * FROM fact_sales ORDER BY order_id")
        with self.assertRaisesRegex(ValueError, "Conflicting warehouse version"):
            run(self.source, self.output)
        self.assertEqual(previous, self.query("SELECT * FROM fact_sales ORDER BY order_id"))
        self.assertEqual(self.query("SELECT customer_name FROM dim_customer WHERE customer_id='C001'"),
                         [("Demo Customer 1",)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM pipeline_runs"), [(1,)])

    def test_conflicting_source_versions_fail_instead_of_choosing_arbitrarily(self):
        row = self.orders()[0]
        self.save([row, dict(row, quantity="99")])
        with self.assertRaisesRegex(ValueError, "Conflicting versions"):
            run(self.source, self.output)

    def test_quarantine_preserves_reason_line_and_original_value(self):
        stats = run(self.source, self.output)
        with (self.output / "silver" / stats["run_id"] / "quarantine.csv").open() as handle:
            bad = list(csv.DictReader(handle))
        self.assertEqual(len(bad), 4)
        self.assertEqual(bad[0]["quantity"], "-2")
        self.assertIn("positive integer", bad[0]["reason"])
        self.assertEqual(bad[0]["source_line"], "1204")
        self.assertEqual(json.loads((self.output / "last_run.json").read_text()), stats)

    def test_bronze_retains_original_bytes_after_source_changes(self):
        original = (self.source / "orders.csv").read_bytes()
        first = run(self.source, self.output)
        self.save([dict(self.orders()[0], updated_at="2025-09-01T00:00:00Z")])
        second = run(self.source, self.output)
        self.assertNotEqual(first["source_hash"], second["source_hash"])
        self.assertEqual((self.output / "bronze" / first["source_hash"] / "orders.csv").read_bytes(), original)

    def test_corrupted_archive_fails(self):
        stats = run(self.source, self.output)
        (self.output / "bronze" / stats["source_hash"] / "orders.csv").write_text("corrupted")
        with self.assertRaisesRegex(ValueError, "Bronze archive mismatch"):
            run(self.source, self.output)

    def test_duplicate_dimension_keys_fail(self):
        path = self.source / "customers.csv"
        text = path.read_text()
        path.write_text(text + text.splitlines()[1] + "\n")
        with self.assertRaisesRegex(ValueError, "unique"):
            run(self.source, self.output)

    def test_malformed_schema_fails(self):
        (self.source / "orders.csv").write_text("wrong,columns\na,b\n")
        with self.assertRaisesRegex(ValueError, "expected columns"):
            run(self.source, self.output)

    def test_money_uses_exact_integer_cents(self):
        row = dict(self.orders()[0], unit_price="0.10", quantity="3")
        self.save([row])
        run(self.source, self.output)
        self.assertEqual(self.query("SELECT unit_price_cents,revenue_cents FROM fact_sales"), [(10, 30)])

    def test_invalid_values_are_rejected(self):
        row = self.orders()[0]
        for changes in ({"unit_price": "NaN"}, {"unit_price": "Infinity"}, {"unit_price": "1.001"},
                        {"unit_price": "1.000000000000000000000000000001"},
                        {"unit_price": "1e-999999999"},
                        {"unit_price": "0"}, {"quantity": "1.2"}, {"quantity": "10001"},
                        {"currency": "EUR"}, {"updated_at": "2025-07-01T00:00:00"},
                        {"order_date": "2025-02-30"}, {"product_id": "missing"}, {"order_id": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize(dict(row, **changes), {row["customer_id"]}, {row["product_id"]})

    def test_equivalent_timezones_and_input_order_do_not_change_winner(self):
        row = self.orders()[0]
        self.save([dict(row, quantity="9", updated_at="2025-07-02T12:00:00+02:00"),
                   row, dict(row, quantity="9", updated_at="2025-07-02T10:00:00Z")])
        stats = run(self.source, self.output)
        self.assertEqual(stats["duplicate_rows"], 2)
        self.assertEqual(self.query("SELECT quantity FROM fact_sales"), [(9,)])

    def test_exported_fact_and_report_totals_match(self):
        run(self.source, self.output)
        for name in ("fact_sales", "monthly_sales", "category_sales", "customer_sales"):
            with (self.output / "reports" / f"{name}.csv").open() as handle:
                self.assertEqual(sum(int(row["revenue_cents"]) for row in csv.DictReader(handle)), 92197183)


if __name__ == "__main__":
    unittest.main()
