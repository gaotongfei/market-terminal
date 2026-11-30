---
id: terminal-market-tracker
type: module-design
status: draft
title: Market Terminal data and interaction
parent: agentic-trader-architecture
---

# Market Terminal data and interaction

## Discovery and storage

Additions come from Binance's public `exchangeInfo`. Only pairs that are trading and Spot-enabled are eligible, regardless of quote currency. The short-lived search catalog is separate from the saved list: a catalog outage or an unavailable ticker must not erase saved pairs or prevent removal. A maintained issuer disclosure identifies verified bStocks; a symbol suffix alone is not a classification.

The watchlist persists its ordered symbols and base/quote metadata in atomic JSON. Missing storage means the list is empty; invalid or unreadable storage does not. In that case the tracker reports the problem and does not overwrite the file. An unsuccessful save leaves both the displayed and saved list unchanged.

## Display and refresh

Moving the watchlist highlight selects the pair immediately. The search picker still requires explicit confirmation before adding a pair to storage.

The shared watchlist selects the pair for both tabs. Price opens first and shows the exact Binance Spot ticker in its quote asset, with the fetch time, above a separate OHLC chart. The chart loads up to the latest 1,000 public Binance Spot klines for one of `5m`, `15m`, `1h`, `4h`, `1d`, or `1w` in a single request. `1h` is the session default; the chosen timeframe stays selected when the pair changes. Terminal width determines how many time slots are visible, not how much history is loaded. The chart uses UTC, leaves gaps instead of inventing candles, and can include the still-open candle.

The chart opens on the latest candles with an auto-fit price scale. Its keyboard controls apply only while it has focus. Panning is local to the loaded history; refresh follows the newest candle only in the latest view and otherwise holds the historical time window as far as the remaining history allows. Manual price zoom holds a fixed range across pans and refreshes until the reader restores auto-fit. Changing pair or timeframe resets both axes.

News shows a best-effort public RSS search for the base asset, newest first and bounded in size and age. Only usable entries with a publisher, publication time, and HTTPS source link are displayed. An RSS redirect is not presented as a direct publisher URL.

Ticker, history, and news refresh independently. Pair changes invalidate all in-flight observations; timeframe changes invalidate only history. Workers do not hold keyboard focus and cannot publish a superseded result. Each feed distinguishes its own failure from an empty result where applicable and does not clear another feed or the watchlist.
