"""CoinGecko provider — preferred for crypto. Free, no API key, broad coverage.

Public API rate limits are modest (~10-30 calls/min); the service caches and
batches by id where possible. Never raises.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import requests

from .base import Quote
from ..importers.symbols import coingecko_id

BASE = "https://api.coingecko.com/api/v3"
TIMEOUT = 10


class CoinGeckoProvider:
    name = "coingecko"

    def __init__(self, vs_currency: str = "usd") -> None:
        self.vs = vs_currency.lower()

    def get_quote(self, symbol: str, asset_type: str) -> Quote | None:
        if asset_type != "crypto":
            return None
        cid = coingecko_id(symbol)
        if not cid:
            return None
        try:
            r = requests.get(
                f"{BASE}/simple/price",
                params={"ids": cid, "vs_currencies": self.vs,
                        "include_24hr_change": "true"},
                timeout=TIMEOUT,
            )
            if r.status_code != 200:
                return None
            data = r.json().get(cid)
            if not data:
                return None
            price = data.get(self.vs)
            if price is None:
                return None
            return Quote(
                symbol=symbol, price=float(price), currency=self.vs.upper(),
                source=self.name, timestamp=datetime.now(timezone.utc),
                change_pct=data.get(f"{self.vs}_24h_change"),
            )
        except Exception:
            return None

    def get_history(self, symbol: str, asset_type: str, days: int) -> pd.Series | None:
        if asset_type != "crypto":
            return None
        cid = coingecko_id(symbol)
        if not cid:
            return None
        try:
            r = requests.get(
                f"{BASE}/coins/{cid}/market_chart",
                params={"vs_currency": self.vs, "days": days, "interval": "daily"},
                timeout=TIMEOUT,
            )
            if r.status_code != 200:
                return None
            prices = r.json().get("prices", [])
            if not prices:
                return None
            idx = [datetime.fromtimestamp(p[0] / 1000, tz=timezone.utc) for p in prices]
            return pd.Series([p[1] for p in prices], index=pd.to_datetime(idx))
        except Exception:
            return None
