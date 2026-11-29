# Market Terminal

Watchlist for Crypto and RWA prices, historical candlesticks, and related public headlines.

![Market Terminal showing the BTC/USDT 15-minute candlestick chart beside the watchlist](docs/images/market-terminal.png)

## Launch

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run this from the repository root in a terminal:

```sh
uv run --locked --no-dev python -m market_tracker
```

## Tests

```sh
uv run --locked pytest -q
```
