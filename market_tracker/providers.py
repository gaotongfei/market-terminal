import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from time import monotonic
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from .models import Candle, Headline, Pair, Quote, Timeframe

_BINANCE = "https://data-api.binance.vision/api/v3"
_GOOGLE_NEWS = "https://news.google.com/rss/search"
_CATALOG_TTL = 300
_HISTORY_LIMIT = 1000
_HISTORY_BYTE_LIMIT = 1024 * 1024
_UTC_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
NEWS_DAYS = 7


class ProviderError(Exception):
    """An upstream request or response that the tracker cannot use."""


async def _download(http: httpx.AsyncClient, url: str, params: dict[str, str], limit: int) -> bytes:
    try:
        async with asyncio.timeout(10), http.stream("GET", url, params=params) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                if len(body) + len(chunk) > limit:
                    raise ProviderError("response was too large")
                body.extend(chunk)
            return bytes(body)
    except (TimeoutError, httpx.TimeoutException) as error:
        raise ProviderError("request timed out") from error
    except httpx.HTTPStatusError:
        raise
    except httpx.RequestError as error:
        raise ProviderError("could not reach the provider") from error


def _positive_price(raw: object) -> Decimal:
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,32}(?:\.[0-9]{1,32})?", raw):
        raise ValueError("invalid price")
    amount = Decimal(raw)
    if amount <= 0:
        raise ValueError("invalid price")
    return amount


class Binance:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._retry_at = 0.0
        self._catalog: tuple[Pair, ...] = ()
        self._catalog_expires = 0.0

    async def _json(self, endpoint: str, params: dict[str, str], limit: int) -> object:
        if monotonic() < self._retry_at:
            raise ProviderError("Binance rate limit; try again later")
        try:
            body = await _download(self._http, f"{_BINANCE}/{endpoint}", params, limit)
            return json.loads(body)
        except httpx.HTTPStatusError as error:
            code = error.response.status_code
            if code in (418, 429):
                retry = error.response.headers.get("Retry-After", "")
                delay = int(retry) if re.fullmatch(r"[0-9]{1,9}", retry) else 60
                self._retry_at = max(self._retry_at, monotonic() + delay)
                raise ProviderError("Binance rate limit; try again later") from error
            raise ProviderError(f"Binance returned HTTP {code}") from error
        except (ValueError, RecursionError) as error:
            raise ProviderError("Binance sent invalid JSON") from error

    async def catalog(self) -> tuple[Pair, ...]:
        if monotonic() < self._catalog_expires:
            return self._catalog
        data = await self._json("exchangeInfo", {
            "permissions": "SPOT", "symbolStatus": "TRADING", "showPermissionSets": "false",
        }, limit=8 * 1024 * 1024)
        if not isinstance(data, dict) or not isinstance(data.get("symbols"), list):
            raise ProviderError("Binance sent an invalid pair catalog")
        pairs: dict[str, Pair] = {}
        for row in data["symbols"]:
            if (not isinstance(row, dict) or not isinstance(row.get("status"), str)
                    or not isinstance(row.get("isSpotTradingAllowed"), bool)):
                raise ProviderError("Binance sent an invalid pair catalog")
            if row["status"] == "TRADING" and row["isSpotTradingAllowed"]:
                try:
                    pair = Pair(row["symbol"], row["baseAsset"], row["quoteAsset"])
                except (KeyError, ValueError) as error:
                    raise ProviderError("Binance sent an invalid pair catalog") from error
                pairs[pair.symbol] = pair
        self._catalog = tuple(pairs.values())
        self._catalog_expires = monotonic() + _CATALOG_TTL
        return self._catalog

    async def price(self, pair: Pair) -> Quote:
        data = await self._json("ticker/price", {"symbol": pair.symbol}, limit=16 * 1024)
        if not isinstance(data, dict) or data.get("symbol") != pair.symbol:
            raise ProviderError("Binance did not return a quote for this pair")
        try:
            amount = _positive_price(data.get("price"))
        except ValueError as error:
            raise ProviderError("Binance sent an invalid price") from error
        return Quote(amount, datetime.now(UTC))

    async def candles(self, pair: Pair, timeframe: Timeframe) -> tuple[Candle, ...]:
        data = await self._json("klines", {
            "symbol": pair.symbol, "interval": timeframe.value, "limit": str(_HISTORY_LIMIT),
        }, limit=_HISTORY_BYTE_LIMIT)
        if not isinstance(data, list) or len(data) > _HISTORY_LIMIT:
            raise ProviderError("Binance sent invalid candle history")
        candles = []
        previous: int | None = None
        interval_ms = timeframe.duration // timedelta(milliseconds=1)
        for row in data:
            try:
                if not isinstance(row, list) or len(row) < 5 or type(row[0]) is not int or row[0] < 0:
                    raise ValueError("invalid candle timestamp")
                if previous is not None and (row[0] <= previous or (row[0] - previous) % interval_ms):
                    raise ValueError("candles do not follow the requested interval")
                opened_at = _UTC_EPOCH + timedelta(milliseconds=row[0])
                opening, high, low, close = map(_positive_price, row[1:5])
                if low > min(opening, close) or high < max(opening, close):
                    raise ValueError("invalid OHLC range")
            except (ValueError, OverflowError) as error:
                raise ProviderError("Binance sent invalid candle history") from error
            candles.append(Candle(opened_at, opening, high, low, close))
            previous = row[0]
        return tuple(candles)


def _plain_text(value: str) -> str:
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())


def _is_source_link(url: str) -> bool:
    if not url or any(not char.isprintable() or char.isspace() for char in url):
        return False
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and bool(parts.hostname) and not parts.username
                and parts.password is None and "\\" not in parts.netloc and "@" not in parts.netloc
                and 0 <= (parts.port or 443) <= 65535)
    except ValueError:
        return False


def _headlines(body: bytes, now: datetime) -> tuple[Headline, ...]:
    try:
        xml = body.decode("utf-8-sig")
        if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml, re.IGNORECASE):
            raise ValueError("unexpected XML declaration")
        root = ElementTree.fromstring(xml)
    except (ValueError, ElementTree.ParseError) as error:
        raise ProviderError("Google News sent invalid RSS") from error
    channel = root.find("channel") if root.tag == "rss" else None
    if channel is None:
        raise ProviderError("Google News sent invalid RSS")
    items = []
    for row in channel.findall("item"):
        publisher = _plain_text(row.findtext("source", ""))[:120]
        title = _plain_text(row.findtext("title", "")).removesuffix(f" - {publisher}")[:350]
        url = row.findtext("link", "").strip()
        if not (publisher and title and len(url) <= 4096 and _is_source_link(url)):
            continue
        try:
            published = parsedate_to_datetime(row.findtext("pubDate", ""))
            if published.tzinfo is None:
                continue
            published = published.astimezone(UTC)
        except (ValueError, OverflowError):
            continue
        if now - timedelta(days=NEWS_DAYS) <= published <= now:
            items.append(Headline(title, publisher, published, url))
    unique: dict[str, Headline] = {}
    for item in sorted(items, key=lambda item: item.published_at, reverse=True):
        unique.setdefault(item.title.casefold(), item)
    return tuple(unique.values())[:6]


class GoogleNews:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def headlines(self, pair: Pair) -> tuple[Headline, ...]:
        try:
            body = await _download(self._http, _GOOGLE_NEWS, {
                "q": f"{pair.news_query} when:{NEWS_DAYS}d", "hl": "en-US", "gl": "US", "ceid": "US:en",
            }, limit=2 * 1024 * 1024)
        except httpx.HTTPStatusError as error:
            raise ProviderError(f"Google News returned HTTP {error.response.status_code}") from error
        return _headlines(body, datetime.now(UTC))
