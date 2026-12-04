"""Reproduce the holdout experiment, diagnostics and figures."""
import csv
import json
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from charts import plot_curves, plot_errors
from curve import Curve, METHODS
from treasury_data import read_csv

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "figures"
FOCUS = date(2023, 10, 19)


def bootstrap_indices(days, block=20):
    if days < 2 or block < 1:
        raise ValueError("Bootstrap requires at least two dates and a positive block length")
    block = min(block, days // 2)
    rng = np.random.default_rng(2024)
    starts = rng.integers(days, size=(2000, (days + block - 1) // block))
    return ((starts[:, :, None] + np.arange(block)) % days).reshape(2000, -1)[:, :days]


def compare(rows):
    rows = sorted(rows, key=lambda row: row.day)
    if not rows or len({row.day for row in rows}) != len(rows):
        raise ValueError("Evaluation requires distinct observation dates")
    results = {}
    detail = []
    flags = []
    samples = bootstrap_indices(len(rows))
    by_tenor = []
    day_means = []
    for method in METHODS:
        daily_errors = []
        repricing = 0.
        flagged_days = 0
        for row in rows:
            quotes = {m: q for m, q in row.par_percent.items() if q is not None}
            curve = Curve(quotes, method)
            violations = curve.negative_forward_intervals()
            flagged_days += bool(violations)
            flags.extend((row.day, method, *v) for v in violations)
            for m, q in quotes.items():
                repricing = max(repricing, abs(curve.par_percent(m / 12) - q) * 100)
            errors = {}
            for m in sorted(quotes)[1:-1]:
                training = quotes.copy()
                target = training.pop(m)
                fitted = Curve(training, method).par_percent(m / 12)
                error = (fitted - target) * 100
                detail.append((row.day, method, m, target, fitted, error))
                errors[m] = error
            if not errors:
                raise ValueError(f"No interior quote to evaluate on {row.day}")
            daily_errors.append(errors)
        means = np.array([np.mean(np.abs(list(d.values()))) for d in daily_errors])
        day_means.append(means)
        ci = np.percentile(means[samples].mean(axis=1), [2.5, 97.5])
        tenors = sorted(set().union(*daily_errors))
        for m in tenors:
            values = np.abs([d.get(m, np.nan) for d in daily_errors])
            blocks = values[samples]
            counts = np.isfinite(blocks).sum(axis=1)
            valid = counts > 0
            draws = np.nansum(blocks[valid], axis=1) / counts[valid]
            count = np.isfinite(values).sum()
            low, high = np.percentile(draws, [2.5, 97.5]) if count >= 2 else ("", "")
            by_tenor.append((method, m, count, np.nanmean(values), low, high))
        errors = np.array([e for d in daily_errors for e in d.values()])
        results[method] = dict(n=errors.size, mae=means.mean(), low=ci[0], high=ci[1],
                               rmse=np.sqrt(np.mean(errors**2)), bias=errors.mean(),
                               flagged=flagged_days, max_fit=repricing)
    diff = day_means[1] - day_means[0]
    low, high = np.percentile(diff[samples].mean(axis=1), [2.5, 97.5])
    print(f"Paired daily MAE, linear zero minus log discount: {diff.mean():.3f} bp "
          f"(95% interval {low:.3f}, {high:.3f})")
    fig = plot_errors(by_tenor)
    fig.savefig(OUT / "holdout-errors.png", dpi=180)
    plt.close(fig)
    for name, headers, records in [
        ("tenor-errors", ["method","months","count","mae_bp","low_bp","high_bp"], by_tenor),
        ("holdouts", ["day","method","months","official_percent","predicted_percent","error_bp"], detail),
        ("violations", ["day","method","start_years","end_years","minimum_forward_decimal"], flags),
    ]:
        with (OUT / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(records)
    return results


def robustness(rows, trades):
    """Compare interpolation on the same dates and measure buyback concentration."""
    errors = {method: [] for method in (*METHODS, "direct_par")}
    for row in rows:
        quotes = {m: q for m, q in row.par_percent.items() if q is not None}
        tenors = sorted(quotes)
        daily = {method: {} for method in errors}
        for left, target, right in zip(tenors, tenors[1:], tenors[2:]):
            truth = quotes[target]
            baseline = quotes[left] + (quotes[right] - quotes[left]) * (target-left)/(right-left)
            daily["direct_par"][target] = abs(baseline-truth)*100
            train = {m: q for m, q in quotes.items() if m != target}
            for method in METHODS:
                daily[method][target] = abs(Curve(train, method).par_percent(target/12)-truth)*100
        for method in errors:
            errors[method].append(daily[method])

    panels = {}
    for name, include in (("all", lambda m: True), ("exclude_one_year", lambda m: m != 12),
                          ("two_years_and_up", lambda m: m >= 24)):
        panels[name] = {method: float(np.mean([np.mean(selected) for day in days
                                               if (selected := [e for m,e in day.items() if include(m)])]))
                        for method, days in errors.items()}

    def intervals(reference, lengths):
        diff = np.array([np.mean(list(a.values())) - np.mean(list(b.values()))
                         for a,b in zip(errors["linear_zero"], errors[reference])])
        return {block: np.percentile(diff[bootstrap_indices(len(rows), block)].mean(axis=1),
                                     [2.5, 97.5]).tolist() for block in lengths}

    n = len(trades) // len(METHODS)
    operations = sorted({t["operation"] for t in trades})
    focus = max(operations, key=lambda day: sum(abs(t["error_per_100"]) for t in trades
                                                 if t["operation"] == day))
    prices = {}
    for method in METHODS:
        records = [t for t in trades if t["method"] == method]
        values = [abs(t["error_per_100"]) for t in records]
        focus_errors = [abs(t["error_per_100"]) for t in records if t["operation"] == focus]
        other_errors = [abs(t["error_per_100"]) for t in records if t["operation"] != focus]
        prices[method] = dict(mae=float(np.mean(values)), focus_share=sum(focus_errors)/sum(values),
                              other_mae=float(np.mean(other_errors)))
    return dict(panels=panels, block_ci=intervals("log_discount", (5,10,20,40,60)),
                direct_ci=intervals("direct_par", (20,))[20], executions=n, operations=len(operations),
                focus=focus, focus_count=sum(t["operation"] == focus for t in trades)//len(METHODS),
                prices=prices)


def write_robustness(rows):
    from market_prices import evaluate as buyback_prices

    audit = robustness(rows, buyback_prices())
    (OUT / "robustness.json").write_text(json.dumps(audit, indent=2) + "\n")


def main():
    OUT.mkdir(exist_ok=True)
    rows = read_csv(ROOT / "data/2023.csv") + read_csv(ROOT / "data/2024.csv")
    results = compare(rows)
    chart = OUT / "curves.png"
    fig = plot_curves(next(r for r in rows if r.day == FOCUS))
    fig.savefig(chart, dpi=180)
    plt.close(fig)
    write_robustness(rows)
    for method, result in results.items():
        print(method, {k:float(v) for k,v in result.items()})


if __name__ == "__main__":
    main()
