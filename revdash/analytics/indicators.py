"""Technical indicators built on the pure-Python `ta` library (Windows-friendly).

All functions accept a pandas Series of closing prices (chronological) and never
raise on short/empty input — they return None when there isn't enough data.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class IndicatorSnapshot:
    symbol: str
    price: float | None = None
    rsi: float | None = None
    ma: float | None = None              # latest moving average (window-day)
    ma_window: int = 200
    ma_cross: str | None = None          # 'golden' (up through MA) | 'death' (down) | None
    above_ma: bool | None = None


def rsi(series: pd.Series, period: int = 14) -> float | None:
    if series is None or len(series) < period + 1:
        return None
    try:
        from ta.momentum import RSIIndicator
        s = series.astype(float).reset_index(drop=True)
        val = RSIIndicator(close=s, window=period).rsi().iloc[-1]
        return float(val) if pd.notna(val) else None
    except Exception:
        return None


def sma(series: pd.Series, window: int = 200) -> float | None:
    if series is None or len(series) < window:
        return None
    try:
        return float(series.astype(float).rolling(window).mean().iloc[-1])
    except Exception:
        return None


def ma_cross(series: pd.Series, window: int = 200) -> str | None:
    """Detect a moving-average cross on the most recent bar.

    'golden' = price was at/below the MA on the prior bar and is now above it.
    'death'  = price was at/above the MA on the prior bar and is now below it.
    """
    if series is None or len(series) < window + 1:
        return None
    try:
        s = series.astype(float)
        ma = s.rolling(window).mean()
        prev_price, prev_ma = s.iloc[-2], ma.iloc[-2]
        cur_price, cur_ma = s.iloc[-1], ma.iloc[-1]
        if pd.isna(prev_ma) or pd.isna(cur_ma):
            return None
        if prev_price <= prev_ma and cur_price > cur_ma:
            return "golden"
        if prev_price >= prev_ma and cur_price < cur_ma:
            return "death"
        return None
    except Exception:
        return None


def compute(symbol: str, series: pd.Series, *, rsi_period: int = 14,
            ma_window: int = 200) -> IndicatorSnapshot:
    if series is None or len(series) == 0:
        return IndicatorSnapshot(symbol=symbol, ma_window=ma_window)
    price = float(series.iloc[-1])
    ma = sma(series, ma_window)
    return IndicatorSnapshot(
        symbol=symbol,
        price=price,
        rsi=rsi(series, rsi_period),
        ma=ma,
        ma_window=ma_window,
        ma_cross=ma_cross(series, ma_window),
        above_ma=(price > ma) if ma is not None else None,
    )
