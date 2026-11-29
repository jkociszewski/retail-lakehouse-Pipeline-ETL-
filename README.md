# Retail Lakehouse

A batch ETL pipeline that consolidates retail orders, customers and products into
a dimensional sales warehouse. It validates incoming CSV files, applies order
corrections and produces monthly, category and customer sales reports.

**Python 3.11+ · SQLite · SQL · CSV · GitHub Actions · no runtime dependencies**

Sales extracts can contain repeated orders, late corrections and invalid values.
The pipeline retains the source files, separates rejected rows for inspection and
loads the latest valid order versions into SQLite. Reprocessing a batch preserves
order counts and revenue totals.

## Quick start

From this directory:

```bash
python3 -m retail_etl.cli demo
python3 -m unittest discover -s tests -v
```

On Windows, use `python` in place of `python3`. No install, cloud account, API key,
or network access is required. All example data is synthetic.

The demo generates 1,206 rows: 1,200 valid orders, two duplicate/superseded
versions, and four invalid rows. The expected result is **1,200 orders** and
**PLN 921,971.83** in revenue. One duplicate is a corrected order; its latest version wins.

```bash
# Process the same source again: 0 inserts, 0 updates, 1,200 skipped orders.
python3 -m retail_etl.cli run

# Print the SQL reports without reloading data.
python3 -m retail_etl.cli report

# Use another source directory or isolated output directory.
python3 -m retail_etl.cli run --source data/source --output output-other
```

`demo` regenerates the deterministic sample sources. Use `run` after editing the
inputs so your changes are retained.

## Architecture

```mermaid
flowchart LR
    A[Orders / Customers / Products CSV] --> B[Bronze: archived source bytes + SHA-256]
    B --> C[Python: contracts, validation, deduplication]
    C --> D[Silver: valid orders]
    C --> Q[Quarantine: row + reason + line]
    D --> E[Gold: SQLite star schema]
    E --> F[SQL analytical views]
    F --> G[CSV reports]
    E --> H[Fact and dimension CSV exports for Power BI]
```

| Layer | Generated artifact | Purpose |
| --- | --- | --- |
| Bronze | `output/bronze/<source_hash>/*.csv` | Retain original bytes; identical inputs reuse the same archive |
| Silver | `output/silver/<run_id>/orders.csv` | Valid, normalized latest versions within this batch |
| Quarantine | `output/silver/<run_id>/quarantine.csv` | Inspect rejected values, reasons, and source lines |
| Gold | `output/warehouse.db` | Persistent dimensional warehouse |
| Reports | `output/reports/*.csv` | Monthly, category, customer and model exports |
| Audit | `pipeline_runs` table + `output/last_run.json` | Successful run metrics and source fingerprint |

Silver represents each submitted batch; Gold accumulates orders across batches.
Python transformations feed Gold directly from the same normalized records written
to Silver. Exported CSV files are convenient handoffs, not transactional tables.

## Data model

```mermaid
erDiagram
    dim_customer ||--o{ fact_sales : customer_key
    dim_product ||--o{ fact_sales : product_key
    dim_date ||--o{ fact_sales : date_key
    fact_sales {
        text order_id PK
        integer customer_key FK
        integer product_key FK
        integer date_key FK
        integer quantity
        integer unit_price_cents
        integer revenue_cents
        text currency
        text source_updated_at
    }
```

**Grain:** one order containing one product. This deliberately simplified contract
excludes multi-line orders, discounts, VAT, refunds, and currency conversion.
`revenue = quantity × unit_price`; monetary values are stored as integer cents
using `Decimal` during parsing. There are no floating-point currency calculations
in the fact table. Human-readable SQL report amounts use rounded division.

Customer/product dimensions use surrogate keys and Type 1 upserts. Name, country
or category changes overwrite attributes and affect historical report grouping.
Missing orders are not deleted from Gold; source absence does not imply deletion.

## ETL guarantees and contracts

- Exact CSV headers and order are required; broken structure fails the batch.
- Reference files must contain complete rows and unique natural keys. Invalid
  reference data fails the batch instead of contaminating dimensions.
- Bad order rows are quarantined: missing IDs, unknown references, invalid dates,
  nonpositive quantities/prices, excess price precision, and unsupported currency.
- Quantities are integers from 1 to 10,000; prices are positive and at most
  PLN 1,000,000; timestamps must include a timezone and are normalized to UTC.
- Latest `updated_at` wins per order. Duplicate/superseded counts include all
  discarded valid versions, not just byte-identical duplicates.
- New orders insert; newer versions update; equal/older versions skip. A conflicting
  payload at the current version's timestamp fails rather than choosing arbitrarily.
- Dimensions, facts, and successful-run audit records commit in one SQLite transaction.
- Source snapshots and Silver outputs can remain after a failed run for diagnosis.
  Report files are generated after commit and can be regenerated by rerunning `run`.

This is incremental **target loading**, not source CDC: every provided source file
is scanned. The full source snapshot is small and intentionally processed in memory.
Run one pipeline process at a time. Failed attempts produce a CLI error, not a row
in `pipeline_runs`; a production scheduler would capture failures and alert.

Source contracts are visible in `data/source/` after the demo. Order headers:

```csv
order_id,customer_id,product_id,order_date,quantity,unit_price,currency,updated_at
```

## Business questions

The views in [schema.sql](retail_etl/sql/schema.sql) answer:

1. How do monthly revenue, order count and average order value change?
2. Which product categories contribute most revenue? (`DENSE_RANK`, window totals)
3. Which customers generate the highest revenue, and which order frequently?

Monthly, category and customer reports use the same fact table, so their revenue
totals should reconcile. Sample results are generated from the synthetic dataset.

## Development

```bash
python3 -m unittest discover -s tests -v
```

Tests cover reconciled revenue, duplicate handling, late corrections, stale events,
transaction rollback, exact cents, quarantine provenance, malformed inputs, source
archive integrity, and CSV exports. CI runs tests and the demo on Python 3.11–3.13.

The implementation uses the Python standard library. The SQL schema and analytical
views live in `retail_etl/sql/schema.sql`; pipeline orchestration and validation
live in `retail_etl/pipeline.py`.

## Documentation

- [Usage and troubleshooting (Polski)](docs/usage-pl.md)
- [Power BI report setup](docs/power-bi.md)
- [Azure deployment design](docs/azure-design.md)
- [Contributing](CONTRIBUTING.md)

## Scope and planned improvements

The current runtime is local: CSV source archives, normalized CSV batches and a
SQLite warehouse. Power BI model exports and setup instructions are included;
the dashboard is built separately. The Azure document describes a planned
deployment using ADF and Databricks with Delta tables.

Planned improvements include multi-line orders, refunds, partitioned extraction
for larger batches and persistent failure logging.
