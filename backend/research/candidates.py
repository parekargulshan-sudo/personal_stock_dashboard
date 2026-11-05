"""Strategy research harness.

Runs several candidate entry logics through the SAME trade simulator, option pricing and charges, on the
same candles, with a train/validate split, and prints a comparison. Usage (from backend/):

    .venv/Scripts/python.exe -m research.candidates NIFTY BANKNIFTY RELIANCE
"""
from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from app.data.instruments import instruments
from app.data.store import get_candles, get_vix_series
from app.db.session import init_db
from app.strategy.backtest import compute_stats, price_option_leg, simulate_trade
from app.strategy.engine import StrategyConfig, compute_features, generate_signals
from app.strategy.indicators import adx, rsi

logging.basicConfig(level=logging.WARNING)

# ----- extra features -----------------------------------------------------------------------------
def extra_features(f: pd.DataFrame) -> pd.DataFrame:
    f = f.copy()
    f["rsi3"] = rsi(f["close"], 3)
    f["low5"] = f["low"].rolling(5).min()
    f["high5"] = f["high"].rolling(5).max()
    f["low6_prev"] = f["low"].shift(1).rolling(6).min()
    f["high6_prev"] = f["high"].shift(1).rolling(6).max()
    f["vwap_rising"] = f["vwap"] > f["vwap"].shift(6)
    f["vwap_falling"] = f["vwap"] < f["vwap"].shift(6)
    day = f["day"]
    above = (f["close"] > f["vwap"]).astype(int)
    f["bars_above_vwap"] = above.groupby([day, (above != above.shift()).cumsum()]).cumsum()
    below = (f["close"] < f["vwap"]).astype(int)
    f["bars_below_vwap"] = below.groupby([day, (below != below.shift()).cumsum()]).cumsum()
    f["adx"] = adx(f, 14)
    f["ema_gap_atr"] = (f["ema_f"] - f["ema_s"]) / f["atr"]
    f["st_bull_6"] = (f["st_dir"] == 1).rolling(6).sum() == 6
    f["st_bear_6"] = (f["st_dir"] == -1).rolling(6).sum() == 6
    f["bull_candle"] = f["close"] > f["open"]
    f["bear_candle"] = f["close"] < f["open"]
    f["body"] = (f["close"] - f["open"]).abs()
    f["range"] = f["high"] - f["low"]
    f["lower_wick"] = np.minimum(f["open"], f["close"]) - f["low"]
    f["upper_wick"] = f["high"] - np.maximum(f["open"], f["close"])
    t = f.index.time
    f["win_late"] = (t >= pd.Timestamp("09:45").time()) & (t <= pd.Timestamp("14:30").time())
    f["win_mid"] = (t >= pd.Timestamp("10:00").time()) & (t <= pd.Timestamp("14:00").time())
    return f


@dataclass
class Candidate:
    name: str
    long_rule: Callable[[pd.DataFrame], pd.Series]
    short_rule: Callable[[pd.DataFrame], pd.Series]
    stop_long: Callable[[pd.DataFrame], pd.Series] | None = None  # explicit stop price series
    stop_short: Callable[[pd.DataFrame], pd.Series] | None = None
    params: dict = field(default_factory=dict)


# ----- candidate definitions -----------------------------------------------------------------------
def c_confluence_long(f):  # the current engine
    return f["ok_CE"]


def c_confluence_short(f):
    return f["ok_PE"]


def c_pullback_long(f):
    trend = (f["st_dir"] == 1) & f["st_bull_6"] & (f["ema_f"] > f["ema_s"]) & (f["close"] > f["vwap"]) & f["vwap_rising"]
    pulled = (f["low6_prev"] <= f["ema_s"]) | (f["low6_prev"] <= f["vwap"] + 0.25 * f["atr"])
    trigger = f["bull_candle"] & (f["close"] > f["ema_f"]) & (f["close"] > f["high"].shift(1))
    not_ext = (f["close"] - f["ema_s"]) < 1.5 * f["atr"]
    return trend & pulled & trigger & not_ext & f["win_late"] & (f["regime"] != "wide")


def c_pullback_short(f):
    trend = (f["st_dir"] == -1) & f["st_bear_6"] & (f["ema_f"] < f["ema_s"]) & (f["close"] < f["vwap"]) & f["vwap_falling"]
    pulled = (f["high6_prev"] >= f["ema_s"]) | (f["high6_prev"] >= f["vwap"] - 0.25 * f["atr"])
    trigger = f["bear_candle"] & (f["close"] < f["ema_f"]) & (f["close"] < f["low"].shift(1))
    not_ext = (f["ema_s"] - f["close"]) < 1.5 * f["atr"]
    return trend & pulled & trigger & not_ext & f["win_late"] & (f["regime"] != "wide")


def c_rsi_dip_long(f):
    trend = (f["st_dir"] == 1) & (f["ema_f"] > f["ema_s"]) & (f["close"] > f["vwap"])
    dip = f["rsi3"].shift(1) < 25
    trigger = f["bull_candle"] & (f["close"] > f["close"].shift(1))
    return trend & dip & trigger & f["win_late"] & (f["regime"] != "wide")


def c_rsi_dip_short(f):
    trend = (f["st_dir"] == -1) & (f["ema_f"] < f["ema_s"]) & (f["close"] < f["vwap"])
    dip = f["rsi3"].shift(1) > 75
    trigger = f["bear_candle"] & (f["close"] < f["close"].shift(1))
    return trend & dip & trigger & f["win_late"] & (f["regime"] != "wide")


def c_orb_long(f):
    first = (f["close"] > f["or_high"]) & ~(f["close"].shift(1) > f["or_high"].shift(1))
    t = f.index.time
    return first & (f["st_dir"] == 1) & (f["close"] > f["vwap"]) & (t <= pd.Timestamp("11:30").time()) & (f["regime"] != "wide") & f["or_high"].notna()


def c_orb_short(f):
    first = (f["close"] < f["or_low"]) & ~(f["close"].shift(1) < f["or_low"].shift(1))
    t = f.index.time
    return first & (f["st_dir"] == -1) & (f["close"] < f["vwap"]) & (t <= pd.Timestamp("11:30").time()) & (f["regime"] != "wide") & f["or_low"].notna()


def c_cpr_bounce_long(f):
    touched = f["low"] <= f["tc"] + 0.2 * f["atr"]
    reclaim = (f["close"] > f["tc"]) & f["bull_candle"]
    return touched & reclaim & (f["st_dir"] == 1) & (f["close"] > f["vwap"]) & f["win_late"] & (f["regime"] != "wide")


def c_cpr_bounce_short(f):
    touched = f["high"] >= f["bc"] - 0.2 * f["atr"]
    reject = (f["close"] < f["bc"]) & f["bear_candle"]
    return touched & reject & (f["st_dir"] == -1) & (f["close"] < f["vwap"]) & f["win_late"] & (f["regime"] != "wide")


def c_vwap_reclaim_long(f):
    # price was below VWAP for >= 3 bars, now closes above it with ST bullish (trend resumption)
    was_below = f["bars_below_vwap"].shift(1) >= 3
    return was_below & (f["close"] > f["vwap"]) & (f["low"] > f["vwap"] - 0.1 * f["atr"]) & (f["st_dir"] == 1) & f["bull_candle"] & f["win_late"] & (f["regime"] != "wide")


def c_vwap_reclaim_short(f):
    was_above = f["bars_above_vwap"].shift(1) >= 3
    return was_above & (f["close"] < f["vwap"]) & (f["high"] < f["vwap"] + 0.1 * f["atr"]) & (f["st_dir"] == -1) & f["bear_candle"] & f["win_late"] & (f["regime"] != "wide")


# --- pullback-to-value v2: trend must be "clean" (price on the right side of VWAP for >= 6 bars, ADX > 20),
# pullback zone is EMA21 / VWAP / CPR top, trigger is a reclaim candle, window 10:00-14:00
def c_value_long(f):
    trend = (f["st_dir"] == 1) & (f["ema_f"] > f["ema_s"]) & (f["close"] > f["vwap"]) & (f["bars_above_vwap"] >= 6) & (f["adx"] > 20) & f["vwap_rising"]
    zone_lo = np.minimum(f["ema_s"], f["vwap"]) - 0.1 * f["atr"]
    zone_hi = np.maximum(np.maximum(f["ema_s"], f["vwap"]), f["tc"].fillna(f["vwap"])) + 0.1 * f["atr"]
    pulled = (f["low6_prev"] <= zone_hi) & (f["low6_prev"] >= zone_lo - 0.5 * f["atr"])
    trigger = f["bull_candle"] & (f["close"] > f["ema_f"]) & (f["close"] > f["high"].shift(1)) & (f["body"] > 0.3 * f["range"])
    not_ext = (f["close"] - f["ema_s"]) < 1.2 * f["atr"]
    return trend & pulled & trigger & not_ext & f["win_mid"] & (f["regime"] != "wide")


def c_value_short(f):
    trend = (f["st_dir"] == -1) & (f["ema_f"] < f["ema_s"]) & (f["close"] < f["vwap"]) & (f["bars_below_vwap"] >= 6) & (f["adx"] > 20) & f["vwap_falling"]
    zone_hi = np.maximum(f["ema_s"], f["vwap"]) + 0.1 * f["atr"]
    zone_lo = np.minimum(np.minimum(f["ema_s"], f["vwap"]), f["bc"].fillna(f["vwap"])) - 0.1 * f["atr"]
    pulled = (f["high6_prev"] >= zone_lo) & (f["high6_prev"] <= zone_hi + 0.5 * f["atr"])
    trigger = f["bear_candle"] & (f["close"] < f["ema_f"]) & (f["close"] < f["low"].shift(1)) & (f["body"] > 0.3 * f["range"])
    not_ext = (f["ema_s"] - f["close"]) < 1.2 * f["atr"]
    return trend & pulled & trigger & not_ext & f["win_mid"] & (f["regime"] != "wide")


# --- confluence score as a filter on top of the pullback trigger
def c_conf_pullback_long(f):
    return c_pullback_long(f) & (f["score_CE"] >= 60)


def c_conf_pullback_short(f):
    return c_pullback_short(f) & (f["score_PE"] >= 60)


def stop_pullback_long(f):
    return f["low6_prev"].combine(f["low"], min) - 0.1 * f["atr"]


def stop_pullback_short(f):
    return f["high6_prev"].combine(f["high"], max) + 0.1 * f["atr"]


def stop_low5_long(f):
    return f["low5"] - 0.1 * f["atr"]


def stop_high5_short(f):
    return f["high5"] + 0.1 * f["atr"]


def stop_or_mid_long(f):
    return (f["or_high"] + f["or_low"]) / 2


def stop_or_mid_short(f):
    return (f["or_high"] + f["or_low"]) / 2


def stop_bc_long(f):
    return f["bc"] - 0.2 * f["atr"]


def stop_tc_short(f):
    return f["tc"] + 0.2 * f["atr"]


CANDIDATES = [
    Candidate("confluence", c_confluence_long, c_confluence_short),
    Candidate("pullback", c_pullback_long, c_pullback_short, stop_pullback_long, stop_pullback_short),
    Candidate("value_v2", c_value_long, c_value_short, stop_pullback_long, stop_pullback_short),
    Candidate("conf+pullback", c_conf_pullback_long, c_conf_pullback_short, stop_pullback_long, stop_pullback_short),
    Candidate("rsi3_dip", c_rsi_dip_long, c_rsi_dip_short, stop_low5_long, stop_high5_short),
    Candidate("orb", c_orb_long, c_orb_short, stop_or_mid_long, stop_or_mid_short),
    Candidate("cpr_bounce", c_cpr_bounce_long, c_cpr_bounce_short, stop_bc_long, stop_tc_short),
    Candidate("vwap_reclaim", c_vwap_reclaim_long, c_vwap_reclaim_short, stop_low5_long, stop_high5_short),
]


# ----- runner --------------------------------------------------------------------------------------
def run_candidate(f: pd.DataFrame, symbol: str, cand: Candidate, cfg: StrategyConfig, target_rr: float, vix, price_options=True) -> list[dict]:
    trades = []
    busy = -1
    for side, rule, stop_fn in (("CE", cand.long_rule, cand.stop_long), ("PE", cand.short_rule, cand.stop_short)):
        ok = rule(f).fillna(False).astype(bool)
        edge = ok & ~ok.shift(1, fill_value=False)
        stops = stop_fn(f) if stop_fn else None
        for i in np.flatnonzero(edge.to_numpy()):
            stop = float(stops.iloc[i]) if stops is not None and pd.notna(stops.iloc[i]) else None
            tr = simulate_trade(f, int(i), side, cfg, stop=stop, target_rr=target_rr)
            if tr is None:
                continue
            tr["symbol"] = symbol
            tr["_i_signal"] = int(i)
            trades.append(tr)
    # enforce one position at a time (signals from both sides merged chronologically)
    trades.sort(key=lambda t: t["_i_signal"])
    kept = []
    for tr in trades:
        if tr["_i_signal"] <= busy:
            continue
        busy = tr["_i_exit"]
        if price_options:
            tr.update(price_option_leg(symbol, tr, cfg, f, vix))
        else:
            tr["net_pnl"] = tr["r_multiple"]; tr["gross_pnl"] = tr["r_multiple"]; tr["charges"] = 0
        tr.pop("path", None)
        kept.append(tr)
    return kept


def summarize(trades: list[dict]) -> dict:
    s = compute_stats(trades)
    return {k: s.get(k) for k in ("trades", "win_rate", "avg_r", "profit_factor", "net_pnl", "max_drawdown")}


def main(symbols: list[str], days: int = 58):
    init_db()
    instruments.ensure_loaded()
    base = StrategyConfig()
    rows = []
    for symbol in symbols:
        df = get_candles(symbol, "5m", days + 3)
        f = compute_features(df, base)
        f, _ = generate_signals(f, base)
        f = extra_features(f)
        vix = get_vix_series(days + 10) if symbol == "NIFTY" else None
        days_sorted = sorted(f["day"].unique())
        split = days_sorted[int(len(days_sorted) * 0.7)]
        for cand in CANDIDATES:
            for rr in (1.0, 1.5, 2.0, 3.0):
                for mgmt in ("none", "breakeven", "scale_out"):
                    upd = {"trail_mode": "none" if mgmt == "scale_out" else mgmt, "scale_out": mgmt == "scale_out", "min_risk_atr": 0.4, "max_risk_atr": 2.0}
                    cfg = base.model_copy(update=upd)
                    trades = run_candidate(f, symbol, cand, cfg, rr, vix)
                    tr = [t for t in trades if pd.Timestamp(t["entry_time"]) < split]
                    va = [t for t in trades if pd.Timestamp(t["entry_time"]) >= split]
                    rows.append({"symbol": symbol, "strategy": cand.name, "rr": rr, "mgmt": mgmt, **summarize(trades),
                                 "train_wr": summarize(tr)["win_rate"], "val_wr": summarize(va)["win_rate"], "val_avg_r": summarize(va)["avg_r"], "val_pnl": summarize(va)["net_pnl"]})
        print(f"\n=== {symbol}  ({len(days_sorted)} sessions, split {split.date()}) ===")
        sub = pd.DataFrame([r for r in rows if r["symbol"] == symbol])
        sub = sub[sub["trades"].fillna(0) >= 10].sort_values(["win_rate", "avg_r"], ascending=False).head(25)
        with pd.option_context("display.width", 220, "display.max_rows", 200):
            print(sub.drop(columns="symbol").to_string(index=False))
    out = pd.DataFrame(rows)
    out.to_csv("research/candidates_results.csv", index=False)
    print("\n=== cross-instrument average by strategy/rr/mgmt (win rate, avg R, PF), >= 10 trades per instrument ===")
    ok = out[out["trades"].fillna(0) >= 10]
    g = ok.groupby(["strategy", "rr", "mgmt"]).agg(instruments=("symbol", "nunique"), trades=("trades", "sum"), win_rate=("win_rate", "mean"), avg_r=("avg_r", "mean"),
                                                 pf=("profit_factor", "mean"), net=("net_pnl", "sum"), val_wr=("val_wr", "mean"), val_avg_r=("val_avg_r", "mean"),
                                                 pos_instr=("net_pnl", lambda s: int((s > 0).sum())))
    with pd.option_context("display.width", 220, "display.max_rows", 200):
        print(g.sort_values(["win_rate"], ascending=False).round(2).to_string())


if __name__ == "__main__":
    main(sys.argv[1:] or ["NIFTY"])
