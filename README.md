# Market Terminal

Watchlist for Crypto and RWA prices, historical candlesticks, and related public headlines.

![Market Terminal showing the BTC/USDT 15-minute candlestick chart beside the watchlist](docs/images/market-terminal.png)

## Launch

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run this from the repository root in a terminal:

```sh
uv run --locked --no-dev python -m market_tracker
```

## Browse the price chart

The chart loads up to **1,000 candles** for the selected pair and timeframe. Terminal width determines how many are visible at once. Press **Tab** until the chart has focus, or click the plot.

- **← / →** — Pan to older or newer candles.
- **+ / −** — Zoom the price scale in or out.
- **0** — Fit the price scale to the visible candles.
- **End** — Return to the latest candles without changing the price scale.

## Tests

```sh
uv run --locked pytest -q
```
