"""Vectorised composite scores (0-100) for the three horizons, so they can be backtested on every bar
and reused unchanged by the live analyzer."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _nz(s: pd.Series) -> pd.Series:
    return s.fillna(0)


def st_score_vec(f: pd.DataFrame) -> pd.Series:
    """Short-term (2-4 weeks): trend + healthy pullback + relative strength + market regime."""
    c = f["close"]
    s = pd.Series(50.0, index=f.index)
    s += np.where(f["uptrend"], 12, np.where(f["downtrend"], -12, 0))
    s += np.where(_nz(f["ema50_slope"]) > 0, 6, -6)
    ext = _nz(f["ext_atr"])
    s += np.where((ext > -1.0) & (ext < 1.0), 8, np.where(ext >= 2.0, -8, 0))  # near the 20 EMA, not extended
    rsi = f["rsi14"]
    s += np.where((rsi > 40) & (rsi < 60), 6, np.where(rsi > 75, -6, np.where(rsi < 30, -3, 0)))
    s += np.where(_nz(f["rs_63"]) > 0, 8, -8)
    s += np.where(_nz(f["rs_20"]) > 0, 4, -4)
    s += np.where(f["bench_above_200"] == 1, 8, -8)
    s += np.where(_nz(f["adx"]) > 20, 4, 0)
    s += np.where(_nz(f["ret_5"]) < -3, 3, np.where(_nz(f["ret_5"]) > 6, -4, 0))  # buy dips, not spikes
    s += np.where(c > f["ema20"], 4, -4)
    return s.clip(0, 100).round()


def mt_score_vec(f: pd.DataFrame) -> pd.Series:
    """Medium-term (1-3 months): EMA stack, MACD, 3-month momentum, relative strength, 52-week position."""
    s = pd.Series(50.0, index=f.index)
    bull = (f["ema20"] > f["ema50"]) & (f["ema50"] > f["ema200"])
    bear = (f["ema20"] < f["ema50"]) & (f["ema50"] < f["ema200"])
    s += np.where(bull, 15, np.where(bear, -15, 0))
    s += np.where(f["macd"] > f["macd_sig"], 8, -8)
    s += np.where(_nz(f["ret_63"]) > 0, 8, -8)
    s += np.where(_nz(f["rs_63"]) > 0, 8, -8)
    p = _nz(f["pct_from_52h"])
    s += np.where(p > -10, 6, np.where(p < -25, -6, 0))
    s += np.where(_nz(f["adx"]) > 20, 5, 0)
    s += np.where(f["bench_above_200"] == 1, 5, -5)
    return s.clip(0, 100).round()


def lt_tech_score_vec(f: pd.DataFrame) -> pd.Series:
    """Long-term (3-12 months): stage analysis + 6/12-month relative strength + 52-week position."""
    c = f["close"]
    s = pd.Series(50.0, index=f.index)
    s += np.where(c > f["sma200"], 15, -15)
    s += np.where(_nz(f["sma200_slope"]) > 0, 10, -10)
    s += np.where(_nz(f["rs_126"]) > 0, 8, -8)
    s += np.where(_nz(f["rs_252"]) > 0, 8, -8)
    p = _nz(f["pct_from_52h"])
    s += np.where(p > -10, 6, np.where(p < -30, -6, 0))
    return s.clip(0, 100).round()
