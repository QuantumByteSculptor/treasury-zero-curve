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
    t1 = frac/2
    def pv(bump):
        return (2*c.discount(t1)*exp(-bump*t1)
                + 102*c.discount(t1+.5)*exp(-bump*(t1+.5)))
    assert quote["dirty"] == pytest.approx(pv(0))
    assert quote["dv01"] == pytest.approx((pv(-.0001)-pv(.0001))/2)
    assert quote["dirty"] - quote["clean"] == pytest.approx(2*(1-frac))
