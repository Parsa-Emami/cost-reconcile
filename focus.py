"""Single-invoice FOCUS CSV adapter for synthetic, local evidence."""

import csv
import hashlib
import io
import re
from collections import Counter

from engine import evaluate


MINOR_DIGITS = {"EUR": 2, "GBP": 2, "JPY": 0, "KWD": 3, "USD": 2}
POLICY_FIELDS = {"currency", "invoice_id", "invoice_minor", "rounding", "accounts", "shared_weights"}
COLUMNS = ("InvoiceId", "BillingCurrency", "BilledCost", "SubAccountId")
RESERVED = {"shared", "unallocated"}
LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,31}")
COST = re.compile(r"-?[0-9]{1,26}(?:\.[0-9]{1,12})?")


def _validate_policy(policy):
    if set(policy) != POLICY_FIELDS:
        raise ValueError("unexpected policy fields")
    if policy["currency"] not in MINOR_DIGITS or type(policy["invoice_minor"]) is not int:
        raise ValueError("invalid invoice currency or amount")
    if policy["rounding"] not in ("exact", "half_even"):
        raise ValueError("missing or unsupported rounding policy")
    invoice_id = policy["invoice_id"]
    if not isinstance(invoice_id, str) or not invoice_id.strip():
        raise ValueError("expected one invoice ID")
    accounts, weights = policy["accounts"], policy["shared_weights"]
    if not isinstance(accounts, dict) or not isinstance(weights, dict):
        raise ValueError("expected account and weight maps")
    for account, label in accounts.items():
        if not account.strip() or not isinstance(label, str) or not LABEL.fullmatch(label):
            raise ValueError("invalid account mapping")
    for label, weight in weights.items():
        if label in RESERVED or not LABEL.fullmatch(label) or type(weight) is not int or weight <= 0:
            raise ValueError("invalid shared weight")


def _minor_units(text, digits, rounding):
    if not COST.fullmatch(text):
        raise ValueError("expected a bounded decimal")
    whole, _, fraction = text.removeprefix("-").partition(".")
    denominator = 10 ** len(fraction)
    amount, remainder = divmod(int(whole + fraction) * 10 ** digits, denominator)
    if remainder and rounding == "exact":
        raise ValueError("fraction of a minor unit")
    if 2 * remainder > denominator or (2 * remainder == denominator and amount % 2):
        amount += 1
    return (-amount if text.startswith("-") else amount), bool(remainder)


def _split_shared(pool, weights):
    """Apply largest remainder to the magnitude, then restore the pool's sign."""
    total = sum(weights.values())
    shares, remainders = {}, {}
    for label, weight in weights.items():
        shares[label], remainders[label] = divmod(abs(pool) * weight, total)
    order = sorted(weights, key=lambda label: (-remainders[label], label))
    for label in order[:abs(pool) - sum(shares.values())]:
        shares[label] += 1
    return {label: -share if pool < 0 else share for label, share in shares.items()}


def reconcile_focus(policy, source):
    _validate_policy(policy)
    currency = policy["currency"]
    digits = MINOR_DIGITS[currency]
    text = source.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("invalid CSV character")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header = next(reader, [])
    if (len(set(header)) != len(header) or any(not key.strip() for key in header)
            or not set(COLUMNS).issubset(header)):
        raise ValueError("ambiguous or missing columns")
    indices = [header.index(name) for name in COLUMNS]
    rows, totals = [], Counter()
    for record, row in enumerate(reader, start=1):
        if record > 10_000 or len(row) != len(header):
            raise ValueError("invalid CSV size or shape")
        invoice, unit, cost, account = (row[index] for index in indices)
        if invoice != policy["invoice_id"] or unit != currency:
            raise ValueError("invoice or currency mismatch")
        amount, rounded = _minor_units(cost, digits, policy["rounding"])
        label = policy["accounts"].get(account, "unallocated")
        totals[label] += amount
        rows.append({"record": record, "destination": label, "amount_minor": amount,
                     "rounded": rounded})
    if not rows or ("shared" in totals and not policy["shared_weights"]):
        raise ValueError("missing evidence or shared allocation weights")

    pool = totals.pop("shared", 0)
    unallocated = totals.pop("unallocated", 0)
    split = _split_shared(pool, policy["shared_weights"])
    summary = {"currency": currency, "invoice_minor": policy["invoice_minor"],
               "allocated_minor": sum(totals.values()), "shared_minor": sum(split.values()),
               "unallocated_minor": unallocated}
    # Counter addition would silently discard recipients with net credits.
    totals.update(split)
    evidence = {**summary, "source_sha256": hashlib.sha256(source).hexdigest(),
                "rounding": policy["rounding"], "minor_digits": digits, "rows": rows,
                "shared_split_minor": split, "recipient_totals_minor": dict(totals)}
    return evaluate(summary, None), evidence
