"""Alert engine: evaluate -> throttle -> deliver -> persist.

Orchestrates the pure rules, the anti-fatigue throttle, and the delivery channels.
Carries `prev_state` between runs (in memory) for book-move and allocation drift.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.engine import Engine

from ..analytics.indicators import IndicatorSnapshot
from ..analytics.portfolio import PortfolioView
from ..config import Settings
from ..db import session_scope
from ..models import AlertEvent
from . import throttle
from .delivery import build_channels
from .rules import Alert, evaluate


@dataclass
class AlertEngine:
    settings: Settings
    engine: Engine | None = None
    channels: list = field(default_factory=list)
    prev_state: dict = field(default_factory=dict)

    @classmethod
    def build(cls, settings: Settings, engine: Engine | None = None) -> "AlertEngine":
        return cls(settings=settings, engine=engine, channels=build_channels(settings))

    def run(self, pv: PortfolioView,
            indicators: dict[str, IndicatorSnapshot] | None = None) -> list[Alert]:
        """One evaluation cycle. Returns the alerts that were actually delivered."""
        indicators = indicators or {}
        candidates, self.prev_state = evaluate(
            pv, indicators, self.settings.alerts, self.prev_state)
        to_fire = throttle.filter_alerts(candidates, self.settings, engine=self.engine)
        for a in to_fire:
            delivered = self._deliver(a)
            self._persist(a, delivered)
        return to_fire

    def _deliver(self, alert: Alert) -> bool:
        delivered_any = False
        for ch in self.channels:
            try:
                if ch.send(alert):
                    delivered_any = True
            except Exception:
                continue
        return delivered_any

    def _persist(self, alert: Alert, delivered: bool) -> None:
        with session_scope(self.engine) as s:
            s.add(AlertEvent(kind=alert.kind, symbol=alert.symbol,
                             message=alert.message, severity=alert.severity,
                             delivered=delivered))
