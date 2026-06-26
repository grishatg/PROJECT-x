"""Pure alert-rule evaluation.

Functions here take already-computed data (a PortfolioView, indicator snapshots,
config thresholds, and a small `prev_state` dict carried between runs) and return
candidate Alerts. They do NO IO — throttling, persistence and delivery live in
engine.py. This keeps the rules trivially testable.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..analytics.indicators import IndicatorSnapshot
from ..analytics.portfolio import PortfolioView


@dataclass
class Alert:
    kind: str          # price_move | portfolio_move | allocation_drift | rsi | ma_cross
    symbol: str
    message: str
    severity: str = "info"     # info | warning

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.symbol}"


def _f(cfg: dict, *path, default=None):
    cur: Any = cfg
    for p in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(p)
    return default if cur is None else cur


def evaluate(pv: PortfolioView, indicators: dict[str, IndicatorSnapshot],
             cfg: dict, prev_state: dict | None = None) -> tuple[list[Alert], dict]:
    """Return (alerts, new_state). `cfg` is the `alerts` config subtree."""
    prev_state = prev_state or {}
    alerts: list[Alert] = []

    price_thr = float(_f(cfg, "price_move_pct", default=5.0))
    book_thr = float(_f(cfg, "portfolio_move_pct", default=5.0))
    drift_thr = float(_f(cfg, "allocation_drift_pct", default=10.0))
    tech_on = bool(_f(cfg, "technical", "enabled", default=True))
    rsi_hi = float(_f(cfg, "technical", "rsi_overbought", default=70))
    rsi_lo = float(_f(cfg, "technical", "rsi_oversold", default=30))

    cur = pv.base_currency

    # --- price moves (per position, day change) ---
    for p in pv.positions:
        if p.day_change_pct is not None and abs(p.day_change_pct) >= price_thr:
            direction = "up" if p.day_change_pct > 0 else "down"
            sev = "warning" if abs(p.day_change_pct) >= price_thr * 2 else "info"
            alerts.append(Alert("price_move", p.symbol,
                f"{p.symbol} {direction} {p.day_change_pct:+.2f}% today "
                f"(now {p.price_base:,.2f} {cur})", sev))

    # --- whole-book move vs previous evaluation ---
    prev_total = prev_state.get("total_value")
    if prev_total and pv.total_value:
        book_move = (pv.total_value - prev_total) / prev_total * 100.0
        if abs(book_move) >= book_thr:
            direction = "up" if book_move > 0 else "down"
            alerts.append(Alert("portfolio_move", "PORTFOLIO",
                f"Portfolio {direction} {book_move:+.2f}% "
                f"(now {pv.total_value:,.2f} {cur})",
                "warning" if abs(book_move) >= book_thr * 2 else "info"))

    # --- allocation drift vs first-observed weights ---
    base_weights = dict(prev_state.get("base_weights", {}))
    for p in pv.positions:
        if p.weight_pct is None:
            continue
        if p.symbol not in base_weights:
            base_weights[p.symbol] = p.weight_pct
        else:
            drift = p.weight_pct - base_weights[p.symbol]
            if abs(drift) >= drift_thr:
                alerts.append(Alert("allocation_drift", p.symbol,
                    f"{p.symbol} allocation drifted {drift:+.1f}pp "
                    f"(now {p.weight_pct:.1f}% of book)", "info"))

    # --- technical: RSI + MA cross ---
    if tech_on:
        for sym, ind in indicators.items():
            if ind.rsi is not None:
                if ind.rsi >= rsi_hi:
                    alerts.append(Alert("rsi", sym,
                        f"{sym} RSI {ind.rsi:.0f} — overbought (>= {rsi_hi:.0f})", "info"))
                elif ind.rsi <= rsi_lo:
                    alerts.append(Alert("rsi", sym,
                        f"{sym} RSI {ind.rsi:.0f} — oversold (<= {rsi_lo:.0f})", "info"))
            if ind.ma_cross == "golden":
                alerts.append(Alert("ma_cross", sym,
                    f"{sym} crossed ABOVE its {ind.ma_window}-day MA (golden cross)", "info"))
            elif ind.ma_cross == "death":
                alerts.append(Alert("ma_cross", sym,
                    f"{sym} crossed BELOW its {ind.ma_window}-day MA (death cross)", "warning"))

    new_state = {
        "total_value": pv.total_value or prev_total,
        "base_weights": base_weights,
    }
    return alerts, new_state
