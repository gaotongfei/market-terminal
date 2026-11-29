import json
import os
from contextlib import suppress
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import Pair


class WatchlistError(Exception):
    """Local watchlist data could not be read or saved."""


def default_path() -> Path:
    data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not data_home.is_absolute():
        data_home = Path.home() / ".local" / "share"
    return data_home / "agentic-trader-terminal" / "watchlist.json"


class Watchlist:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> tuple[Pair, ...]:
        try:
            contents = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ()
        except (OSError, UnicodeError) as error:
            raise WatchlistError(f"Could not read {self.path}") from error
        try:
            rows = json.loads(contents)
            if not isinstance(rows, list):
                raise ValueError("expected a list")
            pairs = tuple(Pair(**row) for row in rows)
            if len({pair.symbol for pair in pairs}) != len(pairs):
                raise ValueError("duplicate pairs")
            return pairs
        except (ValueError, TypeError, RecursionError) as error:
            raise WatchlistError(f"Invalid watchlist file: {self.path}") from error

    def save(self, pairs: tuple[Pair, ...]) -> None:
        temp_path = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", dir=self.path.parent, encoding="utf-8",
                                    prefix=".watchlist-", delete=False) as temp:
                temp_path = Path(temp.name)
                json.dump([asdict(pair) for pair in pairs], temp, ensure_ascii=False, indent=2)
                temp.write("\n")
            temp_path.replace(self.path)
        except OSError as error:
            raise WatchlistError(f"Could not save {self.path}") from error
        finally:
            if temp_path is not None:
                with suppress(OSError):
                    temp_path.unlink(missing_ok=True)
