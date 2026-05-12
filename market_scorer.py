import asyncio
import json
from datetime import datetime, timezone
from typing import Dict, List, Optional

import anthropic
from data.polymarket import PolymarketClient
from config import ANTHROPIC_API_KEY, TARGET_MARKET_COUNT


class MarketScorer:
    """
    Fetches ~500 active Polymarket markets, pulls order-book features for each,
    then asks Claude to score and filter down to TARGET_MARKET_COUNT candidates.

    Scoring axes:
      Gap    — bid/ask spread as a proxy for mispricing opportunity
      Depth  — total order-book liquidity (safe entry/exit)
      Window — time to resolution (sweet spot 24–168 h)
    """

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    async def _market_features(
        self, market: Dict, poly: PolymarketClient
    ) -> Optional[Dict]:
        tokens = market.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        if not yes_token:
            return None

        token_id = yes_token.get("token_id", "")
        condition_id = market.get("conditionId", "")
        if not token_id or not condition_id:
            return None

        try:
            book = await poly.get_order_book(token_id)
        except Exception:
            book = {}

        bids = book.get("bids", [])
        asks = book.get("asks", [])

        best_bid = float(bids[0]["price"]) if bids else 0.0
        best_ask = float(asks[0]["price"]) if asks else 1.0
        gap = max(0.0, best_ask - best_bid)
        depth = sum(float(b.get("size", 0)) for b in bids[:5]) + sum(
            float(a.get("size", 0)) for a in asks[:5]
        )

        end_raw = market.get("endDate") or market.get("end_date_iso") or ""
        hours_left = 9999.0
        if end_raw:
            try:
                end_dt = datetime.fromisoformat(end_raw.replace("Z", "+00:00"))
                hours_left = max(
                    0.0,
                    (end_dt - datetime.now(timezone.utc)).total_seconds() / 3600,
                )
            except Exception:
                pass

        return {
            "condition_id": condition_id,
            "token_id": token_id,
            "question": (market.get("question") or "")[:120],
            "best_bid": round(best_bid, 4),
            "best_ask": round(best_ask, 4),
            "gap": round(gap, 4),
            "depth_usd": round(depth, 2),
            "hours_to_resolution": round(hours_left, 1),
            "volume": float(market.get("volume") or 0),
        }

    async def _collect_features(self, markets: List[Dict]) -> List[Dict]:
        async with PolymarketClient() as poly:
            tasks = [self._market_features(m, poly) for m in markets]
            raw = await asyncio.gather(*tasks, return_exceptions=True)
        return [r for r in raw if r and not isinstance(r, Exception)]

    def _filter_with_claude(self, features: List[Dict]) -> List[Dict]:
        summary = [
            {
                "id": f["condition_id"][:16],
                "question": f["question"],
                "gap": f["gap"],
                "depth_usd": f["depth_usd"],
                "hours": f["hours_to_resolution"],
                "volume": f["volume"],
            }
            for f in features
        ]

        resp = self.client.messages.create(
            model="claude-opus-4-7",
            max_tokens=4000,
            messages=[
                {
                    "role": "user",
                    "content": f"""You are a Polymarket trading analyst. Score and select the best {TARGET_MARKET_COUNT} markets.

Score each on three axes (0–10 each):
• Gap score   — spread > 0.10 is excellent (10), < 0.02 is poor (0–2)
• Depth score — depth > $2 000 is excellent (10), < $200 is poor (0–2)
• Window score — 24–168 h is ideal (10); < 6 h or > 720 h scores poorly

Select the top {TARGET_MARKET_COUNT} by total score (max 30).

Return ONLY a JSON array, nothing else:
[{{"id": "condition_id_prefix", "gap_score": 8, "depth_score": 6, "window_score": 9, "total": 23, "rationale": "brief"}}]

Markets:
{json.dumps(summary, indent=2)}""",
                }
            ],
        )

        try:
            text = resp.content[0].text
            scored = json.loads(text[text.find("[") : text.rfind("]") + 1])
            id_map = {f["condition_id"][:16]: f for f in features}
            result = []
            for s in sorted(scored, key=lambda x: x.get("total", 0), reverse=True):
                key = s.get("id", "")[:16]
                if key in id_map:
                    entry = id_map[key].copy()
                    entry["gap_score"] = s.get("gap_score", 0)
                    entry["depth_score"] = s.get("depth_score", 0)
                    entry["window_score"] = s.get("window_score", 0)
                    entry["total_score"] = s.get("total", 0)
                    entry["rationale"] = s.get("rationale", "")
                    result.append(entry)
            return result[:TARGET_MARKET_COUNT]
        except Exception:
            # Fallback: sort by gap
            return sorted(features, key=lambda x: x.get("gap", 0), reverse=True)[
                :TARGET_MARKET_COUNT
            ]

    async def get_top_markets(self) -> List[Dict]:
        print("Fetching active markets…")
        async with PolymarketClient() as poly:
            markets = await poly.get_markets(limit=500)
        print(f"  Fetched {len(markets)} markets. Pulling order-book data…")

        features = await self._collect_features(markets)
        print(f"  Got features for {len(features)} markets. Scoring with Claude…")

        top = self._filter_with_claude(features)
        print(f"  Selected {len(top)} markets.")
        return top
