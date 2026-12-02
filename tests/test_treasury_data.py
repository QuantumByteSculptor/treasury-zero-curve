from datetime import date

import pytest

import treasury_data as td


def feed(*entries):
    return ("""<feed xmlns="http://www.w3.org/2005/Atom"
        xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices"
        xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">"""
        + "".join(entries) + "</feed>").encode()


def entry(day, fields):
    return (f"<entry><content><m:properties><d:NEW_DATE>{day}T00:00:00</d:NEW_DATE>"
            f"{fields}</m:properties></content></entry>")


def test_inclusive_range_and_missing_pillars(monkeypatch):
    fetched = []
    def fetch(year):
        fetched.append(year)
        if year == 2024:
            return feed(entry("2024-12-31", "<d:BC_10YEAR>4.38</d:BC_10YEAR>"),
                        entry("2024-12-30", "<d:BC_10YEAR>4.55</d:BC_10YEAR>"))
        return feed(entry("2025-01-02", '<d:BC_30YEAR m:null="true"/>'
                          '<d:BC_3MONTH>0.00</d:BC_3MONTH>'))
    monkeypatch.setattr(td, "fetch_year", fetch)
    a, b = td.load_rates(date(2024, 12, 31), date(2025, 1, 2))
    assert fetched == [2024, 2025]
    assert (a.day, b.day) == (date(2024, 12, 31), date(2025, 1, 2))
    assert a.par_percent[120] == 4.38
    assert 1.5 in a.missing_months and 360 in b.missing_months
    assert b.par_percent[3] == 0
    assert td.load_rates(date(2025, 1, 1)) == []
    assert td.load_rates(b.day) == [b]


@pytest.mark.parametrize("fields", ["<d:BC_1MONTH>NaN</d:BC_1MONTH>",
                                    "<d:BC_8YEAR>3</d:BC_8YEAR>", ""])
def test_invalid_observation(fields):
    with pytest.raises(ValueError):
        td.parse_year(feed(entry("1990-01-02", fields)), 1990)


def test_fractional_month():
    row, = td.parse_year(feed(entry("2025-02-18", "<d:BC_1_5MONTH>4.3</d:BC_1_5MONTH>")), 2025)
    assert row.par_percent[1.5] == 4.3


def test_historical_csv_with_unavailable_pillars(tmp_path):
    # First Treasury observation, as shown in the official nominal par table.
    csv = tmp_path / "historical.csv"
    csv.write_text("Date,3 Mo,6 Mo,1 Yr,2 Yr,3 Yr,5 Yr,7 Yr,10 Yr,20 Yr,30 Yr\n"
                   "01/02/1990,7.83,7.89,7.81,7.87,7.90,7.87,7.98,7.94,N/A,8.00\n")
    row, = td.load_rates(date(1990, 1, 2), csv_path=csv)
    assert row.missing_months == (1, 1.5, 2, 4, 240)
    assert row.par_percent[120] == 7.94


def test_frozen_sample_against_published_treasury_tables():
    from pathlib import Path

    tests = Path(__file__).resolve().parent
    tables = td.read_csv(tests / "fixtures" / "treasury_table_checks.csv")
    sample = {row.day: row for year in (2023, 2024)
              for row in td.read_csv(tests.parent / "data" / f"{year}.csv")}
    assert len(tables) == 23
    for reference in tables:
        assert sample[reference.day] == reference


def test_grouped_archive_loaded_once_and_display_only_date_omitted(monkeypatch):
    fetched = []
    def fetch(year):
        fetched.append(year)
        return feed(entry("2010-10-11", "<d:Id>3458</d:Id><d:BC_30YEARDISPLAY>0.00</d:BC_30YEARDISPLAY>"),
                    entry("2010-12-31", "<d:BC_3MONTH>0.00</d:BC_3MONTH>"),
                    entry("2011-01-03", "<d:BC_3MONTH>0.12</d:BC_3MONTH>"))
    monkeypatch.setattr(td, "fetch_year", fetch)
    a, b = td.load_rates(date(2010, 10, 11), date(2011, 1, 3))
    assert fetched == [2010]
    assert (a.day, a.par_percent[3]) == (date(2010, 12, 31), 0)
    assert b.day == date(2011, 1, 3)


@pytest.mark.parametrize("header,valid", [("1.5 Month", True), ("1.5 Mo,1.5 Month", False)])
def test_fractional_month_csv_alias(tmp_path, header, valid):
    path = tmp_path / "rates.csv"
    path.write_text(f"Date,{header}\n02/18/2025,4.2" + ("\n" if valid else ",4.3\n"))
    if valid:
        assert td.read_csv(path)[0].par_percent[1.5] == 4.2
    else:
        with pytest.raises(ValueError, match="Unexpected Treasury CSV columns"):
            td.read_csv(path)


def test_current_month_uses_feed_and_overrides_archive(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 4)

    monkeypatch.setattr(td, "date", FixedDate)
    calls = []

    def download(url, timeout):
        from io import BytesIO

        calls.append(url)
        if url == td.CURRENT_MONTH_XML:
            return BytesIO(feed(entry("2026-12-01", "<d:BC_1MONTH>3.9</d:BC_1MONTH>"),
                                entry("2026-12-02", "<d:BC_1MONTH>4.0</d:BC_1MONTH>")))
        assert url == f"{td.ARCHIVES}/par-yield-curve-rates-2026.xml"
        return BytesIO(feed(entry("2026-11-30", "<d:BC_1MONTH>3.7</d:BC_1MONTH>"),
                            entry("2026-12-01", "<d:BC_1MONTH>3.8</d:BC_1MONTH>")))

    monkeypatch.setattr(td, "urlopen", download)
    row, = td.load_rates(date(2026, 12, 2))
    assert row.par_percent[1] == 4.0
    assert calls == [td.CURRENT_MONTH_XML]
    rows = td.load_rates(date(2026, 11, 30), date(2026, 12, 2))
    assert [r.par_percent[1] for r in rows] == [3.7, 3.9, 4.0]
    assert calls[-2:] == [f"{td.ARCHIVES}/par-yield-curve-rates-2026.xml", td.CURRENT_MONTH_XML]


def test_empty_quotes_are_omitted_but_zero_is_observed(tmp_path):
    body = feed(entry("2024-01-01", '<d:BC_1MONTH m:null="true"/>'),
                entry("2024-01-02", "<d:BC_1MONTH>0</d:BC_1MONTH>"))
    path = tmp_path / "rates.csv"
    path.write_text("Date,1 Mo,3 Mo\n01/01/2024,N/A,\n01/02/2024,0,\n")
    xml_rows = td.parse_year(body, 2024)
    assert xml_rows == td.read_csv(path)
    row, = xml_rows
    assert row.day == date(2024, 1, 2) and row.par_percent[1] == 0
    assert td.load_rates(date(2024, 1, 1), csv_path=path) == []
