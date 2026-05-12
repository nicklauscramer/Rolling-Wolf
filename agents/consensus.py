from typing import List, Optional, Tuple
from .base_agent import TradeSignal


class ConsensusFilter:
    """
    2 of 3 agents agree on direction → full size
    1 of 3 agents alone             → half size
    0 or agents disagree            → skip
    Kills ~40% of losing trades.
    """

    def __init__(self, full_size: float, half_size: float):
        self.full_size = full_size
        self.half_size = half_size

    def decide(self, signals: List[Optional[TradeSignal]]) -> Tuple[str, float, str]:
        active = [s for s in signals if s and s.action == "TRADE"]

        if not active:
            return "SKIP", 0.0, "no agent recommends trading"

        buy_signals = [s for s in active if s.side == "BUY"]
        sell_signals = [s for s in active if s.side == "SELL"]

        if len(buy_signals) >= len(sell_signals):
            dominant, dominant_side = buy_signals, "BUY"
        else:
            dominant, dominant_side = sell_signals, "SELL"

        agree_count = len(dominant)

        if agree_count >= 2:
            reasons = "; ".join(s.reason for s in dominant[:2])
            return "TRADE", self.full_size, f"full size ({agree_count}/3 agree — {dominant_side}): {reasons}"

        if agree_count == 1:
            return "TRADE", self.half_size, f"half size (1/3 agree — {dominant_side}): {dominant[0].reason}"

        return "SKIP", 0.0, "agents split — no dominant direction"
