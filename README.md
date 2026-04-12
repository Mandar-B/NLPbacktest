# NLP Backtest

`NLPbacktest` is a lightweight MVP that turns simple natural-language trading strategies into executable backtests over CSV price data or auto-fetched symbol data.

## What it supports

- Long-only strategies on OHLCV data
- Rule parsing from plain English
- Indicators: SMA, EMA, RSI
- Entry conditions joined with `and`
- Exit conditions joined with `or`
- Automatic daily price downloads for ticker symbols
- Position sizing: all in, fixed percent, fixed dollar, risk per trade
- Basic metrics: total return, CAGR, max drawdown, win rate, Sharpe ratio
- Visual HTML reports with an equity curve and trade table
- React frontend scaffold with benchmark and alpha display
- CAPM-style alpha and beta analytics with configurable risk-free rate
- Stop loss, take profit, and maximum holding-period exits
- Commission and slippage inputs
- Long and short strategy phrasing
- Combined long and short rules in a single strategy
- Position sizing modes: all in, fixed percent, fixed dollar, risk per trade
- Saved backtest history in the UI/API
- Multi-asset backtests with comma-separated symbols and equal-weight allocation
- Custom portfolio weights and weekly/monthly rebalancing for multi-asset runs
- Pairs trading with ratio or spread z-score and momentum rules
- Pairs trading with Bollinger-band entries and optional rolling hedge ratios
- Relative-strength trading against another asset
- Leader-laggard trading using lagged cross-asset strength gaps
- Ranking-based rotation strategies across a symbol universe
- Long-short ranking rotation
- Ranking cash buffers and max-per-name caps
- Recurring investing and DCA strategies with daily, weekly, or monthly purchases
- Named basket rules like `MAG7` with open/green streak conditions
- Politician disclosure copy-trading from a local CSV event file
- Turnover, exposure, and signal diagnostics in backtest results
- Saved-run comparison with normalized equity overlays
- Interactive frontend charts with hover, drag-to-pan, and zoom controls
- Optional LLM translation with pluggable providers like Ollama or OpenAI
- Internal strategy DSL so the LLM targets a stable intermediate format instead of raw parser text

## Quick start

```bash
python3 main.py --symbol AAPL --start 2023-01-01 --end 2024-12-31 --strategy "Buy when the 10 day SMA crosses above the 20 day SMA and RSI is below 65. Sell when the 10 day SMA crosses below the 20 day SMA or RSI is above 75."
```

Multi-asset mode works by passing a comma-separated symbol list:

```bash
python3 main.py --symbol AAPL,MSFT,NVDA --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --position-sizing-mode fixed_percent --position-sizing-value 50 --strategy "Buy when the 10 day SMA crosses above the 20 day SMA. Sell when the 10 day SMA crosses below the 20 day SMA and stop loss at 5% and hold for 15 days."
```

Custom-weight portfolio mode:

```bash
python3 main.py --symbol AAPL,MSFT,NVDA --portfolio-allocation-mode custom_weight --portfolio-weights AAPL:50,MSFT:30,NVDA:20 --rebalance-frequency monthly --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy when the 10 day SMA crosses above the 20 day SMA. Sell when the 10 day SMA crosses below the 20 day SMA and stop loss at 5% and hold for 15 days."
```

Pairs trading mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Long AAPL and short SPY when the 20 day ratio z-score of AAPL and SPY is below -2. Exit when it is above 0."
```

Spread-based pair mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Long AAPL and short SPY when the 20 day spread z-score of AAPL and SPY is below -2. Exit when it is above 0."
```

Relative-strength mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy AAPL when the 20 day relative strength of AAPL versus SPY is above 5%. Sell when it is below 1%."
```

Recurring investing mode:

```bash
python3 main.py --benchmark-symbol SPY --strategy "Buy 1 share of SPY every trading day starting in 2000 and hold."
```

Named basket streak mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy MAG 7 every time it opens in the green 2 days in a row."
```

Politician copy-trading mode:

```bash
python3 main.py --benchmark-symbol SPY --politician-data data/politician_trades.csv --strategy "Copy Nancy Pelosi's moves and hold for 30 days."
```

The politician CSV should include:

```text
politician,symbol,disclosed_date,transaction_date,action,owner,source
```

The checked-in [`data/politician_trades.csv`](/Users/Mandar/Desktop/NLPbacktest/data/politician_trades.csv) file is synthetic example data so you can test the workflow safely. For real data, export or normalize disclosures from official sources like the House Clerk and Senate EFD portals into that CSV shape.

To normalize a raw disclosure CSV export into that shape:

```bash
python3 import_politician_data.py data/sample_politician_import.csv --output data/politician_trades.csv
```

For source-specific mappings, you can use:

```bash
python3 import_politician_data.py data/sample_politician_import.csv --format house --output data/politician_trades.csv
```

```bash
python3 import_politician_data.py data/sample_senate_politician_import.csv --format senate --output data/politician_trades.csv
```

If you have a Politician Trade Tracker / RapidAPI key, you can also sync public endpoint data directly into the same normalized CSV shape:

```bash
export POLITICIAN_TRACKER_API_KEY=your_key_here
python3 import_politician_data.py --provider politiciantradetracker --endpoint committee --query-value Intelligence --output data/politician_trades.csv
```

To sync one politician's full profile and trade history directly:

```bash
export POLITICIAN_TRACKER_API_KEY=your_key_here
python3 import_politician_data.py --provider politiciantradetracker --endpoint profile --query-value "Nancy Pelosi" --output data/politician_trades.csv
```

Supported API-backed sync endpoints are:

- `latest`
- `profile`
- `chamber`
- `party`
- `sector`
- `asset`
- `state`
- `committee`

Some endpoints require `--query-value`, and the free plan is rate-limited, so this path is best used as a light sync step rather than a high-frequency live data source.

The importer currently looks for common columns like:

- `Representative` / `Senator` / `Member` / `Politician`
- `Ticker` or an asset description like `Apple Inc. (AAPL)`
- `Filing Date`
- `Transaction Date`
- `Transaction Type`

It normalizes those into:

```text
politician,symbol,disclosed_date,transaction_date,action,owner,source
```

`--format generic` keeps the looser column guessing logic. `house` and `senate` prefer source-specific column names first.

Other curated universe aliases currently supported:
- `FAANG`
- `BIG_TECH`
- `SEMIS`
- `CLOUD`
- `OIL_MAJORS`
- `BANKS`

These are curated assumptions baked into the app, not official index memberships.

Leader-laggard mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy AAPL when SPY leads AAPL over 20 days by 5%. Sell when it falls below 1%."
```

Ranking rotation mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy top 2 strongest of AAPL,MSFT,SPY each month based on 90 day momentum."
```

Long-short ranking mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy top 1 and short bottom 1 of AAPL,SPY each month based on 90 day momentum."
```

Constrained ranking mode:

```bash
python3 main.py --start 2024-01-01 --end 2024-12-31 --benchmark-symbol SPY --strategy "Buy top 2 strongest of AAPL,MSFT,NVDA,SPY each month based on 90 day momentum with 10% cash buffer and max position of 35% per name."
```

You can also omit `--strategy` and the CLI will prompt for one. If you omit both `--data` and `--symbol`, the CLI will also prompt for a symbol.

CSV mode still works:

```bash
python3 main.py --data data/sample_daily.csv --strategy "Buy when the 5 day SMA crosses above the 10 day SMA. Sell when the 5 day SMA crosses below the 10 day SMA."
```

Each run also writes a visual HTML report into `reports/` unless you override it with `--report`.

## React frontend

The project now includes:

- A Flask API in [`src/nlpbacktest/api.py`](/Users/Mandar/Desktop/NLPbacktest/src/nlpbacktest/api.py)
- A React frontend scaffold in [`frontend/src/App.jsx`](/Users/Mandar/Desktop/NLPbacktest/frontend/src/App.jsx)

Backend:

```bash
PYTHONPATH=src python3 run_api.py
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

The frontend calls `POST /api/backtest` and displays:

- strategy metrics
- equity curve
- drawdown
- trades
- benchmark return
- excess return
- beta
- CAPM alpha
- saved run history
- saved run comparison with normalized equity overlays
- asset breakdown for multi-asset runs
- portfolio allocation mode, target weights, and rebalance frequency
- pairs trading prompts with pair-level backtests
- signal charts for cross-asset and rotation strategies
- turnover, gross exposure, net exposure, and signal summary metrics
- ranking cash buffer and max-per-name controls
- interactive charts with hover, panning, and zooming
- optional LLM translation with original-vs-canonical strategy display
- DSL display showing the exact intermediate strategy block used for execution

## Optional LLM translation

The backtester can optionally use an LLM to rewrite broader natural language into the canonical strategy language that the deterministic parser understands.

Under the hood, the LLM now targets a small internal DSL first, and the app compiles that DSL into the existing `StrategySpec` model. That makes vague prompts more reliable and lets the UI show:

- the original prompt
- the generated DSL
- the readable canonical rewrite
- the assumptions used to fill in missing details

Example DSL:

```text
TYPE: single_asset
SIDE: long
ENTRY: SMA(10) crosses_above SMA(20) AND RSI(14) below 65
EXIT: SMA(10) crosses_below SMA(20) OR RSI(14) above 75
```

Recommended low-cost setup:

```bash
ollama pull gemma3:1b
```

Then in the CLI:

```bash
python3 main.py --symbol AAPL --start 2024-01-01 --end 2024-12-31 --use-llm --llm-provider ollama --strategy "Buy strong tech names when momentum turns up and get out when the trend weakens."
```

Environment options:

- `LLM_PROVIDER`: default translator provider, defaults to `ollama`
- `OLLAMA_MODEL`: default Ollama model, defaults to `gemma3:1b`
- `OLLAMA_BASE_URL`: defaults to `http://127.0.0.1:11434`
- `OPENAI_API_KEY`: required only for the OpenAI provider
- `OPENAI_MODEL`: optional default OpenAI model

Notes:

- Ollama is local-first and avoids per-call API pricing.
- OpenAI remains available as an optional provider.
- The DSL compiler and deterministic backtester still handle the actual execution logic after translation.
- The app now tries direct parser matches and deterministic assumption-based fallbacks before relying on the local model for harder rewrites.
- When the app fills in missing details, it returns those assumptions in the UI so the user can inspect and refine them.

Benchmark analytics now include:

- `benchmark_return_pct`: benchmark total return over the same window
- `excess_return_pct`: strategy return minus benchmark return
- `beta`: covariance(strategy excess returns, benchmark excess returns) / variance(benchmark excess returns)
- `capm_alpha_pct`: annualized CAPM alpha using aligned daily returns and the chosen annual risk-free rate

Execution realism options include:

- `commission_pct`: percent charged on both entry and exit
- `slippage_bps`: basis points applied to execution prices
- `position_sizing_mode`: `all_in`, `fixed_percent`, `fixed_dollar`, or `risk_per_trade`
- `position_sizing_value`: numeric value used by the selected sizing mode

Portfolio mode notes:

- Enter symbols like `AAPL,MSFT,NVDA` in the CLI or frontend.
- You can use equal-weight allocation or provide custom weights like `AAPL:50,MSFT:30,NVDA:20`.
- Rebalancing can be set to `none`, `weekly`, or `monthly`.
- Portfolio analytics are computed from the combined equity curve over shared trading dates.

If you want an installed command, you can still run:

```bash
python3 -m pip install -e . --no-build-isolation
```

That may require a writable virtual environment depending on your machine setup.

## CSV format

The input CSV must contain these lowercase columns:

- `date`
- `open`
- `high`
- `low`
- `close`
- `volume`

## Example strategies

- `Buy when the 5 day SMA crosses above the 20 day SMA. Sell when the 5 day SMA crosses below the 20 day SMA.`
- `Short when the 5 day SMA crosses below the 10 day SMA. Cover when the 5 day SMA crosses above the 10 day SMA.`
- `Buy when the 5 day SMA crosses above the 10 day SMA. Sell when the 5 day SMA crosses below the 10 day SMA. Short when the 5 day SMA crosses below the 10 day SMA. Cover when the 5 day SMA crosses above the 10 day SMA and stop loss at 3% and hold for 8 days.`
- `Enter long when RSI is below 30. Exit when RSI is above 55.`
- `Buy when close is above the 50 day EMA and RSI is below 60. Sell when close is below the 50 day EMA.`
- `Buy when the 10 day SMA crosses above the 20 day SMA. Sell when the 10 day SMA crosses below the 20 day SMA and stop loss at 4% and take profit at 8% and hold for 10 days.`
- `Buy when the 10 day SMA crosses above the 20 day SMA. Sell when the 10 day SMA crosses below the 20 day SMA and stop loss at 5% and hold for 15 days.` on `AAPL,MSFT,NVDA` for an equal-weight portfolio run
- `Long AAPL and short SPY when the 20 day ratio z-score of AAPL and SPY is below -2. Exit when it is above 0.`
- `Long AAPL and short SPY when the 20 day ratio momentum of AAPL and SPY is above 3%. Exit when it is below 1%.`
- `Long AAPL and short SPY when the 20 day spread z-score of AAPL and SPY is below -2. Exit when it is above 0.`
- `Long AAPL and short SPY when the 20 day spread of AAPL and SPY is below the lower Bollinger band. Exit when it crosses above the middle band.`
- `Buy AAPL when the 20 day relative strength of AAPL versus SPY is above 5%. Sell when it is below 1%.`
- `Buy AAPL when SPY leads AAPL over 20 days by 5%. Sell when it falls below 1%.`
- `Buy top 3 strongest of AAPL,MSFT,NVDA,AMZN each month based on 90 day momentum.`
- `Buy top 1 and short bottom 1 of AAPL,SPY each month based on 90 day momentum.`
- `Buy top 2 strongest of AAPL,MSFT,NVDA,SPY each month based on 90 day momentum with 10% cash buffer and max position of 35% per name.`

## Notes

This is intentionally a rules-based parser, not a free-form LLM integration yet. That makes the MVP deterministic, cheap to run locally, and easy to extend. Market data downloads use Yahoo Finance-compatible data with a local cache under `.cache/price_data/`.
