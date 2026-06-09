"""
Crypto Arbitrage Detector — entry point.

Starts three concurrent asyncio coroutines:
  1. BinanceClient  — streams bid/ask prices via WebSocket
  2. CoinbaseClient — streams bid/ask prices via WebSocket
  3. ArbitrageDisplay — reads the shared store, detects spreads, renders terminal UI

All coroutines share a single PriceStore (asyncio-safe).

Usage:
  python main.py
  python main.py --symbols BTC/USDT ETH/USDT SOL/USDT
  python main.py --min-profit 0.003   # only show opps > 0.3% net
"""

import asyncio
import argparse
import logging

from src.price_store import PriceStore
from src.exchanges.binance import BinanceClient
from src.exchanges.coinbase import CoinbaseClient
from src.spread_engine import SpreadEngine
from src.display import ArbitrageDisplay

logging.basicConfig(level=logging.WARNING)  # Suppress info logs in terminal UI

DEFAULT_SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"]
EXCHANGES = ["binance", "coinbase"]


async def main(symbols: list[str], min_profit_pct: float):
    # Shared state
    price_store = PriceStore()
    spread_engine = SpreadEngine(exchanges=EXCHANGES, min_profit_pct=min_profit_pct)
    display = ArbitrageDisplay(price_store, spread_engine, symbols, EXCHANGES)

    # Exchange clients
    binance = BinanceClient(symbols, price_store)
    coinbase = CoinbaseClient(symbols, price_store)

    print(f"\nStarting arbitrage detector for: {', '.join(symbols)}")
    print(f"Min profit threshold: {min_profit_pct*100:.2f}% (after fees)")
    print("Press Ctrl+C to stop.\n")

    await asyncio.sleep(0.5)  # Brief pause before starting UI

    try:
        await asyncio.gather(
            binance.connect(),
            coinbase.connect(),
            display.run(),
        )
    except KeyboardInterrupt:
        pass
    finally:
        binance.stop()
        coinbase.stop()
        print("\nStopped.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Crypto arbitrage detector: Binance vs Coinbase")
    parser.add_argument(
        "--symbols", nargs="+", default=DEFAULT_SYMBOLS,
        help="Normalized symbols to track (e.g. BTC/USDT ETH/USDT)"
    )
    parser.add_argument(
        "--min-profit", type=float, default=0.002,
        help="Minimum net profit %% to flag as opportunity (default: 0.002 = 0.2%%)"
    )
    args = parser.parse_args()

    asyncio.run(main(symbols=args.symbols, min_profit_pct=args.min_profit))
