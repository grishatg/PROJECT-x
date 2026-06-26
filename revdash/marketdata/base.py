"""Market-data provider interfaces and shared types.

A Provider returns a Quote (latest price in the asset's quote currency) and,
optionally, a history series (for moving averages / RSI). Providers must NEVER
raise on network/parse errors — they return None so the service can fall back.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timezone
from typing import Protocol

import pandas as pd


@dataclass
class Quote:
    symbol: str
    price: float
    currency: str
    source: str
    timestamp: datetime
    change_pct: float | None = None   # provider-reported day change, if available
    stale: bool = False
    market_open: bool | None = None


class Provider(Protocol):
    name: str

    def get_quote(self, symbol: str, asset_type: str) -> Quote | None: ...

    def get_history(self, symbol: str, asset_type: str, days: int) -> pd.Series | None: ...


class FXProvider(Protocol):
    def rate(self, base: str, quote: str) -> float | None: ...


# --- market-hours awareness (approximate, timezone-aware) -------------------

def is_crypto(asset_type: str) -> bool:
    return asset_type == "crypto"


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def us_market_open(now: datetime | None = None) -> bool:
    """Rough NYSE/Nasdaq session check: Mon–Fri, 14:30–21:00 UTC (covers EST/EDT
    well enough for 'is it worth polling / is the price live' decisions)."""
    now = now or _now_utc()
    if now.weekday() >= 5:
        return False
    t = now.timetz().replace(tzinfo=None)
    return time(14, 30) <= t <= time(21, 0)


def lse_market_open(now: datetime | None = None) -> bool:
    """Rough LSE session: Mon–Fri, 08:00–16:30 UK. Approximated in UTC."""
    now = now or _now_utc()
    if now.weekday() >= 5:
        return False
    t = now.timetz().replace(tzinfo=None)
    return time(8, 0) <= t <= time(16, 30)


def market_open_for(symbol: str, asset_type: str, now: datetime | None = None) -> bool:
    """True if the relevant market is (approximately) open. Crypto is always open."""
    if is_crypto(asset_type):
        return True
    if symbol.upper().endswith(".L"):
        return lse_market_open(now)
    return us_market_open(now)
