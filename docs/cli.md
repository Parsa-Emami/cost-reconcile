# CLI contract

Run `python3 check.py <fixture.json>` from the repository or pass the absolute path to `check.py`. Inputs are UTF-8 JSON objects up to 2 MiB. The [passing fixture](../examples/pass.json) and [finding fixture](../examples/finding.json) define the current project inputs. This is a pre-1.0 interface.

| Exit | JSON status | Meaning |
| --- | --- | --- |
| 0 | ok | No findings |
| 1 | findings | One or more observations need review |
| 2 | invalid_input | Input could not be evaluated |

The output contains a `findings` array. The negative fixture demonstrates `invoice_unbalanced`.

Amounts and the computed residual are exact integers in minor units. If an amount or residual exceeds the Python runtime’s decimal conversion limit, the CLI returns `invalid_input` with exit 2. It does not round the residual or change the runtime limit.

Run `python3 scripts/benchmark.py` for 100 measured evaluator invocations against the checked-in negative fixture after one warm-up. Results are machine-specific. See R12 before comparing performance across systems.

## Single-invoice FOCUS CSV

Run `python3 check.py examples/focus-policy.json --focus examples/focus.csv`. Supply both paths explicitly. Each file can be up to 2 MiB. The same exit codes apply. A missing file, invalid policy or invalid record returns exit 2 with no partial evidence.

This prototype reads a subset of FOCUS columns from one synthetic invoice and issuer. It requires a UTF-8 CSV with a distinct, nonempty header for every column and 1 to 10,000 records of equal width. The order of columns is flexible. Other columns are ignored.

| Column | Rule |
| --- | --- |
| `InvoiceId` | Every row must match the nonblank `invoice_id` in the [policy](../examples/focus-policy.json). |
| `BillingCurrency` | Every row must match `currency`. Supported minor digits are JPY 0, EUR/GBP/USD 2 and KWD 3. No conversion. |
| `BilledCost` | Signed cost in major units. Use 1–26 ASCII digits, an optional leading minus and an optional decimal point with 1–12 digits. Exponents, whitespace and thousands separators are invalid. |
| `SubAccountId` | Look up the exact value in `accounts`. Blank and unmapped IDs go to `unallocated`. |

The JSON policy takes exactly the six fields shown in the example. Set `invoice_minor` to a signed integer. Choose one `rounding` rule for each record, before grouping.

- `exact` rejects any fraction of a minor unit. Trailing zeros are allowed.
- `half_even` rounds to the nearest minor unit and resolves ties toward the even integer. EUR 1.025 becomes 102 cents and EUR -1.035 becomes -104. Rounding each record can produce a different sum than rounding the invoice once.

In `accounts`, map each nonblank subaccount ID to a recipient label, `shared` or `unallocated`. Labels begin with an ASCII letter and contain at most 32 ASCII letters, digits, hyphens or underscores. Use synthetic labels because they appear in the output.

`shared_weights` maps recipient labels to positive integer weights. Neither reserved name is a recipient. An empty map is allowed only if there are no shared records. Sum all signed shared amounts first. Split the magnitude of the net pool in proportion to the weights, taking whole minor units first. Assign the remaining units by descending fractional remainder, breaking ties by ascending ASCII label. Restore the sign to each share. The example splits 3,001 cents with weights 1 and 2 into 1,000 and 2,001 cents.

### Reading the evidence

`evidence.rows` identifies each logical CSV record starting at 1 after the header. It gives the destination, signed amount in minor units and whether rounding changed the value. Use `source_sha256` to match the exact CSV bytes and retain the policy alongside the report. Repeated records count separately.

`allocated_minor` counts direct amounts only. `shared_minor` equals the sum of `shared_split_minor`. The invoice residual is `invoice_minor - allocated_minor - shared_minor - unallocated_minor`. The per-recipient `recipient_totals_minor` already includes shared amounts, so add only the unallocated amount when checking those totals against the invoice. An `ok` result confirms arithmetic balance even if some costs remain unallocated.
