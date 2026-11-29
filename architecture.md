---
id: agentic-trader-architecture
type: architecture-design
status: draft
title: Market Terminal architecture
parent: agentic-trader
---

# Market Terminal architecture

## Topology

A single Python process owns the Textual UI, an asynchronous outbound HTTP client, and a local watchlist file. It opens no listener and needs no API keys. The tracker composes presentation, provider reads, and watchlist storage; providers and storage never depend on Textual. See `terminal-market-tracker` for the refresh and persistence contracts.

## Boundaries

Binance's public Spot API is the sole market-data provider. Google News receives a search for only the selected base asset, not the entire watchlist. Upstream content is untrusted and rendered as literal text. Only an explicit click on a validated HTTPS source link hands that URL to the system's default browser.

Only watchlist membership and pair metadata persist. The watchlist lives outside the repo in the tracker's own user-data directory. It does not open or migrate previous application data. Use one running tracker per watchlist file; atomic updates prevent partial writes but do not coordinate concurrent edits.
