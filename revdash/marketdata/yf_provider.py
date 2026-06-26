"""yfinance provider — primary source for equities/ETFs, also handles crypto & FX.

yfinance scrapes Yahoo Finance: it is free and broad but UNOFFICIAL and can break.
We treat every call defensively (never raise) so the service can fall back.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from .base import Quote
from ..importers.symbols import to_yf_symbol


class YFinanceProvider:
    name = "yfinance"

    def __init__(self) -> None:
        try:
            import yfinance  # noqa: F401
            self._available = True
        except Exception:
            self._available = False

    def _ticker(self, symbol: str):
        import yfinance as yf
        return yf.Ticker(symbol)

    def get_quote(self, symbol: str, asset_type: str) -> Quote | None:
        if not self._available:
            return None
        yf_symbol = to_yf_symbol(symbol, asset_type)
        try:
            t = self._ticker(yf_symbol)
            price = None
            currency = None
            change_pct = None
            # fast_info is cheap and usually populated.
            fi = getattr(t, "fast_info", None)
            if fi is not None:
                price = _safe(fi, "last_price") or _safe(fi, "lastPrice")
                currency = _safe(fi, "currency")
                prev = _safe(fi, "previous_close") or _safe(fi, "previousClose")
                if price and prev:
                    change_pct = (price - prev) / prev * 100.0
            if price is None:
                hist = t.history(period="2d")
                if hist is not None and not hist.empty:
                    price = float(hist["Close"].iloc[-1])
                    if len(hist) >= 2:
                        prev = float(hist["Close"].iloc[-2])
                        change_pct = (price - prev) / prev * 100.0
            if price is None:
                return None
            return Quote(
                symbol=symbol, price=float(price),
                currency=(currency or _default_ccy(yf_symbol, asset_type)),
                source=self.name, timestamp=datetime.now(timezone.utc),
                change_pct=change_pct,
            )
        except Exception:
            return None

    def get_history(self, symbol: str, asset_type: str, days: int) -> pd.Series | None:
        if not self._available:
            return None
        yf_symbol = to_yf_symbol(symbol, asset_type)
        # Pull extra calendar days so ~`days` trading sessions survive weekends/holidays.
        period_days = int(days * 1.6) + 10
        try:
            t = self._ticker(yf_symbol)
            hist = t.history(period=f"{period_days}d")
            if hist is None or hist.empty:
                return None
            s = hist["Close"].dropna()
            s.index = pd.to_datetime(s.index)
            return s
        except Exception:
            return None

    def fx_rate(self, base: str, quote: str) -> float | None:
        """FX via Yahoo pairs, e.g. USD->GBP uses 'USDGBP=X'."""
        if not self._available or base == quote:
            return 1.0 if base == quote else None
        pair = f"{base.upper()}{quote.upper()}=X"
        try:
            t = self._ticker(pair)
            fi = getattr(t, "fast_info", None)
            if fi is not None:
                px = _safe(fi, "last_price") or _safe(fi, "lastPrice")
                if px:
                    return float(px)
            hist = t.history(period="2d")
            if hist is not None and not hist.empty:
                return float(hist["Close"].iloc[-1])
        except Exception:
            return None
        return None


def _safe(obj, attr):
    try:
        v = obj[attr] if isinstance(obj, dict) else getattr(obj, attr)
        return float(v) if v not in (None, "") else None
    except Exception:
        return None


def _default_ccy(symbol: str, asset_type: str) -> str:
    if asset_type == "crypto":
        return "USD"
    if symbol.upper().endswith(".L"):
        return "GBP"
    return "USD"
