"""Portfolio value history: snapshot the book over time and read it back for charts."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.engine import Engine

from ..db import session_scope
from ..models import PortfolioSnapshot
from .portfolio import PortfolioView


def record_snapshot(pv: PortfolioView, engine: Engine | None = None) -> PortfolioSnapshot:
    """Persist the current portfolio totals as a time-series point."""
    snap = PortfolioSnapshot(
        total_value=pv.total_value, total_cost=pv.total_cost,
        unrealised_pnl=pv.unrealised_pnl, currency=pv.base_currency)
    with session_scope(engine) as s:
        s.add(snap)
        s.flush()
        s.refresh(snap)
        return snap


def load_history(engine: Engine | None = None, limit: int = 5000) -> pd.DataFrame:
    """Return the portfolio value-over-time series as a DataFrame."""
    with session_scope(engine) as s:
        rows = list(s.scalars(
            select(PortfolioSnapshot).order_by(PortfolioSnapshot.captured_at).limit(limit)))
    if not rows:
        return pd.DataFrame(columns=["captured_at", "total_value", "total_cost",
                                     "unrealised_pnl"])
    return pd.DataFrame([{
        "captured_at": r.captured_at,
        "total_value": r.total_value,
        "total_cost": r.total_cost,
        "unrealised_pnl": r.unrealised_pnl,
    } for r in rows])
