"""Parameter sweep with a train / validate split, so a parameter set that only works on the first
part of the history is flagged instead of trusted. Features are computed once and reused."""
from __future__ import annotations

import itertools
from typing import Any

import pandas as pd

from ..data.store import get_candles, get_vix_series
from .backtest import compute_stats, price_option_leg, simulate_trade
from .engine import StrategyConfig, compute_features, generate_signals

DEFAULT_GRID: dict[str, list[Any]] = {
    "target_rr": [1.0, 1.5, 2.0, 3.0],
    "scale_out": [True, False],
    "pb_min_adx": [15, 20, 25],
    "pb_min_bars_beyond_vwap": [3, 6, 9],
    "trail_mode": ["none", "breakeven"],
}

CONFLUENCE_GRID: dict[str, list[Any]] = {
    "sl_atr_mult": [1.0, 1.5],
    "min_risk_atr": [0.4, 0.8],
    "target_rr": [2.0, 3.0, 4.0],
    "min_score": [65, 75, 85],
    "trail_mode": ["none", "breakeven"],
}


def _run(f: pd.DataFrame, symbol: str, cfg: StrategyConfig, vix: pd.Series | None, price_options: bool) -> list[dict]:
    f, signals = generate_signals(f, cfg)
    pos = {ts: i for i, ts in enumerate(f.index)}
    trades: list[dict] = []
    busy = -1
    for _, s in (signals.iterrows() if not signals.empty else []):
        i = pos[s["time"]]
        if i <= busy:
            continue
        tr = simulate_trade(f, i, s["side"], cfg)
        if tr is None:
            continue
        tr["symbol"] = symbol
        if price_options:
            tr.update(price_option_leg(symbol, tr, cfg, f, vix))
        else:
            tr["net_pnl"] = tr["r_multiple"]  # score in R when premium pricing is skipped
            tr["gross_pnl"] = tr["r_multiple"]
            tr["charges"] = 0.0
        busy = tr.pop("_i_exit")
        tr.pop("_i_entry", None)
        tr.pop("path", None)
        trades.append(tr)
    return trades


def _summary(trades: list[dict]) -> dict:
    s = compute_stats(trades)
    keys = ["trades", "win_rate", "avg_r", "profit_factor", "net_pnl", "max_drawdown", "total_r"]
    return {k: s.get(k) for k in keys}


def optimize(symbol: str, days: int, base: StrategyConfig, grid: dict[str, list[Any]] | None = None,
             train_fraction: float = 0.7, price_options: bool = True, max_combos: int = 120) -> dict:
    grid = grid or (CONFLUENCE_GRID if base.strategy == "confluence" else DEFAULT_GRID)
    df = get_candles(symbol, base.interval, days + 3)
    if df.empty or len(df) < 200:
        return {"error": "not enough candle data"}
    feat_cache: dict[tuple, pd.DataFrame] = {}
    vix = get_vix_series(days + 10) if symbol.upper() == "NIFTY" else None
    days_sorted = sorted(df.index.normalize().unique())
    split_day = days_sorted[int(len(days_sorted) * train_fraction)]

    keys = list(grid)
    combos = list(itertools.product(*[grid[k] for k in keys]))[:max_combos]
    results = []
    for values in combos:
        params = dict(zip(keys, values))
        cfg = base.model_copy(update=params)
        fkey = (cfg.supertrend_period, cfg.supertrend_mult, cfg.ema_fast, cfg.ema_slow, cfg.atr_period, cfg.cpr_narrow_pct,
                cfg.cpr_wide_pct, cfg.entry_start, cfg.entry_end, cfg.pb_lookback, cfg.pb_entry_start, cfg.pb_entry_end)
        if fkey not in feat_cache:
            feat_cache[fkey] = compute_features(df, cfg)
        trades = _run(feat_cache[fkey], symbol.upper(), cfg, vix, price_options)
        train = [t for t in trades if pd.Timestamp(t["entry_time"]) < split_day]
        valid = [t for t in trades if pd.Timestamp(t["entry_time"]) >= split_day]
        results.append({"params": params, "all": _summary(trades), "train": _summary(train), "validate": _summary(valid)})

    def rank_key(r: dict) -> tuple:
        a, v = r["all"], r["validate"]
        pf = a.get("profit_factor") or 0
        robust = 1 if (v.get("avg_r") or 0) > 0 and (r["train"].get("avg_r") or 0) > 0 else 0
        return (robust, a.get("avg_r") or -9, pf)

    results.sort(key=rank_key, reverse=True)
    return {
        "symbol": symbol.upper(),
        "sessions": len(days_sorted),
        "split_day": split_day.date().isoformat(),
        "train_sessions": int(sum(d < split_day for d in days_sorted)),
        "validate_sessions": int(sum(d >= split_day for d in days_sorted)),
        "scored_in": "rupees_net" if price_options else "R",
        "grid": grid,
        "results": results,
        "best": results[0] if results else None,
    }
