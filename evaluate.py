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

from curve import Curve, METHODS
from treasury_data import read_csv

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "figures"
LABEL = {"log_discount": "Log-linear discount", "linear_zero": "Linear zero"}
COLORS = ("#006b70", "#b65127")
FOCUS = date(2023, 10, 19)


def bootstrap_indices(days):
    rng = np.random.default_rng(2024)
    starts = rng.integers(days, size=(2000, (days + 19) // 20))
    return ((starts[:, :, None] + np.arange(20)) % days).reshape(2000, -1)[:, :days]


def compare(rows):
    results = {}
    detail = []
    flags = []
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
            errors = []
            for m in sorted(quotes)[1:-1]:
                training = quotes.copy()
                target = training.pop(m)
                fitted = Curve(training, method).par_percent(m / 12)
                error = (fitted - target) * 100
                detail.append((row.day, method, m, target, fitted, error))
                errors.append(error)
            daily_errors.append(errors)
        # Both endpoints and the interior tenor set are constant in this frozen sample.
        errors = np.asarray(daily_errors)
        means = abs(errors).mean(axis=1)
        ci = np.percentile(means[bootstrap_indices(len(rows))].mean(axis=1), [2.5, 97.5])
        results[method] = dict(n=errors.size, mae=means.mean(), low=ci[0], high=ci[1],
                               rmse=np.sqrt(np.mean(errors**2)), bias=errors.mean(),
                               flagged=flagged_days, max_fit=repricing)
    for name, headers, records in [
        ("holdouts", ["day","method","months","official_percent","predicted_percent","error_bp"], detail),
        ("violations", ["day","method","start_years","end_years","minimum_forward_decimal"], flags),
    ]:
        with (OUT / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(records)
    return results


def plot_curves(row):
    fig, (ax, diff) = plt.subplots(2, 1, figsize=(8.5, 5), sharex=True,
                                  height_ratios=(3, 1), layout="constrained")
    t = np.linspace(1/12, 30, 600)
    values = []
    for method, color in zip(METHODS, COLORS):
        c = Curve(row.par_percent, method)
        z = np.array([c.zero_percent(u) for u in t])
        values.append(z)
        ax.plot(t, z, color=color, label=LABEL[method], ls="-" if method == "log_discount" else "--")
    points = sorted((m/12, q) for m,q in row.par_percent.items() if q is not None)
    ax.scatter(*zip(*points), s=19, color="#263747", label="Published par", zorder=4)
    ax.set(title=f"US Treasury par and fitted zero yields  |  {row.day}", ylabel="Annual rate (%)")
    ax.legend(frameon=False, ncol=3, fontsize=9)
    diff.plot(t, (values[1]-values[0])*100, color=COLORS[1])
    diff.axhline(0, color="gray", lw=.6)
    diff.set(xlabel="Maturity (years)", ylabel="Zero spread\n(bp)")
    for axis in (ax, diff):
        axis.grid(axis="y", alpha=.2)
        axis.spines[["top","right"]].set_visible(False)
    return fig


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
        paragraph(.35, "The upper panel compares continuously compounded zero yields with published par yields. "
                  "The lower panel shows linear zero minus log-linear discount. October 19, 2023 illustrates a "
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
        paragraph(.56,"Flagged days have at least one negative instantaneous forward on the full fitted curve. "
                  "We check segment extrema analytically. Exponentiating finite interpolated log discounts "
                  "enforces positive discount factors. A negative forward is a violation of the nonnegative-rate "
                  "assumption. Negative rates can be economically admissible.")
        paragraph(.40,"Treasury has already smoothed the target rates. This experiment measures interpolation "
                  "against the published curve. It does not measure pricing accuracy against traded bonds. "
                  "Endpoint extrapolation is excluded. Historical coverage changes, and this two-year window "
                  "provides limited evidence about other rate regimes.")
        paragraph(.25,"Prices use regular semiannual periods and omit holiday adjustments, issue stubs, "
                  "inflation indexing and floating coupons. Reproduction, data provenance and per-quote "
                  "errors accompany this note in the repository.")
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
