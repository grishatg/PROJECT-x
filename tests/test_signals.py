"""Signals: strategies are no-look-ahead, backtest math sane, layer off by default."""
import numpy as np
import pandas as pd

from revdash.config import Settings
from revdash.signals.backtest import run_backtest
from revdash.signals.strategies import (RsiReversionStrategy, SmaCrossStrategy,
                                        available_strategies)


def test_signals_off_by_default():
    assert Settings.load().signals_enabled is False


def test_sma_strategy_positions_binary_and_lagged():
    prices = pd.Series(np.concatenate([np.linspace(100, 80, 210),
                                       np.linspace(80, 140, 210)]))
    pos = SmaCrossStrategy(50, 200).positions(prices)
    assert set(pd.unique(pos)).issubset({0.0, 1.0})
    assert pos.iloc[0] == 0.0  # shifted, no look-ahead on bar 0


def test_backtest_returns_metrics():
    # uptrend should make a long-biased strategy profitable
    prices = pd.Series(np.linspace(100, 200, 400) + np.random.default_rng(0).normal(0, 1, 400))
    res = run_backtest(SmaCrossStrategy(20, 50), prices, symbol="TEST")
    assert res is not None
    assert res.symbol == "TEST" and res.bars == 400
    assert "not financial advice" in res.disclaimer.lower()
    assert res.max_drawdown_pct <= 0.0  # drawdown is non-positive


def test_backtest_short_series_none():
    assert run_backtest(SmaCrossStrategy(), pd.Series([1.0, 2.0])) is None


def test_rsi_strategy_runs():
    rng = np.random.default_rng(1)
    prices = pd.Series(100 + np.cumsum(rng.normal(0, 1, 300)))
    res = run_backtest(RsiReversionStrategy(14, 30, 50), prices, symbol="X")
    assert res is not None and res.trades >= 0


def test_available_strategies():
    strats = available_strategies()
    assert len(strats) >= 2 and all(hasattr(s, "positions") for s in strats)
