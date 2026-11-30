from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from xml.sax.saxutils import escape

import httpx
import pytest

from market_tracker.models import Candle, Pair, Timeframe, search_pairs
from market_tracker.providers import Binance, GoogleNews, ProviderError

APPLE = Pair("AAPLBUSDT", "AAPLB", "USDT")
ETH_BTC = Pair("ETHBTC", "ETH", "BTC")


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_catalog_uses_exchange_metadata_without_quote_restrictions():
    def row(symbol, base, quote, *, status="TRADING", spot=True):
        return {"symbol": symbol, "baseAsset": base, "quoteAsset": quote,
                "status": status, "isSpotTradingAllowed": spot}

    calls = 0

    def exchange_info(request):
        nonlocal calls
        calls += 1
        assert request.url.host == "data-api.binance.vision"
        assert request.url.path == "/api/v3/exchangeInfo"
        assert request.url.params["permissions"] == "SPOT"
        assert request.url.params["symbolStatus"] == "TRADING"
        assert "X-MBX-APIKEY" not in request.headers
        return httpx.Response(200, json={"symbols": [
            row("ETHBTC", "ETH", "BTC"), row("ETHUSDC", "ETH", "USDC"),
            row("AAPLBUSDT", "AAPLB", "USDT"), row("NVDABUSDT", "NVDAB", "USDT"),
            row("新币EUR", "新币", "EUR"), row("BADEUR", "BAD", "EUR", status="HALT"),
            row("FUTBTC", "FUT", "BTC", spot=False), row("BNBJPY", "BNB", "JPY"),
        ]})

    async with client(exchange_info) as http:
        market = Binance(http)
        catalog = await market.catalog()
        assert await market.catalog() is catalog
    assert calls == 1
    assert [pair.label for pair in catalog] == [
        "ETH/BTC", "ETH/USDC", "AAPLB/USDT", "NVDAB/USDT", "新币/EUR", "BNB/JPY",
    ]
    assert [pair.label for pair in search_pairs(catalog, " eth ")] == ["ETH/BTC", "ETH/USDC"]
    assert search_pairs(catalog, "eth / btc") == [ETH_BTC]
    assert search_pairs(catalog, "Apple") == [APPLE]
    assert search_pairs(catalog, "新币") == [catalog[4]]
    assert search_pairs(catalog, "ORCL") == []
    assert catalog[2].is_bstock and catalog[3].is_bstock
    assert not catalog[-1].is_bstock


async def test_price_uses_binance_symbol_and_keeps_decimal_precision():
    def ticker(request):
        assert request.url.path == "/api/v3/ticker/price"
        assert request.url.params["symbol"] == ETH_BTC.symbol
        return httpx.Response(200, json={"symbol": "ETHBTC", "price": "0.0000000012345600"})

    async with client(ticker) as http:
        quote = await Binance(http).price(ETH_BTC)
    assert quote.amount == Decimal("0.0000000012345600")
    assert quote.display_amount == "0.00000000123456"
    assert quote.fetched_at.tzinfo == UTC


@pytest.mark.parametrize("timeframe", list(Timeframe))
async def test_candles_use_bounded_public_klines_with_exact_prices(timeframe):
    opened_at = datetime(2026, 1, 12, tzinfo=UTC)
    row = [int(opened_at.timestamp() * 1000), "0.0000000012345600", "0.03", "0.0000000001", "0.02"]

    def klines(request):
        assert request.url.host == "data-api.binance.vision"
        assert request.url.path == "/api/v3/klines"
        assert dict(request.url.params) == {"symbol": "ETHBTC", "interval": timeframe.value, "limit": "1000"}
        assert "X-MBX-APIKEY" not in request.headers
        return httpx.Response(200, json=[row])

    async with client(klines) as http:
        assert await Binance(http).candles(ETH_BTC, timeframe) == (
            Candle(opened_at, *(Decimal(raw) for raw in row[1:])),
        )


async def test_candles_accept_a_full_size_binance_response():
    step = 3_600_000
    rows = [
        [index * step, "0.02563478", "0.02595628", "0.02417122", "0.02485930", "74455.70308401",
         (index + 1) * step - 1, "1871.21320117", 165429, "36607.02698361", "919.81901275", "0"]
        for index in range(1000)
    ]
    response = httpx.Response(200, json=rows)
    assert len(response.content) > 64 * 1024
    async with client(lambda request: response) as http:
        candles = await Binance(http).candles(ETH_BTC, Timeframe.HOURLY)
    assert len(candles) == 1000
    assert candles[-1].opened_at - candles[0].opened_at == timedelta(hours=999)


@pytest.mark.parametrize("payload", [
    {}, [[]], [[True, "1", "2", "1", "2"]], [[10**30, "1", "2", "1", "2"]],
    [[0, "1", "1", "1", "2"]], [[0, "1", "2", "NaN", "2"]],
    [[0, "1", "2", "1", "2"], [0, "1", "2", "1", "2"]],
    [[1, "1", "2", "1", "2"], [0, "1", "2", "1", "2"]],
    [[0, "1", "2", "1", "2"], [1, "1", "2", "1", "2"]],
    [[index * 3_600_000, "1", "2", "1", "2"] for index in range(1001)],
])
async def test_candles_reject_malformed_history(payload):
    async with client(lambda request: httpx.Response(200, json=payload)) as http:
        with pytest.raises(ProviderError, match="invalid candle history"):
            await Binance(http).candles(ETH_BTC, Timeframe.HOURLY)


async def test_valid_empty_candle_history_is_not_an_error():
    async with client(lambda request: httpx.Response(200, json=[])) as http:
        assert await Binance(http).candles(ETH_BTC, Timeframe.HOURLY) == ()


@pytest.mark.parametrize("payload", [
    {"symbol": "ETHUSDT", "price": "10.0"}, {"symbol": "ETHBTC", "price": "NaN"},
    {"symbol": "ETHBTC", "price": "0.0"}, {"symbol": "ETHBTC", "price": 1},
    {"code": -1121, "msg": "Invalid symbol."},
])
async def test_rejects_unusable_quotes(payload):
    async with client(lambda request: httpx.Response(200, json=payload)) as http:
        with pytest.raises(ProviderError):
            await Binance(http).price(ETH_BTC)


@pytest.mark.parametrize("response, reason", [
    (lambda: httpx.Response(451), "451"), (lambda: httpx.Response(200, text="error"), "JSON"),
    (lambda: httpx.Response(200, json={"symbols": [{}]}), "catalog"),
])
async def test_catalog_failures_are_not_empty_search_results(response, reason):
    async with client(lambda request: response()) as http:
        with pytest.raises(ProviderError, match=reason):
            await Binance(http).catalog()


async def test_binance_rate_limit_is_shared_by_all_market_data_calls():
    calls = []

    def quota(request):
        calls.append(request.url.path)
        return httpx.Response(429, headers={"Retry-After": "30"})

    async with client(quota) as http:
        market = Binance(http)
        with pytest.raises(ProviderError, match="rate limit"):
            await market.price(ETH_BTC)
        with pytest.raises(ProviderError, match="rate limit"):
            await market.catalog()
        with pytest.raises(ProviderError, match="rate limit"):
            await market.candles(ETH_BTC, Timeframe.HOURLY)
    assert calls == ["/api/v3/ticker/price"]


def rss_item(title, publisher, url, time):
    return (f"<item><title>{escape(title)}</title><source>{escape(publisher)}</source>"
            f"<link>{escape(url)}</link><pubDate>{time}</pubDate></item>")


async def test_headlines_keep_recent_source_links_newest_first():
    recent = datetime.now(UTC) - timedelta(hours=1)
    older = recent - timedelta(days=2)
    first, second = "https://news.google.com/rss/articles/example", "https://example.org/a?q=1&n=2"
    items = [
        rss_item("Old news", "Wire", first, format_datetime(older - timedelta(days=8))),
        rss_item("Earlier story", "Wire", second, format_datetime(older)),
        rss_item("[literal] report - Publisher", "Publisher", first, format_datetime(recent)),
        rss_item("[literal] report", "Wire", first, format_datetime(older)),
        rss_item("No source", "", first, format_datetime(recent)),
        rss_item("Not a link", "Wire", "file:///etc/passwd", format_datetime(recent)),
        rss_item("Missing time", "Wire", first, ""),
        rss_item("Future", "Wire", first, format_datetime(recent + timedelta(days=1))),
    ]

    def news(request):
        assert request.url.host == "news.google.com"
        assert request.url.params["q"] == '"Apple" market when:7d'
        return httpx.Response(200, text=f"<rss><channel>{''.join(items)}</channel></rss>")

    async with client(news) as http:
        headlines = await GoogleNews(http).headlines(APPLE)
    assert [(item.title, item.publisher, item.url) for item in headlines] == [
        ("[literal] report", "Publisher", first), ("Earlier story", "Wire", second),
    ]
    assert headlines[0].published_at == recent.replace(microsecond=0)


async def test_valid_empty_news_feed_is_not_an_error():
    async with client(lambda request: httpx.Response(200, text="<rss><channel/></rss>")) as http:
        assert await GoogleNews(http).headlines(APPLE) == ()


@pytest.mark.parametrize("status, body", [
    (503, ""), (200, "<html/>"), (200, "<!DOCTYPE rss><rss><channel/></rss>"),
    (200, "<rss>"),
])
async def test_news_failure_is_not_an_empty_feed(status, body):
    async with client(lambda request: httpx.Response(status, text=body)) as http:
        with pytest.raises(ProviderError):
            await GoogleNews(http).headlines(APPLE)


async def test_network_timeout_is_reportable_for_either_provider():
    def timeout(request):
        raise httpx.ReadTimeout("timeout", request=request)

    async with client(timeout) as http:
        with pytest.raises(ProviderError, match="timed out"):
            await Binance(http).price(ETH_BTC)
        with pytest.raises(ProviderError, match="timed out"):
            await GoogleNews(http).headlines(APPLE)
