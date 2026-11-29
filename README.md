# Market Terminal

A Python and Textual watchlist for Binance Spot prices and related public headlines. No local server, account, API keys, or trading features.

## Launch

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run this from the repository root in a terminal:

```sh
uv run --locked --no-dev python -m market_tracker
```

`uv` installs the locked runtime dependencies. The tracker needs outbound HTTPS to `data-api.binance.vision` and `news.google.com`; availability may vary by region or network.

## Use

- **`/`** opens pair search. Type a symbol such as `ETH/BTC` or `AAPLB`, or a known asset name. Press **↓** to focus the results, choose a pair with the arrows, then press **Enter** to track it. **Esc** cancels. Search uses Binance's active Spot catalog across quote currencies.
- In the watchlist, use **↑/↓** (or **Home/End**) to switch pairs immediately, without pressing Enter. **`d`** removes the pair shown in the details pane, marked **›** in the watchlist.
- **Tab** focuses the headlines so you can scroll with the arrows or **PgUp/PgDn**. Headlines show the publisher and publication time in UTC. Click **Source link** to open it in your default browser, or press **`l`** to show the full URL for copying. Google News may supply a redirect rather than a direct publisher URL.
- **`r`** refreshes both feeds; **`q`** quits. While a pair is selected, its Binance price and Google News headlines refresh independently (about every 30 seconds and five minutes, respectively). The price timestamp is when the ticker was fetched, not when the last trade occurred. News is a best-effort search for the base asset over the past seven days.

Known Binance **bStocks**, such as `AAPLB/USDT` and `NVDAB/USDT` where available, are tokenized exposure, not ordinary share quotes or direct share ownership. The label uses [BTech's dated ADGM disclosure](https://www.adgm.com/globalassets/market-disclosure/content/disclosure/disclosure-on-outstanding-certificates-as-of-20-nov-2026_11_23_2026_06-31-24.pdf) and [IBITB prospectus](https://www.adgm.com/globalassets/market-disclosure/content/prospectus/btech-holdings---prospectus---24-november---ishares_bitcoin_trust_bstocks.pdf). These sources classify tokens; they do not determine which pairs are available. Binance is not a general equity feed.

## Local data

The watchlist starts empty. It is saved at `$XDG_DATA_HOME/agentic-trader-terminal/watchlist.json` when `XDG_DATA_HOME` is an absolute path, otherwise at `~/.local/share/agentic-trader-terminal/watchlist.json`. Run one tracker per watchlist file. The tracker does not read, modify, or migrate trading data from the old app.

## Tests

```sh
uv run --locked pytest -q
```

Tests use temporary watchlists, mocked HTTP, and Textual's headless driver. See the [architecture](architecture.md) for component boundaries.
