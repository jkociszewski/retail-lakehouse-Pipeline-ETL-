"""Snapshot extraction, validation, incremental loading, and SQL reporting."""

import csv
import hashlib
import json
import shutil
import sqlite3
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .sample import ORDER_FIELDS, write_csv

SILVER_FIELDS = ["order_id", "customer_id", "product_id", "order_date", "quantity",
                 "unit_price_cents", "revenue_cents", "currency", "source_updated_at"]
REPORTS = {
    "monthly_sales": "SELECT * FROM monthly_sales ORDER BY month",
    "category_sales": "SELECT * FROM category_sales ORDER BY revenue_rank, category",
    "customer_sales": "SELECT * FROM customer_sales ORDER BY revenue_cents DESC, customer_id",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_csv(path: Path, expected: list[str]) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != expected:
            raise ValueError(f"{path.name}: expected columns {expected}, got {reader.fieldnames}")
        rows = []
        for number, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path.name}:{number}: malformed CSV row")
            rows.append({key: value.strip() for key, value in row.items()})
        return rows


def references(path: Path, fields: list[str]) -> list[dict]:
    rows = read_csv(path, fields)
    keys = [row[fields[0]] for row in rows]
    if not rows or len(keys) != len(set(keys)) or any(not value for row in rows for value in row.values()):
        raise ValueError(f"{path.name}: reference rows must be nonempty, complete and unique")
    return rows


def normalize(row: dict, customers: set[str], products: set[str]) -> dict:
    if not row["order_id"]:
        raise ValueError("missing order_id")
    if row["customer_id"] not in customers:
        raise ValueError("unknown customer_id")
    if row["product_id"] not in products:
        raise ValueError("unknown product_id")
    if row["currency"] != "PLN":
        raise ValueError("unsupported currency; expected PLN")
    if not row["quantity"].isascii() or not row["quantity"].isdigit():
        raise ValueError("quantity must be a positive integer")
    quantity = int(row["quantity"])
    if not 1 <= quantity <= 10000:
        raise ValueError("quantity outside 1..10000")
    try:
        price = Decimal(row["unit_price"])
        if not price.is_finite() or not Decimal("0") < price <= Decimal("1000000"):
            raise ValueError("unit_price outside (0, 1000000]")
        # Compare before multiplication: Decimal arithmetic can round long inputs.
        if price != price.quantize(Decimal("0.01")):
            raise ValueError("unit_price must have at most two decimal places")
    except InvalidOperation as error:
        raise ValueError("unit_price must be a decimal number") from error
    try:
        order_date = date.fromisoformat(row["order_date"])
        if order_date.isoformat() != row["order_date"]:
            raise ValueError("noncanonical date")
    except ValueError as error:
        raise ValueError("order_date must be a valid YYYY-MM-DD date") from error
    try:
        updated = datetime.fromisoformat(row["updated_at"])
        if updated.tzinfo is None:
            raise ValueError("timezone required")
    except ValueError as error:
        raise ValueError("updated_at must be an ISO timestamp with timezone") from error
    cents = int(price * 100)
    return dict(order_id=row["order_id"], customer_id=row["customer_id"],
                product_id=row["product_id"], order_date=order_date.isoformat(), quantity=quantity,
                unit_price_cents=cents, revenue_cents=quantity * cents, currency="PLN",
                source_updated_at=updated.astimezone(timezone.utc).isoformat(timespec="microseconds"))


def snapshot(source: Path, bronze: Path) -> tuple[Path, str]:
    """Hash the copied bytes, so extraction always reads the archived source."""
    bronze.mkdir(parents=True, exist_ok=True)
    staging = bronze / f".extract-{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        digest = hashlib.sha256()
        for name in ("customers.csv", "products.csv", "orders.csv"):
            shutil.copyfile(source / name, staging / name)
            digest.update(name.encode())
            digest.update(b"\0")
            digest.update((staging / name).read_bytes())
        source_hash = digest.hexdigest()
        destination = bronze / source_hash
        if destination.exists():
            # Refuse silently corrupted archives.
            for name in ("customers.csv", "products.csv", "orders.csv"):
                if (destination / name).read_bytes() != (staging / name).read_bytes():
                    raise ValueError(f"Bronze archive mismatch: {destination / name}")
        else:
            staging.rename(destination)
        return destination, source_hash
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def run(source: Path, output: Path) -> dict:
    started = utc_now()
    run_id = uuid.uuid4().hex
    archived, source_hash = snapshot(source, output / "bronze")
    customers = references(archived / "customers.csv", ["customer_id", "customer_name", "country"])
    products = references(archived / "products.csv", ["product_id", "product_name", "category"])
    rows = read_csv(archived / "orders.csv", ORDER_FIELDS)
    customer_ids = {row["customer_id"] for row in customers}
    product_ids = {row["product_id"] for row in products}
    winners, rejected = {}, []
    valid_count = 0
    for line, row in enumerate(rows, 2):
        try:
            clean = normalize(row, customer_ids, product_ids)
        except ValueError as error:
            rejected.append(dict(source_line=line, reason=str(error), **row))
            continue
        valid_count += 1
        previous = winners.get(clean["order_id"])
        if previous and clean["source_updated_at"] == previous["source_updated_at"] and clean != previous:
            raise ValueError(f"Conflicting versions at identical timestamp: {clean['order_id']}")
        if previous is None or clean["source_updated_at"] > previous["source_updated_at"]:
            winners[clean["order_id"]] = clean
    silver = output / "silver" / run_id
    write_csv(silver / "orders.csv", SILVER_FIELDS, list(winners.values()))
    write_csv(silver / "quarantine.csv", ["source_line", "reason", *ORDER_FIELDS], rejected)
    stats = dict(run_id=run_id, started_at=started, finished_at="", source_hash=source_hash,
                 input_rows=len(rows), rejected_rows=len(rejected),
                 duplicate_rows=valid_count - len(winners), accepted_orders=len(winners),
                 inserted_orders=0, updated_orders=0, skipped_orders=0, total_orders=0)
    connection = sqlite3.connect(output / "warehouse.db")
    try:
        connection.executescript(Path(__file__).with_name("sql").joinpath("schema.sql").read_text())
        with connection:
            connection.executemany(
                "INSERT INTO dim_customer(customer_id,customer_name,country) VALUES(?,?,?) "
                "ON CONFLICT(customer_id) DO UPDATE SET customer_name=excluded.customer_name,country=excluded.country",
                [(c["customer_id"], c["customer_name"], c["country"]) for c in customers])
            connection.executemany(
                "INSERT INTO dim_product(product_id,product_name,category) VALUES(?,?,?) "
                "ON CONFLICT(product_id) DO UPDATE SET product_name=excluded.product_name,category=excluded.category",
                [(p["product_id"], p["product_name"], p["category"]) for p in products])
            customer_keys = dict(connection.execute("SELECT customer_id, customer_key FROM dim_customer"))
            product_keys = dict(connection.execute("SELECT product_id, product_key FROM dim_product"))
            for clean in winners.values():
                day = date.fromisoformat(clean["order_date"])
                date_key = int(day.strftime("%Y%m%d"))
                values = (clean["order_id"], customer_keys[clean["customer_id"]], product_keys[clean["product_id"]],
                          date_key, clean["quantity"], clean["unit_price_cents"], clean["revenue_cents"],
                          clean["currency"], clean["source_updated_at"])
                existing = connection.execute("SELECT * FROM fact_sales WHERE order_id=?", (clean["order_id"],)).fetchone()
                if existing:
                    if values[-1] == existing[-1] and values != existing:
                        raise ValueError(f"Conflicting warehouse version: {clean['order_id']}")
                    if values[-1] <= existing[-1]:
                        stats["skipped_orders"] += 1
                        continue
                connection.execute("INSERT OR IGNORE INTO dim_date VALUES(?,?,?,?,?)",
                                   (date_key, day.isoformat(), day.year, day.month, day.day))
                connection.execute(
                    "INSERT INTO fact_sales VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET "
                    "customer_key=excluded.customer_key,product_key=excluded.product_key,date_key=excluded.date_key,"
                    "quantity=excluded.quantity,unit_price_cents=excluded.unit_price_cents,"
                    "revenue_cents=excluded.revenue_cents,currency=excluded.currency,"
                    "source_updated_at=excluded.source_updated_at", values)
                stats["updated_orders" if existing else "inserted_orders"] += 1
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Foreign key integrity check failed")
            stats["total_orders"] = connection.execute("SELECT COUNT(*) FROM fact_sales").fetchone()[0]
            stats["finished_at"] = utc_now()
            connection.execute(
                f"INSERT INTO pipeline_runs ({','.join(stats)}) VALUES ({','.join('?' for _ in stats)})",
                tuple(stats.values()))
        reports = output / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        for name, query in REPORTS.items():
            cursor = connection.execute(query)
            fields = [column[0] for column in cursor.description]
            write_csv(reports / f"{name}.csv", fields,
                      [dict(zip(fields, record)) for record in cursor.fetchall()])
        # Fact + dimensions can also be imported into the Power BI data model.
        for table in ("fact_sales", "dim_customer", "dim_product", "dim_date"):
            cursor = connection.execute(f"SELECT * FROM {table} ORDER BY 1")
            fields = [column[0] for column in cursor.description]
            write_csv(reports / f"{table}.csv", fields,
                      [dict(zip(fields, record)) for record in cursor.fetchall()])
        (output / "last_run.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    finally:
        connection.close()
    return stats
