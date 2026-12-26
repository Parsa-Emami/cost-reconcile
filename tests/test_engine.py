import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine import evaluate

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples"


def cli(fixture):
    return subprocess.run([sys.executable, str(ROOT / "check.py"), str(fixture)],
                          capture_output=True, text=True, timeout=10, check=False)


class EngineTests(unittest.TestCase):
    def test_pass_fixture(self):
        fixture = FIXTURES / "pass.json"
        self.assertEqual(evaluate(json.loads(fixture.read_text()), fixture), [])

    def test_finding_fixture(self):
        fixture = FIXTURES / "finding.json"
        codes = {item["code"] for item in evaluate(json.loads(fixture.read_text()), fixture)}
        self.assertIn("invoice_unbalanced", codes)

    def test_credits_preserve_minor_units_above_float_precision(self):
        allocation = 2**53 + 1
        data = {"currency": "EUR", "invoice_minor": allocation - 10,
                "allocated_minor": allocation, "shared_minor": -10, "unallocated_minor": 0}
        self.assertEqual(evaluate(data, None), [])
        for residual in (-1, 1):
            change = {"invoice_minor": data["invoice_minor"] + residual}
            self.assertEqual(evaluate({**data, **change}, None), [
                {"code": "invoice_unbalanced", "currency": "EUR", "residual_minor": residual}
            ])


class CliTests(unittest.TestCase):
    def test_reports_pass(self):
        result = cli(FIXTURES / "pass.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"status": "ok", "findings": []})

    def test_reports_findings(self):
        result = cli(FIXTURES / "finding.json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "findings")
        self.assertIn("invoice_unbalanced", {item["code"] for item in report["findings"]})

    def test_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "invalid.json"
            fixture.write_text('{"duplicate": 1, "duplicate": 2}')
            result = cli(fixture)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"status": "invalid_input", "findings": []})

    def test_residual_exceeding_python_decimal_limit_is_a_structured_error(self):
        # Each amount fits separately. Subtracting a credit adds one more digit.
        amount = 10**639
        data = {"currency": "EUR", "invoice_minor": 9 * amount,
                "allocated_minor": -amount, "shared_minor": 0, "unallocated_minor": 0}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large-credit.json"
            path.write_text(json.dumps(data))
            result = subprocess.run([sys.executable, "-X", "int_max_str_digits=640",
                                     str(ROOT / "check.py"), str(path)],
                                    capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"status": "invalid_input", "findings": []})
        self.assertEqual(result.stderr, "")
