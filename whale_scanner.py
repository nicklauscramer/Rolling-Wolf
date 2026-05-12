import asyncio
import json
from collections import defaultdict
from typing import Dict, List

import anthropic
from data.polymarket import PolymarketClient
from config import ANTHROPIC_API_KEY, MIN_WIN_RATE, MIN_TRADE_COUNT, TOP_WHALE_COUNT


class WhaleScanner:
    """
    Scans Polymarket trade history to find wallets with 100+ trades and 70%+ win
    rate, then uses Claude to rank the top 50 by quality as copy-trade targets.
    """

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    async def _discover_wallets(self, target: int = 5000) -> List[str]:
        wallets: set = set()
        async with PolymarketClient() as poly:
            offset = 0
            while len(wallets) < target:
                try:
                    trades = await poly.get_recent_trades(limit=500, offset=offset)
                except Exception as exc:
                    print(f"  fetch error at offset {offset}: {exc}")
                    break
                if not trades:
                    break
                for t in trades:
                    addr = t.get("maker") or t.get("transactor") or ""
                    if addr:
                        wallets.add(addr)
                offset += 500
                await asyncio.sleep(0.15)
        return list(wallets)

    async def _fetch_wallet_batch(self, addresses: List[str]) -> Dict[str, list]:
        result: Dict[str, list] = {}
        async with PolymarketClient() as poly:
            tasks = {addr: poly.get_trades_for_wallet(addr) for addr in addresses}
            raw = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for addr, trades in zip(tasks.keys(), raw):
                if not isinstance(trades, Exception):
                    result[addr] = trades if isinstance(trades, list) else []
        return result

    def _score_wallet(self, trades: list) -> Dict:
        if len(trades) < MIN_TRADE_COUNT:
            return {}

        wins = 0
        profit = 0.0
        for t in trades:
            price = float(t.get("price", 0) or 0)
            size = float(t.get("size", 0) or 0)
            side = (t.get("side") or "BUY").upper()
            # Rough win heuristic: sold at > 0.5, or bought at < 0.5
            is_win = (side == "SELL" and price > 0.5) or (side == "BUY" and price < 0.5)
            if is_win:
                wins += 1
            profit += size * (price - 0.5) * (1 if side == "BUY" else -1)

        win_rate = wins / len(trades)
        if win_rate < MIN_WIN_RATE:
            return {}

        return {
            "trade_count": len(trades),
            "win_rate": round(win_rate, 4),
            "estimated_profit": round(profit, 2),
        }

    async def _gather_metrics(self, wallets: List[str]) -> List[Dict]:
        all_data: Dict[str, list] = {}
        batch_size = 50
        for i in range(0, len(wallets), batch_size):
            batch = wallets[i : i + batch_size]
            data = await self._fetch_wallet_batch(batch)
            all_data.update(data)
            await asyncio.sleep(0.5)
            if i % 500 == 0 and i:
                print(f"  processed {i}/{len(wallets)} wallets…")

        metrics = []
        for addr, trades in all_data.items():
            scored = self._score_wallet(trades)
            if scored:
                metrics.append({"address": addr, **scored})

        return sorted(metrics, key=lambda x: x["estimated_profit"], reverse=True)

    def _rank_with_claude(self, candidates: List[Dict]) -> List[Dict]:
        if not candidates:
            return []

        summary = [
            {
                "address": c["address"],
                "trade_count": c["trade_count"],
                "win_rate": c["win_rate"],
                "estimated_profit": c["estimated_profit"],
            }
            for c in candidates[:150]
        ]

        resp = self.client.messages.create(
            model="claude-opus-4-7",
            max_tokens=2500,
            messages=[
                {
                    "role": "user",
                    "content": f"""You are ranking Polymarket whale traders as copy-trade targets.

All candidates already pass: 100+ trades AND 70%+ win rate.

Rank the best {TOP_WHALE_COUNT} by quality. Favour:
1. High win rate consistency
2. Large absolute profit
3. High trade frequency (active traders)
4. Penalise single-market specialists

Return a JSON array of exactly {TOP_WHALE_COUNT} entries (use the full address string from input):
[{{"rank": 1, "address": "0x...", "reason": "brief reason"}}]

Candidates:
{json.dumps(summary, indent=2)}""",
                }
            ],
        )

        try:
            text = resp.content[0].text
            ranked = json.loads(text[text.find("[") : text.rfind("]") + 1])
            addr_map = {c["address"]: c for c in candidates}
            result = []
            for r in ranked:
                addr = r.get("address", "")
                if addr in addr_map:
                    entry = addr_map[addr].copy()
                    entry["rank"] = r["rank"]
                    entry["claude_reason"] = r.get("reason", "")
                    result.append(entry)
            return result[:TOP_WHALE_COUNT]
        except Exception:
            return candidates[:TOP_WHALE_COUNT]

    async def scan(self) -> List[Dict]:
        print("Step 1/3: Discovering active wallets…")
        wallets = await self._discover_wallets()
        print(f"  Found {len(wallets)} unique wallets.")

        print("Step 2/3: Fetching trade history and scoring…")
        qualified = await self._gather_metrics(wallets)
        print(f"  {len(qualified)} wallets pass criteria (100+ trades, 70%+ win rate).")

        print("Step 3/3: Ranking with Claude…")
        top = self._rank_with_claude(qualified)
        print(f"  Selected {len(top)} whale wallets.")
        return top
