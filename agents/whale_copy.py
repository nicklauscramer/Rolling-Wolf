import json
from typing import Dict, List, Optional
from .base_agent import BaseAgent, TradeSignal


class WhaleCopyAgent(BaseAgent):
    def __init__(self, whales: List[Dict]):
        super().__init__("WhaleCopy")
        self.whale_addresses = {w["address"] for w in whales[:20]}

    async def analyze(self, market: Dict, context: Dict) -> Optional[TradeSignal]:
        market_id = market.get("condition_id", "")
        whale_positions = context.get("whale_positions", {})

        relevant = [
            p for p in whale_positions.get(market_id, [])
            if p.get("wallet") in self.whale_addresses
        ]

        if not relevant:
            return TradeSignal("SKIP", "BUY", 0.0, "no whale positions in this market", market_id)

        prompt = f"""You are a whale copy-trading agent on Polymarket.

Market: {market.get('question', 'Unknown')}
YES bid / ask: {market.get('best_bid', 0):.3f} / {market.get('best_ask', 1):.3f}
Hours to resolution: {market.get('hours_to_resolution', 999):.1f}h

Top-whale positions (wallets with 100+ trades, 70%+ win rate):
{json.dumps(relevant[:5], indent=2)}

Strategy context:
- Whales exit early: 91% exit before settlement, capturing 73% of max profit
- We exit at 85% of expected move or on a 3× volume spike — slightly before them
- Mirror their direction but don't chase stale entries

Should we copy this whale trade?
Respond with JSON only — no other text:
{{"action": "TRADE" or "SKIP", "side": "BUY" or "SELL", "confidence": 0.0-1.0, "reason": "one sentence"}}"""

        resp = self.client.messages.create(
            model="claude-opus-4-7",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        return self._parse_signal(resp.content[0].text, market_id)
