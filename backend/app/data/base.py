"""Data provider contract.

Every provider returns candles as a pandas DataFrame with
    index  : tz-naive DatetimeIndex in Asia/Kolkata wall-clock time, sorted
    columns: open, high, low, close, volume (float)
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

import pandas as pd

CANDLE_COLUMNS = ["open", "high", "low", "close", "volume"]


def empty_candles() -> pd.DataFrame:
    df = pd.DataFrame(columns=CANDLE_COLUMNS, dtype=float)
    df.index = pd.DatetimeIndex([], name="ts")
    return df


def clean_candles(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return empty_candles()
    df = df[CANDLE_COLUMNS].astype(float)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.dropna(subset=["open", "high", "low", "close"])
    df.index.name = "ts"
    return df


class DataProvider(ABC):
    name: str = "base"

    @abstractmethod
    def get_candles(self, symbol: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Intraday or daily candles for a cash-segment symbol (NIFTY, RELIANCE, ...)."""

    @abstractmethod
    def get_ltp(self, symbols: list[str]) -> dict[str, float]:
        """Last traded price keyed by normalised symbol."""

    def get_option_candles(self, groww_symbol: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Historical candles for an option contract. Only Groww can do this; others return empty."""
        return empty_candles()

    def get_option_chain(self, underlying: str, expiry: str) -> dict | None:
        return None

    def status(self) -> dict:
        return {"provider": self.name}
