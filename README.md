# CostReconcile

Reconcile allocated, shared and unattributed costs against a stated invoice total.

**Status** Local proof of concept. See the [roadmap](ROADMAP.md) for product acceptance criteria and release status.

## Overview

FinOps teams need a reproducible trail that ties each billed amount to an allocation category or an explicit residual.

## Quickstart

Requires Python 3.11 or later. Use a system Python installation. The core uses only its standard library and reads local files.


```sh
git clone https://github.com/Parsa-Emami/cost-reconcile.git
cd cost-reconcile
python3 check.py examples/pass.json
python3 check.py examples/finding.json
python3 -m unittest discover -s tests -v
```

The finding fixture deliberately exits with status 1 and reports `invoice_unbalanced`.

To reconcile one synthetic invoice from a local FOCUS CSV, run the following command.

```sh
python3 check.py examples/focus-policy.json --focus examples/focus.csv
```

The example balances at EUR 100.00. The report shows EUR 50.00 for `app`, EUR 45.01 for `ops` and EUR 4.99 unallocated. See the [FOCUS input contract](docs/cli.md#single-invoice-focus-csv) for rounding, shared allocation and supported currencies.

- [CLI contract and examples](docs/cli.md)
- [Architecture](docs/architecture.md) and [threat model](docs/threat-model.md)
- [Project rules](RULES.md), [roadmap](ROADMAP.md), and [contributing](CONTRIBUTING.md)
- [Security reporting](SECURITY.md) and [license](LICENSE)
- [Published documentation](https://parsa-emami.github.io/cost-reconcile/)
