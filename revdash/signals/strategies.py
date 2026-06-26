"""Rule-based signal strategies — isolated, mechanical, OFF by default.

Each strategy maps a price Series to a position Series in {0, 1} (flat or long-only;
no shorting, no leverage). Output is a research signal, never an instruction.
NOT financial advice — see disclaimer.py.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .disclaimer import SHORT


@dataclass
class Strategy:
    key: str
    label: str
    description: str

    def positions(self, prices: pd.Series) -> pd.Series:  # pragma: no cover - overridden
        raise NotImplementedError


class SmaCrossStrategy(Strategy):
    def __init__(self, fast: int = 50, slow: int = 200):
        super().__init__(
            key=f"sma_{fast}_{slow}",
            label=f"SMA {fast}/{slow} crossover",
            description=(f"Long when the {fast}-day SMA is above the {slow}-day SMA, "
                        f"flat otherwise. {SHORT}"))
        self.fast, self.slow = fast, slow

    def positions(self, prices: pd.Series) -> pd.Series:
        prices = prices.astype(float)
        fast = prices.rolling(self.fast).mean()
        slow = prices.rolling(self.slow).mean()
        pos = (fast > slow).astype(float)
        # Act on the next bar (avoid look-ahead): shift signal forward by 1.
        return pos.shift(1).fillna(0.0)


class RsiReversionStrategy(Strategy):
    def __init__(self, period: int = 14, oversold: float = 30, exit_level: float = 50):
        super().__init__(
            key=f"rsi_{period}_{int(oversold)}",
            label=f"RSI({period}) mean-reversion",
            description=(f"Go long when RSI({period}) <= {oversold:.0f} (oversold); "
                        f"exit when RSI >= {exit_level:.0f}. {SHORT}"))
        self.period, self.oversold, self.exit_level = period, oversold, exit_level

    def positions(self, prices: pd.Series) -> pd.Series:
        from ta.momentum import RSIIndicator
        prices = prices.astype(float).reset_index(drop=True)
        rsi = RSIIndicator(close=prices, window=self.period).rsi()
        pos = []
        holding = 0.0
        for v in rsi:
            if pd.isna(v):
                pos.append(0.0)
                continue
            if holding == 0.0 and v <= self.oversold:
                holding = 1.0
            elif holding == 1.0 and v >= self.exit_level:
                holding = 0.0
            pos.append(holding)
        s = pd.Series(pos, index=prices.index)
        return s.shift(1).fillna(0.0)  # act next bar


def available_strategies() -> list[Strategy]:
    return [SmaCrossStrategy(50, 200), RsiReversionStrategy(14, 30, 50)]
