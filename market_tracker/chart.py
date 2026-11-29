from decimal import Decimal, localcontext

from rich.text import Text
from textual.events import Resize
from textual.widget import Widget

from .models import Candle, Timeframe


def render_candles(candles: tuple[Candle, ...], timeframe: Timeframe, width: int, height: int) -> Text:
    if width < 16 or height < 4:
        return Text("Enlarge the terminal to see the chart.")

    step = timeframe.duration
    newest = candles[-1].opened_at
    span = (newest - candles[0].opened_at) // step + 1
    plot_height = height - 1
    middle = (plot_height - 1) // 2

    # Reserve space before selecting the visible candles so the scale reflects only that window.
    axis_width = min(15, width // 3)
    columns = min(span, width - axis_width - 1)
    points: dict[int, Candle] = {}
    for candle in reversed(candles):
        offset = (newest - candle.opened_at) // step
        if offset >= columns:
            break
        points[columns - 1 - offset] = candle
    low = min(candle.low for candle in points.values())
    high = max(candle.high for candle in points.values())

    with localcontext(prec=80):
        spread = high - low

        def row(price: Decimal) -> int:
            return round((high - price) * (plot_height - 1) / spread) if spread else middle

        ticks = ({0: high, middle: high - spread * middle / (plot_height - 1), plot_height - 1: low}
                 if spread else {middle: high})
        labels = _axis_labels(ticks, axis_width)
        grid = [[("┄", "dim") if y in ticks else (" ", "") for _ in range(columns)]
                for y in range(plot_height)]
        for x, candle in points.items():
            top, bottom = row(max(candle.open, candle.close)), row(min(candle.open, candle.close))
            up = candle.close >= candle.open
            color = "green" if up else "red"
            body = "━" if candle.open == candle.close else "█" if up else "▓"
            for y in range(row(candle.high), row(candle.low) + 1):
                grid[y][x] = (body if top <= y <= bottom else "│", color)

    result = Text(no_wrap=True, overflow="crop")
    for y, line in enumerate(grid):
        for glyph, style in line:
            result.append(glyph, style=style)
        if y in labels:
            result.append(f" {labels[y]}", style="dim")
        result.append("\n")
    start = newest - step * (columns - 1)
    pattern = "%m-%d %H:%M" if step.days == 0 else "%Y-%m-%d"
    times = f"{start:{pattern}} → {newest:{pattern}} UTC"
    result.append(times if columns > 1 and len(times) <= width else f"{newest:{pattern}} UTC", style="dim")
    return result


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


class CandleChart(Widget):
    def __init__(self, *, id: str) -> None:
        super().__init__(id=id)
        self._timeframe = Timeframe.HOURLY
        self._candles: tuple[Candle, ...] = ()
        self._status = ""

    def show_history(self, timeframe: Timeframe, candles: tuple[Candle, ...] = (), *, status: str = "") -> None:
        self._timeframe, self._candles, self._status = timeframe, candles, status
        self.refresh()

    def on_resize(self, event: Resize) -> None:
        self.refresh()

    def render(self) -> Text:
        if not self._candles:
            return Text(self._status)
        return render_candles(self._candles, self._timeframe, self.content_size.width, self.content_size.height)
