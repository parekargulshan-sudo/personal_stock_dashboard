"""Technical indicators on 5-minute candles. Pure pandas/numpy, no TA-lib dependency."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False).mean()  # Wilder smoothing


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.DataFrame:
    """Classic Supertrend. Returns columns st (line), st_dir (+1 bull / -1 bear), st_upper, st_lower."""
    hl2 = (df["high"] + df["low"]) / 2
    a = atr(df, period)
    upper = (hl2 + mult * a).to_numpy()
    lower = (hl2 - mult * a).to_numpy()
    close = df["close"].to_numpy()
    n = len(df)
    f_upper = upper.copy()
    f_lower = lower.copy()
    direction = np.ones(n, dtype=int)
    line = np.full(n, np.nan)
    for i in range(1, n):
        # band tightening rule
        if lower[i] > f_lower[i - 1] or close[i - 1] < f_lower[i - 1]:
            f_lower[i] = lower[i]
        else:
            f_lower[i] = f_lower[i - 1]
        if upper[i] < f_upper[i - 1] or close[i - 1] > f_upper[i - 1]:
            f_upper[i] = upper[i]
        else:
            f_upper[i] = f_upper[i - 1]
        # direction
        if direction[i - 1] == 1:
            direction[i] = -1 if close[i] < f_lower[i] else 1
        else:
            direction[i] = 1 if close[i] > f_upper[i] else -1
        line[i] = f_lower[i] if direction[i] == 1 else f_upper[i]
    return pd.DataFrame({"st": line, "st_dir": direction, "st_upper": f_upper, "st_lower": f_lower}, index=df.index)


def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP (resets each day). Index candles carry no volume, so fall back to a time-weighted
    average of typical price, which is what most charting apps draw for NIFTY spot."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.normalize()
    vol = df["volume"].fillna(0)
    if vol.sum() <= 0:
        return tp.groupby(day).expanding().mean().reset_index(level=0, drop=True)
    pv = (tp * vol).groupby(day).cumsum()
    cv = vol.groupby(day).cumsum().replace(0, np.nan)
    out = pv / cv
    # days with zero volume so far: fallback to expanding mean
    return out.fillna(tp.groupby(day).expanding().mean().reset_index(level=0, drop=True))


def daily_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(df.index.normalize())
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last()})
    out.index.name = "day"
    return out


def cpr(df: pd.DataFrame, daily: pd.DataFrame | None = None) -> pd.DataFrame:
    """Central Pivot Range + floor pivots from the *previous* session, broadcast to every intraday bar.

    width_pct = |TC - BC| / pivot * 100. Narrow (< ~0.25% on NIFTY) -> trending day expected.
    """
    d = daily if daily is not None else daily_ohlc(df)
    d = d.sort_index()
    prev = d.shift(1)
    pivot = (prev["high"] + prev["low"] + prev["close"]) / 3
    bc = (prev["high"] + prev["low"]) / 2
    tc = 2 * pivot - bc
    rng = prev["high"] - prev["low"]
    levels = pd.DataFrame(
        {
            "pivot": pivot,
            "bc": np.minimum(bc, tc),
            "tc": np.maximum(bc, tc),
            "r1": 2 * pivot - prev["low"],
            "s1": 2 * pivot - prev["high"],
            "r2": pivot + rng,
            "s2": pivot - rng,
            "r3": prev["high"] + 2 * (pivot - prev["low"]),
            "s3": prev["low"] - 2 * (prev["high"] - pivot),
            "prev_high": prev["high"],
            "prev_low": prev["low"],
            "prev_close": prev["close"],
        }
    )
    levels["cpr_width_pct"] = (levels["tc"] - levels["bc"]).abs() / levels["pivot"] * 100
    day_key = df.index.normalize()
    return levels.reindex(day_key).set_index(df.index)


def opening_range(df: pd.DataFrame, minutes: int = 15) -> pd.DataFrame:
    """High/low of the first `minutes` of each session, available from the bar after the range closes."""
    start = df.index.normalize() + pd.Timedelta(hours=9, minutes=15)
    in_range = (df.index >= start) & (df.index < start + pd.Timedelta(minutes=minutes))
    day = df.index.normalize()
    # per-day max/min of the in-range bars, only revealed once the range is complete (no look-ahead)
    or_high = df["high"].where(in_range).groupby(day).transform("max")
    or_low = df["low"].where(in_range).groupby(day).transform("min")
    done = ~in_range
    return pd.DataFrame({"or_high": or_high.where(done), "or_low": or_low.where(done)}, index=df.index)


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average Directional Index (Wilder). Values above ~20-25 mean the market is trending."""
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    tr = true_range(df).ewm(alpha=1 / n, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / n, adjust=False).mean() / tr
    minus_di = 100 * minus_dm.ewm(alpha=1 / n, adjust=False).mean() / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean().fillna(0)


def bars_since(mask: pd.Series) -> pd.Series:
    """Number of bars since `mask` was last True (0 on the bar itself); NaN before the first True."""
    idx = np.arange(len(mask))
    last = pd.Series(np.where(mask.to_numpy(), idx, np.nan), index=mask.index).ffill()
    return pd.Series(idx, index=mask.index) - last
