"""Symbol normalisation + asset-type detection.

Maps the ticker as it appears in a Revolut statement to a symbol the market-data
providers understand (e.g. yfinance), and guesses the asset type / quote currency.

This is deliberately conservative: when unsure it leaves the symbol unchanged and
marks the asset 'equity'. Unmatched symbols are handled gracefully downstream.
"""
from __future__ import annotations

# Common crypto tickers Revolut supports. Used for asset-type detection only.
KNOWN_CRYPTO = {
    "BTC", "ETH", "XRP", "LTC", "BCH", "ADA", "DOT", "SOL", "DOGE", "MATIC",
    "AVAX", "LINK", "UNI", "ATOM", "XLM", "ALGO", "TRX", "ETC", "FIL", "AAVE",
    "SHIB", "USDC", "USDT", "DAI", "NEAR", "SAND", "MANA", "GRT", "EOS",
}

# Map a crypto ticker to the yfinance pair (quoted vs USD) and CoinGecko id.
CRYPTO_YF_SUFFIX = "-USD"
COINGECKO_IDS = {
    "BTC": "bitcoin", "ETH": "ethereum", "XRP": "ripple", "LTC": "litecoin",
    "BCH": "bitcoin-cash", "ADA": "cardano", "DOT": "polkadot", "SOL": "solana",
    "DOGE": "dogecoin", "MATIC": "matic-network", "AVAX": "avalanche-2",
    "LINK": "chainlink", "UNI": "uniswap", "ATOM": "cosmos", "XLM": "stellar",
    "ALGO": "algorand", "TRX": "tron", "ETC": "ethereum-classic", "FIL": "filecoin",
    "AAVE": "aave", "SHIB": "shiba-inu", "USDC": "usd-coin", "USDT": "tether",
    "DAI": "dai", "NEAR": "near", "SAND": "the-sandbox", "MANA": "decentraland",
    "GRT": "the-graph", "EOS": "eos",
}


def detect_asset_type(symbol: str, hint: str = "") -> str:
    """Return 'crypto', 'etf' or 'equity'."""
    base = symbol.upper().split("-")[0].split(".")[0].strip()
    h = hint.lower()
    if "crypto" in h or base in KNOWN_CRYPTO:
        return "crypto"
    if "etf" in h:
        return "etf"
    return "equity"


def to_yf_symbol(symbol: str, asset_type: str) -> str:
    """Normalise to a yfinance-compatible ticker.

    - crypto:  BTC -> BTC-USD
    - LSE:     a bare symbol flagged as London keeps/gets a .L suffix elsewhere;
               we leave dotted suffixes (VUSA.L) untouched.
    - equity:  returned unchanged (already a valid Yahoo ticker in most cases).
    """
    s = symbol.upper().strip()
    if asset_type == "crypto":
        base = s.split("-")[0]
        return f"{base}{CRYPTO_YF_SUFFIX}"
    return s


def coingecko_id(symbol: str) -> str | None:
    return COINGECKO_IDS.get(symbol.upper().split("-")[0].strip())


def default_quote_currency(symbol: str, asset_type: str) -> str:
    """Best-effort guess of the currency the market quotes this asset in."""
    s = symbol.upper()
    if asset_type == "crypto":
        return "USD"
    if s.endswith(".L"):
        return "GBP"   # NB: many LSE lines are quoted in GBX (pence) — flagged in docs.
    if s.endswith(".DE") or s.endswith(".PA") or s.endswith(".AS"):
        return "EUR"
    return "USD"
