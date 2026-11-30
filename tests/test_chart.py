from datetime import UTC, datetime, timedelta
from decimal import Decimal

from market_tracker.chart import render_candles
from market_tracker.models import Candle, Timeframe

_OPEN = datetime(2026, 1, 12, tzinfo=UTC)


def candle(hour, opening, high, low, closing):
    return Candle(_OPEN + timedelta(hours=hour), *(Decimal(value) for value in (opening, high, low, closing)))


def test_candlestick_wicks_bodies_price_labels_and_time_gap():
    candles = (candle(0, 11, 14, 10, 13), candle(2, 13, 14, 10, 11))
    lines = render_candles(candles, Timeframe.HOURLY, 40, 6).plain.splitlines()
    assert lines[0] == "│┄│ 14"
    assert lines[1] == "█ ▓"
    assert lines[2] == "█┄▓ 12"
    assert lines[4] == "│┄│ 10"
    assert lines[5] == "01-12 00:00 → 01-12 02:00 UTC"


def test_flat_subunit_prices_stay_readable():
    tiny = "0.000000000123456"
    candles = (candle(0, tiny, tiny, tiny, tiny),)
    plot = render_candles(candles, Timeframe.HOURLY, 42, 5).plain
    assert "━" in plot
    assert "1.23456e-10" in plot
    assert "01-12 00:00 UTC" in plot


def test_narrow_axis_uses_scientific_notation_for_small_price_changes():
    candles = (candle(0, "0.00001001", "0.00001004", "0.00001001", "0.00001003"),)
    plot = render_candles(candles, Timeframe.HOURLY, 27, 7).plain
    assert "1.001e-5" in plot
    assert "1.004e-5" in plot


def test_visible_window_excludes_old_prices_and_asks_for_room_if_too_small():
    candles = (candle(0, 99, 100, 98, 99), candle(23, 2, 3, 1, 2))
    plot = render_candles(candles, Timeframe.HOURLY, 20, 5).plain
    assert " 3\n" in plot
    assert "100" not in plot
    assert "01-12 23:00 UTC" in plot
    assert "Enlarge the terminal" in render_candles(candles, Timeframe.HOURLY, 12, 5).plain
    assert "Enlarge the terminal" in render_candles(candles, Timeframe.HOURLY, 20, 3).plain


def test_historical_window_stops_at_the_first_candle_and_handles_gaps():
    candles = (candle(0, 9, 10, 8, 9), candle(100, 99, 100, 98, 99))
    earliest = render_candles(candles, Timeframe.HOURLY, 32, 5, end=_OPEN - timedelta(hours=1)).plain
    assert earliest.endswith("01-12 00:00 → 01-12 20:00 UTC")
    assert " 10\n" in earliest and "100" not in earliest
    gap = render_candles(candles, Timeframe.HOURLY, 32, 5, end=_OPEN + timedelta(hours=70)).plain
    assert "No candles" in gap
    assert gap.endswith("01-14 02:00 → 01-14 22:00 UTC")


def test_fixed_price_range_clips_wicks_without_drawing_out_of_range_bodies():
    candles = (candle(0, 1, 15, 1, 2), candle(1, 20, 24, 19, 23), candle(2, 3, 12, 2, 7))
    lines = render_candles(
        candles, Timeframe.HOURLY, 40, 6, price_range=(Decimal(4), Decimal(10)),
    ).plain.splitlines()
    assert lines[0] == "│┄│ 10"
    assert lines[2] == "│┄█ 7"
    assert lines[4] == "│┄█ 4"
