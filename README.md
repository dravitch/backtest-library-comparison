# Backtesting Library Comparison

> **Important warning**
>
> This repository is a review of backtesting-library behaviour. It is not a
> trading strategy, a signal service, or investment advice.
>
> **NoName is used only as a fixed test witness** to compare implementations.
> It is not presented as a strategy to follow, a validated system, or a source
> of trading signals. Do not trade it, and do not treat any backtest below as a
> prediction of future results.

This repository compares several Python backtesting libraries on the same
reference strategy, **NoName** (RSI, moving averages and ADX). The goal is
reproducibility and methodological comparison, not a claim of profitability.

## What this repository is, and is not

**It is:** a methodological comparison of how libraries implement the same
rules, a record of discrepancies, and a reproducibility exercise.

**It is not:** a trading strategy, a recommendation to buy or sell any asset, a
portfolio-management tool, a certification of performance, or a guarantee that
any library is correct for live trading.

## Scope

- reference strategy used as a test witness: [`strategies/NoNameStrategy.lua`](strategies/NoNameStrategy.lua);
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

These are historical observations about **library consistency**, not a
recommendation of a library or a strategy. They are not a performance
guarantee and do not establish that any library or strategy is suitable for
live trading. See [`DISCLAIMER.md`](DISCLAIMER.md).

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

## Limits and warnings

- The repository is exploratory, not a validated benchmark standard.
- Backtests are simulations, not evidence of achievable live performance.
- Results are sensitive to data quality, survivorship and selection effects,
  execution timing, spreads, fees and slippage.
- The NoName reference strategy is deliberately simple and is not a trading
  recommendation.
- Do not use this repository to make investment decisions without independent
  verification and professional advice.
- Several results have small trade counts and may be sensitive to data quality,
  execution timing, fees and slippage.
- The BTC daily discrepancy is documented but not fully explained.
- No live-trading, order-routing or brokerage credentials are part of this
  repository.
- Nothing here is financial or investment advice.

## Licence

No licence file has been added yet. The publication terms must be chosen by the
repository owner before making the repository public.
