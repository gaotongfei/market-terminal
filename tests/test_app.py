import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from rich.text import Text
from textual.widgets import Input, OptionList, Static, TabbedContent, Tabs

from market_tracker.app import PairPicker, TrackerApp, TrackerScreen
from market_tracker.chart import CandleChart
from market_tracker.models import Pair, Timeframe
from market_tracker.providers import Binance, GoogleNews
from market_tracker.watchlist import Watchlist, WatchlistError

APPLE = Pair("AAPLBUSDT", "AAPLB", "USDT")
ETH = Pair("ETHBTC", "ETH", "BTC")
SOL = Pair("SOLUSDC", "SOL", "USDC")
URL = "https://news.google.com/rss/articles/test-source"


def catalog_response():
    return httpx.Response(200, json={"symbols": [
        {"symbol": pair.symbol, "baseAsset": pair.base, "quoteAsset": pair.quote,
         "status": "TRADING", "isSpotTradingAllowed": True}
        for pair in (APPLE, ETH, SOL)
    ]})


def price_response(symbol, amount="10.500"):
    return httpx.Response(200, json={"symbol": symbol, "price": amount})


def news_response(title="[NEWS] Market report"):
    time = format_datetime(datetime.now(UTC) - timedelta(minutes=1))
    return httpx.Response(200, text=(
        f"<rss><channel><item><title>{title}</title><source>Test Wire</source>"
        f"<pubDate>{time}</pubDate><link>{URL}</link></item></channel></rss>"
    ))


def candle_response(base=10, *, timeframe="1h"):
    step = Timeframe(timeframe).duration // timedelta(milliseconds=1)
    return httpx.Response(200, json=[
        [1768176000000, str(base), str(base + 4), str(base - 1), str(base + 3)],
        [1768176000000 + step, str(base + 3), str(base + 5), str(base), str(base + 1)],
    ])


def good_response(request):
    if request.url.path.endswith("exchangeInfo"):
        return catalog_response()
    if request.url.path.endswith("ticker/price"):
        return price_response(request.url.params["symbol"])
    if request.url.path.endswith("klines"):
        return candle_response(timeframe=request.url.params["interval"])
    return news_response()


def make_app(handler, store):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return http, TrackerApp(Binance(http), GoogleNews(http), store)


def text(screen, selector):
    content = screen.query_one(selector, Static).content
    return content.plain if isinstance(content, Text) else content


async def settle(app, pilot):
    await pilot.pause()
    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=2)
    await pilot.pause()


async def add(app, pilot, query):
    await pilot.press("slash")
    await settle(app, pilot)
    assert isinstance(app.screen, PairPicker)
    app.screen.query_one(Input).value = query
    await pilot.pause()
    await pilot.press("down")
    assert isinstance(app.screen, PairPicker)
    await pilot.press("enter")
    await settle(app, pilot)
    assert isinstance(app.screen, TrackerScreen)


async def test_empty_search_add_switch_remove_and_reload(tmp_path):
    store = Watchlist(tmp_path / "watchlist.json")
    http, app = make_app(good_response, store)
    async with http, app.run_test(size=(64, 20)) as pilot:
        assert text(app.screen, "#masthead") == "Market Terminal · Binance Spot"
        assert text(app.screen, "#pair-title") == "Watchlist is empty"
        await pilot.press("slash", "z", "z", "z")
        await settle(app, pilot)
        assert "No matching active Binance Spot pair" in text(app.screen, "#search-status")
        assert app.screen.query_one(OptionList).option_count == 0
        await pilot.press("escape")

        await add(app, pilot, "apple")
        assert store.load() == (APPLE,)
        assert "AAPLB/USDT" in text(app.screen, "#pair-title")
        assert "Binance bStock · tokenized exposure, not a share quote" == text(app.screen, "#pair-kind")
        assert "Price: 10.5 USDT" in text(app.screen, "#price")
        content = app.screen.query_one("#headlines", Static).content
        assert isinstance(content, Text)
        assert all(fragment in content.plain for fragment in ("[NEWS]", "Test Wire", "UTC", "Source link"))
        await pilot.press("l")
        assert URL in text(app.screen, "#headlines")
        await pilot.press("l")
        assert URL not in text(app.screen, "#headlines")

        await add(app, pilot, "ETH/BTC")
        await add(app, pilot, "SOLUSDC")
        await add(app, pilot, "apple")
        assert store.load() == (APPLE, ETH, SOL)
        assert "already tracked" in text(app.screen, "#notice")
        watch = app.screen.query_one("#watchlist", OptionList)
        assert app.screen.focused is watch
        await pilot.press("down")
        await settle(app, pilot)
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        assert "Price: 10.5 BTC" in text(app.screen, "#price")
        await pilot.press("end")
        await settle(app, pilot)
        assert "SOL/USDC" in text(app.screen, "#pair-title")
        await pilot.press("up")
        await settle(app, pilot)
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        assert watch.highlighted_option.id == ETH.symbol
        assert watch.highlighted_option.prompt.plain == "› ETH/BTC"
        await pilot.press("2", "tab", "tab", "down")
        assert app.screen.focused.id == "headline-panel"
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        await pilot.press("shift+tab", "d")
        await settle(app, pilot)
        assert store.load() == (APPLE, SOL)
        assert "SOL/USDC" in text(app.screen, "#pair-title")

    http, app = make_app(good_response, store)
    async with http, app.run_test() as pilot:
        await settle(app, pilot)
        assert "AAPLB/USDT" in text(app.screen, "#pair-title")
        await pilot.press("d", "d")
        await settle(app, pilot)
        assert text(app.screen, "#pair-title") == "Watchlist is empty"
        assert store.load() == ()


async def test_price_and_news_tabs_follow_the_watchlist_and_allow_timeframe_changes(tmp_path):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((APPLE, ETH))
    history_calls = []

    def handler(request):
        if request.url.path.endswith("klines"):
            history_calls.append((request.url.params["symbol"], request.url.params["interval"]))
        return good_response(request)

    http, app = make_app(handler, store)
    async with http, app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        tabs = app.screen.query_one(TabbedContent)
        timeframes = app.screen.query_one("#timeframes", Tabs)
        chart = app.screen.query_one(CandleChart)
        assert tabs.active == "price-tab"
        assert chart.content_size.height >= 4
        assert "█" in chart.render().plain
        assert timeframes.active == "interval-1h"
        assert history_calls == [(APPLE.symbol, "1h")]
        await pilot.resize_terminal(32, 12)
        await pilot.pause()
        assert "Enlarge the terminal" in chart.render().plain
        await pilot.resize_terminal(80, 24)
        await pilot.pause()
        assert "█" in chart.render().plain
        assert history_calls == [(APPLE.symbol, "1h")]

        assert await pilot.click("#interval-5m")
        await settle(app, pilot)
        assert timeframes.active == "interval-5m"
        assert history_calls[-1] == (APPLE.symbol, "5m")
        await pilot.press("right")
        await settle(app, pilot)
        assert timeframes.active == "interval-15m"
        assert history_calls[-1] == (APPLE.symbol, "15m")

        assert await pilot.click(tabs.get_tab("news-tab"))
        assert tabs.active == "news-tab"
        assert await pilot.click("#watchlist", offset=(1, 0))
        await pilot.press("down")
        await settle(app, pilot)
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        assert tabs.active == "news-tab"
        await pilot.press("1")
        assert tabs.active == "price-tab"
        assert "Price: 10.5 BTC" in text(app.screen, "#price")
        assert history_calls[-1] == (ETH.symbol, "15m")


async def test_chart_keys_pan_loaded_history_and_keep_view_across_refresh(tmp_path):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((ETH, APPLE))
    offset = 0
    history_calls = []
    opened_at = datetime(2026, 1, 12, tzinfo=UTC)

    def handler(request):
        if not request.url.path.endswith("klines"):
            return good_response(request)
        interval = request.url.params["interval"]
        step = Timeframe(interval).duration
        history_calls.append((request.url.params["symbol"], interval))
        return httpx.Response(200, json=[
            [int((opened_at + step * i).timestamp()) * 1000, "100", "108" if i < 1000 else "120", "92", "103"]
            for i in range(offset, offset + 1000)
        ])

    def right_edge(index, timeframe=Timeframe.HOURLY):
        return f"{opened_at + timeframe.duration * index:%m-%d %H:%M} UTC"

    http, app = make_app(handler, store)
    async with http, app.run_test(size=(136, 26)) as pilot:
        await settle(app, pilot)
        chart = app.screen.query_one(CandleChart)
        latest = chart.render().plain
        assert latest.splitlines()[0].count("│") > 60
        assert latest.endswith(right_edge(999))
        await pilot.press("tab", "tab", "tab")
        assert app.screen.focused is chart

        await pilot.press("left")
        older = chart.render().plain
        assert older != latest and not older.endswith(right_edge(999))
        await pilot.press("right")
        assert chart.render().plain == latest

        await pilot.press("left", "+")
        zoomed = chart.render().plain
        assert zoomed != older and zoomed.splitlines()[-1] == older.splitlines()[-1]
        assert zoomed.splitlines()[0].endswith("106.4")
        await pilot.press("-")
        assert chart.render().plain == older
        await pilot.press("+")
        assert history_calls == [(ETH.symbol, "1h")]

        offset = 1
        await pilot.press("r")
        await settle(app, pilot)
        assert chart.render().plain == zoomed
        assert history_calls == [(ETH.symbol, "1h")] * 2

        await pilot.resize_terminal(80, 24)
        await pilot.pause()
        assert chart.render().plain.splitlines()[-1].split(" → ")[-1] == zoomed.splitlines()[-1].split(" → ")[-1]
        await pilot.press("end")
        assert chart.render().plain.endswith(right_edge(1000))
        assert chart.render().plain.splitlines()[0].endswith("106.4")
        await pilot.press("0")
        assert chart.render().plain.splitlines()[0].endswith("120")
        offset = 2
        await pilot.press("r")
        await settle(app, pilot)
        assert chart.render().plain.endswith(right_edge(1001))

        await pilot.press("left", "+")
        assert await pilot.click("#interval-15m")
        await settle(app, pilot)
        assert chart.render().plain.endswith(right_edge(1001, Timeframe.FIFTEEN_MINUTES))
        assert chart.render().plain.splitlines()[0].endswith("120")

        assert await pilot.click(chart, offset=(1, 1))
        assert app.screen.focused is chart
        await pilot.press("left", "+")
        assert await pilot.click("#watchlist", offset=(1, 0))
        await pilot.press("down")
        await settle(app, pilot)
        assert history_calls[-1] == (APPLE.symbol, "15m")
        assert chart.render().plain.endswith(right_edge(1001, Timeframe.FIFTEEN_MINUTES))
        assert chart.render().plain.splitlines()[0].endswith("120")


@pytest.mark.parametrize("show_url", [False, True])
async def test_news_source_link_opens_in_browser(tmp_path, monkeypatch, show_url):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((ETH,))
    http, app = make_app(good_response, store)
    opened = []
    monkeypatch.setattr(app, "open_url", opened.append)

    async with http, app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        await pilot.press("2")
        if show_url:
            await pilot.press("l")
            assert URL in text(app.screen, "#headlines")
        else:
            assert "Source link" in text(app.screen, "#headlines")
        assert await pilot.click("#headlines", offset=(0, 0))
        assert opened == []
        assert await pilot.click("#headlines", offset=(0, 2))
        assert opened == [URL]


@pytest.mark.parametrize("failed", ["price", "history", "news"])
async def test_partial_failures_leave_other_feeds_usable_then_refresh(tmp_path, failed):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((ETH,))
    recovered = False

    def handler(request):
        feed = {"price": "price", "klines": "history", "search": "news"}[request.url.path.split("/")[-1]]
        if feed == failed and not recovered:
            return httpx.Response(503)
        if recovered and feed == "news":
            return httpx.Response(200, text="<rss><channel/></rss>")
        if recovered and feed == "history":
            return httpx.Response(200, json=[])
        return good_response(request)

    http, app = make_app(handler, store)
    async with http, app.run_test() as pilot:
        await settle(app, pilot)
        chart = app.screen.query_one(CandleChart)
        if failed == "price":
            assert text(app.screen, "#price") == "Price unavailable: Binance returned HTTP 503"
        else:
            assert "Price: 10.5 BTC" in text(app.screen, "#price")
        if failed == "history":
            assert chart.render().plain == "Price history unavailable: Binance returned HTTP 503"
        else:
            assert "█" in chart.render().plain
        await pilot.press("2")
        if failed == "news":
            assert text(app.screen, "#headlines") == "News unavailable: Google News returned HTTP 503"
        else:
            assert "Test Wire" in text(app.screen, "#headlines")
        recovered = True
        await pilot.press("r")
        await settle(app, pilot)
        assert text(app.screen, "#headlines") == "No usable headlines in the past 7 days."
        await pilot.press("1")
        assert "Price: 10.5 BTC" in text(app.screen, "#price")
        assert chart.render().plain == "No price history available for this timeframe."


@pytest.mark.parametrize("change", ["pair", "timeframe"])
@pytest.mark.parametrize("notification_pending", [False, True])
async def test_history_does_not_display_late_candles_after_switching(tmp_path, change, notification_pending):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((APPLE, ETH))
    waiting, release = asyncio.Event(), asyncio.Event()

    async def handler(request):
        if not request.url.path.endswith("klines"):
            return good_response(request)
        frame = request.url.params["interval"]
        if (request.url.params["symbol"], frame) == (APPLE.symbol, "1h"):
            waiting.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                await release.wait()
            return candle_response(700)
        return candle_response(100, timeframe=frame)

    http, app = make_app(handler, store)
    async with http, app.run_test(size=(80, 24)) as pilot:
        try:
            await asyncio.wait_for(waiting.wait(), timeout=2)
            await pilot.pause()
            chart = app.screen.query_one(CandleChart)
            assert chart.render().plain == "Loading price history…"
            assert "Price: 10.5 USDT" in text(app.screen, "#price")
            assert "Test Wire" in text(app.screen, "#headlines")

            if notification_pending:
                if change == "pair":
                    control = app.screen.query_one("#watchlist", OptionList)
                    with control.prevent(OptionList.OptionHighlighted):
                        control.highlighted = 1
                    message = OptionList.OptionHighlighted(control, control.highlighted_option, 1)
                else:
                    control = app.screen.query_one("#timeframes", Tabs)
                    with control.prevent(Tabs.TabActivated):
                        control.active = "interval-1d"
                    message = Tabs.TabActivated(control, control.active_tab)
                release.set()
                await settle(app, pilot)
                assert chart.render().plain == "Loading price history…"
                control.post_message(message)
            elif change == "pair":
                await pilot.press("down")
            else:
                assert await pilot.click("#interval-1d")
            await pilot.pause()
            assert "105" in chart.render().plain
        finally:
            release.set()
        await settle(app, pilot)
        assert "105" in chart.render().plain
        assert "705" not in chart.render().plain


async def test_search_failure_does_not_remove_or_block_saved_pairs(tmp_path):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((APPLE, ETH))

    def handler(request):
        if request.url.path.endswith("exchangeInfo"):
            return httpx.Response(451)
        return good_response(request)

    http, app = make_app(handler, store)
    async with http, app.run_test() as pilot:
        await pilot.press("slash", "e", "t", "h")
        await settle(app, pilot)
        message = text(app.screen, "#search-status")
        assert "Pair catalog unavailable" in message and "451" in message
        await pilot.press("escape", "end")
        await settle(app, pilot)
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        assert "Price: 10.5 BTC" in text(app.screen, "#price")
        assert store.load() == (APPLE, ETH)


async def test_navigation_does_not_wait_for_news_or_display_late_results(tmp_path):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((APPLE, ETH))
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def handler(request):
        if '"Apple"' in request.url.params.get("q", ""):
            waiting.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                await release.wait()
            return news_response("Late Apple news")
        if request.url.host == "news.google.com":
            return news_response("Ethereum news")
        return good_response(request)

    http, app = make_app(handler, store)
    try:
        async with http, app.run_test() as pilot:
            try:
                await asyncio.wait_for(waiting.wait(), timeout=2)
                await pilot.pause()
                assert "Price: 10.5 USDT" in text(app.screen, "#price")
                assert text(app.screen, "#headlines") == "Loading headlines…"
                await pilot.press("slash")
                await pilot.pause()
                assert isinstance(app.screen, PairPicker)
                await pilot.press("escape", "down")
                await pilot.pause()
                assert "ETH/BTC" in text(app.screen, "#pair-title")
                assert "Ethereum news" in text(app.screen, "#headlines")
            finally:
                release.set()
            await settle(app, pilot)
            assert "Ethereum news" in text(app.screen, "#headlines")
            assert "Late Apple news" not in text(app.screen, "#headlines")
    finally:
        release.set()


async def test_corrupt_watchlist_is_reported_and_never_overwritten(tmp_path):
    path = tmp_path / "watchlist.json"
    path.write_text("bad watchlist")
    http, app = make_app(good_response, Watchlist(path))
    async with http, app.run_test() as pilot:
        assert text(app.screen, "#pair-title") == "Watchlist unavailable"
        assert "has not been changed" in text(app.screen, "#notice")
        await pilot.press("slash", "d", "r")
        assert isinstance(app.screen, TrackerScreen)
        assert path.read_text() == "bad watchlist"


async def test_failed_save_keeps_selected_pair(tmp_path, monkeypatch):
    store = Watchlist(tmp_path / "watchlist.json")
    store.save((ETH,))

    def fail_save(pairs):
        raise WatchlistError("Could not save")

    monkeypatch.setattr(store, "save", fail_save)
    http, app = make_app(good_response, store)
    async with http, app.run_test() as pilot:
        await pilot.press("d")
        await settle(app, pilot)
        assert "Watchlist unchanged" in text(app.screen, "#notice")
        assert "ETH/BTC" in text(app.screen, "#pair-title")
        assert store.load() == (ETH,)
