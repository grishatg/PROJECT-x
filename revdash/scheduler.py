"""Background scheduler: poll prices, snapshot the book, evaluate alerts.

Exposes `run_refresh_cycle` (one pass, testable/callable on demand) and
`start_scheduler` (APScheduler loop). The dashboard triggers cycles too, so the
app works whether or not the background loop is running.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.engine import Engine

from .alerts.engine import AlertEngine
from .alerts.rules import Alert
from .analytics.indicators import IndicatorSnapshot, compute
from .analytics.history import record_snapshot
from .analytics.portfolio import PortfolioView, build_portfolio
from .config import Settings
from .importers.manual import list_holdings
from .marketdata.service import MarketDataService


@dataclass
class CycleResult:
    portfolio: PortfolioView
    indicators: dict[str, IndicatorSnapshot] = field(default_factory=dict)
    alerts: list[Alert] = field(default_factory=list)


def compute_indicators(holdings, svc: MarketDataService,
                       settings: Settings) -> dict[str, IndicatorSnapshot]:
    tech = settings.alerts.get("technical", {}) or {}
    rsi_period = int(tech.get("rsi_period", 14))
    ma_window = int(tech.get("ma_window", 200))
    out: dict[str, IndicatorSnapshot] = {}
    for h in holdings:
        hist = svc.get_history(h.symbol, h.asset_type, days=ma_window + 30)
        if hist is None:
            continue
        out[h.symbol] = compute(h.symbol, hist, rsi_period=rsi_period, ma_window=ma_window)
    return out


def run_refresh_cycle(settings: Settings, svc: MarketDataService,
                      alert_engine: AlertEngine, *, engine: Engine | None = None,
                      with_indicators: bool = True) -> CycleResult:
    holdings = list_holdings(engine)
    pv = build_portfolio(holdings, svc)
    record_snapshot(pv, engine=engine)
    indicators = compute_indicators(holdings, svc, settings) if with_indicators else {}
    alerts = alert_engine.run(pv, indicators)
    return CycleResult(portfolio=pv, indicators=indicators, alerts=alerts)


def start_scheduler(settings: Settings, svc: MarketDataService,
                    alert_engine: AlertEngine, engine: Engine | None = None):
    """Start an APScheduler background loop. Returns the scheduler (call .shutdown())."""
    from apscheduler.schedulers.background import BackgroundScheduler

    sched = BackgroundScheduler(daemon=True)
    interval = max(15, int(settings.refresh_interval_seconds))

    def job():
        try:
            run_refresh_cycle(settings, svc, alert_engine, engine=engine)
        except Exception as exc:  # never let one bad cycle kill the loop
            print(f"[scheduler] refresh cycle error: {exc}")

    sched.add_job(job, "interval", seconds=interval, id="refresh",
                  max_instances=1, coalesce=True)
    sched.start()
    return sched
