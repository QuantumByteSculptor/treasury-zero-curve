import gzip
from collections import defaultdict
from datetime import date
from hashlib import sha1
from io import BytesIO

from urllib.error import HTTPError

import pytest

import treasury_data
from curve import Curve, bond, curve_time
from market_prices import ROOT, evaluate
from verify_xml import compare


@pytest.mark.parametrize("year,blob", [(2023, "875d89325a09af0eadedb3079396a5e051f15208"),
                                      (2024, "eb68ebfb0e96c2cc40efca066374d5c758659943")])
def test_archived_http_body_matches_every_quote(monkeypatch, year, blob):
    body = gzip.decompress((ROOT / f"tests/fixtures/treasury-{year}.xml.gz").read_bytes())
    assert sha1(f"blob {len(body)}\0".encode() + body).hexdigest() == blob
    def replay(url, timeout):
        if year == 2024 and "/xml?" in url:
            raise HTTPError(url, 404, "Not Found", None, None)
        route = "xml" if year == 2023 else "xmlview"
        assert url == (f"{treasury_data.BASE}/{route}?data=daily_treasury_yield_curve"
                       f"&field_tdr_date_value={year}")
        return BytesIO(body)
    monkeypatch.setattr(treasury_data, "urlopen", replay)
    compare(year)


def test_buyback_totals_from_official_releases():
    totals = defaultdict(list)
    for r in evaluate():
        if r["method"] == "linear_zero":
            totals[r["operation"]].append((r["cusip"], int(r["accepted_par"])))
    assert {d: (len(dict(v)), sum(a for _, a in v)) for d, v in totals.items()} == {
        "2024-09-10": (5, 449_000_000), "2024-11-13": (5, 4_000_000_000),
        "2024-11-20": (14, 2_000_000_000), "2024-12-04": (20, 7_500_000_000)}


def test_forward_settlement_coupon_on_settlement_excluded():
    anchor, settle, maturity = date(2024, 5, 14), date(2024, 5, 15), date(2024, 11, 15)
    c = Curve({6: 4.5, 12: 4.25})
    quote = bond(c, settle, maturity, 4., curve_date=anchor)
    expected = 102 * c.discount(curve_time(anchor, maturity)) / c.discount(curve_time(anchor, settle))
    assert quote["clean"] == pytest.approx(expected)
    assert quote["accrued"] == 0
