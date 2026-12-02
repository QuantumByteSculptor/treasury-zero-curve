from datetime import date

from evaluate import compare
from treasury_data import Observation


def test_holdout_with_changing_tenor_coverage(tmp_path, monkeypatch):
    import csv
    monkeypatch.setattr("evaluate.OUT", tmp_path)
    rows = [Observation(date(2024, 1, i), {6: 3., 12: 3.2, 24: q, 36: 3.8})
            for i, q in enumerate((None, 3.3, 3.4), start=2)]
    result = compare(rows)
    assert all(r["n"] == 5 for r in result.values())
    with (tmp_path / "tenor-errors.csv").open() as stream:
        counts = {r["months"]: int(r["count"]) for r in csv.DictReader(stream)}
    assert counts == {"12": 3, "24": 2}


def test_small_sample_intervals_reflect_variation(tmp_path, monkeypatch):
    monkeypatch.setattr("evaluate.OUT", tmp_path)
    rows = [Observation(date(2024, 1, i), {6: 3., 12: q, 24: 3.5})
            for i, q in enumerate((3., 3.5, 4.), start=2)]
    result = compare(rows)
    assert all(r["low"] < r["high"] for r in result.values())
