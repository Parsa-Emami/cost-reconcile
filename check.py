import argparse
import csv
import json
from pathlib import Path

from engine import evaluate
from focus import reconcile_focus


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def read_input(path):
    limit = 2 * 1024 * 1024
    with path.open("rb") as stream:
        contents = stream.read(limit + 1)
    if len(contents) > limit:
        raise ValueError("input exceeds size limit")
    return contents


def main():
    parser = argparse.ArgumentParser(description="Reconcile allocated, shared and unattributed costs against a stated invoice total.")
    parser.add_argument("fixture", type=Path, help="JSON fixture or FOCUS invoice policy")
    parser.add_argument("--focus", type=Path, metavar="CSV", help="read a local FOCUS CSV using the policy")
    options = parser.parse_args()
    try:
        data = json.loads(read_input(options.fixture).decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict):
            raise ValueError("fixture must be a JSON object")
        extra = {}
        if options.focus is None:
            findings = evaluate(data, options.fixture)
        else:
            findings, extra["evidence"] = reconcile_focus(data, read_input(options.focus))
        # An exact residual can have more decimal digits than either input.
        status = "findings" if findings else "ok"
        report = json.dumps({"status": status, "findings": findings, **extra}, sort_keys=True)
    except (csv.Error, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print(json.dumps({"status": "invalid_input", "findings": []}))
        return 2
    print(report)
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
