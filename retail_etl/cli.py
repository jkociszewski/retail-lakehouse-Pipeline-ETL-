import argparse
import json
import sqlite3
from pathlib import Path

from .pipeline import REPORTS, run
from .sample import generate


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch processing and reporting for retail sales data")
    parser.add_argument("command", choices=["demo", "generate", "run", "report"])
    parser.add_argument("--source", type=Path, default=Path("data/source"))
    parser.add_argument("--output", type=Path, default=Path("output"))
    args = parser.parse_args()
    try:
        if args.command in ("demo", "generate"):
            generate(args.source)
            print(f"Generated synthetic source data in {args.source}")
        if args.command in ("demo", "run"):
            print(json.dumps(run(args.source, args.output), indent=2))
        if args.command in ("demo", "report"):
            database = args.output / "warehouse.db"
            if not database.is_file():
                raise ValueError("Warehouse missing. Run the demo first.")
            connection = sqlite3.connect(database)
            try:
                for name in ("monthly_sales", "category_sales"):
                    cursor = connection.execute(REPORTS[name])
                    print(f"\n{name}")
                    print(" | ".join(column[0] for column in cursor.description))
                    for row in cursor:
                        print(" | ".join(str(value) for value in row))
            finally:
                connection.close()
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Pipeline failed: {error}\n")


if __name__ == "__main__":
    main()
