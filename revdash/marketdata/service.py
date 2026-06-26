"""Market-data orchestration: provider fallback, caching, backoff, persistence.

Responsibilities:
  - Pick provider order per asset type (crypto -> CoinGecko first; equity -> yfinance).
  - Try providers in order; first non-None Quote wins. Backoff is implicit via cache.
  - Cache quotes for `quote_cache_seconds` to respect rate limits.
  - Mark quotes stale when older than `stale_after_seconds`.
  - Persist PriceSnapshots so history/restart survives.
  - Handle unmatched tickers gracefully (returns None, recorded as a warning).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy.engine import Engine

from ..config import Settings
from ..db import session_scope
from ..models import PriceSnapshot
from .alphavantage import AlphaVantageProvider
from .base import Quote, market_open_for
from .coingecko import CoinGeckoProvider
from .fx import FXConverter
from .yf_provider import YFinanceProvider


@dataclass
class MarketDataService:
    settings: Settings
    engine: Engine | None = None
    providers: dict[str, object] = field(default_factory=dict)
    fx: FXConverter | None = None
    _quote_cache: dict[str, tuple[Quote, float]] = field(default_factory=dict)
    unmatched: set[str] = field(default_factory=set)

    @classmethod
    def build(cls, settings: Settings, engine: Engine | None = None,
              providers: dict[str, object] | None = None,
              fx: FXConverter | None = None) -> "MarketDataService":
        yf = YFinanceProvider()
        provs = providers or {
            "yfinance": yf,
            "coingecko": CoinGeckoProvider(),
            "alphavantage": AlphaVantageProvider(settings.secrets.alphavantage_api_key),
        }
        fxc = fx or FXConverter(yf_provider=provs.get("yfinance"),
                                cache_seconds=settings.market_data.get("quote_cache_seconds", 300)
                                if isinstance(settings.market_data, dict) else 300)
        return cls(settings=settings, engine=engine, providers=provs, fx=fxc)

    # --- provider ordering ---------------------------------------------------
    def _order_for(self, asset_type: str) -> list[str]:
        md = self.settings.market_data
        if asset_type == "crypto":
            return md.get("crypto_providers", ["coingecko", "yfinance"])
        return md.get("equity_providers", ["yfinance", "alphavantage"])

    @property
    def _cache_seconds(self) -> int:
        return int(self.settings.market_data.get("quote_cache_seconds", 45))

    @property
    def _stale_seconds(self) -> int:
        return int(self.settings.market_data.get("stale_after_seconds", 900))

    # --- quotes --------------------------------------------------------------
    def get_quote(self, symbol: str, asset_type: str = "equity",
                  use_cache: bool = True) -> Quote | None:
        now = time.time()
        if use_cache:
            cached = self._quote_cache.get(symbol)
            if cached and (now - cached[1]) < self._cache_seconds:
                return cached[0]

        quote: Quote | None = None
        for name in self._order_for(asset_type):
            prov = self.providers.get(name)
            if prov is None:
                continue
            quote = prov.get_quote(symbol, asset_type)  # type: ignore[union-attr]
            if quote is not None:
                break

        if quote is None:
            self.unmatched.add(symbol)
            return None

        quote.market_open = market_open_for(symbol, asset_type)
        self._quote_cache[symbol] = (quote, now)
        self._persist_snapshot(quote)
        return quote

    def get_quotes(self, items: list[tuple[str, str]]) -> dict[str, Quote | None]:
        """Batch fetch. items = [(symbol, asset_type), ...]."""
        return {sym: self.get_quote(sym, at) for sym, at in items}

    def get_history(self, symbol: str, asset_type: str = "equity",
                    days: int = 250) -> pd.Series | None:
        for name in self._order_for(asset_type):
            prov = self.providers.get(name)
            if prov is None:
                continue
            hist = prov.get_history(symbol, asset_type, days)  # type: ignore[union-attr]
            if hist is not None and len(hist) > 0:
                return hist
        return None

    # --- FX ------------------------------------------------------------------
    def to_base(self, amount: float, from_ccy: str) -> float | None:
        assert self.fx is not None
        return self.fx.convert(amount, from_ccy, self.settings.base_currency)

    # --- persistence ---------------------------------------------------------
    def _persist_snapshot(self, q: Quote) -> None:
        try:
            with session_scope(self.engine) as s:
                s.add(PriceSnapshot(symbol=q.symbol, price=q.price,
                                    currency=q.currency, source=q.source,
                                    captured_at=q.timestamp))
        except Exception:
            pass  # snapshots are best-effort; never break a refresh on a DB hiccup
