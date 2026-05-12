from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Optional
import anthropic
from config import ANTHROPIC_API_KEY


@dataclass
class TradeSignal:
    action: str        # "TRADE" or "SKIP"
    side: str          # "BUY" or "SELL"
    confidence: float  # 0.0 – 1.0
    reason: str
    market_id: str


class BaseAgent(ABC):
    def __init__(self, name: str):
        self.name = name
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    @abstractmethod
    async def analyze(self, market: Dict, context: Dict) -> Optional[TradeSignal]:
        pass

    def _parse_signal(self, text: str, market_id: str) -> TradeSignal:
        import json
        try:
            start = text.find("{")
            end = text.rfind("}") + 1
            data = json.loads(text[start:end])
            return TradeSignal(
                action=data.get("action", "SKIP"),
                side=data.get("side", "BUY"),
                confidence=float(data.get("confidence", 0.0)),
                reason=data.get("reason", ""),
                market_id=market_id,
            )
        except Exception:
            return TradeSignal("SKIP", "BUY", 0.0, "parse error", market_id)
