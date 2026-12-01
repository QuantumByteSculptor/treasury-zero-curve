"""Semiannual par bootstrap, with year fractions on a coupon-period clock."""
from bisect import bisect_left
from calendar import monthrange
from datetime import date
from math import exp, expm1, isfinite, log1p, sinh

METHODS = ("log_discount", "linear_zero")


def payments(t):
    """Synthetic par instrument. Short pillars use a single simple-interest payment."""
    if not isfinite(t) or t <= 0:
        raise ValueError("Maturity must be positive and finite")
    if t <= 0.5:
        return [(t, t)]
    if 2 * t != int(2 * t):
        raise ValueError("Coupon par instruments require whole half-years")
    return [(i / 2, 0.5) for i in range(1, int(2 * t) + 1)]


class Curve:
    def __init__(self, par_percent, method="log_discount"):
        if method not in METHODS:
            raise ValueError(f"Unknown interpolation method {method}")
        self.method = method
        self.times = [0.0]
        self.logs = [0.0]
        for months, percent in sorted(par_percent.items()):
            if percent is None:
                continue
            t, rate = months / 12, percent / 100
            if not isfinite(t) or t <= 0 or not isfinite(rate):
                raise ValueError(f"Invalid pillar at {months} months")
            self._fit(t, rate)
        if len(self.times) < 2:
            raise ValueError("No available pillars")

    def _weight(self, t, left, right):
        w = (t - left) / (right - left)
        if self.method == "linear_zero" and left:
            return (1 - w) * t / left, w * t / right
        return 1 - w, w

    def _fit(self, t, rate):
        prev, base = self.times[-1], self.logs[-1]
        schedule = payments(t)
        known = 0.0
        pending = []
        for u, accrual in schedule[:-1]:
            if u <= prev:
                known += rate * accrual * self.discount(u)
            else:
                a, b = self._weight(u, prev, t)
                pending.append((rate * accrual * exp(a * base), b))
        terminal_coupon = rate * schedule[-1][1]
        if terminal_coupon <= -1:
            raise ValueError(f"Nonpositive final cash flow at {t} years")
        log_final_cash = log1p(terminal_coupon)

        def residual(value):
            return expm1(log_final_cash + value) + known + sum(
                c * exp(b * value) for c, b in pending)

        if not pending and known < 1:
            root = log1p(-known) - log_final_cash
        else:
            lo, hi = -32., 32.
            if residual(lo) > 0 or residual(hi) < 0:
                raise ValueError(f"Cannot bracket the discount factor at {t} years")
            for _ in range(120):
                mid = (lo + hi) / 2
                if mid == lo or mid == hi:
                    break
                if residual(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            root = (lo + hi) / 2
        if abs(residual(root)) > 1e-10:
            raise ValueError(f"Calibration failed at {t} years")
        self.times.append(t)
        self.logs.append(root)

    def log_discount(self, t):
        if not 0 <= t <= self.times[-1]:
            raise ValueError(f"Maturity {t} outside curve support [0, {self.times[-1]}]")
        if t == 0:
            return 0.
        i = bisect_left(self.times, t)
        a, b = self._weight(t, self.times[i-1], self.times[i])
        return a * self.logs[i-1] + b * self.logs[i]

    def discount(self, t):
        return exp(self.log_discount(t))

    def zero_percent(self, t):
        if t <= 0:
            raise ValueError("A zero rate requires positive maturity")
        return -100 * self.log_discount(t) / t

    def par_percent(self, t):
        annuity = sum(a * self.discount(u) for u, a in payments(t))
        return -100 * expm1(self.log_discount(t)) / annuity

    def forward_segments(self):
        """One-sided instantaneous forwards at each segment boundary, in decimals."""
        for i in range(1, len(self.times)):
            left, right = self.times[i-1:i+1]
            x, y = self.logs[i-1:i+1]
            if self.method == "linear_zero" and left:
                zl, zr = -x / left, -y / right
                slope = (zr - zl) / (right - left)
                yield left, right, zl + left*slope, zr + right*slope
            else:
                forward = (x - y) / (right - left)
                yield left, right, forward, forward

    def negative_forward_intervals(self):
        return [(l, r, min(f, g)) for l, r, f, g in self.forward_segments()
                if min(f, g) < -1e-12]


def roll_months(anchor, months):
    """Preserve month-end or the original day, clipping short months."""
    y, m = divmod(anchor.year * 12 + anchor.month - 1 + months, 12)
    last = monthrange(y, m + 1)[1]
    month_end = anchor.day == monthrange(anchor.year, anchor.month)[1]
    return date(y, m + 1, last if month_end else min(anchor.day, last))


def curve_time(settlement, payment):
    """Valuation-anchored calendar months with actual-day interpolation within a month."""
    if payment < settlement:
        raise ValueError("Payment precedes settlement")
    months = (payment.year - settlement.year)*12 + payment.month - settlement.month
    left = roll_months(settlement, months)
    if payment < left:
        months -= 1
        left = roll_months(settlement, months)
    if payment == left:
        return months / 12
    right = roll_months(settlement, months + 1)
    return (months + (payment-left).days / (right-left).days) / 12


def bond(curve, settlement: date, maturity: date, coupon_percent: float, *, curve_date=None):
    """Clean and dirty price, accrued interest and parallel zero DV01 per 100 face."""
    if maturity <= settlement or not isfinite(coupon_percent) or coupon_percent < 0:
        raise ValueError("Expected a future maturity and finite nonnegative coupon")
    anchor = curve_date or settlement
    settle_time = curve_time(anchor, settlement)
    settle_discount = curve.discount(settle_time)
    future = []
    d = maturity
    while d > settlement:
        future.append(d)
        d = roll_months(maturity, -6 * len(future))
    fraction = (future[-1] - settlement).days / (future[-1] - d).days
    coupon = coupon_percent / 2
    accrued = coupon * (1 - fraction)
    dirty = dv01 = 0.
    for payment in future:
        t = curve_time(anchor, payment)
        pv = (coupon + 100 * (payment == maturity)) * curve.discount(t) / settle_discount
        dirty += pv
        dv01 += pv * sinh(0.0001*(t - settle_time))
    return dict(dirty=dirty, clean=dirty-accrued, accrued=accrued, dv01=dv01)
