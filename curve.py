"""Semiannual par bootstrap, with year fractions on a coupon-period clock."""
from bisect import bisect_left
from calendar import monthrange
from datetime import date
from math import exp, isfinite, log

METHODS = ("log_discount", "linear_zero")


def payments(t):
    """Synthetic par instrument. Short pillars use a single simple-interest payment."""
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
            if t <= 0 or not isfinite(rate):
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
        known = 0.0
        pending = []
        for u, accrual in payments(t):
            cash = rate * accrual + (u == t)
            if u <= prev:
                known += cash * self.discount(u)
            else:
                a, b = self._weight(u, prev, t)
                pending.append((cash * exp(a * base), b))

        def residual(value):
            return known + sum(c * exp(b * value) for c, b in pending) - 1

        if len(pending) == 1 and pending[0][0] > 0 and known < 1:
            root = log((1 - known) / pending[0][0])
        else:
            lo, hi = -32., 32.
            if residual(lo) * residual(hi) > 0:
                raise ValueError(f"Cannot bracket the discount factor at {t} years")
            for _ in range(53):
                mid = (lo + hi) / 2
                if residual(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            root = (lo + hi) / 2
        if abs(residual(root)) > 1e-10:
            raise ValueError(f"Calibration failed at {t} years")
        self.times.append(t)
        self.logs.append(root)

    def discount(self, t):
        if not 0 <= t <= self.times[-1]:
            raise ValueError(f"Maturity {t} outside curve support [0, {self.times[-1]}]")
        if t == 0:
            return 1.
        i = bisect_left(self.times, t)
        a, b = self._weight(t, self.times[i-1], self.times[i])
        return exp(a * self.logs[i-1] + b * self.logs[i])

    def zero_percent(self, t):
        if t <= 0:
            raise ValueError("A zero rate requires positive maturity")
        return -100 * log(self.discount(t)) / t

    def par_percent(self, t):
        annuity = sum(a * self.discount(u) for u, a in payments(t))
        return 100 * (1 - self.discount(t)) / annuity

    def negative_forward_intervals(self):
        intervals = []
        for i in range(1, len(self.times)):
            l, r = self.times[i-1:i+1]
            x, y = self.logs[i-1:i+1]
            minimum = (x - y) / (r - l)
            if self.method == "linear_zero" and l:
                zl, zr = -x/l, -y/r
                slope = (zr - zl) / (r - l)
                minimum = min(zl + l*slope, zr + r*slope)
            if minimum < -1e-12:
                intervals.append((l, r, minimum))
        return intervals


def bond(curve, settlement: date, maturity: date, coupon_percent: float):
    """Clean and dirty price, accrued interest and parallel zero DV01 per 100 face."""
    if maturity <= settlement or not isfinite(coupon_percent) or coupon_percent < 0:
        raise ValueError("Expected a future maturity and finite nonnegative coupon")
    future = []
    end_of_month = maturity.day == monthrange(maturity.year, maturity.month)[1]
    month_index = maturity.year * 12 + maturity.month - 1
    while True:
        year, month = divmod(month_index, 12)
        last = monthrange(year, month + 1)[1]
        d = date(year, month + 1, last if end_of_month else min(last, maturity.day))
        if d <= settlement:
            break
        future.append(d)
        month_index -= 6
    fraction = (future[-1] - settlement).days / (future[-1] - d).days
    coupon = coupon_percent / 2
    accrued = coupon * (1 - fraction)
    dirty = dv01 = 0.
    for i in range(len(future)):
        t = (i + fraction) / 2
        pv = (coupon + 100 * (i == len(future) - 1)) * curve.discount(t)
        dirty += pv
        dv01 += pv * (exp(0.0001*t) - exp(-0.0001*t)) / 2
    return dict(dirty=dirty, clean=dirty-accrued, accrued=accrued, dv01=dv01)
