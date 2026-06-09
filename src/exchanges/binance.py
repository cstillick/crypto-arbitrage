"""
Binance WebSocket client.

Connects to Binance's combined stream endpoint and subscribes to
bookTicker streams for each symbol. bookTicker gives best bid/ask
with sub-millisecond updates — ideal for arbitrage detection.

Symbol format: Binance uses BTCUSDT (no slash, no hyphen).

Docs: https://binance-docs.github.io/apidocs/spot/en/#individual-symbol-book-ticker-streams
"""

import asyncio
import json
import logging
import time

import websockets

from src.price_store import PriceStore

log = logging.getLogger(__name__)

WS_URL = "wss://stream.binance.com:9443/stream"
EXCHANGE_NAME = "binance"

# Binance → normalized symbol mapping (e.g. "BTCUSDT" → "BTC/USDT")
def normalize_symbol(binance_symbol: str) -> str:
    """Convert Binance symbol format to normalized form."""
    mapping = {
        "BTCUSDT": "BTC/USDT",
        "ETHUSDT": "ETH/USDT",
        "SOLUSDT": "SOL/USDT",
        "BNBUSDT": "BNB/USDT",
        "XRPUSDT": "XRP/USDT",
        "ADAUSDT": "ADA/USDT",
        "DOGEUSDT": "DOGE/USDT",
    }
    return mapping.get(binance_symbol.upper(), binance_symbol)


class BinanceClient:
    """
    Async WebSocket client for Binance best bid/ask streams.

    Connects to the combined stream endpoint and subscribes to
    <symbol>@bookTicker for each requested symbol.

    Args:
        symbols: List of normalized symbols, e.g. ["BTC/USDT", "ETH/USDT"]
        price_store: Shared PriceStore to write quotes into
        reconnect_delay: Seconds to wait before reconnecting on disconnect
    """

    # Reverse mapping: normalized → Binance format
    _TO_BINANCE = {v: k for k, v in {
        "BTCUSDT": "BTC/USDT", "ETHUSDT": "ETH/USDT", "SOLUSDT": "SOL/USDT",
        "BNBUSDT": "BNB/USDT", "XRPUSDT": "XRP/USDT", "ADAUSDT": "ADA/USDT",
        "DOGEUSDT": "DOGE/USDT",
    }.items()}

    def __init__(self, symbols: list[str], price_store: PriceStore, reconnect_delay: float = 3.0):
        self.symbols = symbols
        self.price_store = price_store
        self.reconnect_delay = reconnect_delay
        self._running = False
        self.message_count = 0
        self.last_message_ts: float | None = None

    def _build_url(self) -> str:
        streams = "/".join(
            f"{self._TO_BINANCE.get(s, s.replace('/', '').replace('-', '')).lower()}@bookTicker"
            for s in self.symbols
        )
        return f"{WS_URL}?streams={streams}"

    async def connect(self):
        """Start the WebSocket connection with auto-reconnect."""
        self._running = True
        url = self._build_url()
        log.info(f"[Binance] Connecting to {url}")

        while self._running:
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    log.info("[Binance] Connected")
                    async for raw in ws:
                        if not self._running:
                            break
                        await self._handle_message(raw)
            except websockets.ConnectionClosed as e:
                log.warning(f"[Binance] Connection closed ({e}), reconnecting in {self.reconnect_delay}s...")
            except Exception as e:
                log.error(f"[Binance] Error: {e}, reconnecting in {self.reconnect_delay}s...")

            if self._running:
                await asyncio.sleep(self.reconnect_delay)

    async def _handle_message(self, raw: str):
        try:
            msg = json.loads(raw)
            data = msg.get("data", msg)

            symbol_raw = data.get("s", "")
            bid = float(data.get("b", 0))
            ask = float(data.get("a", 0))

            if bid <= 0 or ask <= 0:
                return

            symbol = normalize_symbol(symbol_raw)
            await self.price_store.update(symbol, EXCHANGE_NAME, bid, ask)
            self.message_count += 1
            self.last_message_ts = time.time()

        except (KeyError, ValueError, json.JSONDecodeError) as e:
            log.debug(f"[Binance] Parse error: {e}")

    def stop(self):
        self._running = False
