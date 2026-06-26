"""Anti-fatigue: quiet hours + per-(kind,symbol) debounce against the alert log."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..config import Settings
from ..db import session_scope
from ..models import AlertEvent
from .rules import Alert


def in_quiet_hours(settings: Settings, now: datetime | None = None) -> bool:
    now = now or datetime.now()
    return settings.in_quiet_hours(now.time())


def should_fire(alert: Alert, settings: Settings, *, engine: Engine | None = None,
                now: datetime | None = None) -> bool:
    """True if this alert is not a duplicate within the debounce window."""
    now = now or datetime.now(timezone.utc)
    min_minutes = int((settings.alerts.get("min_minutes_between_repeats", 60)))
    window_start = now - timedelta(minutes=min_minutes)
    with session_scope(engine) as s:
        recent = s.scalar(
            select(AlertEvent)
            .where(AlertEvent.kind == alert.kind,
                   AlertEvent.symbol == alert.symbol,
                   AlertEvent.fired_at >= window_start)
            .order_by(AlertEvent.fired_at.desc()))
        return recent is None


def filter_alerts(alerts: list[Alert], settings: Settings, *,
                  engine: Engine | None = None,
                  now: datetime | None = None) -> list[Alert]:
    """Drop alerts in quiet hours or within the debounce window."""
    if not settings.alerts.get("enabled", True):
        return []
    if in_quiet_hours(settings, now=(now or datetime.now())):
        return []
    out = []
    for a in alerts:
        if should_fire(a, settings, engine=engine, now=now):
            out.append(a)
    return out
