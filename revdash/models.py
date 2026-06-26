"""SQLAlchemy ORM models — the persistent store that survives restarts.

Tables:
  holdings           — current positions (one row per symbol/account)
  transactions       — raw imported/manual buy/sell/dividend rows (audit + cost basis)
  price_snapshots    — latest & historical quotes per symbol (in quote currency)
  portfolio_snapshots— total portfolio value over time (in base currency)
  alert_events       — fired alerts (for throttling/debounce + history)
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (Boolean, DateTime, Float, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Holding(Base):
    """A current position. Quantity & cost basis are maintained from transactions
    or set directly via manual entry."""

    __tablename__ = "holdings"
    __table_args__ = (UniqueConstraint("symbol", "account", name="uix_symbol_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)          # e.g. AAPL, VUSA.L, BTC
    name: Mapped[str] = mapped_column(String(120), default="")
    asset_type: Mapped[str] = mapped_column(String(20), default="equity")  # equity|etf|crypto
    account: Mapped[str] = mapped_column(String(40), default="revolut")
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    avg_cost: Mapped[float] = mapped_column(Float, default=0.0)          # per-unit, in cost_currency
    cost_currency: Mapped[str] = mapped_column(String(8), default="GBP")
    # The currency the market quotes this asset in (USD for most US stocks).
    quote_currency: Mapped[str] = mapped_column(String(8), default="USD")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    @property
    def cost_basis(self) -> float:
        return self.quantity * self.avg_cost


class Transaction(Base):
    """An imported or manually-entered trade/event. Source of truth for cost basis."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    asset_type: Mapped[str] = mapped_column(String(20), default="equity")
    account: Mapped[str] = mapped_column(String(40), default="revolut")
    side: Mapped[str] = mapped_column(String(12), default="buy")        # buy|sell|dividend|transfer
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    price: Mapped[float] = mapped_column(Float, default=0.0)            # per-unit in currency
    fees: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), default="GBP")
    traded_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    source: Mapped[str] = mapped_column(String(20), default="manual")   # csv|manual
    raw: Mapped[str] = mapped_column(Text, default="")                  # original row for audit
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class PriceSnapshot(Base):
    """A quote for a symbol at a point in time, in the asset's quote currency."""

    __tablename__ = "price_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    source: Mapped[str] = mapped_column(String(20), default="yfinance")
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)


class PortfolioSnapshot(Base):
    """Total portfolio value over time, in base currency — powers the history chart."""

    __tablename__ = "portfolio_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    total_value: Mapped[float] = mapped_column(Float)
    total_cost: Mapped[float] = mapped_column(Float)
    unrealised_pnl: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="GBP")
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)


class AlertEvent(Base):
    """A fired alert — persisted for debounce/throttle decisions and history."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)   # price_move|rsi|ma_cross|portfolio|allocation
    symbol: Mapped[str] = mapped_column(String(40), default="", index=True)
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(12), default="info")  # info|warning
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    fired_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
