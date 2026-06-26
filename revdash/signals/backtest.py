"""Backtest harness — no rule is trusted untested.

Simulates a long/flat strategy on daily closes and reports return, volatility,
Sharpe (rf=0), max drawdown, trade count and win rate, against a buy & hold
benchmark. NOT financial advice — research only.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

from .disclaimer import SHORT
from .strategies import Strategy


@dataclass
class BacktestResult:
    strategy: str
    symbol: str
    bars: int
    total_return_pct: float
    buy_hold_return_pct: float
    annualised_return_pct: float
    volatility_pct: float
    sharpe: float
    max_drawdown_pct: float
    trades: int
    win_rate_pct: float
    disclaimer: str = SHORT

    def to_dict(self) -> dict:
        return asdict(self)


def _max_drawdown(equity: pd.Series) -> float:
    roll_max = equity.cummax()
    dd = (equity - roll_max) / roll_max
    return float(dd.min() * 100.0) if len(dd) else 0.0


def run_backtest(strategy: Strategy, prices: pd.Series, symbol: str = "",
                 periods_per_year: int = 252) -> BacktestResult | None:
    prices = prices.astype(float).dropna()
    if len(prices) < 5:
        return None
    rets = prices.pct_change().fillna(0.0)
    pos = strategy.positions(prices).reindex(prices.index).fillna(0.0)
    strat_rets = pos * rets

    equity = (1 + strat_rets).cumprod()
    bh_equity = (1 + rets).cumprod()

    total_return = float(equity.iloc[-1] - 1) * 100
    bh_return = float(bh_equity.iloc[-1] - 1) * 100
    n = len(strat_rets)
    ann_return = float((equity.iloc[-1] ** (periods_per_year / n) - 1) * 100) if n else 0.0
    vol = float(strat_rets.std() * np.sqrt(periods_per_year) * 100)
    mean_ann = float(strat_rets.mean() * periods_per_year)
    sharpe = float(mean_ann / (strat_rets.std() * np.sqrt(periods_per_year))) \
        if strat_rets.std() > 0 else 0.0
    mdd = _max_drawdown(equity)

    # Trades = entries (0->1 transitions); win rate over completed holding spells.
    changes = pos.diff().fillna(pos.iloc[0])
    entries = int((changes > 0).sum())
    wins, spells = _spell_outcomes(pos, rets)

    return BacktestResult(
        strategy=strategy.label, symbol=symbol, bars=n,
        total_return_pct=round(total_return, 2),
        buy_hold_return_pct=round(bh_return, 2),
        annualised_return_pct=round(ann_return, 2),
        volatility_pct=round(vol, 2), sharpe=round(sharpe, 2),
        max_drawdown_pct=round(mdd, 2), trades=entries,
        win_rate_pct=round((wins / spells * 100) if spells else 0.0, 1))


def _spell_outcomes(pos: pd.Series, rets: pd.Series) -> tuple[int, int]:
    """Count winning vs total long spells (a contiguous run where pos==1)."""
    wins = spells = 0
    in_spell = False
    spell_ret = 1.0
    for p, r in zip(pos.values, rets.values):
        if p == 1.0:
            if not in_spell:
                in_spell = True
                spell_ret = 1.0
            spell_ret *= (1 + r)
        else:
            if in_spell:
                spells += 1
                if spell_ret > 1.0:
                    wins += 1
                in_spell = False
    if in_spell:
        spells += 1
        if spell_ret > 1.0:
            wins += 1
    return wins, spells
