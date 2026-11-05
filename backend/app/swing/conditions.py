"""Evidence-based conditions for the three horizons.

Each condition was tested on 44 NSE large caps over Sep 2021 - Nov 2026 (research/swing_conditions.py)
by measuring the forward return after every day it was true. UNIVERSE_EVIDENCE stores those numbers so
the UI can show them next to the stock's own history. Baseline = every stock-day."""
from __future__ import annotations

import pandas as pd

UNIVERSE_EVIDENCE: dict[str, dict] = {
    "baseline": {"n": 55044, "fwd10": 0.41, "hit10": 53, "fwd21": 0.95, "hit21": 54, "fwd63": 3.29, "hit63": 59, "fwd126": 7.22, "hit126": 65},
    # short term
    "dip_reversal": {"n": 398, "fwd10": 0.32, "hit10": 53, "fwd21": 2.46, "hit21": 60, "years": "5/6", "label": "5-day drop > 6% then a close above the previous day's high"},
    "dip_reversal_trades": {"n": 192, "win_rate": 62.5, "avg_r": 0.20, "profit_factor": 1.72, "avg_pct": 2.1, "avg_hold": 16, "years": "6/6",
                            "label": "dip_reversal rule with the 15% drawdown filter, wide stop, 20 EMA / 1.5R target, 21-day limit (2021-2026, 44 stocks)"},
    "sharp_drop": {"n": 2264, "fwd10": 0.75, "hit10": 55, "fwd21": 1.44, "hit21": 55, "years": "6/6", "label": "5-day drop > 6%"},
    "rsi_oversold": {"n": 1872, "fwd10": 0.62, "hit10": 54, "fwd21": 1.12, "hit21": 55, "years": "4/6", "label": "RSI(14) < 30"},
    "rsi2_dip": {"n": 3687, "fwd10": 0.65, "hit10": 55, "fwd21": 1.27, "hit21": 55, "years": "4/6", "label": "RSI(2) < 5"},
    "five_down": {"n": 1367, "fwd10": 0.79, "hit10": 55, "fwd21": 1.20, "hit21": 55, "years": "4/6", "label": "5 consecutive down days"},
    # medium term
    "drawdown25": {"n": 5776, "fwd21": 2.35, "hit21": 60, "fwd63": 6.43, "hit63": 68, "years": "5/6", "label": "25%+ below the 52-week high"},
    "drawdown25_stable": {"n": 2449, "fwd21": 2.23, "hit21": 59, "fwd63": 5.14, "hit63": 67, "years": "3/4", "label": "25%+ below 52-week high with RSI(14) back above 45"},
    "recovery_ema50": {"n": 704, "fwd21": 2.23, "hit21": 60, "fwd63": 4.20, "hit63": 64, "years": "5/5", "label": "below the 200-DMA and crossing back above the 50 EMA"},
    "year_negative": {"n": 6752, "fwd21": 1.99, "hit21": 60, "fwd63": 4.81, "hit63": 65, "years": "6/6", "label": "12-month return below -10%"},
    # long term
    "drawdown25_lt": {"n": 4872, "fwd126": 9.57, "hit126": 73, "years": "5/6", "label": "25%+ below the 52-week high"},
    "year_negative_lt": {"n": 5528, "fwd126": 7.22, "hit126": 70, "years": "6/6", "label": "12-month return below -10%"},
    "bench_bear_lt": {"n": 10296, "fwd126": 10.36, "hit126": 75, "years": "4/5", "label": "NIFTY below its 200-DMA"},
    # underperformers (REDUCE)
    "extended_year": {"n": 9675, "fwd63": 2.37, "hit63": 53, "fwd126": 5.50, "hit126": 54, "years": "3/6", "label": "12-month return above 40%"},
    "stage2": {"n": 25502, "fwd21": 0.70, "hit21": 53, "fwd63": 3.11, "hit63": 58, "fwd126": 7.72, "hit126": 63, "years": "1/6", "label": "above a rising 200-DMA with positive 6-month relative strength"},
    "near_high": {"n": 14899, "fwd21": 0.70, "hit21": 53, "fwd63": 2.98, "hit63": 56, "fwd126": 8.02, "hit126": 64, "years": "1/6", "label": "within 5% of the 52-week high"},
}


def conditions(f: pd.DataFrame) -> dict[str, pd.Series]:
    c, h, rsi = f["close"], f["high"], f["rsi14"]
    p52 = f["pct_from_52h"]
    turning = (c > c.shift(1)) & (rsi > rsi.shift(3))
    out = {
        "dip_reversal": (f["ret_5"].shift(1) < -6) & (c > h.shift(1)),
        "sharp_drop": f["ret_5"] < -6,
        "rsi_oversold": rsi < 30,
        "rsi_oversold_turning": (rsi.shift(1) < 32) & turning,
        "rsi2_dip": f["rsi2"] < 5,
        "rsi2_reversal": (f["rsi2"].shift(1) < 5) & (c > h.shift(1)),
        "five_down": f["down_days"] >= 5,
        "drawdown25": p52 < -25,
        "drawdown25_stable": (p52 < -25) & (rsi > 45),
        "recovery_ema50": (c < f["sma200"]) & (c > f["ema50"]) & (c.shift(1) <= f["ema50"].shift(1)),
        "year_negative": f["ret_252"] < -10,
        "extended_year": f["ret_252"] > 40,
        "stage2": (c > f["sma200"]) & (f["sma200_slope"] > 0) & (f["rs_126"] > 0),
        "near_high": p52 > -5,
        "extended_now": (f["ext_atr"] > 2.5) | (rsi > 75),
        "bench_bear": f["bench_above_200"] == 0,
    }
    return {k: v.fillna(False).astype(bool) for k, v in out.items()}


def own_history(f: pd.DataFrame, mask: pd.Series, horizon: int) -> dict | None:
    """How this stock itself behaved after the condition: n, mean forward return, hit rate."""
    fwd = (f["close"].shift(-horizon) / f["open"].shift(-1) - 1) * 100
    v = fwd[mask].dropna()
    if len(v) < 3:
        return None
    return {"n": int(len(v)), "fwd": round(float(v.mean()), 2), "hit": round(float((v > 0).mean() * 100)), "horizon": horizon}
