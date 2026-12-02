"""Load nominal US Treasury par yields. Maturities are months, yields are percent."""
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from urllib.request import urlopen
import xml.etree.ElementTree as ET

RATES_URL = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"
ARCHIVES = f"{RATES_URL}/daily-treasury-rate-archives"
CURRENT_MONTH_XML = f"{RATES_URL}/current-month/par-yield-curve/xml/current-month.xml"
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
    "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
}
FIELDS = {
    **{f"BC_{m}MONTH": m for m in (1, 2, 3, 4, 6)},
    "BC_1_5MONTH": 1.5,
    **{f"BC_{y}YEAR": 12 * y for y in (1, 2, 3, 5, 7, 10, 20, 30)},
}


@dataclass
class Observation:
    day: date
    par_percent: dict[float, float | None]

    @property
    def missing_months(self) -> tuple[float, ...]:
        return tuple(sorted(m for m, rate in self.par_percent.items() if rate is None))


def parse_year(body: bytes, year: int) -> list[Observation]:
    return _parse_archive(body, year, year)


def _parse_archive(body: bytes, first_year: int, last_year: int) -> list[Observation]:
    root = ET.fromstring(body)
    if root.tag != f"{{{NS['a']}}}feed":
        raise ValueError("Expected an Atom feed")
    observations = {}
    seen_dates = set()
    for entry in root.findall("a:entry", NS):
        props = entry.find("a:content/m:properties", NS)
        if props is None:
            raise ValueError("Missing OData properties")
        day = datetime.fromisoformat(props.findtext("d:NEW_DATE", "", NS)).date()
        if not first_year <= day.year <= last_year or day in seen_dates:
            raise ValueError(f"Unexpected or duplicate observation date {day}")
        seen_dates.add(day)
        rates = dict.fromkeys(FIELDS.values())
        seen = set()
        for element in props:
            field = element.tag.removeprefix(f"{{{NS['d']}}}")
            if field not in FIELDS:
                if field.startswith("BC_") and field not in {"BC_30YEARDISPLAY"}:
                    raise ValueError(f"Unrecognized Treasury field {field} on {day}")
                continue
            if field in seen:
                raise ValueError(f"Duplicate {field} on {day}")
            seen.add(field)
            raw = (element.text or "").strip()
            if element.get(f"{{{NS['m']}}}null") == "true" or raw in {"", "N/A"}:
                continue
            value = float(raw)
            if not isfinite(value):
                raise ValueError(f"Invalid {field} on {day}: {raw}")
            rates[FIELDS[field]] = value
        if not seen:
            # The 2010 archive includes a non-quotation row with display metadata only.
            metadata = {f"{{{NS['d']}}}{tag}" for tag in ("Id", "NEW_DATE", "BC_30YEARDISPLAY")}
            if (props.findtext("d:BC_30YEARDISPLAY", None, NS) == "0.00"
                    and all(el.tag in metadata for el in props)):
                continue
            raise ValueError(f"No recognized Treasury pillars on {day}")
        if any(rate is not None for rate in rates.values()):
            observations[day] = Observation(day, rates)
    return [observations[d] for d in sorted(observations)]


def archive_period(year: int) -> tuple[int, int]:
    if year < 1990:
        raise ValueError("Treasury par yield history starts in 1990")
    if year <= 2023:
        first = year // 10 * 10
        return first, min(first + 9, 2023)
    return year, year


def fetch_year(year: int) -> bytes:
    """Fetch the official XML archive containing the supplied year."""
    first, last = archive_period(year)
    period = str(first) if first == last else f"{first}-{last}"
    url = f"{ARCHIVES}/par-yield-curve-rates-{period}.xml"
    with urlopen(url, timeout=30) as response:
        return response.read()


def load_rates(start: date, end: date | None = None, *, csv_path=None) -> list[Observation]:
    """Return observed dates in the inclusive interval, in ascending order."""
    end = start if end is None else end
    if end < start:
        raise ValueError("End date precedes start date")
    if start.year < 1990:
        raise ValueError("Treasury par yield history starts in 1990")
    if csv_path is not None:
        return [r for r in read_csv(csv_path) if start <= r.day <= end]
    today = date.today()
    month_start = today.replace(day=1)
    result = {}
    year = start.year
    while year <= min(end.year, today.year):
        first, last = archive_period(year)
        if year == today.year and start >= month_start:
            break
        rows = _parse_archive(fetch_year(year), first, last)
        observed = {r.day.year for r in rows}
        for required in range(year, min(last, end.year, today.year - 1) + 1):
            if required not in observed:
                raise ValueError(f"No records for {required} in Treasury archive {first}-{last}")
        year = last + 1
        result.update((row.day, row) for row in rows if start <= row.day <= end)
    if start <= today and end >= month_start:
        with urlopen(CURRENT_MONTH_XML, timeout=30) as response:
            # At the start of January the latest published month may still be December.
            rows = _parse_archive(response.read(), today.year - 1, today.year)
        result.update((row.day, row) for row in rows if start <= row.day <= end)
    return [result[day] for day in sorted(result)]


def read_csv(path):
    """Read an official Treasury par-curve CSV export (including archived years)."""
    import csv

    labels = {f"{m:g} Mo" if m < 12 else f"{m // 12} Yr": m for m in FIELDS.values()}
    labels["1.5 Month"] = 1.5
    observations = {}
    seen_dates = set()
    with open(path, newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        header = reader.fieldnames or []
        if ("Date" not in header or not labels.keys() & set(header)
                or set(header) - labels.keys() - {"Date"} or len(header) != len(set(header))
                or {"1.5 Mo", "1.5 Month"} <= set(header)):
            raise ValueError(f"Unexpected Treasury CSV columns: {header}")
        for record in reader:
            if None in record or None in record.values():
                raise ValueError(f"Malformed CSV row at line {reader.line_num}")
            day = datetime.strptime(record["Date"], "%m/%d/%Y").date()
            if day in seen_dates:
                raise ValueError(f"Duplicate observation date {day}")
            seen_dates.add(day)
            rates = dict.fromkeys(FIELDS.values())
            for label in labels.keys() & record.keys():
                months = labels[label]
                raw = record[label].strip()
                if raw not in {"", "N/A"}:
                    rates[months] = float(raw)
                    if not isfinite(rates[months]):
                        raise ValueError(f"Invalid {label} on {day}")
            if any(rate is not None for rate in rates.values()):
                observations[day] = Observation(day, rates)
    return [observations[d] for d in sorted(observations)]
