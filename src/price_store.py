"""
Thread-safe in-memory price store shared across WebSocket clients.

Each exchange client writes its latest price into the store.
The spread engine reads from the store to detect opportunities.

Structure:
  {
    "BTC/USDT": {
      "binance":  {"bid": 67100.0, "ask": 67105.0, "ts": 1718000000.123},
      "coinbase": {"bid": 67150.0, "ask": 67155.0, "ts": 1718000000.201},
    },
    ...
  }

Using asyncio.Lock for safe concurrent reads/writes across coroutines.
"""

import asyncio
import time
from dataclasses import dataclass, field


@dataclass
class PriceQuote:
    bid: float
    ask: float
    timestamp: float = field(default_factory=time.time)

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def age_ms(self) -> float:
        """How old this quote is in milliseconds."""
        return (time.time() - self.timestamp) * 1000


class PriceStore:
    """
    Asyncio-safe shared price store.

    Supports multiple exchanges per symbol. Exchange clients write here;
    the spread engine reads here.
    """

    def __init__(self):
        self._data: dict[str, dict[str, PriceQuote]] = {}
        self._lock = asyncio.Lock()
        self._update_count = 0

    async def update(self, symbol: str, exchange: str, bid: float, ask: float):
        """Write a new price quote for a symbol on an exchange."""
        async with self._lock:
            if symbol not in self._data:
                self._data[symbol] = {}
            self._data[symbol][exchange] = PriceQuote(bid=bid, ask=ask)
            self._update_count += 1

    async def get_all(self) -> dict[str, dict[str, PriceQuote]]:
        """Return a snapshot of all prices."""
        async with self._lock:
            return {
                symbol: dict(exchanges)
                for symbol, exchanges in self._data.items()
            }

    async def get_symbol(self, symbol: str) -> dict[str, PriceQuote] | None:
        async with self._lock:
            return dict(self._data[symbol]) if symbol in self._data else None

    @property
    def update_count(self) -> int:
        return self._update_count

    @property
    def symbols(self) -> list[str]:
        return list(self._data.keys())
