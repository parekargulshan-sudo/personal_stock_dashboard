"""Confluence strategy: Supertrend + VWAP + CPR (+ EMA / opening range / RSI as weighted confirmations).

The raw idea (Supertrend buy + candle above VWAP) fires far too often on NIFTY 5-minute charts.
This engine turns every ingredient into a weighted score (0-100) and only fires when the hard filters
pass AND the score clears `min_score`. Stop-loss and target are derived from ATR and the Supertrend
line so the risk is defined on the underlying, then translated into which option to buy.
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from .indicators import adx, atr, bars_since, cpr, ema, opening_range, rsi, supertrend, vwap


class Weights(BaseModel):
    st_fresh: float = 25  # supertrend flipped in our favour within `fresh_flip_bars`
    st_aligned: float = 15  # supertrend already in our favour (older flip)
    vwap_full: float = 20  # whole candle beyond VWAP
    vwap_half: float = 10  # only the close beyond VWAP
    cpr_beyond: float = 15  # price beyond the CPR band (above TC for CE, below BC for PE)
    cpr_mid: float = 5  # price on the right side of the central pivot but still inside the band
    ema: float = 10  # 9 EMA on the right side of 21 EMA
    regime_narrow: float = 15  # narrow CPR day (trend day expected)
    regime_normal: float = 5
    regime_wide_penalty: float = 15  # wide CPR day (range day expected)
    or_break: float = 10  # beyond the opening range
    rsi_ok: float = 5  # RSI 50-70 (CE) / 30-50 (PE)
    rsi_over_penalty: float = 10  # RSI > 75 (CE) / < 25 (PE): chasing
    vwap_slope: float = 5  # VWAP rising (CE) / falling (PE)


class StrategyConfig(BaseModel):
    # "pullback": trend + pullback-to-value + reclaim candle (higher win rate, fewer trades) [default]
    # "confluence": Supertrend flip / VWAP / CPR breakout score (more trades, lower win rate, bigger winners)
    strategy: str = "pullback"
    interval: str = "5m"
    # pullback-mode filters
    pb_min_bars_beyond_vwap: int = 6  # price must have been on the right side of VWAP for this many bars
    pb_min_adx: float = 20.0
    pb_lookback: int = 6  # bars to look back for the pullback low/high
    pb_max_ext_atr: float = 1.2  # skip if close is further than this (ATR) from EMA21
    pb_entry_start: str = "10:00"
    pb_entry_end: str = "14:00"
    supertrend_period: int = 10
    supertrend_mult: float = 3.0
    ema_fast: int = 9
    ema_slow: int = 21
    atr_period: int = 14
    rsi_period: int = 14
    or_minutes: int = 15
    fresh_flip_bars: int = 4

    cpr_narrow_pct: float = 0.25
    cpr_wide_pct: float = 0.60
    block_wide_cpr: bool = True
    require_full_candle_beyond_vwap: bool = True

    min_score: float = 75
    entry_start: str = "09:30"
    entry_end: str = "14:30"
    exit_time: str = "15:15"
    hold_mode: str = "intraday"  # intraday | two_day
    overnight_min_r: float = 0.5  # two_day: hold overnight only if the trade is at least this many R in profit at the close

    sl_atr_mult: float = 1.0
    min_risk_atr: float = 0.4
    max_risk_atr: float = 2.0
    target_rr: float = 1.5
    trail_mode: str = "none"  # none | breakeven | supertrend
    breakeven_at_r: float = 1.0
    exit_on_st_flip: bool = True
    fill: str = "next_open"  # next_open | close
    # scale-out: book part of the position at scale_out_r and move the stop to breakeven for the rest
    scale_out: bool = True
    scale_out_r: float = 1.0
    scale_out_fraction: float = 0.5

    moneyness: str = "ATM"  # ATM | ITM1 | OTM1 | ITM2
    lots: int = 1
    weights: Weights = Field(default_factory=Weights)

    @property
    def hold_days(self) -> int:
        return 2 if self.hold_mode == "two_day" else 1


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


# ----- features ---------------------------------------------------------------------------------
def compute_features(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    f = df.copy()
    st = supertrend(f, cfg.supertrend_period, cfg.supertrend_mult)
    f = f.join(st)
    f["vwap"] = vwap(f)
    f["ema_f"] = ema(f["close"], cfg.ema_fast)
    f["ema_s"] = ema(f["close"], cfg.ema_slow)
    f["atr"] = atr(f, cfg.atr_period)
    f["rsi"] = rsi(f["close"], cfg.rsi_period)
    f = f.join(cpr(f))
    f = f.join(opening_range(f, cfg.or_minutes))
    flip = f["st_dir"] != f["st_dir"].shift(1)
    f["st_flip_age"] = bars_since(flip)
    f["regime"] = np.select(
        [f["cpr_width_pct"] < cfg.cpr_narrow_pct, f["cpr_width_pct"] > cfg.cpr_wide_pct], ["narrow", "wide"], default="normal"
    )
    f.loc[f["cpr_width_pct"].isna(), "regime"] = "unknown"
    t = f.index.time
    f["in_window"] = (t >= _t(cfg.entry_start)) & (t <= _t(cfg.entry_end))
    f["day"] = f.index.normalize()
    # pullback-mode features
    f["adx"] = adx(f, 14)
    above = (f["close"] > f["vwap"]).astype(int)
    f["bars_above_vwap"] = above.groupby([f["day"], (above != above.shift()).cumsum()]).cumsum()
    below = (f["close"] < f["vwap"]).astype(int)
    f["bars_below_vwap"] = below.groupby([f["day"], (below != below.shift()).cumsum()]).cumsum()
    lb = cfg.pb_lookback
    f["pb_low"] = f["low"].shift(1).rolling(lb).min()
    f["pb_high"] = f["high"].shift(1).rolling(lb).max()
    f["pb_window"] = (t >= _t(cfg.pb_entry_start)) & (t <= _t(cfg.pb_entry_end))
    return f


def _pullback_rule(f: pd.DataFrame, cfg: StrategyConfig, side: str) -> tuple[pd.Series, pd.Series]:
    """Trend + pullback-to-value + reclaim candle. Returns (ok, explicit stop price)."""
    long = side == "CE"
    a = f["atr"]
    body = (f["close"] - f["open"]).abs()
    rng = (f["high"] - f["low"]).replace(0, np.nan)
    if long:
        trend = ((f["st_dir"] == 1) & (f["ema_f"] > f["ema_s"]) & (f["close"] > f["vwap"]) & (f["bars_above_vwap"] >= cfg.pb_min_bars_beyond_vwap)
                 & (f["adx"] > cfg.pb_min_adx) & (f["vwap"] > f["vwap"].shift(6)))
        zone_lo = np.minimum(f["ema_s"], f["vwap"]) - 0.1 * a
        zone_hi = np.maximum(np.maximum(f["ema_s"], f["vwap"]), f["tc"].fillna(f["vwap"])) + 0.1 * a
        pulled = (f["pb_low"] <= zone_hi) & (f["pb_low"] >= zone_lo - 0.5 * a)
        trigger = (f["close"] > f["open"]) & (f["close"] > f["ema_f"]) & (f["close"] > f["high"].shift(1)) & (body > 0.3 * rng)
        not_ext = (f["close"] - f["ema_s"]) < cfg.pb_max_ext_atr * a
        stop = np.minimum(f["pb_low"], f["low"]) - 0.1 * a
    else:
        trend = ((f["st_dir"] == -1) & (f["ema_f"] < f["ema_s"]) & (f["close"] < f["vwap"]) & (f["bars_below_vwap"] >= cfg.pb_min_bars_beyond_vwap)
                 & (f["adx"] > cfg.pb_min_adx) & (f["vwap"] < f["vwap"].shift(6)))
        zone_hi = np.maximum(f["ema_s"], f["vwap"]) + 0.1 * a
        zone_lo = np.minimum(np.minimum(f["ema_s"], f["vwap"]), f["bc"].fillna(f["vwap"])) - 0.1 * a
        pulled = (f["pb_high"] >= zone_lo) & (f["pb_high"] <= zone_hi + 0.5 * a)
        trigger = (f["close"] < f["open"]) & (f["close"] < f["ema_f"]) & (f["close"] < f["low"].shift(1)) & (body > 0.3 * rng)
        not_ext = (f["ema_s"] - f["close"]) < cfg.pb_max_ext_atr * a
        stop = np.maximum(f["pb_high"], f["high"]) + 0.1 * a
    wide_ok = (f["regime"] != "wide") if cfg.block_wide_cpr else True
    ok = (trend & pulled & trigger & not_ext & f["pb_window"] & wide_ok & f["atr"].notna()).fillna(False).astype(bool)
    return ok, pd.Series(stop, index=f.index)


# ----- scoring ----------------------------------------------------------------------------------
def _score(f: pd.DataFrame, cfg: StrategyConfig, side: str) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    w = cfg.weights
    long = side == "CE"
    sgn = 1 if long else -1
    c = f["close"]
    aligned = f["st_dir"] == sgn
    fresh = aligned & (f["st_flip_age"] <= cfg.fresh_flip_bars)
    full_vwap = (f["low"] > f["vwap"]) if long else (f["high"] < f["vwap"])
    half_vwap = (c > f["vwap"]) if long else (c < f["vwap"])
    cpr_beyond = (c > f["tc"]) if long else (c < f["bc"])
    cpr_mid = ((c > f["pivot"]) & ~cpr_beyond) if long else ((c < f["pivot"]) & ~cpr_beyond)
    cpr_wrong = (c < f["bc"]) if long else (c > f["tc"])
    ema_ok = (f["ema_f"] > f["ema_s"]) if long else (f["ema_f"] < f["ema_s"])
    narrow = f["regime"] == "narrow"
    normal = f["regime"] == "normal"
    wide = f["regime"] == "wide"
    or_break = (c > f["or_high"]) if long else (c < f["or_low"])
    rsi_ok = f["rsi"].between(50, 70) if long else f["rsi"].between(30, 50)
    rsi_over = (f["rsi"] > 75) if long else (f["rsi"] < 25)
    vslope = (f["vwap"] > f["vwap"].shift(3)) if long else (f["vwap"] < f["vwap"].shift(3))

    comp = pd.DataFrame(
        {
            "st_fresh": fresh * w.st_fresh,
            "st_aligned": (aligned & ~fresh) * w.st_aligned,
            "vwap_full": full_vwap * w.vwap_full,
            "vwap_half": (half_vwap & ~full_vwap) * w.vwap_half,
            "cpr_beyond": cpr_beyond * w.cpr_beyond,
            "cpr_mid": cpr_mid * w.cpr_mid,
            "ema": ema_ok * w.ema,
            "regime_narrow": narrow * w.regime_narrow,
            "regime_normal": normal * w.regime_normal,
            "regime_wide": -(wide * w.regime_wide_penalty),
            "or_break": or_break.fillna(False) * w.or_break,
            "rsi_ok": rsi_ok * w.rsi_ok,
            "rsi_over": -(rsi_over * w.rsi_over_penalty),
            "vwap_slope": vslope * w.vwap_slope,
        },
        index=f.index,
    ).astype(float)
    score = comp.sum(axis=1).clip(0, 100)

    vwap_cond = full_vwap if cfg.require_full_candle_beyond_vwap else half_vwap
    hard = (
        aligned
        & vwap_cond
        & ~cpr_wrong
        & f["in_window"]
        & f["atr"].notna()
        & f["pivot"].notna()
        & (~wide if cfg.block_wide_cpr else True)
    )
    ok = hard & (score >= cfg.min_score)
    return score, ok, comp


def _levels(row: pd.Series, side: str, cfg: StrategyConfig, entry: float | None = None) -> dict:
    """Stop-loss / target on the underlying for a trade entered at `entry` (default: the bar close)."""
    entry = float(row["close"]) if entry is None else float(entry)
    a = float(row["atr"])
    st_line = float(row["st"])
    explicit = row.get(f"stop_{side}") if hasattr(row, "get") else None
    explicit = float(explicit) if explicit is not None and pd.notna(explicit) else None
    if side == "CE":
        sl = explicit if explicit is not None else max(st_line, entry - cfg.sl_atr_mult * a)
        risk = entry - sl
        risk = min(max(risk, cfg.min_risk_atr * a), cfg.max_risk_atr * a)
        sl = entry - risk
        target = entry + cfg.target_rr * risk
        res = [row[k] for k in ("r1", "r2", "r3") if pd.notna(row[k]) and row[k] > entry]
        cpr_target = float(min(res)) if res else None
    else:
        sl = explicit if explicit is not None else min(st_line, entry + cfg.sl_atr_mult * a)
        risk = sl - entry
        risk = min(max(risk, cfg.min_risk_atr * a), cfg.max_risk_atr * a)
        sl = entry + risk
        target = entry - cfg.target_rr * risk
        sup = [row[k] for k in ("s1", "s2", "s3") if pd.notna(row[k]) and row[k] < entry]
        cpr_target = float(max(sup)) if sup else None
    sgn = 1 if side == "CE" else -1
    return {
        "entry": round(entry, 2),
        "stop_loss": round(sl, 2),
        "target": round(target, 2),
        "scale_out_level": round(entry + sgn * cfg.scale_out_r * risk, 2) if cfg.scale_out else None,
        "risk_points": round(risk, 2),
        "reward_points": round(abs(target - entry), 2),
        "cpr_target": round(cpr_target, 2) if cpr_target else None,
        "atr": round(a, 2),
        "supertrend_line": round(st_line, 2),
    }


def _reasons(comp_row: pd.Series) -> list[str]:
    names = {
        "st_fresh": "Supertrend just flipped in favour",
        "st_aligned": "Supertrend aligned",
        "vwap_full": "Whole candle beyond VWAP",
        "vwap_half": "Close beyond VWAP",
        "cpr_beyond": "Price beyond CPR band",
        "cpr_mid": "Price on right side of pivot",
        "ema": "9/21 EMA aligned",
        "regime_narrow": "Narrow CPR (trend day)",
        "regime_normal": "Normal CPR width",
        "regime_wide": "Wide CPR (range day) penalty",
        "or_break": "Opening range broken",
        "rsi_ok": "RSI healthy",
        "rsi_over": "RSI over-extended penalty",
        "vwap_slope": "VWAP sloping in favour",
    }
    out = []
    for k, v in comp_row.items():
        if v != 0:
            out.append(f"{'+' if v > 0 else ''}{int(v)} {names[k]}")
    return out


# ----- signals ----------------------------------------------------------------------------------
def generate_signals(f: pd.DataFrame, cfg: StrategyConfig) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (features with score/ok columns, signal table). A signal is the first bar on which the
    full condition set becomes true (edge-triggered), so a persisting setup does not spam entries."""
    f = f.copy()
    sig_rows = []
    for side in ("CE", "PE"):
        score, ok, comp = _score(f, cfg, side)
        f[f"score_{side}"] = score
        if cfg.strategy == "pullback":
            ok, stop = _pullback_rule(f, cfg, side)
            f[f"stop_{side}"] = stop.where(ok)
        f[f"ok_{side}"] = ok
        edge = ok & ~ok.shift(1, fill_value=False)
        for ts in f.index[edge]:
            row = f.loc[ts]
            lv = _levels(row, side, cfg)
            sig_rows.append(
                {
                    "time": ts,
                    "side": side,
                    "score": float(score[ts]),
                    "regime": row["regime"],
                    "cpr_width_pct": round(float(row["cpr_width_pct"]), 3) if pd.notna(row["cpr_width_pct"]) else None,
                    "reasons": _reasons(comp.loc[ts]),
                    **lv,
                }
            )
    signals = pd.DataFrame(sig_rows)
    if not signals.empty:
        signals = signals.sort_values("time").reset_index(drop=True)
    return f, signals


def score_breakdown(f: pd.DataFrame, cfg: StrategyConfig, ts: pd.Timestamp, side: str) -> dict:
    _, _, comp = _score(f, cfg, side)
    row = comp.loc[ts]
    return {k: float(v) for k, v in row.items()}


def latest_state(f: pd.DataFrame, cfg: StrategyConfig) -> dict:
    """Strategy view of the most recent bar: active setup (if any), score for both sides, levels."""
    last = f.iloc[-1]
    ts = f.index[-1]
    out = {
        "time": ts.isoformat(),
        "close": round(float(last["close"]), 2),
        "regime": last["regime"],
        "cpr_width_pct": round(float(last["cpr_width_pct"]), 3) if pd.notna(last["cpr_width_pct"]) else None,
        "supertrend_dir": int(last["st_dir"]),
        "vwap": round(float(last["vwap"]), 2),
        "score_CE": round(float(last["score_CE"]), 1),
        "score_PE": round(float(last["score_PE"]), 1),
        "in_window": bool(last["in_window"]),
        "active": None,
    }
    for side in ("CE", "PE"):
        if bool(last[f"ok_{side}"]):
            ok = f[f"ok_{side}"]
            # when did this setup start? walk back while ok stays true
            start = ts
            for t in reversed(f.index[:-1]):
                if not ok[t]:
                    break
                start = t
            age = int(((ts - start).total_seconds()) // 300)
            lv = _levels(f.loc[start], side, cfg)
            since = f.loc[start:]
            if side == "CE":
                invalid = bool((since["low"] <= lv["stop_loss"]).any())
                done = bool((since["high"] >= lv["target"]).any())
            else:
                invalid = bool((since["high"] >= lv["stop_loss"]).any())
                done = bool((since["low"] <= lv["target"]).any())
            out["active"] = {
                "side": side,
                "signal_time": start.isoformat(),
                "bars_since_signal": age,
                "score": round(float(last[f"score_{side}"]), 1),
                "reasons": _reasons(pd.Series(score_breakdown(f, cfg, ts, side))),
                "stop_hit": invalid,
                "target_hit": done,
                "status": "STOPPED" if invalid else ("TARGET_DONE" if done else ("FRESH" if age <= cfg.fresh_flip_bars else "RUNNING")),
                **lv,
            }
            break
    return out
