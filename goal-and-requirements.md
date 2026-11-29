---
id: agentic-trader
type: goal-and-requirements
status: active
title: Terminal Market Tracker
---

# Terminal Market Tracker

Give an individual reader one place to check a set of Binance Spot pairs and their related news from a terminal, without an account or local server.

## Capabilities

- Find active Binance Spot pairs across quote currencies. Start with an empty local watchlist, add or remove pairs, and select any tracked pair directly.
- Show the selected pair's Binance price in the pair's quote asset, alongside related headlines with publisher, publication time, and source link. Identify verified bStocks as tokenized exposure rather than ordinary share quotes. Binance availability is not general equity coverage.
- Keep keyboard navigation responsive during refresh. Distinguish an empty watchlist, no matching pair, no recent headlines, and a provider failure. If one provider fails, still show the other provider's data when available.

## Non-goals

No browser UI, direct equity quotes, strategies, sentiment scores, trade advice, AI commentary, trading, or backtesting.
