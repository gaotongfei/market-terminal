from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext

from rich.text import Text
from textual.binding import Binding
from textual.events import Resize
from textual.widget import Widget

from .models import Candle, Timeframe


_MIN_WIDTH = 16
_MIN_HEIGHT = 4
_PriceRange = tuple[Decimal, Decimal]


@dataclass(frozen=True, slots=True)
class _CandleWindow:
    start: datetime
    end: datetime
    columns: int
    points: dict[int, Candle]

    def fitted_prices(self) -> _PriceRange | None:
        if self.points:
            return (min(candle.low for candle in self.points.values()),
                    max(candle.high for candle in self.points.values()))
        return None


def _axis_width(width: int) -> int:
    return min(15, width // 3)


def _visible_window(candles: tuple[Candle, ...], timeframe: Timeframe, width: int,
                    end: datetime | None) -> _CandleWindow:
    step = timeframe.duration
    oldest, latest = candles[0].opened_at, candles[-1].opened_at
    span = (latest - oldest) // step + 1
    columns = min(span, width - _axis_width(width) - 1)
    last_slot = min(span - 1, max(columns - 1, (end - oldest) // step)) if end is not None else span - 1
    start = oldest + step * (last_slot + 1 - columns)
    end = oldest + step * last_slot
    points = {(candle.opened_at - start) // step: candle for candle in candles if start <= candle.opened_at <= end}
    return _CandleWindow(start, end, columns, points)


def render_candles(candles: tuple[Candle, ...], timeframe: Timeframe, width: int, height: int, *,
                   end: datetime | None = None, price_range: _PriceRange | None = None) -> Text:
    if width < _MIN_WIDTH or height < _MIN_HEIGHT:
        return Text("Enlarge the terminal to see the chart.")

    window = _visible_window(candles, timeframe, width, end)
    limits = price_range or window.fitted_prices()
    plot_height = height - 1
    result = Text(no_wrap=True, overflow="crop")
    if limits is None:
        result.append("No candles in this window." + "\n" * plot_height)
    else:
        _render_plot(result, window, limits, plot_height, _axis_width(width))

    pattern = "%m-%d %H:%M" if timeframe.duration.days == 0 else "%Y-%m-%d"
    times = f"{window.start:{pattern}} → {window.end:{pattern}} UTC"
    result.append(times if window.columns > 1 and len(times) <= width else f"{window.end:{pattern}} UTC", style="dim")
    return result


def _render_plot(result: Text, window: _CandleWindow, limits: _PriceRange, height: int, axis_width: int) -> None:
    low, high = limits
    middle = (height - 1) // 2
    with localcontext(prec=80):
        spread = high - low

        def row(price: Decimal) -> int:
            price = min(high, max(low, price))
            return round((high - price) * (height - 1) / spread) if spread else middle

        ticks = {0: high, middle: high - spread * middle / (height - 1), height - 1: low} if spread else {middle: high}
        labels = _axis_labels(ticks, axis_width)
        grid = [[("┄", "dim") if y in ticks else (" ", "") for _ in range(window.columns)] for y in range(height)]
        for x, candle in window.points.items():
            if candle.high < low or candle.low > high:
                continue
            body_low, body_high = sorted((candle.open, candle.close))
            color = "green" if candle.close >= candle.open else "red"
            body = "━" if body_low == body_high else "█" if color == "green" else "▓"
            body_rows = range(row(body_high), row(body_low) + 1) if body_high >= low and body_low <= high else ()
            for y in range(row(candle.high), row(candle.low) + 1):
                grid[y][x] = (body if y in body_rows else "│", color)

    for y, line in enumerate(grid):
        for glyph, style in line:
            result.append(glyph, style=style)
        if y in labels:
            result.append(f" {labels[y]}", style="dim")
        result.append("\n")


def _axis_labels(ticks: dict[int, Decimal], width: int) -> dict[int, str]:
    def fit(prices: dict[int, Decimal]) -> dict[int, str]:
        for scientific in (False, True):
            for precision in (6, 5, 4, 3, *range(7, 16)):
                labels = {}
                for y, price in prices.items():
                    rounded = Decimal(format(price, f".{precision}g")).normalize()
                    notation = "e" if scientific or not -5 <= rounded.adjusted() <= 7 else "f"
                    labels[y] = format(rounded, notation)
                if all(len(label) <= width for label in labels.values()) and len(set(labels.values())) == len(labels):
                    return labels
        return {}

    labels = fit(ticks)
    if not labels and len(ticks) > 2:
        labels = fit({y: ticks[y] for y in (min(ticks), max(ticks))})
    return labels


class CandleChart(Widget, can_focus=True):
    BINDINGS = [
        Binding("left", "pan(-1)", show=False),
        Binding("right", "pan(1)", show=False),
        Binding("plus", "zoom_price(1)", show=False),
        Binding("minus", "zoom_price(-1)", show=False),
        Binding("0", "fit_price", show=False),
        Binding("end", "latest", show=False),
    ]

    def __init__(self, *, id: str) -> None:
        super().__init__(id=id)
        self._timeframe = Timeframe.HOURLY
        self._candles: tuple[Candle, ...] = ()
        self._status = ""
        self._end: datetime | None = None
        self._price_range: _PriceRange | None = None

    def reset_history(self, timeframe: Timeframe, *, status: str = "") -> None:
        self._timeframe = timeframe
        self._end = self._price_range = None
        self.show_history(status=status)

    def show_history(self, candles: tuple[Candle, ...] = (), *, status: str = "") -> None:
        self._candles, self._status = candles, status
        self.refresh()

    def _window(self) -> _CandleWindow | None:
        if self._candles and self.content_size.width >= _MIN_WIDTH and self.content_size.height >= _MIN_HEIGHT:
            return _visible_window(self._candles, self._timeframe, self.content_size.width, self._end)
        return None

    def action_pan(self, direction: int) -> None:
        if (window := self._window()) is None:
            return
        oldest, latest = self._candles[0].opened_at, self._candles[-1].opened_at
        distance = self._timeframe.duration * max(1, window.columns // 4)
        if direction < 0:
            end = window.end - min(distance, window.start - oldest)
        else:
            end = window.end + min(distance, latest - window.end)
        self._end = None if end == latest else end
        self.refresh()

    def action_zoom_price(self, direction: int) -> None:
        if (window := self._window()) is None or (limits := self._price_range or window.fitted_prices()) is None:
            return
        low, high = limits
        with localcontext(prec=80):
            center = (low + high) / 2
            spread = (high - low) or center / 50
            factor = Decimal("0.8") if direction > 0 else Decimal("1.25")
            radius = spread * factor / 2
            lower, upper = max(Decimal(0), center - radius), center + radius
            if lower < upper:
                self._price_range = lower, upper
                self.refresh()

    def action_fit_price(self) -> None:
        self._price_range = None
        self.refresh()

    def action_latest(self) -> None:
        self._end = None
        self.refresh()

    def on_resize(self, event: Resize) -> None:
        self.refresh()

    def render(self) -> Text:
        if not self._candles:
            return Text(self._status)
        return render_candles(self._candles, self._timeframe, self.content_size.width, self.content_size.height,
                              end=self._end, price_range=self._price_range)
