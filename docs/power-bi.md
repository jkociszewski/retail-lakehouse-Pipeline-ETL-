# Build a Power BI report

The pipeline exports fact and dimension CSV files for a Power BI sales report.
This guide covers the model, measures and report layout. The `.pbix` file is
created separately in Power BI Desktop.

## Model

Run `python3 -m retail_etl.cli demo`, then import the following CSV files from
`output/reports` using Text/CSV in Power BI Desktop:

- `fact_sales.csv`
- `dim_customer.csv`
- `dim_product.csv`
- `dim_date.csv`

Use UTF-8 encoding and comma delimiters. Set keys, quantities and cents to Whole
Number, `full_date` to Date, and source timestamps to Date/Time/Timezone in Power
Query. Keep business IDs and currency as Text.

Create one-to-many relationships with single-direction filtering from dimensions:

| One side | Many side |
| --- | --- |
| `dim_customer[customer_key]` | `fact_sales[customer_key]` |
| `dim_product[product_key]` | `fact_sales[product_key]` |
| `dim_date[date_key]` | `fact_sales[date_key]` |

Use the dimensions for slicers and axes. This follows the
[Microsoft star-schema guidance](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema).

## DAX measures

```dax
Revenue PLN = DIVIDE(SUM(fact_sales[revenue_cents]), 100)

Orders = COUNTROWS(fact_sales)

Units = SUM(fact_sales[quantity])

Average Order PLN = DIVIDE([Revenue PLN], [Orders])

Active Customers = DISTINCTCOUNT(fact_sales[customer_key])
```

Create each measure separately. The single-product order grain makes `COUNTROWS`
equivalent to order count here. Change it to `DISTINCTCOUNT(order_id)` if the model
is extended to order lines. Format revenue and average value as PLN currency.

## One-page dashboard

1. KPI cards: Revenue PLN, Orders, Average Order PLN, Active Customers.
2. Line chart: `dim_date[full_date]` by month, Revenue PLN on the Y axis.
3. Bar chart: `dim_product[category]` and Revenue PLN.
4. Customer table: customer name, country, Orders, Revenue PLN; sort by revenue.
5. Slicers: country, category and month.

Unfiltered checks: **PLN 921,971.83** revenue, **1,200** orders, **50** active
customers. Reconcile the cards against the SQL report exports. On source updates,
rerun the ETL, then refresh Power BI. CSV import is a snapshot, not a live connection.

For an immediate flat report instead, import `monthly_sales.csv`, `category_sales.csv`
or `customer_sales.csv` separately. Do not join these preaggregated reports into
the fact model or sum their totals together.
