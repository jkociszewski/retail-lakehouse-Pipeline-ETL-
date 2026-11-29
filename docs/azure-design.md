# Azure deployment design

Status: planned extension. The current pipeline runs locally with Python, SQLite
and CSV files. This design describes how to move storage, batch orchestration
and transformations to Azure while preserving the existing data contracts.

## Component mapping

| Current component | Proposed Azure component | Implementation work still needed |
| --- | --- | --- |
| Source CSV files | Operational extracts in ADLS Gen2 landing storage | Set up a storage account, identities and landing contracts |
| Local CLI orchestration | Azure Data Factory pipeline | Configure linked services, copy activity, notebook execution and monitoring |
| Content-addressed Bronze folders | Immutable source objects in ADLS Gen2 | Record source version/checksum and manifest; define retention |
| Python cleaning + Silver CSV | Databricks transformation into Silver Delta tables | Port validation, quarantine rules and version selection to Spark |
| SQLite dimensions and facts | Gold Delta dimensional tables | Implement dimension key assignment and version-aware fact `MERGE` |
| CSV exports | Databricks SQL or a chosen warehouse serving layer | Configure a supported Power BI connection and credentials |
| CLI metrics + SQLite audit | Pipeline monitoring plus a durable audit table | Capture failures, alerts, retries and run-level lineage |

ADF pipelines group activities such as copying data and invoking transformations;
see [Microsoft's pipeline and activity documentation](https://learn.microsoft.com/en-us/azure/data-factory/concepts-pipelines-activities).
The separation of raw, validated, and business-facing data follows the
[Databricks medallion design](https://learn.microsoft.com/en-us/azure/databricks/lakehouse/medallion).

## Proposed execution flow

```mermaid
flowchart LR
    S[Source CSV] --> A[ADF Copy Activity]
    A --> B[ADLS Bronze]
    B --> D[Databricks validation notebook]
    D --> V[Silver Delta + quarantine]
    V --> G[Gold Delta fact and dimensions]
    G --> Q[Databricks SQL]
    Q --> P[Power BI]
```

Preserve the tested business rules when porting: normalize timestamps before
comparison, deduplicate the merge source, reject same-version conflicts, and
match on stable order IDs. Bronze archiving by itself does not provide a Delta
transaction log, schema enforcement, time travel, or distributed processing.

SQLite's local transaction spans dimensions, facts and the audit row. A cloud
implementation must explicitly design consistency across tables rather than
assuming the same cross-table transaction behavior. Use controlled publication
or batch-version markers so reports see a consistent completed batch.

## Implementation and validation

1. Create an isolated development storage location with managed identity access.
2. Land the generated CSV files and retain source metadata.
3. Implement and run a Databricks notebook producing Silver and Gold Delta tables.
4. Re-run the same batch and compare row counts, revenue and version history.
5. Trigger the notebook from ADF and record the run ID, row counts and processing metrics.
6. Connect Power BI and reconcile totals with the local fixture.

Keep infrastructure configuration and notebooks in version control. For larger
data, replace in-memory lists and full-file rescans with partitioned processing
and a source-specific incremental extraction strategy.
