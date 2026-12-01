"""Reproduce the holdout experiment, diagnostics, figure and two-page research note."""
import csv
from datetime import date
from pathlib import Path
from textwrap import fill

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

from charts import LABEL, plot_curves, plot_errors
from curve import Curve, METHODS
from treasury_data import read_csv

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "figures"
FOCUS = date(2023, 10, 19)


def bootstrap_indices(days):
    rng = np.random.default_rng(2024)
    starts = rng.integers(days, size=(2000, (days + 19) // 20))
    return ((starts[:, :, None] + np.arange(20)) % days).reshape(2000, -1)[:, :days]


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
            low, high = np.percentile(draws, [2.5, 97.5])
            by_tenor.append((method, m, np.isfinite(values).sum(), np.nanmean(values), low, high))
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


def report(rows, results, figure):
    with PdfPages(OUT / "research-note.pdf") as pdf:
        fig = plt.figure(figsize=(8.27, 11.69))
        def paragraph(y, s):
            fig.text(.09, y, fill(s, 88), va="top", fontsize=10, linespacing=1.5)
        fig.text(.09,.92,"Reconstructing US Treasury zero yields", fontsize=21, weight="bold")
        paragraph(.87, "How accurately does each bootstrap recover an omitted published par yield? "
                  "The sample contains 500 daily nominal Treasury curves from January 2023 through December 2024.")
        canvas = fig.add_axes([.07,.39,.86,.40])
        canvas.imshow(plt.imread(figure))
        canvas.axis("off")
        paragraph(.35, "The left panels compare continuously compounded zero rates with published par rates and show the spread between methods. "
                  "The right panels show discount factors and instantaneous forwards. October 19, 2023 illustrates a "
                  "curve with elevated short rates and a rising long end.")
        paragraph(.23, "We fit each pillar to a synthetic par instrument. Up to six months it pays simple interest at maturity. "
                  "Longer instruments pay semiannual coupons. Both fits use D(0) = 1. Between pillars we interpolate "
                  "either log discount factors or continuously compounded zero rates.")
        pdf.savefig(fig)
        plt.close(fig)
        fig = plt.figure(figsize=(8.27, 11.69))
        fig.text(.09,.92,"Withholding one maturity", fontsize=21, weight="bold")
        paragraph(.86,"For each day and method, remove each of the 11 interior quotes in turn, refit from scratch "
                  "and recover the missing par yield. Errors below are in basis points. The interval covers mean "
                  "absolute error and uses 2,000 circular block bootstrap replicates of 20 consecutive observation days.")
        ax = fig.add_axes([.08,.61,.84,.12])
        ax.axis("off")
        cells = [[LABEL[m], f"{r['mae']:.2f}", f"{r['low']:.2f} to {r['high']:.2f}",
                  f"{r['rmse']:.2f}", f"{r['flagged']} / {len(rows)}"] for m,r in results.items()]
        table = ax.table(cellText=cells,colLabels=["Method","MAE","95% interval","RMSE","Flagged days"],
                         loc="center",colWidths=[.29,.12,.23,.13,.22],cellLoc="center")
        table.auto_set_font_size(False)
        table.set_fontsize(9)
        table.scale(1,1.8)
        canvas = fig.add_axes([.09, .32, .82, .27])
        canvas.imshow(plt.imread(OUT / "holdout-errors.png"))
        canvas.axis("off")
        paragraph(.29, "A flagged day has a negative instantaneous forward on the full fit. Both segment "
                  "endpoints are checked. Negative rates can be economically admissible. Treasury smooths the "
                  "published targets, so holdout errors measure reconstruction of its curve.")
        paragraph(.17, "In a separate check on 44 executed buyback clean prices across four 2024 operations, "
                  "MAE per $100 face was $0.38 for log-linear discount and $0.34 for linear zero. "
                  "Both overvalued all 14 long bonds accepted on November 20. Buyback timing, liquidity and "
                  "maturity vary together. CUSIPs, source releases and per-security errors accompany this note.")
        pdf.savefig(fig)
        plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    rows = read_csv(ROOT / "data/2023.csv") + read_csv(ROOT / "data/2024.csv")
    results = compare(rows)
    chart = OUT / "curves.png"
    fig = plot_curves(next(r for r in rows if r.day == FOCUS))
    fig.savefig(chart, dpi=180)
    plt.close(fig)
    report(rows, results, chart)
    for method, result in results.items():
        print(method, {k:float(v) for k,v in result.items()})


if __name__ == "__main__":
    main()
