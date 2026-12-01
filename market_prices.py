"""Reprice published nominal Treasury buyback executions per 100 face."""
import csv
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import mean

from curve import METHODS, Curve, bond
from treasury_data import read_csv

ROOT = Path(__file__).resolve().parent


def evaluate():
    curves = {r.day: r for r in read_csv(ROOT / "data/2024.csv")}
    output = []
    with (ROOT / "data/buybacks-2024.csv").open() as source:
        for record in csv.DictReader(source):
            operation, settlement, maturity = (date.fromisoformat(record[k])
                                               for k in ("operation", "settlement", "maturity"))
            observed = float(record["clean_price"])
            for method in METHODS:
                curve = Curve(curves[operation].par_percent, method)
                price = bond(curve, settlement, maturity, float(record["coupon_percent"]),
                             curve_date=operation)
                error = price["clean"] - observed
                output.append(dict(**record, method=method, model_clean=price["clean"],
                                   error_per_100=error, dv01=price["dv01"],
                                   error_over_dv01_bp=error/price["dv01"]))
    return output


def main():
    rows = evaluate()
    with (ROOT / "figures/buyback-prices.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    from charts import COLORS, LABEL, plt, style
    fig, ax = plt.subplots(figsize=(8, 4.6), layout="constrained")
    days = sorted({r["operation"] for r in rows})
    for j, method in enumerate(METHODS):
        for i, day in enumerate(days):
            group = [r for r in rows if r["operation"] == day and r["method"] == method]
            offset = (j - .5) * .28
            xs = [i + offset + .16*(k/(len(group)-1) - .5) if len(group) > 1
                  else i + offset for k in range(len(group))]
            ax.scatter(xs, [r["error_per_100"] for r in group], s=21, alpha=.8,
                       marker=("o", "D")[j], color=COLORS[j], label=LABEL[method] if i==0 else None)
    ax.axhline(0, color="gray", lw=.8)
    ax.set_xticks(range(len(days)), days)
    ax.set(xlabel="Treasury buyback operation date", ylabel="Model minus execution ($ per $100 face)")
    ax.set_title("Clean price errors on accepted buyback offers", loc="left", weight="bold")
    style(ax)
    ax.legend(frameon=False)
    fig.savefig(ROOT / "figures/buyback-prices.png", dpi=180)
    plt.close(fig)
    print("method             operation     n      MAE     RMSE     bias    maxAbs")
    for method in METHODS:
        for day in sorted({r["operation"] for r in rows}) + ["all"]:
            errors = [r["error_per_100"] for r in rows if r["method"] == method
                      and day in ("all", r["operation"])]
            print(f"{method:18} {day:10} {len(errors):4} {mean(map(abs, errors)):8.4f}"
                  f" {sqrt(mean(e*e for e in errors)):8.4f} {mean(errors):8.4f}"
                  f" {max(map(abs, errors)):8.4f}")


if __name__ == "__main__":
    main()
