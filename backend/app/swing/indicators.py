"""Daily indicators. Builds on the intraday indicator primitives."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..strategy.indicators import adx, atr, ema, rsi


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=max(2, n // 2)).mean()


def macd(close: pd.Series, fast: int = 12, slow: int = 26, sig: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    line = ema(close, fast) - ema(close, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    g = df.resample("W-FRI")
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last(), "volume": g["volume"].sum()})
    return out.dropna(subset=["close"])


def compute_daily_features(df: pd.DataFrame, bench: pd.DataFrame | None = None) -> pd.DataFrame:
    """Adds every column the swing rules and the horizon analysis use. `bench` = NIFTY daily candles."""
    f = df.copy()
    c = f["close"]
    f["ema20"], f["ema50"], f["ema200"] = ema(c, 20), ema(c, 50), ema(c, 200)
    f["sma5"], f["sma200"] = sma(c, 5), sma(c, 200)
    f["rsi14"], f["rsi2"] = rsi(c, 14), rsi(c, 2)
    f["atr"] = atr(f, 14)
    f["atr_pct"] = f["atr"] / c * 100
    f["adx"] = adx(f, 14)
    f["macd"], f["macd_sig"], f["macd_hist"] = macd(c)
    f["dc20_high"], f["dc20_low"] = f["high"].rolling(20).max().shift(1), f["low"].rolling(20).min().shift(1)
    f["dc55_high"], f["dc55_low"] = f["high"].rolling(55).max().shift(1), f["low"].rolling(55).min().shift(1)
    f["high52"], f["low52"] = f["high"].rolling(252, min_periods=120).max(), f["low"].rolling(252, min_periods=120).min()
    f["pct_from_52h"] = (c / f["high52"] - 1) * 100
    f["pct_from_52l"] = (c / f["low52"] - 1) * 100
    f["vol_sma20"] = f["volume"].rolling(20).mean()
    f["vol_ratio"] = f["volume"] / f["vol_sma20"].replace(0, np.nan)
    for n in (5, 20, 63, 126, 252):
        f[f"ret_{n}"] = c.pct_change(n) * 100
    f["sma200_slope"] = f["sma200"].pct_change(20) * 100  # % change of the 200-DMA over ~1 month
    f["ema50_slope"] = f["ema50"].pct_change(10) * 100
    f["ema20_slope"] = f["ema20"].pct_change(5) * 100
    f["low5"] = f["low"].rolling(5).min()
    f["high5"] = f["high"].rolling(5).max()
    f["low10"] = f["low"].rolling(10).min()
    f["high10"] = f["high"].rolling(10).max()
    f["ext_atr"] = (c - f["ema20"]) / f["atr"]  # extension from the 20 EMA in ATRs
    f["up_days"] = (c > c.shift(1)).astype(int).groupby((c <= c.shift(1)).cumsum()).cumsum()
    f["down_days"] = (c < c.shift(1)).astype(int).groupby((c >= c.shift(1)).cumsum()).cumsum()
    # relative strength vs benchmark: stock return minus index return over the window
    if bench is not None and not bench.empty:
        b = bench["close"].reindex(f.index, method="ffill")
        for n in (20, 63, 126, 252):
            f[f"rs_{n}"] = (c.pct_change(n) - b.pct_change(n)) * 100
        f["bench_above_200"] = (b > b.rolling(200, min_periods=100).mean()).astype(int)
    else:
        for n in (20, 63, 126, 252):
            f[f"rs_{n}"] = np.nan
        f["bench_above_200"] = 1
    f["uptrend"] = (c > f["ema200"]) & (f["ema50"] > f["ema200"])
    f["downtrend"] = (c < f["ema200"]) & (f["ema50"] < f["ema200"])
    return f
