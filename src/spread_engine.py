"""
Spread detection engine.

Computes cross-exchange arbitrage opportunities after accounting for
trading fees. An opportunity exists when:

  net_spread = (sell_price × (1 - sell_fee)) - (buy_price × (1 + buy_fee))
  net_spread > min_profit_threshold

Fee model (maker fees, approximate):
  Binance:  0.10% per side
  Coinbase: 0.50% per side (Advanced Trade, lower tiers)

A "real" arb system would also account for:
  - Withdrawal/deposit fees and delays (usually the killer)
  - Execution latency (price may move before fill)
  - Slippage on large orders
  - Capital tied up on both exchanges simultaneously

This demo detects the signal; actually executing it is a separate problem.
"""

from __future__ import annotations
import time
from dataclasses import dataclass, field

from src.price_store import PriceStore, PriceQuote


# ── Fee model ─────────────────────────────────────────────────────────────────

FEES: dict[str, float] = {
    "binance":  0.001,   # 0.10% maker fee
    "coinbase": 0.005,   # 0.50% maker fee
}

DEFAULT_MIN_PROFIT_PCT = 0.002   # Only flag if net profit > 0.2% (above noise)
MAX_QUOTE_AGE_MS = 2_000         # Ignore quotes older than 2 seconds


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class Opportunity:
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float          # ask on the buy exchange (what we pay)
    sell_price: float         # bid on the sell exchange (what we receive)
    gross_spread_pct: float   # (sell_bid - buy_ask) / buy_ask × 100
    net_profit_pct: float     # after fees
    net_profit_usd: float     # per 1 unit traded
    detected_at: float = field(default_factory=time.time)

    def __str__(self) -> str:
        return (
            f"{self.symbol} | BUY {self.buy_exchange} @ ${self.buy_price:,.2f} "
            f"→ SELL {self.sell_exchange} @ ${self.sell_price:,.2f} "
            f"| net {self.net_profit_pct:+.3f}%"
        )


# ── Engine ────────────────────────────────────────────────────────────────────

class SpreadEngine:
    """
    Polls the PriceStore and computes cross-exchange spreads.

    For each symbol with quotes from both exchanges, checks whether
    buying on one and selling on the other (after fees) is profitable.
    """

    def __init__(
        self,
        exchanges: list[str],
        min_profit_pct: float = DEFAULT_MIN_PROFIT_PCT,
        max_quote_age_ms: float = MAX_QUOTE_AGE_MS,
    ):
        self.exchanges = exchanges
        self.min_profit_pct = min_profit_pct
        self.max_quote_age_ms = max_quote_age_ms
        self.opportunities_detected: int = 0
        self.scans_performed: int = 0

    def _net_profit(
        self,
        buy_exchange: str,
        buy_ask: float,
        sell_exchange: str,
        sell_bid: float,
    ) -> tuple[float, float]:
        """
        Compute net profit after fees for buying on one exchange and selling on another.

        Returns (net_profit_pct, net_profit_usd_per_unit).
        Negative means it's a loss after fees.
        """
        buy_fee = FEES.get(buy_exchange, 0.001)
        sell_fee = FEES.get(sell_exchange, 0.001)

        cost = buy_ask * (1 + buy_fee)
        revenue = sell_bid * (1 - sell_fee)
        net_pct = (revenue - cost) / cost
        net_usd = revenue - cost
        return net_pct, net_usd

    def check_symbol(
        self,
        symbol: str,
        quotes: dict[str, PriceQuote],
    ) -> list[Opportunity]:
        """
        Check all exchange pairs for a symbol and return any profitable opportunities.

        Both buy and sell quotes must be fresh (within max_quote_age_ms).
        """
        opportunities = []
        exchange_list = [e for e in self.exchanges if e in quotes]

        if len(exchange_list) < 2:
            return []

        for i, buy_ex in enumerate(exchange_list):
            for sell_ex in exchange_list:
                if buy_ex == sell_ex:
                    continue

                buy_q = quotes[buy_ex]
                sell_q = quotes[sell_ex]

                # Reject stale quotes
                if buy_q.age_ms > self.max_quote_age_ms or sell_q.age_ms > self.max_quote_age_ms:
                    continue

                # We buy at the ask (what the market wants to sell to us)
                # We sell at the bid (what the market wants to buy from us)
                buy_ask = buy_q.ask
                sell_bid = sell_q.bid

                gross_spread_pct = (sell_bid - buy_ask) / buy_ask * 100
                net_pct, net_usd = self._net_profit(buy_ex, buy_ask, sell_ex, sell_bid)

                if net_pct >= self.min_profit_pct:
                    opp = Opportunity(
                        symbol=symbol,
                        buy_exchange=buy_ex,
                        sell_exchange=sell_ex,
                        buy_price=buy_ask,
                        sell_price=sell_bid,
                        gross_spread_pct=gross_spread_pct,
                        net_profit_pct=net_pct * 100,
                        net_profit_usd=net_usd,
                    )
                    opportunities.append(opp)
                    self.opportunities_detected += 1

        return opportunities

    async def scan(self, price_store: PriceStore) -> list[Opportunity]:
        """
        Scan all symbols in the price store for arbitrage opportunities.
        Returns list of current opportunities (may be empty most of the time).
        """
        all_quotes = await price_store.get_all()
        self.scans_performed += 1
        opportunities = []
        for symbol, quotes in all_quotes.items():
            opps = self.check_symbol(symbol, quotes)
            opportunities.extend(opps)
        return opportunities


def compute_spread_summary(quotes: dict[str, PriceQuote]) -> dict:
    """
    Compute a display summary for a symbol's current quotes across exchanges.
    Used by the terminal display — not for trade decisions.
    """
    exchanges = list(quotes.keys())
    if len(exchanges) < 2:
        return {}

    prices = {ex: q.mid for ex, q in quotes.items()}
    mids = list(prices.values())
    spread_pct = (max(mids) - min(mids)) / min(mids) * 100 if min(mids) > 0 else 0

    return {
        "prices": prices,
        "spread_pct": spread_pct,
        "ages_ms": {ex: round(q.age_ms, 1) for ex, q in quotes.items()},
    }
