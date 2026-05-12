from typing import Dict, Optional
from .base_agent import BaseAgent, TradeSignal


class ConvergenceAgent(BaseAgent):
    def __init__(self):
        super().__init__("Convergence")

    async def analyze(self, market: Dict, context: Dict) -> Optional[TradeSignal]:
        market_id = market.get("condition_id", "")
        mid = (market.get("best_bid", 0) + market.get("best_ask", 1)) / 2

        prompt = f"""You are a convergence trading agent on Polymarket. You look for markets where the outcome is becoming increasingly clear and the price will converge to 0 or 1.

Market: {market.get('question', 'Unknown')}
Current YES mid-price: {mid:.3f}
Bid / Ask: {market.get('best_bid', 0):.3f} / {market.get('best_ask', 1):.3f}
Hours to resolution: {market.get('hours_to_resolution', 999):.1f}h
Volume: ${market.get('volume', 0):.0f}
Depth: ${market.get('depth_usd', 0):.0f}

Assess whether this market is converging to a clear outcome:
1. Price near extremes (< 0.15 or > 0.85) suggests near-certainty — is there still room to profit?
2. With {market.get('hours_to_resolution', 999):.0f}h remaining, is there time for the edge to materialise?
3. What direction is momentum likely heading?

Respond with JSON only — no other text:
{{"action": "TRADE" or "SKIP", "side": "BUY" or "SELL", "confidence": 0.0-1.0, "reason": "one sentence"}}"""

        resp = self.client.messages.create(
            model="claude-opus-4-7",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        return self._parse_signal(resp.content[0].text, market_id)
