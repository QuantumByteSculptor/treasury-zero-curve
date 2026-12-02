"""Compare regenerated research outputs with the files committed to Git."""
import csv
from io import StringIO
from itertools import zip_longest
import json
from math import isclose
from pathlib import Path
import subprocess

CSV_NUMERIC_COLUMNS = {
    "holdouts.csv": {"official_percent", "predicted_percent", "error_bp"},
    "tenor-errors.csv": {"mae_bp", "low_bp", "high_bp"},
    "violations.csv": {"start_years", "end_years", "minimum_forward_decimal"},
    "buyback-prices.csv": {"model_clean", "error_per_100", "dv01", "error_over_dv01_bp"},
}


def compare(expected, actual, label):
    if isinstance(expected, dict) and isinstance(actual, dict) and expected.keys() == actual.keys():
        for key in expected:
            compare(expected[key], actual[key], f"{label}.{key}")
    elif isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        for i, (a, b) in enumerate(zip(expected, actual)):
            compare(a, b, f"{label}[{i}]")
    elif isinstance(expected, float) and isinstance(actual, (float, int)):
        if not isclose(expected, actual, rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")
    elif expected != actual:
        raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")


def compare_csv(expected, actual, filename):
    before, after = (csv.DictReader(StringIO(data)) for data in (expected, actual))
    compare(before.fieldnames, after.fieldnames, f"{filename}:header")
    for line, (a, b) in enumerate(zip_longest(before, after), start=2):
        label = f"{filename}:{line}"
        if a is None or b is None or None in a or None in b or None in (*a.values(), *b.values()):
            raise ValueError(f"{label}: missing or malformed row")
        for key in a:
            x, y = a[key], b[key]
            if key in CSV_NUMERIC_COLUMNS[filename] and x and y:
                x, y = float(x), float(y)
            compare(x, y, f"{label}:{key}")


def main():
    for filename in ("robustness.json", *CSV_NUMERIC_COLUMNS):
        path = Path("figures") / filename
        expected = subprocess.check_output(["git", "show", f"HEAD:{path.as_posix()}"], text=True)
        actual = path.read_text()
        if path.suffix == ".csv":
            compare_csv(expected, actual, filename)
        else:
            compare(json.loads(expected), json.loads(actual), filename)
        print(f"{path}: reproduced")


if __name__ == "__main__":
    main()
