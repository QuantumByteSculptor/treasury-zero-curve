"""Compare complete live annual Treasury feeds with the frozen CSV sample."""
from datetime import date
from pathlib import Path

from treasury_data import load_rates, read_csv

ROOT = Path(__file__).resolve().parent


def compare(year):
    live = {r.day: r for r in load_rates(date(year, 1, 1), date(year, 12, 31))}
    frozen = {r.day: r for r in read_csv(ROOT / f"data/{year}.csv")}
    if live.keys() != frozen.keys():
        raise ValueError(f"{year}: differing dates: {sorted(live.keys() ^ frozen.keys())}")
    for day, row in frozen.items():
        for months, quote in row.par_percent.items():
            value = live[day].par_percent[months]
            if value != quote:
                raise ValueError(f"{day} {months} months: live={value}, frozen={quote}")
    rates = sum(q is not None for r in live.values() for q in r.par_percent.values())
    print(f"{year}: {len(live)} dates, {rates} quotes and all missing pillars match.")


if __name__ == "__main__":
    for year in (2023, 2024):
        compare(year)
