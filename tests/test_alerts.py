"""Alert rule, throttle, and engine tests."""
from datetime import datetime, time, timedelta, timezone

import pytest

from revdash.alerts import throttle
from revdash.alerts.engine import AlertEngine
from revdash.alerts.rules import Alert, evaluate
from revdash.analytics.indicators import IndicatorSnapshot
from revdash.analytics.portfolio import PortfolioView, PositionView
from revdash.config import Settings
from revdash.models import AlertEvent


def _pos(symbol, day_change=None, weight=None, mv=1000.0, asset="equity"):
    return PositionView(symbol=symbol, name=symbol, asset_type=asset, quantity=1,
                        quote_currency="USD", cost_currency="GBP", price_native=100,
                        price_base=80, market_value=mv, cost_basis=70,
                        unrealised_pnl=10, pnl_pct=14.0, day_change_pct=day_change,
                        weight_pct=weight)


def _cfg():
    return Settings.load().alerts


def test_price_move_alert_fires_on_threshold():
    pv = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", day_change=6.0)])
    alerts, _ = evaluate(pv, {}, _cfg(), {})
    assert any(a.kind == "price_move" and a.symbol == "AAPL" for a in alerts)


def test_price_move_below_threshold_silent():
    pv = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", day_change=1.0)])
    alerts, _ = evaluate(pv, {}, _cfg(), {})
    assert not any(a.kind == "price_move" for a in alerts)


def test_book_move_uses_prev_state():
    pv = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", mv=11000)],
                       total_value=11000)
    alerts, state = evaluate(pv, {}, _cfg(), {"total_value": 10000})
    assert any(a.kind == "portfolio_move" for a in alerts)
    assert state["total_value"] == 11000


def test_allocation_drift():
    cfg = _cfg()
    # first eval sets baseline weight 50; second eval at 65 -> drift 15 >= 10
    pv1 = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", weight=50.0)])
    _, st = evaluate(pv1, {}, cfg, {})
    pv2 = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", weight=65.0)])
    alerts, _ = evaluate(pv2, {}, cfg, st)
    assert any(a.kind == "allocation_drift" for a in alerts)


def test_technical_rsi_and_ma_cross():
    ind = {"AAPL": IndicatorSnapshot(symbol="AAPL", price=100, rsi=80, ma=90,
                                     ma_cross="golden", above_ma=True)}
    pv = PortfolioView(base_currency="GBP", positions=[_pos("AAPL")])
    alerts, _ = evaluate(pv, ind, _cfg(), {})
    kinds = {a.kind for a in alerts}
    assert "rsi" in kinds and "ma_cross" in kinds


def test_quiet_hours_suppresses(engine):
    s = Settings.load()
    s.raw.setdefault("alerts", {})["quiet_hours"] = {"enabled": True,
                                                     "start": "00:00", "end": "23:59"}
    a = Alert("price_move", "AAPL", "test")
    out = throttle.filter_alerts([a], s, engine=engine,
                                 now=datetime(2024, 1, 1, 12, 0))
    assert out == []


def test_debounce_blocks_repeat(engine):
    s = Settings.load()
    s.raw.setdefault("alerts", {})["quiet_hours"] = {"enabled": False}
    s.raw["alerts"]["min_minutes_between_repeats"] = 60
    a = Alert("price_move", "AAPL", "test")
    now = datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc)
    first = throttle.filter_alerts([a], s, engine=engine, now=now)
    assert len(first) == 1
    # persist it as fired
    from revdash.db import session_scope
    with session_scope(engine) as sess:
        sess.add(AlertEvent(kind="price_move", symbol="AAPL", message="t",
                            fired_at=now))
    again = throttle.filter_alerts([a], s, engine=engine,
                                   now=now + timedelta(minutes=10))
    assert again == []  # within debounce window


def test_engine_delivers_and_persists(engine):
    s = Settings.load()
    s.raw.setdefault("alerts", {})["delivery"] = {"console": True, "desktop": False,
                                                  "email": False}
    s.raw["alerts"]["quiet_hours"] = {"enabled": False}
    eng = AlertEngine.build(s, engine=engine)
    pv = PortfolioView(base_currency="GBP", positions=[_pos("AAPL", day_change=9.0)])
    fired = eng.run(pv, {})
    assert any(a.kind == "price_move" for a in fired)
    from revdash.db import session_scope
    with session_scope(engine) as sess:
        assert sess.query(AlertEvent).count() >= 1
