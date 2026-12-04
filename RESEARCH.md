# US Treasury Zero Curve — Research and Reproducibility

[Project overview](README.md) · [Reproduce](#reproduce) · [Results](#results) · [Data and provenance](#data-and-provenance) · [Curve conventions](#curve-pricing-and-diagnostics)

How accurately can a bootstrap recover a published Treasury par yield when that maturity is withheld? Across 500 daily curves in 2023–2024, linear interpolation of continuously compounded zero rates recovered an interior par yield with **7.42 bp mean absolute error**. Log-linear interpolation of discount factors gave **8.00 bp**. Both methods repriced the synthetic instruments used for calibration to numerical precision.

![Published par yields and fitted zero yields for October 19, 2023, with the difference between methods in basis points](figures/curves.png)

Read the panels clockwise from the top left: published par and fitted zero yields, the present value of a dollar, instantaneous forwards and the zero-rate spread between methods. The logarithmic maturity axis gives bills room alongside long bonds. Forward segments are drawn separately so that jumps at calibration pillars remain visible. [Two-page research note](figures/research-note.pdf)

## Reproduce

From the repository root, the pricing CLI and both data loaders use only the Python standard library (3.11+). The frozen CSVs make these commands work offline.

```sh
python3 cli.py 2023-10-19 --csv data/2023.csv --years 4.25
python3 cli.py 2023-10-19 --csv data/2023.csv --method linear_zero --bond 2033-02-15 --coupon 3.5
```

Omit `--years` to print the fitted pillars. Omit `--csv` to request the Treasury XML archive. For tests, evaluation and graphics, install the pinned analysis environment with Python 3.14.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python evaluate.py
.venv/bin/python market_prices.py
.venv/bin/python cli.py 2024-12-31 --csv data/2024.csv --plot year-end.pdf
```

The evaluation writes the [individual predictions](figures/holdouts.csv), [flagged forward intervals](figures/violations.csv), and evaluation figures. Absolute error uses the recovered **par** yield. Comparing the omitted par quote directly to a fitted zero would mix two different rates.

## Results

| Interpolation | Held-out quotes | MAE (bp) | 95% interval for MAE | RMSE (bp) | Mean signed error (bp) | Full curves flagged |
|---|---:|---:|---:|---:|---:|---:|
| Log-linear discount | 5,500 | 8.00 | 7.23–8.73 | 10.84 | −3.32 | 0/500 (0%) |
| Linear zero | 5,500 | 7.42 | 6.72–8.16 | 10.07 | +1.22 | 0/500 (0%) |

On every observed day, remove each of the 11 interior quotes separately, recalibrate all subsequent knots, then predict the omitted instrument's par coupon. The 1-month and 30-year endpoints remain in the calibration to avoid extrapolation. Each day contributes equally. The signed error is predicted minus published. The 95% percentile intervals resample complete days in circular blocks of 20 consecutive observations, using 2,000 replicates and seed 2024. The block length is a modeling choice. The intervals describe uncertainty within this sample and are sensitive to serial dependence.

![Mean absolute error and pointwise 95% block-bootstrap intervals by withheld maturity](figures/holdout-errors.png)

The **paired** difference in daily MAE (linear zero minus log-linear discount) is −0.59 bp, with a 95% interval of −0.81 to −0.35 bp. Each bootstrap draw uses identical dates for both methods. At one year, the MAEs are 8.38 and 18.79 bp respectively. At twenty years they are 20.65 and 16.84 bp. The latter holdout leaves a twenty-year gap between the surviving ten- and thirty-year pillars. The per-tenor intervals are pointwise and use only observed quotes. The CSV includes their counts. [Error statistics by maturity](figures/tenor-errors.csv)

For short evaluation samples the block length is capped at half the number of dates (rounded down), with a minimum sample of two dates. A maturity observed on only one date has a point estimate and no interval. The published 500-date analysis uses the full 20-day blocks.

### Sensitivity to the benchmark and maturity mix

| Held-out targets | Log-linear discount | Linear zero | Direct linear par |
|---|---:|---:|---:|
| All 11 interior maturities | 8.00 | 7.42 | 7.50 |
| Excluding the 1-year target | 6.93 | 7.32 | 7.40 |
| Targets of 2 years and longer | 7.93 | 9.43 | 9.60 |

Values are daily-weighted MAE in bp. Direct linear par joins the nearest surviving par quotes in maturity space and supplies a yield-recovery benchmark. The mean paired difference between linear zero and this baseline is −0.080 bp (95% interval −0.122 to −0.037), below the 1 bp reporting increment of an individual quote. The ordering between bootstraps reverses when the 1-year error is excluded from scoring. The 1-year quote remains available when other maturities are withheld. The paired interval favors linear zero for the complete maturity set across block lengths of 5, 10, 20, 40 and 60 observations. [Machine-readable results](figures/robustness.json)

The maximum absolute in-sample par repricing error was below 3 × 10⁻¹³ bp for both methods. This checks the calibration equations. Treasury has already smoothed the target curve, so holdout accuracy describes recovery of that published shape. The separate execution benchmark below uses security-level prices and settlement dates.

## Executed Treasury buyback prices

Four 2024 operations provide 44 security-operation observations. Each price is the volume-weighted average accepted **clean** price for one CUSIP in one operation, rounded to three decimals. The files include every accepted nominal security in these four releases. The per-operation counts and accepted par amounts reconcile to Treasury's published totals. [September 10 results](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2024/BBR_20240910174000.pdf) · [November 13 results](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2024/BBR_20241113184000.pdf) · [November 20 results](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2024/BBR_20241120184000.pdf) · [December 4 results](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2024/BBR_20241204184000.pdf) · [Treasury clean-price definition](https://www.treasurydirect.gov/files/laws-and-regulations/buyback-rules/bb-reg-gsr-buyback.pdf)

Fit each method to the operation day's CMT curve and apply it to the security's actual coupon, maturity and reported settlement date. A cash flow at T after settlement S receives the forward discount factor D(T)/D(S), with both times measured from the operation date. Subtract accrued interest at settlement to obtain the comparable clean price. Aggregate errors give each CUSIP-operation equal weight. Positive error means the model priced the bond higher than Treasury paid.

| Interpolation | MAE | RMSE | Mean signed error | Largest absolute error |
|---|---:|---:|---:|---:|
| Log-linear discount | 0.3797 | 0.6375 | +0.3762 | 1.6266 |
| Linear zero | 0.3354 | 0.5676 | +0.3352 | 1.4876 |

All four metrics are dollars per $100 face. On November 20, both methods overpriced all 14 accepted long bonds, with MAEs of 1.0934 and 0.9702 respectively. On the other three dates, each method's operation-level MAE was below 0.051. These dates were selected to cover several maturity buckets. Operations differ in maturity, liquidity and timing. A daily par curve can reflect information arriving after the buyback. With only four operation dates, this comparison cannot isolate those effects or establish performance across the secondary market. [Input observations](data/buybacks-2024.csv) · [Prices and signed errors by CUSIP](figures/buyback-prices.csv)

The 20 November operation contributes 91.6% of the total absolute error for log-linear discount and 92.0% for linear zero. Excluding that operation, MAE falls to $0.047 and $0.039 per $100 face, respectively. These four operations provide case-level evidence. The operation-day Treasury CMT curve uses indicative bid-side quotations near 3:30 p.m. New York time, so the comparison can include intraday movements between the buyback and the CMT snapshot. [Treasury yield curve methodology](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/treasury-yield-curve-methodology)

![Model minus executed clean price for each accepted security, grouped by date](figures/buyback-prices.png)

## Data and provenance

The primary source is the US Treasury's nominal Daily Treasury Par Yield Curve. Rates are annual percentage points. The API accepts a date or an inclusive range, downloads each required XML archive once and returns published dates in order. For the current month the loader uses the live Treasury XML and gives it precedence on overlapping dates. Earlier months use the archive containing the requested dates. Rows with all quotes missing are omitted in both formats, and a published zero is retained. With a local file the same interface filters Treasury-format CSV records. The supported Treasury history begins in 1990. [Feed specification](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed) · [Official CSV archives](https://home.treasury.gov/interest-rates-data-csv-archive/)

```python
from datetime import date
from treasury_data import load_rates

observations = load_rates(date(2024, 1, 1), date(2024, 12, 31), csv_path="data/2024.csv")
row = observations[-1]
print(row.day, row.par_percent[120], row.missing_months)  # 2024-12-31 4.58 (1.5,)
```

Each row exposes all known pillars in months. Absent fields, XML nulls, blanks and N/A become None. A numeric zero stays zero. Unpublished dates produce no observation. The 1.5-month pillar began in February 2025, the four-month pillar in October 2022 and the two-month pillar in October 2018. Historical gaps can also occur inside a series. Treasury changed its own interpolation in December 2021. [Treasury series and methodology notes](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve)

The frozen sample contains 250 rows from each year and 13 quoted maturities per row. The 2023 file and 2024 observations through December 13 were retrieved from public copies of the Treasury exports. The final 11 dates of 2024 were recovered from Treasury's published table. Tests cross-check all 13 quotes on both year-end dates. The original mirror Git blob IDs are 3bc38c966d00e736289ab5ff03d7e3bbc2181e77 (2023) and 6ae25ddb6e4c28c2bbc5ec349df98f561e120841 (partial 2024). [2023 mirror](https://github.com/cassianoadaniel/Yield-Curve-Models/blob/main/daily-treasury-rates_2023.csv) · [2024 mirror](https://github.com/cassianoadaniel/Yield-Curve-Models/blob/main/daily-treasury-rates_2024.csv) · [Treasury December 2023](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202312&type=daily_treasury_yield_curve) · [Treasury December 2024](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202412&type=daily_treasury_yield_curve)

An additional transcription check matched all 299 published rates on 23 dates across four months, including the date plotted above. The test compares the frozen sample with a separate [fixture from the published tables](tests/fixtures/treasury_table_checks.csv). These are targeted spot checks. [March 2023](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202303&type=daily_treasury_yield_curve) · [October 2023](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202310&type=daily_treasury_yield_curve) · [August 2024](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202408&type=daily_treasury_yield_curve) · [September 2024](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value=202409&type=daily_treasury_yield_curve)

### If the live feed changes

The offline regression suite replays two complete archived annual XML response bodies through the normal loader. All 500 dates, 6,500 numeric quotes and 500 missing 1.5-month pillars match the local CSV sample. The compressed fixtures preserve the original bytes and the tests check their Git blob IDs. The independently retrieved files can share upstream Treasury data. [Pinned 2023 XML copy](https://github.com/HermanDp45/AlphaTransfer/blob/bb715c67233881f7697d16f23e6e87a6db4ae021/final_solution/data/raw/us_treasury_curve_2023.xml) · [Pinned 2024 XML copy](https://github.com/HermanDp45/AlphaTransfer/blob/bb715c67233881f7697d16f23e6e87a6db4ae021/final_solution/data/raw/us_treasury_curve_2024.xml)

Run `python3 verify_xml.py` for the network check, or dispatch **Verify live Treasury XML** in GitHub Actions. The Treasury website now serves static XML archives. Years 1990–2019 are grouped by decade, 2020–2023 share one file, and years from 2024 have individual files. On December 1, 2026 the connected runner downloaded the 2020–2023 and 2024 XML archives directly from Treasury and matched all 500 sample dates, 6,500 quotes and missing pillars. The historical archive contains a display-only record for October 11, 2010 with no published rate. The loader omits such records and preserves genuine quoted zeros. [Official 2020–2023 XML](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives/par-yield-curve-rates-2020-2023.xml) · [Official 2024 XML](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives/par-yield-curve-rates-2024.xml)

To use the primary-source alternative, download the official archive below and pass its filename as csv_path or --csv. [Treasury CSV, 1990–2024](https://home.treasury.gov/system/files/276/yield-curve-rates-1990-2024.csv)

FRED also distributes constant-maturity series such as DGS3MO, DGS2 and DGS10. For manual recovery, download each available series, align on publication date and retain dots or unavailable tenors as missing. Convert the result to the sample CSV layout and record the source and retrieval date. FRED maturity coverage can differ. [FRED ten-year constant maturity](https://fred.stlouisfed.org/series/DGS10)

## Curve, pricing and diagnostics

Start at D(0) = 1. For a short pillar with annual decimal coupon c and term T of six months or less, solve (1 + cT)D(T) = 1. For each longer pillar, solve D(T) + (c/2) Σ D(k/2) = 1, summing over all semiannual coupon dates through T. Intermediate cash flows depend on the interpolation rule, so each method solves its own knot values. For multi-payment segments the bootstrap brackets and bisects in log-discount space.

* **Log-linear discount** makes the instantaneous forward constant within each segment. For regularly spaced cash flows this gives particularly simple discount ratios.
* **Linear zero** interpolates z(T) = −log(D(T))/T. This gives continuously varying zero yields and an affine instantaneous forward inside each segment. It can produce a negative local forward even when discount factors decrease at every knot.

Both methods use a constant zero rate between time zero and the shortest available pillar, and reject queries beyond the longest available pillar. Short rates use a simplified simple-interest convention and exact month fractions. Treasury quotes its par curve on a bond-equivalent basis. The simple-interest mapping below six months is a modeling approximation. A published CMT is a fitted constant-maturity quote and need not equal the yield on an individual bill. [Treasury explanation of quotation and day-count conventions](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/interest-rates-frequently-asked-questions)

Bond prices use a face value of 100, a fixed annual coupon in percent, regular semiannual cash flows counted backward from maturity, and an end-of-month roll for month-end maturities. By default the curve date is settlement. Supply curve_date to bond() to price for a later settlement using forward discount factors. Accrued interest uses actual elapsed days divided by actual days in the bond's coupon period. Discounting uses a single curve-date-anchored calendar for all securities. A payment exactly N calendar months after the curve date maps to N/12 years. Between monthly anniversaries, the fractional month is the elapsed fraction of that actual month interval. For example, from January 31, 2024, February 29 maps to 1/12 and March 15 to (1 + 15/31)/12. This project convention keeps dated payments aligned with the published month pillars. On a coupon date the model excludes that day's payment. Dirty price discounts remaining cash flows. Clean price subtracts accrued interest. DV01 is half the dirty-price difference between parallel continuous zero shifts of −1 and +1 bp, per 100 face. This measures a zero-curve shift. A par-quote shock followed by recalibration defines a different sensitivity.

Finite log discounts imply positive discount factors. For each full calibration we additionally test for increasing discounts under a nonnegative-forward assumption. We check the constant forward or both one-sided segment endpoints, with a decimal-rate tolerance of 1e-12. Violations retain their interval and minimum forward. Negative rates can be economically admissible. These checks cover model consistency, and cannot establish the absence of arbitrage across traded securities.

Analytic regression tests also generate par quotes from a known flat continuous zero rate, then compare recovered discount factors and zero rates at unseen maturities. Cases include negative, zero and near-zero rates. These tests complement the historical cash-flow repricing checks.

The model covers nominal regular fixed-coupon securities and zero-coupon cash flows within curve support. Auction stubs, automatic settlement calendars, holiday rolls, STRIPS quotation conventions, TIPS, FRNs and security-specific liquidity require additional conventions. The two-year comparison covers one market regime.

## License

The project's original source code and documentation are available under the [MIT License](LICENSE).
Third-party datasets and archived inputs remain subject to the terms of their respective sources.
