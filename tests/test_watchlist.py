from pathlib import Path

import pytest

from market_tracker.models import Pair
from market_tracker.watchlist import Watchlist, WatchlistError, default_path

PAIRS = (Pair("ETHBTC", "ETH", "BTC"), Pair("新币USDC", "新币", "USDC"))


def test_returns_empty_without_creating_a_file(tmp_path):
    path = tmp_path / "tracker" / "watchlist.json"
    assert Watchlist(path).load() == ()
    assert not path.parent.exists()


def test_persists_order_additions_and_removals_across_instances(tmp_path):
    path = tmp_path / "tracker" / "watchlist.json"
    legacy = tmp_path / "data" / "trader.sqlite"
    legacy.parent.mkdir()
    legacy.write_bytes(b"old user data")
    Watchlist(path).save(PAIRS)
    assert Watchlist(path).load() == PAIRS
    Watchlist(path).save(PAIRS[1:])
    assert Watchlist(path).load() == PAIRS[1:]
    Watchlist(path).save(())
    assert Watchlist(path).load() == ()
    assert legacy.read_bytes() == b"old user data"


@pytest.mark.parametrize("contents", [
    b"\xff", b"oops", b"null", b"[{}]", b'{"ETHBTC": 1}',
    b'[{"symbol": "ETHBTC", "base": "ETH", "quote": "BTC"},'
    b' {"symbol": "ETHBTC", "base": "ETH", "quote": "BTC"}]',
])
def test_reports_invalid_storage_and_leaves_it_untouched(tmp_path, contents):
    path = tmp_path / "watchlist.json"
    path.write_bytes(contents)
    with pytest.raises(WatchlistError, match="watchlist"):
        Watchlist(path).load()
    assert path.read_bytes() == contents


def test_failed_atomic_replace_leaves_last_saved_list(tmp_path, monkeypatch):
    path = tmp_path / "watchlist.json"
    store = Watchlist(path)
    store.save(PAIRS)

    def fail_replace(source, target):
        raise PermissionError(target)

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(WatchlistError, match="Could not save"):
        store.save(())
    assert store.load() == PAIRS
    assert list(tmp_path.iterdir()) == [path]


def test_uses_absolute_xdg_data_home_not_project_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert default_path() == tmp_path / "agentic-trader-terminal" / "watchlist.json"
    monkeypatch.setenv("XDG_DATA_HOME", "relative-path")
    assert default_path() == Path.home() / ".local/share/agentic-trader-terminal/watchlist.json"
