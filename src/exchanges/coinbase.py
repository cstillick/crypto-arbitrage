"""
Coinbase Advanced Trade WebSocket client.

Connects to Coinbase's WebSocket feed and subscribes to the "ticker"
channel for each product. The ticker channel provides best bid/ask
on every trade or quote update.

Symbol format: Coinbase uses BTC-USD (hyphen-separated).

Docs: https://docs.cdp.coinbase.com/advanced-trade/docs/ws-channels#ticker-channel
"""

import asyncio
import json
import logging
import time

import websockets

from src.price_store import PriceStore

log = logging.getLogger(__name__)

WS_URL = "wss://advanced-trade-ws.coinbase.com"
EXCHANGE_NAME = "coinbase"

# Normalized → Coinbase product ID (e.g. "BTC/USDT" → "BTC-USDT")
# Note: Coinbase primarily quotes against USD; USDT pairs may have less liquidity
_TO_COINBASE = {
    "BTC/USDT":  "BTC-USD",
    "ETH/USDT":  "ETH-USD",
    "SOL/USDT":  "SOL-USD",
    "BNB/USDT":  "BNB-USD",
    "XRP/USDT":  "XRP-USD",
    "ADA/USDT":  "ADA-USD",
    "DOGE/USDT": "DOGE-USD",
}

# Reverse: Coinbase product ID → normalized symbol
_FROM_COINBASE = {v: k for k, v in _TO_COINBASE.items()}


class CoinbaseClient:
    """
    Async WebSocket client for Coinbase Advanced Trade ticker feed.

    Subscribes to the "ticker" channel which provides best_bid and best_ask
    on each price update.

    Args:
        symbols: List of normalized symbols, e.g. ["BTC/USDT", "ETH/USDT"]
        price_store: Shared PriceStore to write quotes into
        reconnect_delay: Seconds to wait before reconnecting on disconnect
    """

    def __init__(self, symbols: list[str], price_store: PriceStore, reconnect_delay: float = 3.0):
        self.symbols = symbols
        self.price_store = price_store
        self.reconnect_delay = reconnect_delay
        self._running = False
        self.message_count = 0
        self.last_message_ts: float | None = None

    def _product_ids(self) -> list[str]:
        return [_TO_COINBASE[s] for s in self.symbols if s in _TO_COINBASE]

    def _subscribe_msg(self) -> str:
        return json.dumps({
            "type": "subscribe",
            "product_ids": self._product_ids(),
            "channel": "ticker",
        })

    async def connect(self):
        """Start the WebSocket connection with auto-reconnect."""
        self._running = True
        log.info(f"[Coinbase] Connecting to {WS_URL}")

        while self._running:
            try:
                async with websockets.connect(WS_URL, ping_interval=20, ping_timeout=10) as ws:
                    await ws.send(self._subscribe_msg())
                    log.info(f"[Coinbase] Subscribed to {self._product_ids()}")
                    async for raw in ws:
                        if not self._running:
                            break
                        await self._handle_message(raw)
            except websockets.ConnectionClosed as e:
                log.warning(f"[Coinbase] Connection closed ({e}), reconnecting in {self.reconnect_delay}s...")
            except Exception as e:
                log.error(f"[Coinbase] Error: {e}, reconnecting in {self.reconnect_delay}s...")

            if self._running:
                await asyncio.sleep(self.reconnect_delay)

    async def _handle_message(self, raw: str):
        try:
            msg = json.loads(raw)
            msg_type = msg.get("type") or msg.get("channel")

            # Coinbase Advanced Trade wraps events in a "events" array
            events = msg.get("events", [])
            for event in events:
                for ticker in event.get("tickers", []):
                    await self._process_ticker(ticker)

            # Also handle legacy flat format
            if msg_type == "ticker" and "best_bid" in msg:
                await self._process_ticker(msg)

        except (KeyError, ValueError, json.JSONDecodeError) as e:
            log.debug(f"[Coinbase] Parse error: {e}")

    async def _process_ticker(self, ticker: dict):
        product_id = ticker.get("product_id", "")
        bid_str = ticker.get("best_bid") or ticker.get("best_bid_price", "")
        ask_str = ticker.get("best_ask") or ticker.get("best_ask_price", "")

        if not bid_str or not ask_str:
            return

        try:
            bid = float(bid_str)
            ask = float(ask_str)
        except ValueError:
            return

        if bid <= 0 or ask <= 0:
            return

        symbol = _FROM_COINBASE.get(product_id)
        if not symbol:
            return

        await self.price_store.update(symbol, EXCHANGE_NAME, bid, ask)
        self.message_count += 1
        self.last_message_ts = time.time()

    def stop(self):
        self._running = False
