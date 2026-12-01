"""Inspect a Treasury curve or price a nominal fixed-coupon security."""
import argparse
from datetime import date
import json

from curve import Curve, METHODS, bond
from treasury_data import load_rates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date", type=date.fromisoformat)
    parser.add_argument("--csv", help="Local Treasury CSV, e.g. data/2023.csv")
    parser.add_argument("--years", type=float, help="Query maturity in years")
    parser.add_argument("--method", choices=METHODS, default=METHODS[0])
    parser.add_argument("--bond", type=date.fromisoformat, metavar="MATURITY")
    parser.add_argument("--coupon", type=float, metavar="PERCENT")
    parser.add_argument("--plot", metavar="PATH", help="Save a comparison chart (PNG, PDF or SVG)")
    args = parser.parse_args()
    if (args.bond is None) != (args.coupon is None):
        parser.error("--bond and --coupon must be supplied together")
    rows = load_rates(args.date, csv_path=args.csv)
    row = next((r for r in rows if r.day == args.date), None)
    if row is None:
        parser.error(f"No published observation for {args.date}")
    curve = Curve(row.par_percent, args.method)
    result = dict(date=str(row.day), method=args.method, missing_months=row.missing_months,
                  negative_forward_intervals=curve.negative_forward_intervals())
    if args.years is None:
        result["pillars"] = [dict(years=t, discount=curve.discount(t),
                                  zero_percent=curve.zero_percent(t)) for t in curve.times[1:]]
    else:
        result.update(years=args.years, discount=curve.discount(args.years),
                      zero_percent=curve.zero_percent(args.years))
    if args.bond:
        result["bond"] = bond(curve, row.day, args.bond, args.coupon)
    if args.plot:
        from charts import plot_curves
        figure = plot_curves(row)
        figure.savefig(args.plot, dpi=180)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
