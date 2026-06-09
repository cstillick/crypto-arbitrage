# Crypto Arbitrage Detector

Real-time cross-exchange arbitrage detection between Binance and Coinbase, streamed via WebSocket and displayed in a live terminal UI.

## What Is Crypto Arbitrage?

The same asset (e.g. BTC) trades at slightly different prices on different exchanges simultaneously. If BTC is $67,100 on Binance and $67,250 on Coinbase, you could theoretically buy on Binance and sell on Coinbase for a ~$150 profit per coin.

In practice, this is much harder than it sounds (see Limitations). The detector's job is to find the signal — execution is a separate problem.

## Architecture

```
Binance WebSocket ──────────────────────────┐
(wss://stream.binance.com)                  │
  bookTicker: best bid/ask per symbol       ▼
                                    ┌──────────────┐
                                    │  PriceStore  │  asyncio-safe
                                    │  (in-memory) │  shared state
                                    └──────┬───────┘
Coinbase WebSocket ─────────────────────►  │
(wss://advanced-trade-ws.coinbase.com)     │
  ticker: best bid/ask per product         ▼
                                    ┌──────────────┐
                                    │ SpreadEngine │  checks every 0.5s
                                    │              │  net = sell_bid×(1-fee)
                                    │              │       - buy_ask×(1+fee)
                                    └──────┬───────┘
                                           │
                                    ┌──────▼───────┐
                                    │   Display    │  Rich live terminal
                                    │  (rich Live) │  prices + opportunities
                                    └──────────────┘
```

## Terminal UI

```
┌─────────────────────────────────────────────────────────────────────┐
│  🔍 Crypto Arbitrage Detector   Binance ↔ Coinbase   │  14:32:07   │
├──────────────────────────────────┬──────────────────────────────────┤
│  Live Prices                     │  Detected Opportunities          │
│                                  │                                  │
│  BTC/USDT  $67,102  $67,105      │  14:31:55  BTC/USDT             │
│            $67,148  $67,152      │  BUY binance  $67,105           │
│  Spread:   0.066%                │  SELL coinbase $67,148          │
│                                  │  Net: +0.021%  $14.08/BTC       │
│  ETH/USDT  $3,512   $3,513  ...  │                                  │
├──────────────────────────────────┴──────────────────────────────────┤
│  Uptime: 00:04:23 │ Symbols: 4/4 │ Updates: 1,847 │ Opps found: 3  │
└─────────────────────────────────────────────────────────────────────┘
```

## Setup

```bash
pip install -r requirements.txt

# Run with default symbols (BTC, ETH, SOL, XRP)
python main.py

# Custom symbols and profit threshold
python main.py --symbols BTC/USDT ETH/USDT --min-profit 0.003
```

## Fee Model

| Exchange | Maker Fee | Notes |
|----------|-----------|-------|
| Binance  | 0.10%     | Standard tier; BNB discount available |
| Coinbase | 0.50%     | Advanced Trade; lower with volume |

Net profit = `sell_bid × (1 - sell_fee) - buy_ask × (1 + buy_fee)`

An opportunity is flagged only when net profit > threshold (default 0.2%) so fee noise doesn't trigger false positives.

## Why Latency Matters

Crypto arbitrage opportunities typically last **milliseconds**. By the time a human sees one, it's usually gone. Real arb systems:
- Co-locate servers near exchange matching engines
- Use kernel bypass networking (DPDK) for sub-microsecond latency
- Pre-position capital on both exchanges to avoid withdrawal delays
- Execute in < 1ms from signal detection to fill confirmation

This detector shows you *when* opportunities exist — it's a signal generator, not an execution engine.

## Limitations (important for interviews)

1. **Withdrawal latency**: Moving BTC from Binance to Coinbase takes 10–60 minutes. You need capital pre-deployed on both exchanges, limiting capital efficiency.
2. **Execution risk**: By the time your order hits the matching engine, the price may have moved.
3. **Regulatory differences**: USDT vs USD spread introduces FX risk.
4. **Competition**: HFT firms run this with microsecond latency. Retail-scale arb on liquid pairs is nearly impossible profitably.
5. **This is educational**: Real arb requires exchange API keys, order execution, risk management, and significant capital.

## Tech Stack

Python · asyncio · websockets · Rich · No external APIs required (public WebSocket feeds)
