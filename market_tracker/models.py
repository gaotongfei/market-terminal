from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

# BTech's ADGM disclosure (2026-11-20) and IBITB prospectus; see README.
_BSTOCKS = frozenset("""
AAOIB AAPLB ADBEB AGPUB ALABB AMATB AMCB AMDB AMZNB ANTB APPB ARMB ASMLB ASTSB
AVGOB AXTIB BABAB BBB BEB BMNRB BNCB BOTB BRKBB BSPB CBRSB COHRB COINB CRCLB
CRDOB CRMB CRWDB CRWVB CYPHB DELLB DJTB DRAMB EWJB EWTB EWYB EWZB EWZSB FLNCB
FWDIB GEVB GLWB GMEB GOOGLB GPROB GSB HIMSB HOODB HPEB IBITB IBMB INTCB INTWB
IRENB IWMB JPMB KORUB KSTRB LITEB LLYB MDBB MELIB METAB MRNAB MRVLB MSFTB MSTRB
MUB MUUB MVLLB NBISB NFLXB NOKB NUB NVDAB ORCLB PDDB PENGB PLTRB PYPLB QCOMB
QNTB QQQB RDDTB RKLBB SECZB SHAZB SKDDB SKHYB SKUUB SMCIB SMHB SNDKB SNXXB SOXLB
SOXSB SPCXB SPYB SQQQB STXB TMFB TQQQB TSLAB TSMB USARB USDEB UVXYB VSTB WDCB
WENB ZMB
""".split())
_NAMES = {
    "AAPLB": "Apple",
    "AMZNB": "Amazon",
    "GOOGLB": "Alphabet",
    "IBITB": "iShares Bitcoin Trust",
    "MSFTB": "Microsoft",
    "NVDAB": "NVIDIA",
    "TSLAB": "Tesla",
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
}


@dataclass(frozen=True, slots=True)
class Pair:
    symbol: str
    base: str
    quote: str

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and 0 < len(value) <= 64 and value.isalnum()
                   for value in (self.symbol, self.base, self.quote)):
            raise ValueError("Invalid Binance pair")

    @property
    def label(self) -> str:
        return f"{self.base}/{self.quote}"

    @property
    def name(self) -> str:
        return _NAMES.get(self.base, self.base)

    @property
    def is_bstock(self) -> bool:
        return self.base in _BSTOCKS

    @property
    def news_query(self) -> str:
        if self.is_bstock:
            underlying = _NAMES.get(self.base, self.base[:-1])
            return f'"{underlying}" market'
        return f'"{self.name}" crypto'


@dataclass(frozen=True, slots=True)
class Quote:
    amount: Decimal
    fetched_at: datetime

    @property
    def display_amount(self) -> str:
        text = format(self.amount, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text


class Timeframe(StrEnum):
    FIVE_MINUTES = "5m"
    FIFTEEN_MINUTES = "15m"
    HOURLY = "1h"
    FOUR_HOURS = "4h"
    DAILY = "1d"
    WEEKLY = "1w"

    @property
    def duration(self) -> timedelta:
        minutes_per_unit = {"m": 1, "h": 60, "d": 1440, "w": 10080}
        return timedelta(minutes=int(self.value[:-1]) * minutes_per_unit[self.value[-1]])


@dataclass(frozen=True, slots=True)
class Candle:
    opened_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True, slots=True)
class Headline:
    title: str
    publisher: str
    published_at: datetime
    url: str


def search_pairs(catalog: tuple[Pair, ...], query: str) -> list[Pair]:
    term = "".join(query.split()).casefold()
    symbol_term = term.replace("/", "")
    if not symbol_term:
        return []
    matches = []
    for pair in catalog:
        symbol = pair.symbol.casefold()
        keys = (pair.base.casefold(), "".join(pair.name.split()).casefold())
        if term == pair.label.casefold() or symbol_term == symbol:
            rank = 0
        elif term in keys:
            rank = 1
        elif symbol.startswith(symbol_term) or any(key.startswith(term) for key in keys):
            rank = 2
        elif symbol_term in symbol or any(term in key for key in keys):
            rank = 3
        else:
            continue
        matches.append((rank, symbol, pair))
    return [pair for _, _, pair in sorted(matches, key=lambda match: match[:2])]
