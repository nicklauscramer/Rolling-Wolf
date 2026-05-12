import asyncio
import time
from dataclasses import dataclass, field
from typing import Dict, Optional

from data.polymarket import PolymarketClient
from config import EXIT_PROFIT_PCT, VOLUME_SPIKE_MULTIPLIER, CLOB_API, CHAIN_ID


@dataclass
class Position:
    market_id: str
    token_id: str
    side: str           # "BUY" or "SELL"
    size_usd: float
    entry_price: float
    entry_time: float = field(default_factory=time.time)
    baseline_volume: float = 0.0
    order_id: str = ""


class TradeExecutor:
    """
    Places and monitors positions via the Polymarket CLOB.
    Falls back to simulation mode when POLYMARKET_PRIVATE_KEY is absent.
    """

    def __init__(
        self,
        private_key: str,
        api_key: str = "",
        api_secret: str = "",
        api_passphrase: str = "",
    ):
        self.simulation = private_key in ("", "simulation")
        self.open_positions: Dict[str, Position] = {}
        self._clob = None

        if not self.simulation:
            try:
                from py_clob_client.client import ClobClient
                from py_clob_client.clob_types import ApiCreds

                creds = (
                    ApiCreds(
                        api_key=api_key,
                        api_secret=api_secret,
                        api_passphrase=api_passphrase,
                    )
                    if api_key
                    else None
                )
                self._clob = ClobClient(
                    host=CLOB_API,
                    chain_id=CHAIN_ID,
                    key=private_key,
                    creds=creds,
                )
                print("CLOB client initialised.")
            except ImportError:
                print(
                    "Warning: py-clob-client not installed — switching to simulation mode."
                )
                self.simulation = True

    # ------------------------------------------------------------------
    # Order placement
    # ------------------------------------------------------------------

    async def place_order(
        self, market: Dict, side: str, size_usd: float
    ) -> Optional[str]:
        price = (
            market.get("best_ask", 0.5)
            if side == "BUY"
            else market.get("best_bid", 0.5)
        )
        price = float(price)
        market_id = market.get("condition_id", "")
        token_id = market.get("token_id", "")

        if self.simulation:
            order_id = f"sim_{market_id[:8]}_{int(time.time())}"
            print(
                f"  [SIM] {side} ${size_usd:.2f} on '{market.get('question','')[:50]}'"
                f" @ {price:.3f}  →  {order_id}"
            )
        else:
            order_id = await self._live_order(token_id, side, price, size_usd)
            if not order_id:
                return None
            print(f"  [LIVE] {side} ${size_usd:.2f} @ {price:.3f}  →  {order_id}")

        self.open_positions[market_id] = Position(
            market_id=market_id,
            token_id=token_id,
            side=side,
            size_usd=size_usd,
            entry_price=price,
            order_id=order_id,
        )
        return order_id

    async def _live_order(
        self, token_id: str, side: str, price: float, size_usd: float
    ) -> Optional[str]:
        try:
            from py_clob_client.clob_types import OrderArgs, OrderType

            shares = round(size_usd / price, 2)
            args = OrderArgs(token_id=token_id, price=price, size=shares, side=side)
            signed = self._clob.create_order(args)
            result = self._clob.post_order(signed, OrderType.GTC)
            return result.get("orderID")
        except Exception as exc:
            print(f"  Order failed: {exc}")
            return None

    # ------------------------------------------------------------------
    # Exit monitoring
    # ------------------------------------------------------------------

    async def _should_exit(self, pos: Position) -> bool:
        try:
            async with PolymarketClient() as poly:
                book = await poly.get_order_book(pos.token_id)
                recent_trades = await poly.get_market_trades(pos.market_id, limit=20)
        except Exception:
            return False

        bids = book.get("bids", [])
        current_price = float(bids[0]["price"]) if bids else pos.entry_price

        # 85% of expected move
        if pos.side == "BUY":
            expected_move = 1.0 - pos.entry_price
            gain_pct = (current_price - pos.entry_price) / expected_move if expected_move else 0
        else:
            expected_move = pos.entry_price
            gain_pct = (pos.entry_price - current_price) / expected_move if expected_move else 0

        if gain_pct >= EXIT_PROFIT_PCT:
            print(f"  EXIT (profit target {gain_pct:.1%} of move): {pos.market_id[:12]}")
            return True

        # 3× volume spike
        if isinstance(recent_trades, list) and pos.baseline_volume > 0:
            recent_vol = sum(float(t.get("size", 0)) for t in recent_trades[:5])
            if recent_vol > pos.baseline_volume * VOLUME_SPIKE_MULTIPLIER:
                print(
                    f"  EXIT (volume spike {recent_vol:.0f} vs baseline {pos.baseline_volume:.0f}): "
                    f"{pos.market_id[:12]}"
                )
                return True

        return False

    async def _close_position(self, pos: Position):
        if self.simulation:
            print(f"  [SIM] Closed position {pos.order_id}")
            return
        exit_side = "SELL" if pos.side == "BUY" else "BUY"
        await self._live_order(pos.token_id, exit_side, pos.entry_price, pos.size_usd)

    async def monitor_and_exit(self):
        """Long-running loop — cancel this task to stop monitoring."""
        while True:
            for market_id, pos in list(self.open_positions.items()):
                if await self._should_exit(pos):
                    await self._close_position(pos)
                    del self.open_positions[market_id]
            await asyncio.sleep(60)
