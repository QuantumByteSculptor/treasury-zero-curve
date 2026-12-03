# US Treasury Zero Curve

Bootstrap nominal US Treasury zero-coupon curves from published par yields. Compare interpolation methods, price fixed-coupon securities, and calculate DV01.

[Quick start](#quick-start) · [Research and reproducibility](RESEARCH.md) · [Research note](figures/research-note.pdf) · [MIT license](LICENSE)

![Par and zero yields, discount factors, instantaneous forwards, and the spread between methods for October 19, 2023](figures/curves.png)

*One Treasury curve fitted using linear zero rates and log-linear discount factors.*

## Results

| Withheld-maturity benchmark | Mean absolute error |
| --- | ---: |
| Linear zero interpolation | **7.42 bp** |
| Log-linear discount interpolation | **8.00 bp** |

The test withholds each of 11 interior quotes across 500 daily curves in 2023–2024. The research also compares model clean prices with 44 security–operation observations across four Treasury buybacks. The results describe recovery of the published curve and this sample of executed prices. [Results and limitations](RESEARCH.md#results) · [Buyback benchmark](RESEARCH.md#executed-treasury-buyback-prices)

## Quick start

The CLI and bundled CSV examples run offline with Python 3.11+ and the standard library. Run these commands from the repository root.

```sh
python3 cli.py 2023-10-19 --csv data/2023.csv --years 4.25
python3 cli.py 2023-10-19 --csv data/2023.csv --method linear_zero --bond 2033-02-15 --coupon 3.5
```

The first command estimates a zero rate at the requested maturity. The second prices a fixed-coupon bond. Omitting `--csv` selects the official Treasury XML feed. [Full reproduction environment and commands](RESEARCH.md#reproduce)

## Data and provenance

The primary input is the [US Treasury Daily Par Yield Curve](https://home.treasury.gov/treasury-daily-interest-rate-xml-feed). The repository includes frozen samples, validation inputs, and downloadable results. [Data and provenance](RESEARCH.md#data-and-provenance)

## License

The project's original source code and documentation are available under the [MIT License](LICENSE). Third-party datasets and archived inputs remain subject to the terms of their respective sources.
