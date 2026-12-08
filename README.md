# Backtesting Library Comparison

This repository compares several Python backtesting libraries on the same
trend-following strategy, **NoName** (RSI, moving averages and ADX). The goal is
reproducibility and methodological comparison, not a claim of profitability.

## Scope

- strategy source: [`strategies/NoNameStrategy.lua`](strategies/NoNameStrategy.lua);
- implementations: backtesting.py, VectorBT, Backtrader, Fastquant and PyAlgoTrade;
- markets: SPY, EUR/USD, BTC and other assets described in the reports;
- timeframes: daily, 1 hour and shorter tests when the data permits;
- results, graphs, methodology and known discrepancies are in [`docs/`](docs/).

## Main observations

From the current reports:

- **VectorBT** is the most consistent implementation on the tested series, with
  reported differences below 0.1% on returns for several assets and timeframes.
- **backtesting.py** is simple and useful for prototyping, but diverged on some
  volatile daily series.
- **Backtrader** was slower and remained inconsistent on BTC daily despite
  several corrections; its short-timeframe results were closer.
- Fastquant and PyAlgoTrade are represented as additional comparison tracks,
  not as validated production tools.
- Some samples contain fewer than 30 trades; they are explicitly treated as
  insufficient for statistical conclusions.

These are historical observations from the repository. They are not a
performance guarantee and do not establish that any library or strategy is
suitable for live trading.

## Repository layout

```text
code/                 selected implementations by library
docs/                 method, reports, results and graphs
docs/assets/          exported charts
strategies/           NoName strategy source
results/              optimization cache
archive/              older code versions, logs and setup files
setup/shell.nix       Nix development environment
```

## Reproduction

The original environment is described in [`setup/shell.nix`](setup/shell.nix).
The libraries are not vendored in this repository: install them in an isolated
environment, then run the corresponding script from `code/`.

Market data is not committed. The scripts expect locally obtained data and may
use different sources; read the report for the exact series and limitations.

## Limits

- The repository is exploratory, not a validated benchmark standard.
- Several results have small trade counts and may be sensitive to data quality,
  execution timing, fees and slippage.
- The BTC daily discrepancy is documented but not fully explained.
- No live-trading, order-routing or brokerage credentials are part of this
  repository.
- Nothing here is financial or investment advice.

## Licence

No licence file has been added yet. The publication terms must be chosen by the
repository owner before making the repository public.
