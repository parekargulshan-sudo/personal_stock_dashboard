"""Candidate daily strategies.

Short-term rules produce `long` / `short` booleans plus the initial stop for each bar; the backtester
turns them into trades with a common exit model. Regime rules (medium / long term) produce an
in/out state series instead of discrete entries."""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd
from pydantic import BaseModel


class SwingConfig(BaseModel):
    strategy: str = "dip_reversal"  # short-term rule name (see RULES); dip_reversal is the evidence-based default
    target_rr: float = 1.5  # target as a multiple of the initial risk
    max_hold_days: int = 21  # time stop (trading days)
    exit_mode: str = "ema20"  # target | ema20 (target = max(R target, 20 EMA)) | trail_ema20 | sma5
    stop_atr: float = 2.0  # generic ATR stop for rules without a structural stop
    stop_mode: str = "wide"  # structural (5-day low - 0.3 ATR) | wide (5-day low - 1.5 ATR) | atr (stop_atr below close)
    min_adx: float = 15.0
    allow_short: bool = False  # research found no short-side edge in NSE large caps; off by default
    require_bench_trend: bool = False  # only take longs when NIFTY is above its 200-DMA (shorts when below)
    require_rs: bool = False  # only take longs in stocks beating NIFTY over 3 months (shorts in laggards)
    charges_pct: float = 0.25  # round-trip delivery charges + slippage, % of notional
    mt_rule: str = "trend_follow"
    lt_rule: str = "stage2"


# ----- helpers ---------------------------------------------------------------------------------------
def _structural_stop(f: pd.DataFrame, side: str, cfg: SwingConfig) -> pd.Series:
    """Below the 5-day low (long) / above the 5-day high (short), bounded to 1-3 ATR from the close."""
    c, a = f["close"], f["atr"]
    if side == "long":
        raw = f["low5"] - 0.3 * a
        return pd.concat([raw, c - 3 * a], axis=1).max(axis=1).clip(upper=c - 1.0 * a)
    raw = f["high5"] + 0.3 * a
    return pd.concat([raw, c + 3 * a], axis=1).min(axis=1).clip(lower=c + 1.0 * a)


def _atr_stop(f: pd.DataFrame, side: str, cfg: SwingConfig) -> pd.Series:
    return f["close"] - cfg.stop_atr * f["atr"] if side == "long" else f["close"] + cfg.stop_atr * f["atr"]


def _crossed_up(s: pd.Series, level: float | pd.Series) -> pd.Series:
    return (s > level) & (s.shift(1) <= (level.shift(1) if isinstance(level, pd.Series) else level))


def _crossed_down(s: pd.Series, level: float | pd.Series) -> pd.Series:
    return (s < level) & (s.shift(1) >= (level.shift(1) if isinstance(level, pd.Series) else level))


# ----- short-term rules -------------------------------------------------------------------------------
def rule_pullback(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """Trend + pullback to the 20 EMA + reclaim day. The daily cousin of the intraday pullback strategy."""
    c, o, h, l = f["close"], f["open"], f["high"], f["low"]
    touched20 = (l.rolling(3).min() <= f["ema20"] * 1.01) | (f["rsi14"].shift(1).rolling(3).min() < 45)
    long = (
        f["uptrend"] & (f["ema50_slope"] > 0) & touched20
        & (c > h.shift(1)) & (c > f["ema20"]) & (c > o)
        & (f["ext_atr"] < 1.5) & (f["adx"] > cfg.min_adx)
    )
    touched20s = (h.rolling(3).max() >= f["ema20"] * 0.99) | (f["rsi14"].shift(1).rolling(3).max() > 55)
    short = (
        f["downtrend"] & (f["ema50_slope"] < 0) & touched20s
        & (c < l.shift(1)) & (c < f["ema20"]) & (c < o)
        & (f["ext_atr"] > -1.5) & (f["adx"] > cfg.min_adx)
    )
    return pd.DataFrame({"long": long, "short": short, "stop_long": _structural_stop(f, "long", cfg), "stop_short": _structural_stop(f, "short", cfg)})


def rule_rsi2(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """Connors-style mean reversion: deep 2-day RSI dip inside a long-term uptrend; exit above the 5-SMA."""
    c = f["close"]
    long = (c > f["sma200"]) & (f["rsi2"] < 10) & (c < f["sma5"])
    short = (c < f["sma200"]) & (f["rsi2"] > 90) & (c > f["sma5"])
    return pd.DataFrame({"long": long, "short": short, "stop_long": c - 3 * f["atr"], "stop_short": c + 3 * f["atr"]})


def rule_breakout(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """55-day Donchian breakout with volume confirmation, above the 200 EMA."""
    c, o = f["close"], f["open"]
    long = (c > f["dc55_high"]) & (f["vol_ratio"] > 1.3) & (c > f["ema200"]) & (c > o)
    short = (c < f["dc55_low"]) & (f["vol_ratio"] > 1.3) & (c < f["ema200"]) & (c < o)
    return pd.DataFrame({"long": long, "short": short, "stop_long": _atr_stop(f, "long", cfg), "stop_short": _atr_stop(f, "short", cfg)})


def rule_breakout20(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """20-day high breakout in an uptrend (faster than the 55-day)."""
    c, o = f["close"], f["open"]
    long = (c > f["dc20_high"]) & (f["vol_ratio"] > 1.2) & f["uptrend"] & (c > o) & (f["ext_atr"] < 2.5)
    short = (c < f["dc20_low"]) & (f["vol_ratio"] > 1.2) & f["downtrend"] & (c < o) & (f["ext_atr"] > -2.5)
    return pd.DataFrame({"long": long, "short": short, "stop_long": _structural_stop(f, "long", cfg), "stop_short": _structural_stop(f, "short", cfg)})


def rule_macd(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """MACD histogram turns positive in an uptrend with trend strength."""
    c = f["close"]
    long = _crossed_up(f["macd_hist"], 0.0) & (c > f["ema200"]) & (f["adx"] > cfg.min_adx)
    short = _crossed_down(f["macd_hist"], 0.0) & (c < f["ema200"]) & (f["adx"] > cfg.min_adx)
    return pd.DataFrame({"long": long, "short": short, "stop_long": _structural_stop(f, "long", cfg), "stop_short": _structural_stop(f, "short", cfg)})


def rule_rsi_reclaim(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """RSI(14) crosses back above 50 (long) / below 50 (short) with the 50/200 trend aligned."""
    c = f["close"]
    long = _crossed_up(f["rsi14"], 50.0) & f["uptrend"] & (f["ema50_slope"] > 0)
    short = _crossed_down(f["rsi14"], 50.0) & f["downtrend"] & (f["ema50_slope"] < 0)
    return pd.DataFrame({"long": long, "short": short, "stop_long": _structural_stop(f, "long", cfg), "stop_short": _structural_stop(f, "short", cfg)})


def rule_ema_cross(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """20/50 EMA cross filtered by the 200 EMA."""
    c = f["close"]
    long = _crossed_up(f["ema20"], f["ema50"]) & (c > f["ema200"])
    short = _crossed_down(f["ema20"], f["ema50"]) & (c < f["ema200"])
    return pd.DataFrame({"long": long, "short": short, "stop_long": _atr_stop(f, "long", cfg), "stop_short": _atr_stop(f, "short", cfg)})


def rule_inside_break(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """Break of an inside day (or NR4) in the direction of the trend."""
    h, l, c = f["high"], f["low"], f["close"]
    rng = h - l
    inside = (h.shift(1) <= h.shift(2)) & (l.shift(1) >= l.shift(2))
    nr4 = rng.shift(1) <= rng.shift(1).rolling(4).min()
    tight = inside | nr4
    long = tight & (c > h.shift(1)) & f["uptrend"] & (f["ema20_slope"] > 0) & (f["ext_atr"] < 2)
    short = tight & (c < l.shift(1)) & f["downtrend"] & (f["ema20_slope"] < 0) & (f["ext_atr"] > -2)
    return pd.DataFrame({"long": long, "short": short, "stop_long": _structural_stop(f, "long", cfg), "stop_short": _structural_stop(f, "short", cfg)})


def rule_dip_reversal(f: pd.DataFrame, cfg: SwingConfig) -> pd.DataFrame:
    """Evidence-based contrarian entry: a sharp 5-day drop (or RSI washout) followed by the first reversal day,
    i.e. a close above the previous day's high. Long only."""
    c, h = f["close"], f["high"]
    dip = f["ret_5"].shift(1) < -6  # a sharp 5-day fall into yesterday
    context = f["pct_from_52h"] < -15  # in a stock already well off its 52-week high
    reversal = c > h.shift(1)  # first close above the previous day's high
    long = dip & context & reversal
    short = pd.Series(False, index=f.index)
    if cfg.stop_mode == "wide":
        stop_l, stop_s = f["low5"] - 1.5 * f["atr"], f["high5"] + 1.5 * f["atr"]
    elif cfg.stop_mode == "atr":
        stop_l, stop_s = _atr_stop(f, "long", cfg), _atr_stop(f, "short", cfg)
    else:
        stop_l, stop_s = _structural_stop(f, "long", cfg), _structural_stop(f, "short", cfg)
    return pd.DataFrame({"long": long, "short": short, "stop_long": stop_l, "stop_short": stop_s})


RULES: dict[str, Callable[[pd.DataFrame, SwingConfig], pd.DataFrame]] = {
    "dip_reversal": rule_dip_reversal,
    "pullback": rule_pullback,
    "rsi2": rule_rsi2,
    "breakout55": rule_breakout,
    "breakout20": rule_breakout20,
    "macd": rule_macd,
    "rsi_reclaim": rule_rsi_reclaim,
    "ema_cross": rule_ema_cross,
    "inside_break": rule_inside_break,
}

RULE_NOTES = {
    "dip_reversal": "5-day drop > 6% in a stock 15%+ below its 52-week high, then the first close above the previous day's high (long only; stop 5-day low - 1.5 ATR, target 20 EMA or 1.5R, 21-day limit)",
    "pullback": "uptrend (50 > 200 EMA, rising 50) · pullback to the 20 EMA · reclaim of the previous day's high",
    "rsi2": "mean reversion: RSI(2) < 10 above the 200-SMA, exit on a close above the 5-SMA",
    "breakout55": "55-day high breakout with 1.3x volume above the 200 EMA",
    "breakout20": "20-day high breakout with volume inside an uptrend",
    "macd": "MACD histogram turns positive above the 200 EMA with ADX confirmation",
    "rsi_reclaim": "RSI(14) crosses back above 50 inside an uptrend",
    "ema_cross": "20 EMA crosses above the 50 EMA above the 200 EMA",
    "inside_break": "inside-day / NR4 breakout in the trend direction",
}


# ----- regime rules (medium / long term) ------------------------------------------------------------
def regime_trend_follow(f: pd.DataFrame) -> pd.Series:
    """Medium-term: in when 20 > 50 > 200 EMA with price above the 50 EMA; out after two closes below the 50 EMA
    or when the 20 EMA drops below the 50 EMA. Returns +1 (long bias), -1 (short bias) or 0."""
    c = f["close"]
    up_in = (f["ema20"] > f["ema50"]) & (f["ema50"] > f["ema200"]) & (c > f["ema50"])
    up_out = ((c < f["ema50"]) & (c.shift(1) < f["ema50"].shift(1))) | (f["ema20"] < f["ema50"])
    dn_in = (f["ema20"] < f["ema50"]) & (f["ema50"] < f["ema200"]) & (c < f["ema50"])
    dn_out = ((c > f["ema50"]) & (c.shift(1) > f["ema50"].shift(1))) | (f["ema20"] > f["ema50"])
    return _state(up_in, up_out, dn_in, dn_out)


def regime_weekly_supertrend(f: pd.DataFrame) -> pd.Series:
    from ..strategy.indicators import supertrend
    from .indicators import weekly

    w = weekly(f[["open", "high", "low", "close", "volume"]])
    st = supertrend(w, 10, 3.0)
    d = st["st_dir"].reindex(f.index, method="ffill").fillna(0).astype(int)
    return d


def regime_stage2(f: pd.DataFrame) -> pd.Series:
    """Long-term: Weinstein stage-2 style. In when price is above a rising 200-DMA and the stock has outperformed
    NIFTY over 6 months; out after five closes below the 200-DMA or when the 200-DMA turns down."""
    c = f["close"]
    rs = f["rs_126"].fillna(0)
    up_in = (c > f["sma200"]) & (f["sma200_slope"] > 0) & (rs > 0)
    below5 = (c < f["sma200"]).rolling(5).sum() >= 5
    up_out = below5 | (f["sma200_slope"] < -0.5)
    dn_in = (c < f["sma200"]) & (f["sma200_slope"] < 0) & (rs < 0)
    above5 = (c > f["sma200"]).rolling(5).sum() >= 5
    dn_out = above5 | (f["sma200_slope"] > 0.5)
    return _state(up_in, up_out, dn_in, dn_out)


def regime_golden_cross(f: pd.DataFrame) -> pd.Series:
    return pd.Series(np.where(f["ema50"] > f["ema200"], 1, -1), index=f.index)


def _state(up_in: pd.Series, up_out: pd.Series, dn_in: pd.Series, dn_out: pd.Series) -> pd.Series:
    ui, uo, di, do = up_in.to_numpy(), up_out.to_numpy(), dn_in.to_numpy(), dn_out.to_numpy()
    out = np.zeros(len(ui), dtype=int)
    s = 0
    for i in range(len(ui)):
        if s == 1 and uo[i]:
            s = 0
        elif s == -1 and do[i]:
            s = 0
        if s == 0:
            if ui[i]:
                s = 1
            elif di[i]:
                s = -1
        out[i] = s
    return pd.Series(out, index=up_in.index)


REGIMES: dict[str, Callable[[pd.DataFrame], pd.Series]] = {
    "trend_follow": regime_trend_follow,
    "weekly_supertrend": regime_weekly_supertrend,
    "stage2": regime_stage2,
    "golden_cross": regime_golden_cross,
}
