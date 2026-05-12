import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
POLYMARKET_PRIVATE_KEY = os.getenv("POLYMARKET_PRIVATE_KEY", "")
POLYMARKET_API_KEY = os.getenv("POLYMARKET_API_KEY", "")
POLYMARKET_API_SECRET = os.getenv("POLYMARKET_API_SECRET", "")
POLYMARKET_API_PASSPHRASE = os.getenv("POLYMARKET_API_PASSPHRASE", "")

MAX_POSITION_SIZE = float(os.getenv("MAX_POSITION_SIZE", "50"))
HALF_SIZE_FACTOR = 0.5
MIN_WIN_RATE = 0.70
MIN_TRADE_COUNT = 100
TOP_WHALE_COUNT = 50

TARGET_MARKET_COUNT = 35

EXIT_PROFIT_PCT = 0.85
VOLUME_SPIKE_MULTIPLIER = 3.0

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"

CHAIN_ID = 137  # Polygon mainnet
