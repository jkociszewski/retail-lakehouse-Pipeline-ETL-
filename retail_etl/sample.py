"""Generate small, deterministic, entirely synthetic source files."""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ORDER_FIELDS = ["order_id", "customer_id", "product_id", "order_date", "quantity",
                "unit_price", "currency", "updated_at"]


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def generate(destination: Path) -> None:
    """The same seed always produces the same 1,206 input rows."""
    rng = random.Random(42)
    customers = [dict(customer_id=f"C{i:03}", customer_name=f"Demo Customer {i}",
                      country=["PL", "DE", "CZ"][i % 3]) for i in range(1, 51)]
    products = [dict(product_id=f"P{i:03}", product_name=f"Demo Product {i}",
                     category=["Electronics", "Home", "Sports"][i % 3])
                for i in range(1, 13)]
    orders = []
    for i in range(1, 1201):
        orders.append(dict(
            order_id=f"O{i:05}", customer_id=rng.choice(customers)["customer_id"],
            product_id=rng.choice(products)["product_id"],
            order_date=(date(2025, 1, 1) + timedelta(days=rng.randrange(180))).isoformat(),
            quantity=str(rng.randint(1, 5)), unit_price=f"{rng.randint(1000, 49999) / 100:.2f}",
            currency="PLN", updated_at="2025-07-01T10:00:00Z"))
    orders.append(dict(orders[0]))  # Exact duplicate.
    orders.append(dict(orders[1], quantity="6", updated_at="2025-07-02T10:00:00Z"))
    orders.extend([
        dict(orders[2], order_id="BAD01", quantity="-2"),
        dict(orders[3], order_id="BAD02", customer_id="UNKNOWN"),
        dict(orders[4], order_id="BAD03", order_date="2025-02-30"),
        dict(orders[5], order_id="BAD04", unit_price="not-a-number"),
    ])
    write_csv(destination / "customers.csv", list(customers[0]), customers)
    write_csv(destination / "products.csv", list(products[0]), products)
    write_csv(destination / "orders.csv", ORDER_FIELDS, orders)
