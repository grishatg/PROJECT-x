"""FX conversion to the base currency (default GBP), with caching + fallbacks.

Handles the GBX/GBp pence quirk: LSE instruments are often quoted in pence, which
yfinance reports as currency 'GBp'. We normalise pence -> GBP (divide by 100).

FX source order (first that returns a rate wins, then cached):
  1. frankfurter.app   — free, no key, fast, ECB fiat rates (the right tool for FX)
  2. yfinance pairs    — USDGBP=X (works offline-of-frankfurter; user's machine)
  3. exchangerate.host — legacy fallback
A dedicated FX API is preferred over scraping a quote provider for rates.
"""
from __future__ import annotations

import time

import requests

FRANKFURTER = "https://api.frankfurter.app/latest"
EXCHANGERATE_HOST = "https://api.exchangerate.host/latest"
TIMEOUT = 8


class FXConverter:
    def __init__(self, yf_provider=None, cache_seconds: int = 300,
                 use_http: bool = True) -> None:
        self.yf = yf_provider
        self.cache_seconds = cache_seconds
        # When False, only the injected yf_provider is consulted — used by tests
        # to stay deterministic and offline.
        self.use_http = use_http
        self._cache: dict[tuple[str, str], tuple[float, float]] = {}  # (b,q)->(rate, ts)

    # --- pence normalisation -------------------------------------------------
    @staticmethod
    def normalise_pence(amount: float, currency: str) -> tuple[float, str]:
        """Convert a GBp/GBX (pence) amount to GBP. No-op for other currencies."""
        if currency in {"GBp", "GBX", "GBx", "gbp_pence"}:
            return amount / 100.0, "GBP"
        return amount, currency.upper()

    def _now(self) -> float:
        return time.time()

    def rate(self, base: str, quote: str) -> float | None:
        """1 unit of `base` expressed in `quote`."""
        base, quote = base.upper(), quote.upper()
        if base == quote:
            return 1.0
        key = (base, quote)
        cached = self._cache.get(key)
        if cached and (self._now() - cached[1]) < self.cache_seconds:
            return cached[0]

        rate = self._frankfurter(base, quote) if self.use_http else None
        # Fallback 1: yfinance pair (works on a machine with Yahoo access).
        if rate is None and self.yf is not None and hasattr(self.yf, "fx_rate"):
            rate = self.yf.fx_rate(base, quote)
        # Fallback 2: exchangerate.host.
        if rate is None and self.use_http:
            rate = self._exchangerate_host(base, quote)
        if rate is not None:
            self._cache[key] = (rate, self._now())
        return rate

    def _frankfurter(self, base: str, quote: str) -> float | None:
        try:
            r = requests.get(FRANKFURTER, params={"from": base, "to": quote},
                            timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            return r.json().get("rates", {}).get(quote)
        except Exception:
            return None

    def _exchangerate_host(self, base: str, quote: str) -> float | None:
        try:
            r = requests.get(EXCHANGERATE_HOST,
                            params={"base": base, "symbols": quote}, timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            return r.json().get("rates", {}).get(quote)
        except Exception:
            return None

    def convert(self, amount: float, from_ccy: str, to_ccy: str) -> float | None:
        """Convert amount, handling the pence quirk first."""
        amount, from_ccy = self.normalise_pence(amount, from_ccy)
        if from_ccy == to_ccy.upper():
            return amount
        r = self.rate(from_ccy, to_ccy)
        if r is None:
            return None
        return amount * r
