"""
Rich terminal live display for the arbitrage detector.

Layout:
  ┌─────────────────────────────────────────────────────────────────┐
  │  🔍 Crypto Arbitrage Detector   Binance ↔ Coinbase              │
  ├────────────────────────┬────────────────────────────────────────┤
  │  Live Prices           │  Detected Opportunities                │
  │  (price table)         │  (opportunity log)                     │
  ├────────────────────────┴────────────────────────────────────────┤
  │  Stats: uptime | scans | opportunities | msg rate               │
  └─────────────────────────────────────────────────────────────────┘

Updates every 0.5 seconds using Rich's Live context.
"""

import time
from collections import deque
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from src.price_store import PriceStore, PriceQuote
from src.spread_engine import SpreadEngine, Opportunity, compute_spread_summary

console = Console()

REFRESH_RATE = 0.5   # seconds between display updates
MAX_OPPORTUNITIES = 20  # keep last N opportunities in the log


class ArbitrageDisplay:
    """
    Manages the Rich live terminal display.

    Args:
        price_store: Shared price store
        spread_engine: Spread detection engine
        symbols: List of symbols being tracked
        exchanges: List of exchange names
    """

    def __init__(
        self,
        price_store: PriceStore,
        spread_engine: SpreadEngine,
        symbols: list[str],
        exchanges: list[str],
    ):
        self.price_store = price_store
        self.spread_engine = spread_engine
        self.symbols = symbols
        self.exchanges = exchanges
        self.start_time = time.time()
        self._opportunity_log: deque[Opportunity] = deque(maxlen=MAX_OPPORTUNITIES)

    def add_opportunities(self, opps: list[Opportunity]):
        for opp in opps:
            self._opportunity_log.appendleft(opp)

    def _uptime(self) -> str:
        elapsed = int(time.time() - self.start_time)
        h, r = divmod(elapsed, 3600)
        m, s = divmod(r, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _make_header(self) -> Text:
        t = Text()
        t.append("  🔍 Crypto Arbitrage Detector  ", style="bold white")
        t.append("Binance ↔ Coinbase", style="dim")
        t.append(f"  │  {datetime.now().strftime('%H:%M:%S')}", style="dim cyan")
        return t

    def _make_prices_table(self, all_quotes: dict) -> Table:
        table = Table(box=box.SIMPLE_HEAD, show_footer=False, expand=True)
        table.add_column("Symbol",   style="bold cyan",  no_wrap=True)
        for ex in self.exchanges:
            table.add_column(f"{ex.capitalize()} Bid", justify="right", style="green")
            table.add_column(f"{ex.capitalize()} Ask", justify="right", style="red")
        table.add_column("Spread %", justify="right")
        table.add_column("Age (ms)",  justify="right", style="dim")

        for symbol in self.symbols:
            quotes = all_quotes.get(symbol, {})
            if not quotes:
                table.add_row(symbol, *["–"] * (len(self.exchanges) * 2 + 2))
                continue

            summary = compute_spread_summary(quotes)
            row = [symbol]

            for ex in self.exchanges:
                q = quotes.get(ex)
                if q:
                    row.append(f"${q.bid:,.2f}")
                    row.append(f"${q.ask:,.2f}")
                else:
                    row.append("–")
                    row.append("–")

            spread_pct = summary.get("spread_pct", 0)
            spread_color = "yellow" if spread_pct > 0.3 else "dim"
            row.append(Text(f"{spread_pct:.3f}%", style=spread_color))

            max_age = max(summary.get("ages_ms", {}).values(), default=0)
            age_color = "red" if max_age > 1500 else "dim"
            row.append(Text(f"{max_age:.0f}", style=age_color))

            table.add_row(*row)

        return table

    def _make_opportunities_table(self) -> Table:
        table = Table(box=box.SIMPLE_HEAD, show_footer=False, expand=True)
        table.add_column("Time",    style="dim",         no_wrap=True)
        table.add_column("Symbol",  style="bold cyan",   no_wrap=True)
        table.add_column("Buy @",   style="green",       justify="right")
        table.add_column("Sell @",  style="red",         justify="right")
        table.add_column("Net %",   style="bold yellow", justify="right")
        table.add_column("Est. $/unit", justify="right")

        if not self._opportunity_log:
            table.add_row("–", "Waiting for opportunities…", "–", "–", "–", "–")
            return table

        for opp in list(self._opportunity_log)[:15]:
            ts = datetime.fromtimestamp(opp.detected_at).strftime("%H:%M:%S")
            table.add_row(
                ts,
                opp.symbol,
                f"{opp.buy_exchange} ${opp.buy_price:,.2f}",
                f"{opp.sell_exchange} ${opp.sell_price:,.2f}",
                f"{opp.net_profit_pct:+.3f}%",
                f"${opp.net_profit_usd:.4f}",
            )

        return table

    def _make_stats_panel(self, all_quotes: dict) -> Panel:
        total_updates = self.price_store.update_count
        uptime = self._uptime()
        scans = self.spread_engine.scans_performed
        opps = self.spread_engine.opportunities_detected
        active_symbols = sum(1 for s in self.symbols if s in all_quotes)

        text = Text()
        text.append(f"  Uptime: ", style="dim")
        text.append(uptime, style="cyan")
        text.append(f"   |   Symbols: ", style="dim")
        text.append(f"{active_symbols}/{len(self.symbols)}", style="white")
        text.append(f"   |   Scans: ", style="dim")
        text.append(f"{scans:,}", style="white")
        text.append(f"   |   Price updates: ", style="dim")
        text.append(f"{total_updates:,}", style="white")
        text.append(f"   |   Opportunities detected: ", style="dim")
        text.append(f"{opps}", style="bold yellow" if opps > 0 else "white")
        text.append(f"   |   Min profit threshold: ", style="dim")
        text.append(f"{self.spread_engine.min_profit_pct*100:.2f}%", style="white")

        return Panel(text, style="dim", padding=(0, 1))

    def make_layout(self, all_quotes: dict) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )
        layout["body"].split_row(
            Layout(name="prices", ratio=1),
            Layout(name="opportunities", ratio=1),
        )

        layout["header"].update(
            Panel(self._make_header(), style="bold", padding=(0, 1))
        )
        layout["prices"].update(
            Panel(self._make_prices_table(all_quotes), title="[bold]Live Prices[/bold]", border_style="blue")
        )
        layout["opportunities"].update(
            Panel(self._make_opportunities_table(), title="[bold yellow]Detected Opportunities[/bold yellow]", border_style="yellow")
        )
        layout["footer"].update(self._make_stats_panel(all_quotes))

        return layout

    async def run(self):
        """Start the live display loop. Runs until interrupted."""
        with Live(console=console, refresh_per_second=int(1 / REFRESH_RATE), screen=True) as live:
            while True:
                all_quotes = await self.price_store.get_all()

                # Check for opportunities
                opps = await self.spread_engine.scan(self.price_store)
                if opps:
                    self.add_opportunities(opps)

                layout = self.make_layout(all_quotes)
                live.update(layout)

                import asyncio
                await asyncio.sleep(REFRESH_RATE)
