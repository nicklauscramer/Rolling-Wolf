#!/usr/bin/env python3
"""
Rolling Wolf — Polymarket trading bot
Three-agent consensus system: Arbitrage | Convergence | WhaleCopy
"""
import asyncio
import json
import os
from datetime import datetime
from typing import List

from whale_scanner import WhaleScanner
from market_scorer import MarketScorer
from agents.arbitrage import ArbitrageAgent
from agents.convergence import ConvergenceAgent
from agents.whale_copy import WhaleCopyAgent
from agents.consensus import ConsensusFilter
from executor import TradeExecutor
from config import (
    POLYMARKET_PRIVATE_KEY,
    POLYMARKET_API_KEY,
    POLYMARKET_API_SECRET,
    POLYMARKET_API_PASSPHRASE,
    MAX_POSITION_SIZE,
    HALF_SIZE_FACTOR,
)

WHALES_CACHE = "whales_cache.json"
MARKETS_CACHE = "markets_cache.json"
WHALE_TTL_HOURS = 24
MARKET_TTL_HOURS = 1


def _cache_fresh(path: str, ttl_hours: float) -> bool:
    if not os.path.exists(path):
        return False
    age = (datetime.now().timestamp() - os.path.getmtime(path)) / 3600
    return age < ttl_hours


async def load_whales(scanner: WhaleScanner) -> List[dict]:
    if _cache_fresh(WHALES_CACHE, WHALE_TTL_HOURS):
        with open(WHALES_CACHE) as f:
            whales = json.load(f)
        print(f"Loaded {len(whales)} whales from cache.")
        return whales
    whales = await scanner.scan()
    with open(WHALES_CACHE, "w") as f:
        json.dump(whales, f, indent=2)
    return whales


async def load_markets(scorer: MarketScorer) -> List[dict]:
    if _cache_fresh(MARKETS_CACHE, MARKET_TTL_HOURS):
        with open(MARKETS_CACHE) as f:
            markets = json.load(f)
        print(f"Loaded {len(markets)} markets from cache.")
        return markets
    markets = await scorer.get_top_markets()
    with open(MARKETS_CACHE, "w") as f:
        json.dump(markets, f, indent=2)
    return markets


async def trading_cycle(
    whales: List[dict],
    markets: List[dict],
    executor: TradeExecutor,
):
    arb = ArbitrageAgent()
    conv = ConvergenceAgent()
    whale = WhaleCopyAgent(whales)
    consensus = ConsensusFilter(
        full_size=MAX_POSITION_SIZE,
        half_size=MAX_POSITION_SIZE * HALF_SIZE_FACTOR,
    )

    print(f"\nAnalysing {len(markets)} markets with 3-agent consensus filter…")
    trades_placed = 0
    skipped = 0

    for market in markets:
        if market.get("condition_id") in executor.open_positions:
            continue

        context: dict = {"whale_positions": {}}

        arb_sig, conv_sig, whale_sig = await asyncio.gather(
            arb.analyze(market, context),
            conv.analyze(market, context),
            whale.analyze(market, context),
        )

        action, size, reason = consensus.decide([arb_sig, conv_sig, whale_sig])

        if action == "TRADE":
            # Majority side wins; fall back to BUY if all skipped
            signals = [s for s in [arb_sig, conv_sig, whale_sig] if s and s.action == "TRADE"]
            buy_count = sum(1 for s in signals if s.side == "BUY")
            side = "BUY" if buy_count >= len(signals) / 2 else "SELL"

            print(f"\n→ TRADE: {market.get('question', '')[:65]}")
            print(f"  {reason}")
            order_id = await executor.place_order(market, side, size)
            if order_id:
                trades_placed += 1
        else:
            skipped += 1

    total = trades_placed + skipped
    filter_rate = skipped / total * 100 if total else 0
    print(
        f"\nCycle complete — {trades_placed} trades placed, "
        f"{skipped} skipped ({filter_rate:.1f}% filtered)."
    )


async def main():
    print("=" * 60)
    print("  Rolling Wolf — Polymarket Bot")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    if not POLYMARKET_PRIVATE_KEY:
        print("No POLYMARKET_PRIVATE_KEY set — running in simulation mode.\n")

    executor = TradeExecutor(
        private_key=POLYMARKET_PRIVATE_KEY or "simulation",
        api_key=POLYMARKET_API_KEY,
        api_secret=POLYMARKET_API_SECRET,
        api_passphrase=POLYMARKET_API_PASSPHRASE,
    )
    scanner = WhaleScanner()
    scorer = MarketScorer()

    whales = await load_whales(scanner)
    print(f"Tracking {len(whales)} whale wallets.\n")

    while True:
        markets = await load_markets(scorer)
        monitor_task = asyncio.create_task(executor.monitor_and_exit())

        await trading_cycle(whales, markets, executor)

        monitor_task.cancel()
        try:
            await monitor_task
        except asyncio.CancelledError:
            pass

        print("\nSleeping 10 minutes before next cycle…")
        await asyncio.sleep(600)


if __name__ == "__main__":
    asyncio.run(main())
