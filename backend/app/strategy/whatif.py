"""What-if simulator: 'had I taken the trade at this moment, what would have happened?'"""
from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from ..data.store import get_candles, get_vix_series
from .backtest import price_option_leg, simulate_trade
from .engine import StrategyConfig, compute_features, generate_signals, latest_state


def simulate_what_if(symbol: str, at: datetime, side: str | None, cfg: StrategyConfig) -> dict:
    """side=None -> use whatever the strategy said at `at` (or the nearest signal of that day)."""
    end = datetime.combine(at.date(), datetime.max.time()) + timedelta(days=3)
    days = (end - (at - timedelta(days=12))).days
    df = get_candles(symbol, cfg.interval, days, end=min(end, datetime.now()))
    if df.empty:
        return {"error": "no candle data for that period"}
    f = compute_features(df, cfg)
    f, signals = generate_signals(f, cfg)
    at_ts = pd.Timestamp(at)
    later = f.index[f.index >= at_ts]
    if len(later) == 0:
        return {"error": "requested time is after the last available candle"}
    ts = later[0]
    i = f.index.get_loc(ts)
    day_signals = signals[pd.to_datetime(signals["time"]).dt.normalize() == ts.normalize()] if not signals.empty else signals

    chosen_side = side
    note = None
    if chosen_side is None:
        row = f.loc[ts]
        if row["ok_CE"]:
            chosen_side = "CE"
        elif row["ok_PE"]:
            chosen_side = "PE"
        elif not day_signals.empty:
            nearest = day_signals.iloc[(pd.to_datetime(day_signals["time"]) - ts).abs().argsort().iloc[0]]
            chosen_side = nearest["side"]
            ts = pd.Timestamp(nearest["time"])
            i = f.index.get_loc(ts)
            note = f"No setup at the requested time; used the nearest strategy signal at {ts.strftime('%H:%M')}"
        else:
            chosen_side = "CE" if row["close"] >= row["vwap"] else "PE"
            note = "No strategy signal that day; simulated a forced trade in the VWAP direction"

    # simulate from this bar with fill at the bar close (user is acting 'now')
    cfg_fill = cfg.model_copy(update={"fill": "close"})
    tr = simulate_trade(f, i, chosen_side, cfg_fill)
    if tr is None:
        return {"error": "could not simulate"}
    tr["symbol"] = symbol.upper()
    vix = get_vix_series(60) if symbol.upper() == "NIFTY" else None
    tr.update(price_option_leg(symbol, tr, cfg, f, vix))
    i_exit = tr.pop("_i_exit")
    tr.pop("_i_entry", None)

    # alternative: hold to the day's close (ignores the stop/target)
    day = f["day"].iloc[i]
    day_bars = f[(f["day"] == day) & (f.index >= ts)]
    sgn = 1 if chosen_side == "CE" else -1
    hold_close = float(day_bars["close"].iloc[-1])
    alt_hold = {"exit": round(hold_close, 2), "pnl_points": round(sgn * (hold_close - tr["entry"]), 2),
                "exit_time": day_bars.index[-1].isoformat()}

    state_at = latest_state(f.iloc[: i + 1], cfg)
    return {
        "symbol": symbol.upper(),
        "requested_time": at.isoformat(),
        "used_time": ts.isoformat(),
        "side": chosen_side,
        "note": note,
        "strategy_state_at_entry": state_at,
        "trade": tr,
        "hold_to_close": alt_hold,
        "day_signals": [
            {**{k: (v.isoformat() if isinstance(v, pd.Timestamp) else v) for k, v in s.items()}} for s in day_signals.to_dict("records")
        ],
        "bars": [
            {"time": t.isoformat(), "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close)}
            for t, r in f[f["day"] == day].iterrows()
        ],
    }
