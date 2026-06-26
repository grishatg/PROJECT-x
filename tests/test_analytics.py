"""Analytics + indicator tests (mocked market data)."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from revdash.analytics import indicators
from revdash.analytics.history import load_history, record_snapshot
from revdash.analytics.portfolio import build_portfolio
from revdash.config import Settings
from revdash.importers.manual import upsert_holding, list_holdings
from revdash.marketdata.base import Quote
from revdash.marketdata.fx import FXConverter
from revdash.marketdata.service import MarketDataService


class FakeQuoteProvider:
    """Returns fixed prices per symbol."""
    name = "fake"

    def __init__(self, prices):
        self.prices = prices

    def get_quote(self, symbol, asset_type):
        p = self.prices.get(symbol)
        if p is None:
            return None
        price, ccy, chg = p
        return Quote(symbol=symbol, price=price, currency=ccy, source=self.name,
                     timestamp=datetime.now(timezone.utc), change_pct=chg)

    def get_history(self, symbol, asset_type, days):
        return None


class FakeFX:
    def fx_rate(self, base, quote):
        rates = {("USD", "GBP"): 0.80, ("EUR", "GBP"): 0.85}
        if base == quote:
            return 1.0
        return rates.get((base, quote))


# --- indicators -------------------------------------------------------------

def test_rsi_and_sma_short_series_none():
    s = pd.Series([1, 2, 3])
    assert indicators.rsi(s, 14) is None
    assert indicators.sma(s, 200) is None


def test_sma_value():
    s = pd.Series(range(1, 11), dtype=float)  # 1..10
    assert indicators.sma(s, 5) == 8.0  # mean of 6..10


def test_ma_cross_golden():
    # 50 days below a flat-ish MA then jump above
    flat = [100.0] * 200
    s = pd.Series(flat + [130.0])  # last bar jumps above the 200-MA
    assert indicators.ma_cross(s, 200) == "golden"


def test_rsi_trending_up_high():
    s = pd.Series(np.linspace(10, 50, 60))  # steadily rising
    val = indicators.rsi(s, 14)
    assert val is not None and val > 70


# --- portfolio --------------------------------------------------------------

def _svc(engine, prices):
    return MarketDataService.build(
        Settings.load(), engine=engine,
        providers={"yfinance": FakeQuoteProvider(prices),
                   "alphavantage": FakeQuoteProvider({}),
                   "coingecko": FakeQuoteProvider(prices)},
        fx=FXConverter(yf_provider=FakeFX(), use_http=False))


def test_portfolio_pnl_and_allocation(engine):
    # USD stock @ price 200 (cost 150), GBP figures via 0.80 FX
    upsert_holding(symbol="AAPL", quantity=10, avg_cost=150, asset_type="equity",
                  cost_currency="USD", quote_currency="USD", engine=engine)
    # crypto BTC, quoted USD
    upsert_holding(symbol="BTC", quantity=0.1, avg_cost=30000, asset_type="crypto",
                  cost_currency="USD", quote_currency="USD", engine=engine)
    svc = _svc(engine, {"AAPL": (200.0, "USD", 1.5), "BTC": (40000.0, "USD", -2.0)})
    pv = build_portfolio(list_holdings(engine), svc)

    aapl = next(p for p in pv.positions if p.symbol == "AAPL")
    # market value = 10 * 200 * 0.80 = 1600 GBP; cost = 10*150*0.80 = 1200; pnl = 400
    assert abs(aapl.market_value - 1600.0) < 1e-6
    assert abs(aapl.cost_basis - 1200.0) < 1e-6
    assert abs(aapl.unrealised_pnl - 400.0) < 1e-6
    # totals: BTC mv = 0.1*40000*0.8 = 3200; total = 4800
    assert abs(pv.total_value - 4800.0) < 1e-6
    alloc = pv.allocation
    assert abs(alloc["equity"] + alloc["crypto"] - 100.0) < 1e-6


def test_unpriced_position_handled(engine):
    upsert_holding(symbol="ZZZZ", quantity=5, avg_cost=10, asset_type="equity",
                  cost_currency="GBP", quote_currency="USD", engine=engine)
    svc = _svc(engine, {})  # no price available
    pv = build_portfolio(list_holdings(engine), svc)
    assert pv.unpriced_symbols == ["ZZZZ"]
    assert pv.positions[0].priced is False


def test_history_snapshot_roundtrip(engine):
    upsert_holding(symbol="AAPL", quantity=1, avg_cost=100, cost_currency="GBP",
                  quote_currency="USD", engine=engine)
    svc = _svc(engine, {"AAPL": (100.0, "USD", 0.0)})
    pv = build_portfolio(list_holdings(engine), svc)
    record_snapshot(pv, engine=engine)
    df = load_history(engine=engine)
    assert len(df) == 1 and "total_value" in df.columns
