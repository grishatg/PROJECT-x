"""Market-data service tests — fully mocked, no network."""
from datetime import datetime, timezone

import pandas as pd

from revdash.config import Settings
from revdash.marketdata.base import Quote, market_open_for, us_market_open
from revdash.marketdata.fx import FXConverter
from revdash.marketdata.service import MarketDataService


class FakeProvider:
    def __init__(self, name, price=None, hist=None):
        self.name = name
        self.price = price
        self.hist = hist
        self.calls = 0

    def get_quote(self, symbol, asset_type):
        self.calls += 1
        if self.price is None:
            return None
        return Quote(symbol=symbol, price=self.price, currency="USD",
                     source=self.name, timestamp=datetime.now(timezone.utc))

    def get_history(self, symbol, asset_type, days):
        return self.hist


class FakeFX:
    def __init__(self, rate=0.79):
        self._rate = rate

    def fx_rate(self, base, quote):
        return self._rate if base != quote else 1.0


def _settings():
    s = Settings.load()
    return s


def test_fallback_when_primary_fails(engine):
    primary = FakeProvider("yfinance", price=None)       # fails
    fallback = FakeProvider("alphavantage", price=123.0)  # succeeds
    svc = MarketDataService.build(
        _settings(), engine=engine,
        providers={"yfinance": primary, "alphavantage": fallback,
                   "coingecko": FakeProvider("coingecko")},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))
    q = svc.get_quote("AAPL", "equity")
    assert q is not None and q.price == 123.0 and q.source == "alphavantage"
    assert primary.calls == 1 and fallback.calls == 1


def test_cache_avoids_repeat_calls(engine):
    primary = FakeProvider("yfinance", price=50.0)
    svc = MarketDataService.build(
        _settings(), engine=engine,
        providers={"yfinance": primary, "alphavantage": FakeProvider("av"),
                   "coingecko": FakeProvider("cg")},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))
    svc.get_quote("AAPL", "equity")
    svc.get_quote("AAPL", "equity")
    assert primary.calls == 1  # second served from cache


def test_crypto_prefers_coingecko(engine):
    cg = FakeProvider("coingecko", price=42000.0)
    yf = FakeProvider("yfinance", price=99999.0)
    svc = MarketDataService.build(
        _settings(), engine=engine,
        providers={"yfinance": yf, "coingecko": cg, "alphavantage": FakeProvider("av")},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))
    q = svc.get_quote("BTC", "crypto")
    assert q.source == "coingecko" and q.price == 42000.0


def test_unmatched_ticker_is_recorded(engine):
    svc = MarketDataService.build(
        _settings(), engine=engine,
        providers={"yfinance": FakeProvider("yfinance"),
                   "alphavantage": FakeProvider("av"),
                   "coingecko": FakeProvider("cg")},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))
    assert svc.get_quote("ZZZZ", "equity") is None
    assert "ZZZZ" in svc.unmatched


def test_fx_conversion_and_pence():
    fx = FXConverter(yf_provider=FakeFX(rate=0.79), use_http=False)
    # 100 USD -> GBP at 0.79
    assert abs(fx.convert(100, "USD", "GBP") - 79.0) < 1e-6
    # pence handling: 500 GBp -> 5 GBP (no rate needed)
    assert abs(fx.convert(500, "GBp", "GBP") - 5.0) < 1e-6


def test_market_hours_crypto_always_open():
    assert market_open_for("BTC", "crypto") is True
    # weekend stock closed
    sat = datetime(2024, 6, 1, 15, 0, tzinfo=timezone.utc)  # Saturday
    assert us_market_open(sat) is False


def test_persists_snapshot(engine):
    from revdash.db import session_scope
    from revdash.models import PriceSnapshot
    svc = MarketDataService.build(
        _settings(), engine=engine,
        providers={"yfinance": FakeProvider("yfinance", price=10.0),
                   "alphavantage": FakeProvider("av"), "coingecko": FakeProvider("cg")},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))
    svc.get_quote("AAPL", "equity")
    with session_scope(engine) as s:
        rows = s.query(PriceSnapshot).all()
        assert len(rows) == 1 and rows[0].price == 10.0
