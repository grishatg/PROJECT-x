"""Portfolio analytics: per-position and book-level P&L, allocation, totals.

All monetary outputs are in the base currency (default GBP). Each position's live
price (in its quote currency) and its cost basis (in its cost currency) are each
converted to base via live FX before any arithmetic, so mixed-currency books are
correct.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..models import Holding
from ..marketdata.service import MarketDataService


@dataclass
class PositionView:
    symbol: str
    name: str
    asset_type: str
    quantity: float
    quote_currency: str
    cost_currency: str
    price_native: float | None          # latest price in quote currency
    price_base: float | None            # latest price in base currency
    market_value: float | None          # base currency
    cost_basis: float                   # base currency
    unrealised_pnl: float | None        # base currency
    pnl_pct: float | None
    day_change_pct: float | None
    weight_pct: float | None = None     # share of total portfolio value
    market_open: bool | None = None
    stale: bool = False
    priced: bool = True                 # False if no live price available


@dataclass
class PortfolioView:
    base_currency: str
    positions: list[PositionView] = field(default_factory=list)
    total_value: float = 0.0
    total_cost: float = 0.0
    unrealised_pnl: float = 0.0
    pnl_pct: float | None = None
    unpriced_symbols: list[str] = field(default_factory=list)

    @property
    def allocation(self) -> dict[str, float]:
        """Weight by asset_type (%), for the allocation chart."""
        out: dict[str, float] = {}
        for p in self.positions:
            if p.market_value:
                out[p.asset_type] = out.get(p.asset_type, 0.0) + p.market_value
        if self.total_value:
            return {k: v / self.total_value * 100 for k, v in out.items()}
        return {}


def build_portfolio(holdings: list[Holding], svc: MarketDataService) -> PortfolioView:
    base = svc.settings.base_currency
    pv = PortfolioView(base_currency=base)

    rows: list[PositionView] = []
    for h in holdings:
        quote = svc.get_quote(h.symbol, h.asset_type)
        # Cost basis in base currency (handles pence + FX).
        cost_base = svc.to_base(h.cost_basis, h.cost_currency)
        cost_base = cost_base if cost_base is not None else h.cost_basis

        if quote is None:
            rows.append(PositionView(
                symbol=h.symbol, name=h.name or h.symbol, asset_type=h.asset_type,
                quantity=h.quantity, quote_currency=h.quote_currency,
                cost_currency=h.cost_currency, price_native=None, price_base=None,
                market_value=None, cost_basis=cost_base, unrealised_pnl=None,
                pnl_pct=None, day_change_pct=None, priced=False))
            pv.unpriced_symbols.append(h.symbol)
            continue

        price_base = svc.to_base(quote.price, quote.currency)
        price_base = price_base if price_base is not None else quote.price
        market_value = price_base * h.quantity
        pnl = market_value - cost_base
        pnl_pct = (pnl / cost_base * 100.0) if cost_base else None

        rows.append(PositionView(
            symbol=h.symbol, name=h.name or h.symbol, asset_type=h.asset_type,
            quantity=h.quantity, quote_currency=quote.currency,
            cost_currency=h.cost_currency, price_native=quote.price,
            price_base=price_base, market_value=market_value, cost_basis=cost_base,
            unrealised_pnl=pnl, pnl_pct=pnl_pct, day_change_pct=quote.change_pct,
            market_open=quote.market_open, stale=quote.stale))

    total_value = sum(r.market_value for r in rows if r.market_value) or 0.0
    total_cost = sum(r.cost_basis for r in rows) or 0.0
    for r in rows:
        if r.market_value and total_value:
            r.weight_pct = r.market_value / total_value * 100.0

    pv.positions = rows
    pv.total_value = total_value
    pv.total_cost = total_cost
    pv.unrealised_pnl = total_value - total_cost
    pv.pnl_pct = (pv.unrealised_pnl / total_cost * 100.0) if total_cost else None
    return pv
