from typing import Dict, Optional
from .base_agent import BaseAgent, TradeSignal


class ArbitrageAgent(BaseAgent):
    def __init__(self):
        super().__init__("Arbitrage")

    async def analyze(self, market: Dict, context: Dict) -> Optional[TradeSignal]:
        market_id = market.get("condition_id", "")
        prompt = f"""You are an arbitrage trading agent on Polymarket.

Market: {market.get('question', 'Unknown')}
YES bid / ask: {market.get('best_bid', 0):.3f} / {market.get('best_ask', 1):.3f}
Spread (gap): {market.get('gap', 0):.4f}
Order book depth: ${market.get('depth_usd', 0):.0f}
Hours to resolution: {market.get('hours_to_resolution', 999):.1f}h
Total volume: ${market.get('volume', 0):.0f}

Identify a genuine arbitrage / mispricing opportunity:
1. Is the spread large enough to profit after fees (~1% round trip)?
2. Does the current price seem mis-calibrated vs realistic resolution probability?
3. Is there sufficient depth to enter and exit cleanly?

Respond with JSON only — no other text:
{{"action": "TRADE" or "SKIP", "side": "BUY" or "SELL", "confidence": 0.0-1.0, "reason": "one sentence"}}"""

        resp = self.client.messages.create(
            model="claude-opus-4-7",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        return self._parse_signal(resp.content[0].text, market_id)
