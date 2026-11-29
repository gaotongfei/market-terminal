---
id: terminal-market-tracker
type: module-design
status: draft
title: Terminal tracker data and interaction
parent: agentic-trader-architecture
---

# Terminal tracker data and interaction

## Discovery and storage

Additions come from Binance's public `exchangeInfo`. Only pairs that are trading and Spot-enabled are eligible, regardless of quote currency. The short-lived search catalog is separate from the saved list: a catalog outage or an unavailable ticker must not erase saved pairs or prevent removal. A maintained issuer disclosure identifies verified bStocks; a symbol suffix alone is not a classification.

The watchlist persists its ordered symbols and base/quote metadata in atomic JSON. Missing storage means the list is empty; invalid or unreadable storage does not. In that case the tracker reports the problem and does not overwrite the file. An unsuccessful save leaves both the displayed and saved list unchanged.

## Display and refresh

Moving the watchlist highlight selects the pair immediately. The search picker still requires explicit confirmation before adding a pair to storage.

Fetch prices and headlines independently for the selected pair. A successful price is the exact Binance Spot ticker in its quote asset, with the local fetch time. Headlines are a best-effort public RSS search for the base asset, newest first and bounded in size and age. Only usable entries with a publisher, publication time, and HTTPS source link are displayed. An RSS redirect is not presented as a direct publisher URL.

Selection changes invalidate in-flight observations. Refresh workers do not hold keyboard focus and cannot publish a superseded result. A failed feed replaces that feed's reading with its own unavailable state without affecting the other feed or the watchlist.
