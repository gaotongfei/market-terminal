from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Footer, Input, OptionList, Static, Tab, TabbedContent, TabPane, Tabs
from textual.widgets.option_list import Option
from textual.worker import get_current_worker

from .chart import CandleChart
from .models import Headline, Pair, Timeframe, search_pairs
from .providers import NEWS_DAYS, Binance, GoogleNews, ProviderError
from .watchlist import Watchlist, WatchlistError


class PairPicker(ModalScreen[Pair | None]):
    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("down", "results", show=False)]

    def __init__(self, market: Binance, tracked: tuple[Pair, ...]) -> None:
        super().__init__()
        self._market = market
        self._tracked = {pair.symbol for pair in tracked}
        self._catalog: tuple[Pair, ...] | None = None
        self._matches: list[Pair] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="picker"):
            yield Static("Find a Binance Spot pair", classes="heading")
            yield Input(placeholder="e.g. ETH/BTC, SOL, AAPLB", id="pair-query", max_length=80)
            yield Static("Loading Binance Spot catalog…", id="search-status", markup=False)
            yield OptionList(id="pair-results")
            yield Static("↓ Choose result   Enter Track   Esc Cancel", classes="muted")

    def on_mount(self) -> None:
        self.query_one(Input).focus()
        self._load_catalog()

    @work
    async def _load_catalog(self) -> None:
        try:
            self._catalog = await self._market.catalog()
        except ProviderError as error:
            if not get_current_worker().is_cancelled:
                self.query_one("#search-status", Static).update(
                    f"Pair catalog unavailable: {error}. Press Esc, then / to retry."
                )
        else:
            if not get_current_worker().is_cancelled:
                self._show_matches()

    @on(Input.Changed)
    def _show_matches(self) -> None:
        if self._catalog is None:
            return
        query = self.query_one(Input).value.strip()
        self._matches = search_pairs(self._catalog, query)
        results = self.query_one(OptionList)
        results.clear_options().add_options(
            Option(Text(pair.label + (" · bStock" if pair.is_bstock else "")
                        + (" · tracked" if pair.symbol in self._tracked else "")), id=pair.symbol)
            for pair in self._matches
        )
        if self._matches:
            results.highlighted = 0
            count = len(self._matches)
            message = f"{count} matching {'pair' if count == 1 else 'pairs'}"
        elif query:
            message = "No matching active Binance Spot pair. Try a symbol like ETH/BTC."
        else:
            message = "Type a symbol, base asset, or known name to search."
        self.query_one("#search-status", Static).update(message)

    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(Input.Submitted)
    def action_results(self) -> None:
        if self._matches:
            self.query_one(OptionList).focus()

    @on(OptionList.OptionSelected)
    def choose_result(self, event: OptionList.OptionSelected) -> None:
        pair = next((match for match in self._matches if match.symbol == event.option_id), None)
        if pair is not None:
            self.dismiss(pair)


def _news_text(items: tuple[Headline, ...], show_urls: bool) -> Text:
    text = Text()
    for index, item in enumerate(items):
        if index:
            text.append("\n\n")
        text.append(item.title, style="bold")
        text.append(f"\n{item.publisher} · {item.published_at:%Y-%m-%d %H:%M} UTC\n")
        text.append(
            item.url if show_urls else "Source link ↗",
            style=Style(underline=True, meta={"@click": ("screen.open_news_source", (item.url,))}),
        )
    return text


class TrackerScreen(Screen[None]):
    BINDINGS = [
        Binding("1", "show_tab('price-tab')", "Price"),
        Binding("2", "show_tab('news-tab')", "News"),
        Binding("slash", "search", "Find pair", key_display="/"),
        Binding("d", "remove", "Remove selected"),
        Binding("r", "refresh", "Refresh"),
        Binding("l", "toggle_links", "URLs"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, market: Binance, news: GoogleNews, store: Watchlist) -> None:
        super().__init__()
        self._market, self._news, self._store = market, news, store
        self._pairs: tuple[Pair, ...] = ()
        self._selected: Pair | None = None
        self._timeframe = Timeframe.HOURLY
        self._headlines: tuple[Headline, ...] = ()
        self._show_urls = False
        self._can_edit = True

    def compose(self) -> ComposeResult:
        yield Static(f"{self.app.title} · Binance Spot", id="masthead")
        with Horizontal(id="desk"):
            with Vertical(id="sidebar"):
                yield Static("Watchlist", classes="heading")
                yield OptionList(id="watchlist")
                yield Static("↑↓ Switch pair", classes="muted")
            with Vertical(id="detail"):
                yield Static(id="pair-title", classes="heading", markup=False)
                yield Static(id="pair-kind", classes="muted", markup=False)
                with TabbedContent(initial="price-tab", id="detail-tabs"):
                    with TabPane("Price", id="price-tab"):
                        yield Static(id="price", markup=False)
                        yield Static(id="history-heading", classes="heading", markup=False)
                        yield Tabs(*(Tab(frame.value, id=f"interval-{frame.value}") for frame in Timeframe),
                                   active=f"interval-{self._timeframe.value}", id="timeframes")
                        yield CandleChart(id="price-history")
                        yield Static("Tab: chart · ←/→ Pan · +/− Price · 0 Fit · End Latest",
                                     id="chart-help", classes="muted", markup=False)
                    with TabPane("News", id="news-tab"):
                        with VerticalScroll(id="headline-panel"):
                            yield Static("Recent headlines · Google News", classes="heading")
                            yield Static(id="headlines", markup=False)
        yield Static(id="notice", classes="muted", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        try:
            self._set_watchlist(self._store.load())
        except WatchlistError as error:
            self._can_edit = False
            self._notice(f"{error}. Fix the file and restart; it has not been changed.")
        self._select(self._pairs[0] if self._pairs else None)
        self.query_one("#watchlist", OptionList).focus()
        self.set_interval(30, self._refresh_market)
        self.set_interval(300, self._refresh_news)

    def _notice(self, value: str) -> None:
        self.query_one("#notice", Static).update(value)

    def _set_watchlist(self, pairs: tuple[Pair, ...]) -> None:
        self._pairs = pairs
        self.query_one("#watchlist", OptionList).set_options(
            Option(Text(f"  {pair.label}"), id=pair.symbol) for pair in pairs
        )

    def _select(self, pair: Pair | None) -> None:
        options = self.query_one("#watchlist", OptionList)
        previous = self._selected
        if previous is not None and previous != pair and previous in self._pairs:
            options.replace_option_prompt(previous.symbol, Text(f"  {previous.label}"))
        self._selected = pair
        self._headlines = ()
        title = self.query_one("#pair-title", Static)
        kind = self.query_one("#pair-kind", Static)
        price = self.query_one("#price", Static)
        headlines = self.query_one("#headlines", Static)
        panel = self.query_one("#headline-panel", VerticalScroll)
        self.query_one("#detail-tabs", TabbedContent).display = pair is not None
        if pair is None:
            for group in ("price", "history", "news"):
                self.workers.cancel_group(self, group)
            self.query_one(CandleChart).reset_history(self._timeframe)
            title.update("Watchlist is empty" if self._can_edit else "Watchlist unavailable")
            kind.update("Press / to find and track an active Binance Spot pair." if self._can_edit else "")
            price.update("")
            headlines.update("")
        else:
            options.replace_option_prompt(pair.symbol, Text(f"› {pair.label}"))
            options.highlighted = self._pairs.index(pair)
            title.update(pair.label if pair.name == pair.base else f"{pair.label} · {pair.name}")
            kind.update("Binance bStock · tokenized exposure, not a share quote" if pair.is_bstock
                        else "Binance Spot pair")
            price.update("Price: loading…")
            self.query_one("#history-heading", Static).update(f"Price history · {pair.quote}")
            self.query_one(CandleChart).reset_history(self._timeframe, status="Loading price history…")
            headlines.update("Loading headlines…")
            panel.scroll_home(animate=False)
            self.action_refresh()

    def _save(self, pairs: tuple[Pair, ...]) -> bool:
        try:
            self._store.save(pairs)
        except WatchlistError as error:
            self._notice(f"{error}. Watchlist unchanged.")
            return False
        self._set_watchlist(pairs)
        return True

    def action_search(self) -> None:
        if self._can_edit:
            self.app.push_screen(PairPicker(self._market, self._pairs), self._track)

    def _track(self, pair: Pair | None) -> None:
        if pair is None:
            return
        existing = next((tracked for tracked in self._pairs if tracked.symbol == pair.symbol), None)
        if existing is not None:
            self._select(existing)
            self._notice(f"{existing.label} is already tracked.")
        elif self._save((*self._pairs, pair)):
            self._select(pair)
            self._notice(f"Tracking {pair.label}.")
        self.query_one("#watchlist", OptionList).focus()

    @on(OptionList.OptionHighlighted, "#watchlist")
    def switch_pair(self, event: OptionList.OptionHighlighted) -> None:
        if event.option is not event.option_list.highlighted_option:
            return
        pair = self._pairs[event.option_index]
        if pair != self._selected:
            self._notice("")
            self._select(pair)

    def action_remove(self) -> None:
        if (pair := self._selected) is None:
            return
        index = self._pairs.index(pair)
        pairs = tuple(tracked for tracked in self._pairs if tracked != pair)
        if self._save(pairs):
            self._select(pairs[min(index, len(pairs) - 1)] if pairs else None)
            self._notice(f"Removed {pair.label}.")

    def action_show_tab(self, tab: str) -> None:
        if self._selected is not None:
            self.query_one("#detail-tabs", TabbedContent).active = tab

    @on(Tabs.TabActivated, "#timeframes")
    def switch_timeframe(self, event: Tabs.TabActivated) -> None:
        if event.tab.id is None or event.tab.id != event.tabs.active:
            return
        timeframe = Timeframe(event.tab.id.removeprefix("interval-"))
        if timeframe != self._timeframe:
            self._timeframe = timeframe
            if self._selected is not None:
                self.query_one(CandleChart).reset_history(timeframe, status="Loading price history…")
                self._read_history(self._selected, timeframe)

    def action_refresh(self) -> None:
        self._refresh_market()
        self._refresh_news()

    def action_toggle_links(self) -> None:
        self._show_urls = not self._show_urls
        if self._headlines:
            self.query_one("#headlines", Static).update(_news_text(self._headlines, self._show_urls))

    def action_open_news_source(self, url: str) -> None:
        if any(item.url == url for item in self._headlines):
            self.app.open_url(url)

    def action_quit(self) -> None:
        self.app.exit()

    def _refresh_market(self) -> None:
        if self._selected is not None:
            self._read_price(self._selected)
            self._read_history(self._selected, self._timeframe)

    def _refresh_news(self) -> None:
        if self._selected is not None:
            self._read_news(self._selected)

    def _is_current_pair(self, pair: Pair) -> bool:
        highlighted = self.query_one("#watchlist", OptionList).highlighted_option
        return self._selected == pair and highlighted is not None and highlighted.id == pair.symbol

    @work(group="price", exclusive=True)
    async def _read_price(self, pair: Pair) -> None:
        try:
            quote = await self._market.price(pair)
            text = f"Price: {quote.display_amount} {pair.quote} · fetched {quote.fetched_at:%H:%M:%S} UTC"
        except ProviderError as error:
            text = f"Price unavailable: {error}"
        if not get_current_worker().is_cancelled and self._is_current_pair(pair):
            self.query_one("#price", Static).update(text)

    @work(group="history", exclusive=True)
    async def _read_history(self, pair: Pair, timeframe: Timeframe) -> None:
        try:
            candles = await self._market.candles(pair, timeframe)
            status = "No price history available for this timeframe."
        except ProviderError as error:
            candles = ()
            status = f"Price history unavailable: {error}"
        if (not get_current_worker().is_cancelled and self._is_current_pair(pair)
                and self._timeframe == timeframe
                and self.query_one("#timeframes", Tabs).active == f"interval-{timeframe.value}"):
            self.query_one(CandleChart).show_history(candles, status=status)

    @work(group="news", exclusive=True)
    async def _read_news(self, pair: Pair) -> None:
        try:
            items = await self._news.headlines(pair)
            status = f"No usable headlines in the past {NEWS_DAYS} days."
        except ProviderError as error:
            items = ()
            status = f"News unavailable: {error}"
        if not get_current_worker().is_cancelled and self._is_current_pair(pair):
            self._headlines = items
            self.query_one("#headlines", Static).update(_news_text(items, self._show_urls) if items else status)


class TrackerApp(App[None]):
    TITLE = "Market Terminal"
    CSS_PATH = "tracker.tcss"
    ENABLE_COMMAND_PALETTE = False

    def __init__(self, market: Binance, news: GoogleNews, store: Watchlist) -> None:
        super().__init__()
        self._tracker = TrackerScreen(market, news, store)

    def get_default_screen(self) -> TrackerScreen:
        return self._tracker
