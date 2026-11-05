"""Daily backtester for the swing rules and the regime rules.

Fills are at the next day's open. Within a day the stop is assumed to be hit before the target
(conservative). A gap through the stop exits at the open."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from .strategies import REGIMES, RULES, SwingConfig


def simulate(f: pd.DataFrame, i_sig: int, side: str, cfg: SwingConfig, stop: float) -> dict | None:
    n = len(f)
    i_entry = i_sig + 1
    if i_entry >= n:
        return None
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    sma5 = f["sma5"].to_numpy()
    ema20 = f["ema20"].to_numpy()
    sgn = 1 if side == "long" else -1
    entry = float(o[i_entry])
    risk = (entry - stop) * sgn
    if not np.isfinite(risk) or risk <= 0 or risk / entry < 0.004:
        return None  # gapped through the stop, or a stop too tight to be real
    target = entry + sgn * cfg.target_rr * risk
    if cfg.exit_mode == "ema20":  # mean-reversion target: back to the 20 EMA, but at least the R target
        e20 = float(ema20[i_sig])
        if np.isfinite(e20):
            target = max(target, e20) if side == "long" else min(target, e20)
    mfe = mae = 0.0
    exit_px = exit_reason = None
    i = i_entry
    exit_next_open = None
    for i in range(i_entry, n):
        if exit_next_open:
            exit_px, exit_reason = float(o[i]), exit_next_open
            break
        if side == "long":
            if o[i] <= stop:
                exit_px, exit_reason = float(o[i]), "STOP"
                break
            if l[i] <= stop:
                exit_px, exit_reason = stop, "STOP"
                break
            if cfg.exit_mode in ("target", "ema20") and h[i] >= target:
                exit_px, exit_reason = (float(o[i]) if o[i] >= target else target), "TARGET"
                break
            mfe, mae = max(mfe, h[i] - entry), max(mae, entry - l[i])
        else:
            if o[i] >= stop:
                exit_px, exit_reason = float(o[i]), "STOP"
                break
            if h[i] >= stop:
                exit_px, exit_reason = stop, "STOP"
                break
            if cfg.exit_mode in ("target", "ema20") and l[i] <= target:
                exit_px, exit_reason = (float(o[i]) if o[i] <= target else target), "TARGET"
                break
            mfe, mae = max(mfe, entry - l[i]), max(mae, h[i] - entry)
        held = i - i_entry + 1
        if cfg.exit_mode == "sma5" and ((side == "long" and c[i] > sma5[i]) or (side == "short" and c[i] < sma5[i])):
            exit_next_open = "MEAN"
        elif cfg.exit_mode == "trail_ema20" and ((side == "long" and c[i] < ema20[i]) or (side == "short" and c[i] > ema20[i])):
            exit_next_open = "TRAIL"
        elif cfg.exit_mode == "trail_ema20" and (c[i] - entry) * sgn >= risk:
            stop = max(stop, entry) if side == "long" else min(stop, entry)  # breakeven after 1R
        if held >= cfg.max_hold_days and exit_next_open is None:
            exit_px, exit_reason = float(c[i]), "TIME"
            break
    if exit_px is None:
        exit_px, exit_reason = float(c[n - 1]), "OPEN"
        i = n - 1
    gross_pct = (exit_px - entry) * sgn / entry * 100
    net_pct = gross_pct - cfg.charges_pct
    risk_pct = risk / entry * 100
    return {
        "side": "BUY" if side == "long" else "SELL",
        "signal_date": f.index[i_sig].strftime("%Y-%m-%d"),
        "entry_date": f.index[i_entry].strftime("%Y-%m-%d"),
        "exit_date": f.index[i].strftime("%Y-%m-%d"),
        "entry": round(entry, 2), "stop": round(float(stop), 2), "target": round(float(target), 2), "exit": round(exit_px, 2),
        "exit_reason": exit_reason, "hold_days": int(i - i_entry + 1),
        "risk_pct": round(risk_pct, 2), "gross_pct": round(gross_pct, 2), "net_pct": round(net_pct, 2),
        "r_multiple": round(net_pct / risk_pct, 2) if risk_pct else 0.0,
        "mfe_pct": round(mfe / entry * 100, 2), "mae_pct": round(mae / entry * 100, 2),
        "_i_entry": i_entry, "_i_exit": i,
    }


def apply_filters(f: pd.DataFrame, cfg: SwingConfig, long: pd.Series, short: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Optional market-regime and relative-strength filters on top of a rule's raw signals."""
    long, short = long.fillna(False), short.fillna(False)
    if cfg.require_bench_trend:
        long = long & (f["bench_above_200"] == 1)
        short = short & (f["bench_above_200"] == 0)
    if cfg.require_rs:
        rs = f["rs_63"].fillna(0)
        long = long & (rs > 0)
        short = short & (rs < 0)
    return long.to_numpy(), short.to_numpy()


def run_random(f: pd.DataFrame, cfg: SwingConfig, every: int = 12, seed: int = 0) -> list[dict]:
    """Calibration baseline: a long entry every `every` bars with the generic ATR stop and the same exit model."""
    rng = np.random.default_rng(seed)
    trades, busy_until = [], -1
    for i in range(210, len(f) - 1):
        if i <= busy_until or rng.integers(every) != 0:
            continue
        t = simulate(f, i, "long", cfg, float(f["close"].iloc[i] - cfg.stop_atr * f["atr"].iloc[i]))
        if t:
            trades.append(t)
            busy_until = t["_i_exit"]
    return trades


def run_rule(f: pd.DataFrame, cfg: SwingConfig, rule: str | None = None, start: datetime | None = None) -> list[dict]:
    """Every trade the rule would have produced on this feature frame (one position at a time)."""
    sig = RULES[rule or cfg.strategy](f, cfg)
    trades: list[dict] = []
    busy_until = -1
    long_, short_ = apply_filters(f, cfg, sig["long"], sig["short"])
    sl, ss = sig["stop_long"].to_numpy(), sig["stop_short"].to_numpy()
    first = 0 if start is None else int(f.index.searchsorted(pd.Timestamp(start)))
    for i in range(max(first, 210), len(f) - 1):
        if i <= busy_until:
            continue
        if long_[i]:
            t = simulate(f, i, "long", cfg, float(sl[i]))
        elif short_[i] and cfg.allow_short:
            t = simulate(f, i, "short", cfg, float(ss[i]))
        else:
            continue
        if t:
            trades.append(t)
            busy_until = t["_i_exit"]
    return trades


def stats(trades: list[dict]) -> dict:
    closed = [t for t in trades if t["exit_reason"] != "OPEN"]
    if not closed:
        return {"trades": 0}
    r = np.array([t["r_multiple"] for t in closed])
    pct = np.array([t["net_pct"] for t in closed])
    wins, losses = r[r > 0], r[r <= 0]
    pf = float(wins.sum() / -losses.sum()) if len(losses) and losses.sum() < 0 else None
    eq = np.cumsum(pct)
    dd = float((np.maximum.accumulate(eq) - eq).max()) if len(eq) else 0.0
    return {
        "trades": len(closed), "win_rate": round(len(wins) / len(closed) * 100, 1),
        "avg_r": round(float(r.mean()), 2), "avg_win_r": round(float(wins.mean()), 2) if len(wins) else 0.0,
        "avg_loss_r": round(float(losses.mean()), 2) if len(losses) else 0.0,
        "profit_factor": round(pf, 2) if pf else None, "avg_pct": round(float(pct.mean()), 2),
        "total_pct": round(float(pct.sum()), 1), "max_dd_pct": round(dd, 1),
        "avg_hold": round(float(np.mean([t["hold_days"] for t in closed])), 1),
        "by_side": {s: _side(closed, s) for s in ("BUY", "SELL") if any(t["side"] == s for t in closed)},
        "by_exit": {k: int(sum(1 for t in closed if t["exit_reason"] == k)) for k in sorted({t["exit_reason"] for t in closed})},
    }


def _side(closed: list[dict], side: str) -> dict:
    ts = [t for t in closed if t["side"] == side]
    r = np.array([t["r_multiple"] for t in ts])
    return {"trades": len(ts), "win_rate": round(float((r > 0).mean() * 100), 1), "avg_r": round(float(r.mean()), 2), "total_pct": round(float(sum(t["net_pct"] for t in ts)), 1)}


# ----- regime backtest ---------------------------------------------------------------------------
def run_regime(f: pd.DataFrame, rule: str, start: datetime | None = None, charges_pct: float = 0.25) -> dict:
    """Holds the stock while the regime is +1 (and a short bias while -1, reported separately).
    Returns the list of positions and buy-and-hold for comparison."""
    state = REGIMES[rule](f).to_numpy()
    o, c = f["open"].to_numpy(), f["close"].to_numpy()
    first = 0 if start is None else int(f.index.searchsorted(pd.Timestamp(start)))
    first = max(first, 210)
    pos: list[dict] = []
    cur = 0
    i_entry = None
    for i in range(first, len(f)):
        s = int(state[i])
        if s != cur:
            if cur != 0 and i_entry is not None and i + 1 < len(f):
                pos.append(_regime_pos(f, i_entry, i + 1, cur, charges_pct))
            cur = s
            i_entry = i + 1 if s != 0 and i + 1 < len(f) else None
    if cur != 0 and i_entry is not None and i_entry < len(f):
        p = _regime_pos(f, i_entry, len(f) - 1, cur, charges_pct, open_=True)
        pos.append(p)
    bh = (c[-1] / o[first] - 1) * 100 if len(c) > first else 0.0
    longs = [p for p in pos if p["side"] == "BUY"]
    return {
        "rule": rule, "positions": pos,
        "long": _regime_stats(longs), "short": _regime_stats([p for p in pos if p["side"] == "SELL"]),
        "buy_hold_pct": round(float(bh), 1),
        "time_in_market_pct": round(sum(p["hold_days"] for p in longs) / max(1, len(f) - first) * 100, 1),
        "state_now": int(state[-1]),
    }


def _regime_pos(f: pd.DataFrame, i_entry: int, i_exit: int, side: int, charges_pct: float, open_: bool = False) -> dict:
    entry = float(f["open"].iloc[i_entry])
    exit_px = float(f["close"].iloc[i_exit]) if open_ else float(f["open"].iloc[i_exit])
    pct = (exit_px - entry) / entry * 100 * side - charges_pct
    return {"side": "BUY" if side == 1 else "SELL", "entry_date": f.index[i_entry].strftime("%Y-%m-%d"), "exit_date": f.index[i_exit].strftime("%Y-%m-%d"),
            "entry": round(entry, 2), "exit": round(exit_px, 2), "net_pct": round(pct, 2), "hold_days": int(i_exit - i_entry), "open": open_}


def _regime_stats(pos: list[dict]) -> dict:
    closed = [p for p in pos if not p["open"]]
    if not closed:
        return {"trades": 0}
    pct = np.array([p["net_pct"] for p in closed])
    wins = pct[pct > 0]
    return {"trades": len(closed), "win_rate": round(float((pct > 0).mean() * 100), 1), "avg_pct": round(float(pct.mean()), 2),
            "total_pct": round(float(pct.sum()), 1), "avg_hold": round(float(np.mean([p["hold_days"] for p in closed])), 1),
            "profit_factor": round(float(wins.sum() / -pct[pct <= 0].sum()), 2) if (pct <= 0).any() and pct[pct <= 0].sum() < 0 else None}
