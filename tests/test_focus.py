import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from focus import reconcile_focus


ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "examples" / "focus-policy.json"
CSV = ROOT / "examples" / "focus.csv"
HEADER = b"InvoiceId,BillingCurrency,BilledCost,SubAccountId\n"


def invoice(*rows, currency="EUR", total=0, **changes):
    policy = {**json.loads(POLICY.read_bytes()), "currency": currency, "invoice_minor": total,
              **changes}
    source = HEADER + "".join(f"demo-1,{currency},{amount},{account}\n"
                               for amount, account in rows).encode()
    return reconcile_focus(policy, source)


class FocusTests(unittest.TestCase):
    def test_exact_and_half_even_across_currency_scales(self):
        for unit, cost, expected in [
            ("JPY", "0.5", 0), ("JPY", "-1.5", -2), ("USD", "1.025", 102),
            ("GBP", "-1.035", -104), ("KWD", "0.001500000001", 2),
            ("KWD", "-0.001499999999", -1), ("EUR", "90071992547409.935", 9007199254740994),
        ]:
            with self.subTest(cost=cost):
                findings, evidence = invoice((cost, "team-a"), currency=unit, total=expected)
                self.assertEqual(findings, [])
                self.assertEqual(evidence["allocated_minor"], expected)
                self.assertTrue(evidence["rows"][0]["rounded"])
                with self.assertRaises(ValueError):
                    invoice((cost, "team-a"), currency=unit, rounding="exact")
        _, evidence = invoice(("-0.1000", "team-b"), rounding="exact")
        self.assertEqual(evidence["recipient_totals_minor"], {"app": 0, "ops": -10})
        self.assertFalse(evidence["rows"][0]["rounded"])

    def test_rounding_is_per_record_and_residual_is_signed(self):
        findings, evidence = invoice(("0.005", "pool"), ("0.005", "pool"), total=1)
        self.assertEqual(evidence["shared_minor"], 0)
        self.assertEqual(findings, [{"code": "invoice_unbalanced", "currency": "EUR",
                                     "residual_minor": 1}])

    def test_largest_remainder_is_signed_and_independent_of_map_order(self):
        for weights in ({"b": 1, "a": 1}, {"a": 1, "b": 1}):
            for sign in (-1, 1):
                _, evidence = invoice((str(sign * 5), "pool"), currency="JPY",
                                      shared_weights=weights)
                self.assertEqual(evidence["shared_split_minor"], {"a": 3 * sign, "b": 2 * sign})

    def test_pool_is_net_and_distributed_once_with_no_lost_credits(self):
        for total in range(-21, 22):
            with self.subTest(total=total):
                findings, evidence = invoice(("1", "pool"), (str(total - 1), "pool"),
                                             ("-2", "team-a"), ("3", "unknown"),
                                             currency="JPY", total=total + 1)
                self.assertEqual(findings, [])
                self.assertEqual(evidence["shared_minor"], total)
                self.assertEqual(evidence["unallocated_minor"], 3)
                self.assertEqual(sum(evidence["recipient_totals_minor"].values()), total - 2)
                self.assertLessEqual(abs(evidence["shared_split_minor"]["app"] * 3 - total), 1)

    def test_rejects_non_decimal_or_excess_precision(self):
        for value in ("", " ", "+1", "1.", ".1", "1e1", "1_0", "NaN", "-Infinity", "١",
                      "1" * 27, "0." + "1" * 13):
            with self.subTest(value=value), self.assertRaises(ValueError):
                invoice((value, "team-a"))

    def test_rejects_ambiguous_policy_and_missing_weights(self):
        for change in ({"currency": "ZZZ"}, {"currency": "eur"}, {"total": True},
                       {"rounding": "truncate"}, {"accounts": {"": "app"}}, {"typo": 1},
                       {"shared_weights": {}}, {"shared_weights": {"shared": 1}},
                       *({"shared_weights": {"app": v}} for v in (True, 0, -1, 1.5, "1"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                invoice(("0", "pool"), **change)
        findings, evidence = invoice(("2.00", "team-a"), total=200, shared_weights={})
        self.assertEqual(findings, [])
        self.assertEqual(evidence["shared_split_minor"], {})

    def test_extra_columns_and_multiline_fields_preserve_logical_record_numbers(self):
        source = (b'\xef\xbb\xbfSubAccountId,InvoiceId,Description,BilledCost,BillingCurrency\r\n'
                  b'team-a,demo-1,"a,b\r\nc",0.01,EUR\r\n,demo-1,other,0,EUR\r\n')
        _, evidence = reconcile_focus(json.loads(POLICY.read_bytes()), source)
        self.assertEqual([row["record"] for row in evidence["rows"]], [1, 2])
        self.assertEqual(evidence["allocated_minor"], 1)


class FocusCliTests(unittest.TestCase):
    def run_cli(self, policy, csv, code):
        result = subprocess.run([sys.executable, str(ROOT / "check.py"), str(policy),
                                 "--focus", str(csv)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_example_balances_without_exposing_source_ids(self):
        report = self.run_cli(POLICY, CSV, 0)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["findings"], [])
        evidence = report["evidence"]
        self.assertEqual(evidence["source_sha256"], hashlib.sha256(CSV.read_bytes()).hexdigest())
        self.assertEqual(evidence["shared_split_minor"], {"app": 1000, "ops": 2001})
        self.assertEqual(evidence["recipient_totals_minor"], {"app": 5000, "ops": 4501})
        self.assertEqual(evidence["unallocated_minor"], 499)
        self.assertEqual(evidence["rows"][2], {"record": 3, "amount_minor": -100,
                                              "destination": "ops", "rounded": False})
        for raw in ("demo-1", "team-a", "team-b"):
            self.assertNotIn(raw, json.dumps(report))

    def test_mismatch_keeps_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "focus.csv"
            path.write_bytes(CSV.read_bytes().replace(b"4.99", b"5.00"))
            report = self.run_cli(POLICY, path, 1)
        self.assertEqual(report["status"], "findings")
        self.assertEqual(report["findings"], [{"code": "invoice_unbalanced",
                                               "currency": "EUR", "residual_minor": -1}])
        self.assertEqual(report["evidence"]["unallocated_minor"], 500)

    def test_bad_rows_and_oversized_inputs_return_no_partial_evidence(self):
        valid = b"demo-1,EUR,1,team-a\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "focus.csv"
            for i, source in enumerate([
                b"", HEADER, HEADER.replace(b"InvoiceId", b"BillingCurrency") + valid,
                HEADER.replace(b"BilledCost", b"EffectiveCost") + valid,
                HEADER.replace(b"BilledCost", b"BilledCost,BilledCost")
                + b"demo-1,EUR,100.00,0,pool",
                HEADER + valid + b"demo-1,USD,2,pool", HEADER + valid + b"other,EUR,2,pool",
                HEADER + valid + b"demo-1,EUR,2", HEADER + valid + b"demo-1,EUR,2,pool,extra",
                HEADER + b'demo-1,EUR,2,"unfinished', HEADER + valid + b"\xff",
                HEADER + valid * 10_001, b" " * (2 * 1024 * 1024 + 1),
            ]):
                with self.subTest(case=i):
                    path.write_bytes(source)
                    self.assertEqual(self.run_cli(POLICY, path, 2),
                                     {"status": "invalid_input", "findings": []})
