# Architecture

The CLI parses a JSON fixture or a JSON policy paired with an explicitly supplied local CSV. The FOCUS adapter converts signed decimal strings to integer minor units, accumulates costs by destination and splits the net shared pool. Both modes use the same integer residual evaluator. Findings are serialized as structured JSON on stdout. Exit status allows local scripts and CI to distinguish pass, findings and invalid input.

The repository uses synthetic fixtures at two boundaries. Unit tests call the evaluator, while process tests run the checked-in CLI. No product server or cloud service is required for these paths.

The [R07](../ROADMAP.md) adapter implements a [single-invoice CSV subset](cli.md#single-invoice-focus-csv). Go, DuckDB and Parquet remain future options. [ADR 0001](adr/0001-local-evidence.md) records the offline boundary for the proof of concept.
