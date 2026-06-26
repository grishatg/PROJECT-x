"""Persisting transactions and (re)building positions, plus manual holdings CRUD.

Cost basis uses the **average cost method** (UK Section 104 pooling-style): each buy
adds to a pooled cost; each sell removes cost proportionally at the running average.
This keeps avg_cost meaningful for unrealised-P&L and is the right default for UK CGT.
We *flag* CGT/dividend nuance in the docs rather than computing tax.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine

from ..db import session_scope
from ..models import Holding, Transaction
from .csv_import import ImportResult, ParsedTransaction
from .symbols import default_quote_currency


def persist_transactions(txns: list[ParsedTransaction], *, source: str = "csv",
                        engine: Engine | None = None) -> int:
    """Write parsed transactions to the DB. Returns count written."""
    n = 0
    with session_scope(engine) as s:
        for t in txns:
            s.add(Transaction(
                symbol=t.symbol, asset_type=t.asset_type, account="revolut",
                side=t.side, quantity=t.quantity, price=t.price, fees=t.fees,
                currency=t.currency, traded_at=t.traded_at, source=source, raw=t.raw,
            ))
            n += 1
    return n


def rebuild_positions(engine: Engine | None = None) -> list[Holding]:
    """Recompute all holdings from the transaction ledger (average-cost method)."""
    with session_scope(engine) as s:
        txns = list(s.scalars(select(Transaction).order_by(Transaction.traded_at)))

        # symbol -> running pool
        pools: dict[str, dict] = {}
        for t in txns:
            p = pools.setdefault(t.symbol, {
                "qty": 0.0, "cost": 0.0, "asset_type": t.asset_type,
                "currency": t.currency, "name": "",
            })
            if t.side == "buy":
                p["qty"] += t.quantity
                p["cost"] += t.quantity * t.price + t.fees
            elif t.side == "sell":
                if p["qty"] > 0:
                    avg = p["cost"] / p["qty"]
                    sell_qty = min(t.quantity, p["qty"])
                    p["qty"] -= sell_qty
                    p["cost"] -= avg * sell_qty
                    if p["qty"] <= 1e-9:
                        p["qty"] = 0.0
                        p["cost"] = 0.0
            # dividends/other: ignored for position size & cost basis here.
            p["asset_type"] = t.asset_type
            p["currency"] = t.currency

        # Replace holdings table from pools (keep only non-zero positions).
        s.execute(delete(Holding))
        result: list[Holding] = []
        for symbol, p in pools.items():
            if p["qty"] <= 1e-9:
                continue
            avg_cost = p["cost"] / p["qty"] if p["qty"] else 0.0
            h = Holding(
                symbol=symbol, name=p["name"], asset_type=p["asset_type"],
                account="revolut", quantity=p["qty"], avg_cost=avg_cost,
                cost_currency=p["currency"],
                quote_currency=default_quote_currency(symbol, p["asset_type"]),
            )
            s.add(h)
            result.append(h)
        return result


def import_csv_and_rebuild(content: str | bytes, parse_result: ImportResult | None = None,
                          engine: Engine | None = None) -> tuple[ImportResult, int]:
    """Convenience: parse (if needed), persist, rebuild positions."""
    from .csv_import import parse_csv
    res = parse_result or parse_csv(content)
    written = persist_transactions(res.transactions, source="csv", engine=engine)
    rebuild_positions(engine=engine)
    return res, written


def upsert_holding(*, symbol: str, quantity: float, avg_cost: float,
                  asset_type: str = "equity", cost_currency: str = "GBP",
                  quote_currency: str | None = None, name: str = "",
                  notes: str = "", engine: Engine | None = None) -> Holding:
    """Add or update a holding manually (does not touch the transaction ledger)."""
    symbol = symbol.strip().upper()
    qc = quote_currency or default_quote_currency(symbol, asset_type)
    with session_scope(engine) as s:
        h = s.scalar(select(Holding).where(Holding.symbol == symbol,
                                           Holding.account == "revolut"))
        if h is None:
            h = Holding(symbol=symbol, account="revolut")
            s.add(h)
        h.quantity = quantity
        h.avg_cost = avg_cost
        h.asset_type = asset_type
        h.cost_currency = cost_currency
        h.quote_currency = qc
        h.name = name
        h.notes = notes
        h.updated_at = datetime.now(timezone.utc)
        s.flush()
        s.refresh(h)
        return h


def delete_holding(symbol: str, engine: Engine | None = None) -> bool:
    symbol = symbol.strip().upper()
    with session_scope(engine) as s:
        h = s.scalar(select(Holding).where(Holding.symbol == symbol))
        if h is None:
            return False
        s.delete(h)
        return True


def list_holdings(engine: Engine | None = None) -> list[Holding]:
    with session_scope(engine) as s:
        return list(s.scalars(select(Holding).order_by(Holding.symbol)))
