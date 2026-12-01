from datetime import date
from math import exp
from pathlib import Path

import pytest

from curve import Curve, METHODS, bond
from treasury_data import load_rates, read_csv

DATA = Path(__file__).resolve().parents[1] / "data"


def test_published_year_end_cross_checks():
    # Nominal Treasury monthly tables, December 2023 and December 2024.
    for year, day, expected in [
        (2023, 29, [5.60,5.59,5.40,5.41,5.26,4.79,4.23,4.01,3.84,3.88,3.88,4.20,4.03]),
        (2024, 31, [4.40,4.39,4.37,4.32,4.24,4.16,4.25,4.27,4.38,4.48,4.58,4.86,4.78]),
    ]:
        rows = read_csv(DATA / f"{year}.csv")
        assert len(rows) == 250
        row, = load_rates(date(year, 12, day), csv_path=DATA / f"{year}.csv")
        assert row.missing_months == (1.5,)
        assert [q for m,q in sorted(row.par_percent.items()) if q is not None] == expected


@pytest.mark.parametrize("method", METHODS)
def test_all_published_instruments_price_at_par(method):
    for year in (2023, 2024):
        for row in read_csv(DATA / f"{year}.csv"):
            c = Curve(row.par_percent, method)
            for months, coupon in row.par_percent.items():
                if coupon is None:
                    continue
                years = months / 12
                if years <= .5:
                    price = (100 + years*coupon) * c.discount(years)
                else:
                    price = 100*c.discount(years) + coupon/2 * sum(
                        c.discount(k/2) for k in range(1, int(2*years)+1))
                assert price == pytest.approx(100, abs=1e-9, rel=0)


@pytest.mark.parametrize("method", METHODS)
def test_negative_forward_reported(method):
    curve = Curve({6: 5., 12: 1.}, method)
    assert curve.negative_forward_intervals()[0][:2] == (.5, 1.)
    with pytest.raises(ValueError):
        curve.discount(1.01)


def test_forward_turn_inside_segment():
    # Discount factors decrease at knots, but the linear-zero forward turns negative.
    curve = Curve({6: 6., 12: 3.2}, "linear_zero")
    assert curve.discount(1) < curve.discount(.5)
    assert curve.negative_forward_intervals()[0][:2] == (.5, 1.)


def test_month_end_bond_and_dv01():
    c = Curve({6: 4., 12: 4.}, "log_discount")
    quote = bond(c, date(2024, 2, 29), date(2025, 2, 28), 4.)
    assert quote["clean"] == pytest.approx(100)
    assert quote["accrued"] == 0
    quote = bond(c, date(2024, 4, 30), date(2025, 2, 28), 4.)
    frac = (date(2024,8,31)-date(2024,4,30)).days / 184
    t1 = 4/12  # April 30 to August 31 spans four settlement-anchored months.
    def pv(bump):
        return (2*c.discount(t1)*exp(-bump*t1)
                + 102*c.discount(t1+.5)*exp(-bump*(t1+.5)))
    assert quote["dirty"] == pytest.approx(pv(0))
    assert quote["dv01"] == pytest.approx((pv(-.0001)-pv(.0001))/2)
    assert quote["dirty"] - quote["clean"] == pytest.approx(2*(1-frac))


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("continuous_rate", [-.01, 0., 1e-18, .045])
def test_flat_curve_recovers_independent_off_grid_prices(method, continuous_rate):
    from math import expm1
    # Analytic bond prices from a known discount function, without using Curve.
    quotes = {m: 100*expm1(continuous_rate*m/12)/(m/12) if m <= 6 else
              200*expm1(continuous_rate/2) for m in (1, 3, 6, 12, 24, 84, 360)}
    curve = Curve(quotes, method)
    for t in (1/12, .17, .87, 2.67, 19.125, 30):
        assert curve.zero_percent(t) == pytest.approx(100*continuous_rate, abs=1e-26, rel=2e-14)
        assert curve.discount(t) == pytest.approx(exp(-continuous_rate*t), abs=3e-14, rel=0)
    # The short end remains observable even when exp(log D) rounds to one.
    assert curve.zero_percent(1/12) == pytest.approx(100*continuous_rate, abs=1e-28, rel=1e-14)
    assert curve.par_percent(1/12) == pytest.approx(quotes[1], abs=1e-28, rel=1e-14)


def test_date_clock_is_independent_of_coupon_schedule():
    from curve import curve_time
    settle = date(2024, 1, 31)
    curve = Curve({6: 4., 12: 4., 24: 4.})
    assert curve_time(settle, date(2024, 2, 29)) == 1/12
    assert curve_time(settle, date(2024, 3, 15)) == pytest.approx((1 + 15/31)/12)
    # Strip the final cash flow from a two-payment bond using a zero-coupon bond.
    # The remaining coupon must match a standalone claim on the same payment date.
    last, first = date(2025, 2, 28), date(2024, 8, 31)
    # A February 2025 maturity also pays in February 2024; settle after that date.
    settle = date(2024, 4, 17)
    price = bond(curve, settle, last, 4.)["dirty"]
    strip = bond(curve, settle, last, 0.)["dirty"]
    assert price - 1.02*strip == pytest.approx(.02*bond(curve, settle, first, 0.)["dirty"])
