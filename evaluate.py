"""Reproduce the holdout experiment, diagnostics, figure and two-page research note."""
import csv
import json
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


def report(rows, results, figure):
    """Typeset a two-page paper with selectable prose, table and source links."""
    from market_prices import evaluate as buyback_prices

    audit = robustness(rows, buyback_prices())
    (OUT / "robustness.json").write_text(json.dumps(audit, indent=2) + "\n")
    all_mae = audit["panels"]["all"]
    ex = audit["panels"]["exclude_one_year"]
    low, high = audit["block_ci"][20]
    direct_low, direct_high = audit["direct_ci"]
    log_price, zero_price = (audit["prices"][m] for m in METHODS)
    focus = date.fromisoformat(audit["focus"]).strftime("%d %B %Y")
    title = "Reconstructing the US Treasury zero-coupon curve"
    repo = "https://github.com/QuantumByteSculptor/treasury-zero-curve"
    meta = {"Title": title, "Author": "Paul Nuyttens",
            "Subject": "Par-yield interpolation and executed Treasury buyback prices"}
    with plt.rc_context({"font.family": "DejaVu Serif", "pdf.fonttype": 42}), PdfPages(
            OUT / "research-note.pdf", metadata=meta) as pdf:
        def page(number):
            fig = plt.figure(figsize=(8.27, 11.69))
            fig.text(.10, .956, "PAUL NUYTTENS", size=8)
            fig.text(.90, .956, "FIXED INCOME   /   RESEARCH NOTE", ha="right", size=8)
            fig.add_artist(plt.Line2D([.10,.90], [.946,.946], transform=fig.transFigure,
                                      color=".35", lw=.6))
            fig.text(.5, .033, str(number), ha="center", size=9)
            return fig

        def body(y, text, size=10, width=86):
            fig.text(.10, y, fill(text, width), va="top", fontsize=size, linespacing=1.38)

        def section(y, text):
            fig.text(.10, y, text, va="top", size=13, weight="bold")

        fig = page(1)
        fig.text(.10,.91,"Reconstructing the US Treasury\nzero-coupon curve", va="top",
                 size=23, linespacing=1.12)
        fig.text(.10,.815,"Paul Nuyttens   ·   Revised 2 December 2026", size=10)
        section(.777, "Abstract")
        body(.746, f"We reconstruct a discount curve from published Treasury par yields. "
             f"Across {len(rows)} dates, linear zeros give {all_mae['linear_zero']:.2f} bp of mean "
             f"absolute error, versus {all_mae['log_discount']:.2f} for log discounts and "
             f"{all_mae['direct_par']:.2f} for direct par interpolation. The bootstrap ranking reverses "
             f"when one-year targets are excluded. We also evaluate {audit['executions']} accepted "
             f"buyback prices across {audit['operations']} operations.")
        section(.624, "1   Data and calibration")
        body(.592, "The 2023–2024 sample spans one month to thirty years [1]. Let D(T) be today's "
             "value of one dollar at maturity T. We anchor D(0) at one and fit each longer knot "
             "in sequence. For annual decimal coupon c and semiannual payments, par requires")
        fig.text(.5,.501,r"$1 = D(T) + (c/2)\sum_{k=1}^{2T} D(k/2).$", ha="center", size=13)
        body(.475, "Through six months we use simple interest, D(T) = 1/(1 + cT). Between pillars "
             "we interpolate either log D(T) or the continuous zero yield, −log D(T)/T. Each "
             "method discounts its own intermediate coupons during calibration.")
        ax = fig.add_axes([.09,.115,.82,.285])
        ax.imshow(plt.imread(figure))
        ax.axis("off")
        body(.102, "Figure 1. Published par yields, fitted zeros, discount factors and instantaneous "
             "forwards on 19 October 2023. The lower-left panel plots linear zero minus log-linear "
             "discount in basis points. Maturity is on a logarithmic scale.", 8.5, 96)
        pdf.savefig(fig)
        plt.close(fig)

        fig = page(2)
        section(.91, "2   Withheld yields and executed prices")
        body(.876, "For each date, remove each interior quote in turn, rebuild the curve "
             "and predict its par yield. Both endpoints remain in the fit. For mean absolute error "
             "(MAE), 95% percentile intervals resample complete dates in circular 20-day blocks "
             "(2,000 replicates). Predictions are paired across methods on the same dates.")
        body(.769, "Table 1. Withheld-maturity par errors and buyback clean-price errors. Yield errors are "
             "in bp. Price MAE is in dollars per $100 face, with one vote per security-operation.", 9, 94)
        axis = fig.add_axes([.10,.625,.80,.095])
        axis.axis("off")
        cells = []
        for method, r in results.items():
            cells.append([LABEL[method], f"{r['mae']:.2f}", f"{r['low']:.2f}–{r['high']:.2f}",
                          f"{r['rmse']:.2f}", f"{audit['prices'][method]['mae']:.3f}"])
        cells.append(["Direct linear par", f"{all_mae['direct_par']:.2f}", "—", "—", "—"])
        table = axis.table(cellText=cells, colLabels=["Interpolation","MAE","95% interval","RMSE","Price MAE"],
                           colWidths=[.34,.13,.22,.14,.17], bbox=[0,0,1,1], cellLoc="center")
        table.auto_set_font_size(False)
        table.set_fontsize(9)
        for (r, c), cell in table.get_celld().items():
            cell.visible_edges = "BT" if r == 0 else "B" if r == len(cells) else ""
            cell.set_linewidth(.55)
            if c == 0:
                cell.get_text().set_ha("left")
        body(.598, f"Linear zero minus log discounts gives {all_mae['linear_zero']-all_mae['log_discount']:+.2f} bp "
             f"(95% interval {low:+.2f} to {high:+.2f}). Omitting one-year targets reverses the order "
             f"({ex['linear_zero']:.2f} versus {ex['log_discount']:.2f} bp). Against a straight line between "
             f"neighboring par quotes, the difference is {all_mae['linear_zero']-all_mae['direct_par']:+.3f} bp "
             f"({direct_low:+.3f} to {direct_high:+.3f}). The par baseline tests yield recovery.")
        body(.473, f"For the buybacks [2], discount remaining flows to settlement S using D(T)/D(S) "
             f"and subtract accrued interest. The {audit['focus_count']} bonds on {focus} contribute "
             f"{log_price['focus_share']:.0%} and {zero_price['focus_share']:.0%} of absolute error, respectively. "
             f"Excluding that operation, MAE falls to {log_price['other_mae']:.3f} and {zero_price['other_mae']:.3f} "
             f"dollars per $100 face.")
        section(.352, "3   Interpretation and limitations")
        body(.321, f"Treasury smooths the targets. The holdout tests recovery across maturities within a date. "
             f"The forward check flags {results['log_discount']['flagged']} and {results['linear_zero']['flagged']} "
             f"full curves, respectively, under a nonnegative-rate assumption. Buyback timing, maturity and "
             f"liquidity vary together. Valuation assumes regular nominal coupons, unadjusted payment dates "
             f"and a simplified bill convention.")
        section(.177, "Sources and replication")
        for y, label, url in [
            (.140, "[1]  US Treasury. Daily Treasury Par Yield Curve Rates.", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"),
            (.114, "[2]  US Treasury Fiscal Data. Treasury Securities Buybacks.", "https://fiscaldata.treasury.gov/datasets/treasury-securities-buybacks/"),
            (.088, "Replication files, source releases and per-observation errors (GitHub).", repo)]:
            fig.text(.10, y, label, size=9, url=url, color="#164955")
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
