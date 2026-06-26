"""Alpha Vantage provider — FALLBACK only (free key, ~25 requests/day).

Used when yfinance fails. Requires ALPHAVANTAGE_API_KEY in .env; without it this
provider is inert (returns None) so the app still works on yfinance + CoinGecko.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import requests

from .base import Quote

BASE = "https://www.alphavantage.co/query"
TIMEOUT = 12


class AlphaVantageProvider:
    name = "alphavantage"

    def __init__(self, api_key: str | None) -> None:
        self.api_key = api_key

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def get_quote(self, symbol: str, asset_type: str) -> Quote | None:
        if not self.available or asset_type == "crypto":
            return None
        try:
            r = requests.get(BASE, params={
                "function": "GLOBAL_QUOTE", "symbol": symbol, "apikey": self.api_key,
            }, timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            q = r.json().get("Global Quote") or {}
            price = q.get("05. price")
            if not price:
                return None
            change_pct = None
            cp = q.get("10. change percent", "").replace("%", "")
            try:
                change_pct = float(cp) if cp else None
            except ValueError:
                pass
            return Quote(
                symbol=symbol, price=float(price),
                currency="USD",  # AV global quote is exchange-native; assume USD for US listings
                source=self.name, timestamp=datetime.now(timezone.utc),
                change_pct=change_pct,
            )
        except Exception:
            return None

    def get_history(self, symbol: str, asset_type: str, days: int) -> pd.Series | None:
        if not self.available or asset_type == "crypto":
            return None
        try:
            r = requests.get(BASE, params={
                "function": "TIME_SERIES_DAILY", "symbol": symbol,
                "outputsize": "full" if days > 100 else "compact", "apikey": self.api_key,
            }, timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            ts = r.json().get("Time Series (Daily)") or {}
            if not ts:
                return None
            items = sorted(ts.items())
            idx = [datetime.fromisoformat(d).replace(tzinfo=timezone.utc) for d, _ in items]
            vals = [float(v["4. close"]) for _, v in items]
            return pd.Series(vals, index=pd.to_datetime(idx)).tail(days)
        except Exception:
            return None
