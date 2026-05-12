import aiohttp
from typing import Optional

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"


class PolymarketClient:
    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(
            headers={"User-Agent": "polymarket-wolf/1.0"}
        )
        return self

    async def __aexit__(self, *args):
        if self.session:
            await self.session.close()

    async def get_markets(self, limit: int = 500, active: bool = True) -> list:
        params: dict = {"limit": limit}
        if active:
            params["active"] = "true"
            params["closed"] = "false"
        async with self.session.get(f"{GAMMA_API}/markets", params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return data if isinstance(data, list) else data.get("markets", [])

    async def get_trades_for_wallet(self, maker_address: str, limit: int = 500) -> list:
        params = {"maker_address": maker_address, "limit": limit}
        async with self.session.get(f"{DATA_API}/trades", params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return data if isinstance(data, list) else data.get("data", [])

    async def get_recent_trades(self, limit: int = 500, offset: int = 0) -> list:
        params = {"limit": limit, "offset": offset}
        async with self.session.get(f"{DATA_API}/trades", params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return data if isinstance(data, list) else data.get("data", [])

    async def get_order_book(self, token_id: str) -> dict:
        async with self.session.get(
            f"{CLOB_API}/book", params={"token_id": token_id}
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def get_market_trades(self, condition_id: str, limit: int = 50) -> list:
        params = {"market": condition_id, "limit": limit}
        async with self.session.get(f"{DATA_API}/trades", params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return data if isinstance(data, list) else data.get("data", [])
