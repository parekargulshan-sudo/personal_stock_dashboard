"""Trade simulation and backtest statistics.

A trade is simulated bar by bar on the underlying with the stop/target from the engine, then the
option leg is priced: with real option candles when the provider can supply them (Groww), otherwise
with Black-Scholes using India VIX (NIFTY) or realised volatility (stocks) as implied vol.
"""
from __future__ import annotations

import logging
from datetime import datetime, time
from typing import Any

import numpy as np
import pandas as pd

from ..data import options as opt
from ..data.store import get_candles, get_provider, get_vix_series
from .engine import StrategyConfig, _levels, compute_features, generate_signals

log = logging.getLogger(__name__)

_option_cache: dict[tuple, pd.DataFrame] = {}


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


# ----- single trade ------------------------------------------------------------------------------
def simulate_trade(f: pd.DataFrame, i_signal: int, side: str, cfg: StrategyConfig,
                   stop: float | None = None, target_rr: float | None = None,
                   entry: float | None = None, target: float | None = None, fixed_levels: bool = False) -> dict[str, Any] | None:
    """Walk forward from the signal bar until stop, target, Supertrend flip or the time stop.

    stop: explicit stop price (e.g. a pullback low); default derives it from ATR / Supertrend.
    target_rr: override for cfg.target_rr.
    entry / target / fixed_levels: used by paper trading to replay a trade whose fill price and levels
    are already known (no ATR clamping is applied then).
    """
    n = len(f)
    if entry is not None:
        i_entry = i_signal
    elif cfg.fill == "next_open":
        if i_signal + 1 >= n:
            return None
        i_entry = i_signal + 1
        entry = float(f["open"].iloc[i_entry])
    else:
        i_entry = i_signal
        entry = float(f["close"].iloc[i_entry])
    sig_row = f.iloc[i_signal]
    rr = cfg.target_rr if target_rr is None else target_rr
    if stop is None and f"stop_{side}" in f.columns and pd.notna(sig_row[f"stop_{side}"]):
        stop = float(sig_row[f"stop_{side}"])
    if fixed_levels and stop is not None and target is not None:
        risk = abs(entry - stop)
        lv = {"stop_loss": round(stop, 2), "target": round(target, 2), "risk_points": round(risk, 2)}
    elif stop is not None:
        a = float(sig_row["atr"])
        risk = (entry - stop) if side == "CE" else (stop - entry)
        risk = min(max(risk, cfg.min_risk_atr * a), cfg.max_risk_atr * a)
        sl = entry - risk if side == "CE" else entry + risk
        target = entry + rr * risk if side == "CE" else entry - rr * risk
        lv = {"stop_loss": round(sl, 2), "target": round(target, 2), "risk_points": round(risk, 2)}
    else:
        lv = _levels(sig_row, side, cfg, entry=entry)
        if target_rr is not None:
            lv["target"] = round(entry + rr * lv["risk_points"] if side == "CE" else entry - rr * lv["risk_points"], 2)
    sl, target, risk = lv["stop_loss"], lv["target"], lv["risk_points"]
    long = side == "CE"
    sgn = 1 if long else -1
    entry_day = f.index[i_entry].normalize()
    exit_t = _t(cfg.exit_time)
    last_day_allowed = entry_day
    if cfg.hold_mode == "two_day":
        later_days = f["day"][f["day"] > entry_day].unique()
        if len(later_days):
            last_day_allowed = pd.Timestamp(later_days[0])

    mfe = mae = 0.0
    be_moved = False
    exit_price = exit_reason = None
    scale_level = entry + sgn * cfg.scale_out_r * risk if cfg.scale_out else None
    partial_exit = partial_time = None
    i = i_entry
    path = []
    for i in range(i_entry, n):
        bar = f.iloc[i]
        ts = f.index[i]
        day = bar["day"]
        hi, lo, close = float(bar["high"]), float(bar["low"]), float(bar["close"])
        if i > i_entry:
            # intra-bar: stop first (conservative), then target
            if (long and lo <= sl) or (not long and hi >= sl):
                exit_price, exit_reason = sl, "STOP" if not be_moved or (sgn * (sl - entry) <= 0) else "TRAIL_STOP"
                if be_moved and abs(sl - entry) < 1e-9:
                    exit_reason = "BREAKEVEN"
                break
            if scale_level is not None and partial_exit is None and ((long and hi >= scale_level) or (not long and lo <= scale_level)):
                partial_exit, partial_time = scale_level, ts
                sl = entry  # breakeven for the remainder
                be_moved = True
            if (long and hi >= target) or (not long and lo <= target):
                exit_price, exit_reason = target, "TARGET"
                break
        fav = sgn * ((hi if long else lo) - entry)
        adv = sgn * ((lo if long else hi) - entry)
        mfe, mae = max(mfe, fav), min(mae, adv)
        path.append({"time": ts.isoformat(), "close": close, "pnl_points": round(sgn * (close - entry), 2), "stop": round(sl, 2)})

        # end of session handling
        is_last_bar_of_day = (i + 1 >= n) or (f["day"].iloc[i + 1] != day) or (ts.time() >= exit_t)
        if is_last_bar_of_day:
            unreal_r = sgn * (close - entry) / risk if risk else 0
            carry = cfg.hold_mode == "two_day" and day < last_day_allowed and unreal_r >= cfg.overnight_min_r and bar["st_dir"] == sgn
            if not carry:
                exit_price, exit_reason = close, "TIME_EXIT" if day == entry_day else "DAY2_EXIT"
                break
        if cfg.exit_on_st_flip and i > i_entry and bar["st_dir"] != sgn:
            exit_price, exit_reason = close, "ST_FLIP"
            break
        # trailing
        if cfg.trail_mode in ("breakeven", "supertrend") and not be_moved and sgn * (close - entry) >= cfg.breakeven_at_r * risk:
            sl = entry
            be_moved = True
        if cfg.trail_mode == "supertrend" and be_moved:
            st_line = float(bar["st"])
            sl = max(sl, st_line) if long else min(sl, st_line)
    if exit_price is None:  # data ended while in trade
        exit_price, exit_reason = float(f["close"].iloc[i]), "OPEN"
    if partial_exit is not None:
        fr = cfg.scale_out_fraction
        pnl_pts = sgn * (fr * (partial_exit - entry) + (1 - fr) * (exit_price - entry))
    else:
        pnl_pts = sgn * (exit_price - entry)
    return {
        "scale_out_level": round(scale_level, 2) if scale_level is not None else None,
        "partial_exit": round(partial_exit, 2) if partial_exit is not None else None,
        "partial_exit_time": partial_time.isoformat() if partial_time is not None else None,
        "partial_fraction": cfg.scale_out_fraction if partial_exit is not None else None,
        "symbol": None,
        "side": side,
        "signal_time": f.index[i_signal].isoformat(),
        "entry_time": f.index[i_entry].isoformat(),
        "exit_time": f.index[i].isoformat(),
        "entry": round(entry, 2),
        "stop_loss": round(lv["stop_loss"], 2),
        "target": round(target, 2),
        "exit": round(exit_price, 2),
        "exit_reason": exit_reason,
        "risk_points": round(risk, 2),
        "pnl_points": round(pnl_pts, 2),
        "r_multiple": round(pnl_pts / risk, 2) if risk else 0.0,
        "mfe_points": round(mfe, 2),
        "mae_points": round(mae, 2),
        "hold_minutes": int((f.index[i] - f.index[i_entry]).total_seconds() // 60),
        "regime": sig_row["regime"],
        "score": round(float(sig_row[f"score_{side}"]), 1) if f"score_{side}" in f.columns else None,
        "path": path,
        "_i_entry": i_entry,
        "_i_exit": i,
    }


# ----- option leg --------------------------------------------------------------------------------
def _actual_option_prices(pick: opt.OptionPick, entry_time: datetime, exit_time: datetime) -> tuple[float, float] | None:
    provider = get_provider()
    if provider.name != "groww":
        return None
    key = (pick.groww_symbol, entry_time.date())
    df = _option_cache.get(key)
    if df is None:
        try:
            df = provider.get_option_candles(pick.groww_symbol, "5m", datetime.combine(entry_time.date(), time(9, 15)),
                                             datetime.combine(exit_time.date(), time(15, 30)))
        except Exception as exc:
            log.warning("option candles failed for %s: %s", pick.groww_symbol, exc)
            df = pd.DataFrame()
        _option_cache[key] = df
    if df.empty:
        return None
    try:
        e = df.loc[df.index >= pd.Timestamp(entry_time)].iloc[0]["open"]
        x = df.loc[df.index <= pd.Timestamp(exit_time)].iloc[-1]["close"]
        return float(e), float(x)
    except Exception:
        return None


def price_option_leg(symbol: str, trade: dict, cfg: StrategyConfig, f: pd.DataFrame, vix: pd.Series | None) -> dict:
    entry_time = datetime.fromisoformat(trade["entry_time"])
    exit_time = datetime.fromisoformat(trade["exit_time"])
    pick = opt.select_option(symbol, trade["entry"], trade["side"], entry_time, cfg.hold_days, cfg.moneyness)
    if pick is None:
        return {"option": None}
    expiry = datetime.fromisoformat(pick.expiry).date()
    lot = pick.lot_size or 1
    qty = lot * cfg.lots

    vix_val = None
    if vix is not None and not vix.empty:
        s = vix[vix.index <= pd.Timestamp(entry_time)]
        vix_val = float(s.iloc[-1]) if not s.empty else float(vix.iloc[0])
    hist = f["close"][f.index <= pd.Timestamp(entry_time)]
    iv = opt.implied_vol_guess(symbol, hist, vix_val)

    actual = _actual_option_prices(pick, entry_time, exit_time)
    partial_prem = None
    if actual:
        prem_in, prem_out = actual
        source = "groww_candles"
        if trade.get("partial_exit") is not None:
            p = _actual_option_prices(pick, entry_time, datetime.fromisoformat(trade["partial_exit_time"]))
            partial_prem = p[1] if p else None
    else:
        t_in = opt.time_to_expiry_years(entry_time, expiry)
        t_out = opt.time_to_expiry_years(exit_time, expiry)
        prem_in = opt.bs_price(trade["entry"], pick.strike, t_in, iv, pick.opt_type)
        prem_out = opt.bs_price(trade["exit"], pick.strike, t_out, iv, pick.opt_type)
        source = "black_scholes"
    if trade.get("partial_exit") is not None and partial_prem is None:
        t_p = opt.time_to_expiry_years(datetime.fromisoformat(trade["partial_exit_time"]), expiry)
        partial_prem = opt.bs_price(trade["partial_exit"], pick.strike, t_p, iv, pick.opt_type)
    greeks = opt.bs_greeks(trade["entry"], pick.strike, opt.time_to_expiry_years(entry_time, expiry), iv, pick.opt_type)
    # what the stop and target on the underlying mean in premium terms (same time as entry, so pure delta/gamma)
    t_in = opt.time_to_expiry_years(entry_time, expiry)
    prem_sl = opt.bs_price(trade["stop_loss"], pick.strike, t_in, iv, pick.opt_type)
    prem_tg = opt.bs_price(trade["target"], pick.strike, t_in, iv, pick.opt_type)
    if partial_prem is not None:
        fr = trade["partial_fraction"]
        q1, q2 = qty * fr, qty * (1 - fr)
        gross = (partial_prem - prem_in) * q1 + (prem_out - prem_in) * q2
        charges = opt.CHARGES.round_trip(prem_in, partial_prem, q1) + opt.CHARGES.round_trip(prem_in, prem_out, q2) - opt.CHARGES.brokerage_per_order
    else:
        gross = (prem_out - prem_in) * qty
        charges = opt.CHARGES.round_trip(prem_in, prem_out, qty)
    charges = round(charges, 2)
    prem_in, prem_out, prem_sl, prem_tg, gross = (float(x) for x in (prem_in, prem_out, prem_sl, prem_tg, gross))
    return {
        "premium_partial": round(float(partial_prem), 2) if partial_prem is not None else None,
        "option": pick.to_dict(),
        "iv_used": round(iv * 100, 2),
        "price_source": source,
        "premium_entry": round(prem_in, 2),
        "premium_exit": round(prem_out, 2),
        "premium_at_stop": round(prem_sl, 2),
        "premium_at_target": round(prem_tg, 2),
        "greeks_at_entry": greeks,
        "qty": qty,
        "lots": cfg.lots,
        "gross_pnl": round(gross, 2),
        "charges": charges,
        "net_pnl": round(gross - charges, 2),
        "max_loss_at_stop": round((prem_sl - prem_in) * qty - charges, 2),
        "gain_at_target": round((prem_tg - prem_in) * qty - charges, 2),
    }


# ----- full backtest -----------------------------------------------------------------------------
def run_backtest(symbol: str, days: int, cfg: StrategyConfig, include_paths: bool = False) -> dict:
    df = get_candles(symbol, cfg.interval, days + 3)
    if df.empty or len(df) < 100:
        return {"symbol": symbol, "error": "not enough candle data", "trades": [], "stats": {}}
    f = compute_features(df, cfg)
    f, signals = generate_signals(f, cfg)
    vix = get_vix_series(days + 10) if symbol.upper() == "NIFTY" else None
    pos_to_i = {ts: i for i, ts in enumerate(f.index)}

    trades: list[dict] = []
    busy_until = -1
    for _, s in (signals.iterrows() if not signals.empty else []):
        i = pos_to_i[s["time"]]
        if i <= busy_until:
            continue
        tr = simulate_trade(f, i, s["side"], cfg)
        if tr is None:
            continue
        tr["symbol"] = symbol.upper()
        tr["reasons"] = s["reasons"]
        tr.update(price_option_leg(symbol, tr, cfg, f, vix))
        busy_until = tr.pop("_i_exit")
        tr.pop("_i_entry", None)
        if not include_paths:
            tr.pop("path", None)
        trades.append(tr)

    stats = compute_stats(trades)
    if cfg.scale_out and cfg.lots < 2:
        stats["note"] = "scale-out books half the position at the first target, which needs at least 2 lots; results assume the position can be split"
    first_day = f.index[0].date().isoformat()
    last_day = f.index[-1].date().isoformat()
    return {
        "symbol": symbol.upper(),
        "from": first_day,
        "to": last_day,
        "sessions": int(f["day"].nunique()),
        "config": cfg.model_dump(),
        "signals": int(len(signals)),
        "trades": trades,
        "stats": stats,
        "price_source": trades[0]["price_source"] if trades and "price_source" in trades[0] else None,
    }


def compute_stats(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0}
    t = pd.DataFrame(trades)
    r = t["r_multiple"]
    pnl = t["net_pnl"] if "net_pnl" in t else pd.Series(0.0, index=t.index)
    wins = t[pnl > 0]
    losses = t[pnl <= 0]
    gross_win = float(pnl[pnl > 0].sum())
    gross_loss = float(-pnl[pnl <= 0].sum())
    eq = pnl.cumsum()
    dd = eq - eq.cummax()
    eq_r = r.cumsum()
    dd_r = eq_r - eq_r.cummax()

    def group(col: str) -> dict:
        g = t.groupby(col)
        return {
            str(k): {"trades": int(len(v)), "win_rate": round(float((v["net_pnl"] > 0).mean() * 100), 1),
                     "avg_r": round(float(v["r_multiple"].mean()), 2), "net_pnl": round(float(v["net_pnl"].sum()), 2)}
            for k, v in g
        }

    t["hour"] = pd.to_datetime(t["entry_time"]).dt.hour
    return {
        "trades": int(len(t)),
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate": round(float(len(wins) / len(t) * 100), 1),
        "avg_r": round(float(r.mean()), 2),
        "expectancy_r": round(float(r.mean()), 2),
        "avg_win_r": round(float(wins["r_multiple"].mean()), 2) if len(wins) else 0.0,
        "avg_loss_r": round(float(losses["r_multiple"].mean()), 2) if len(losses) else 0.0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "net_pnl": round(float(pnl.sum()), 2),
        "gross_pnl": round(float(t["gross_pnl"].sum()), 2) if "gross_pnl" in t else None,
        "charges": round(float(t["charges"].sum()), 2) if "charges" in t else None,
        "avg_pnl": round(float(pnl.mean()), 2),
        "best_trade": round(float(pnl.max()), 2),
        "worst_trade": round(float(pnl.min()), 2),
        "max_drawdown": round(float(dd.min()), 2),
        "max_drawdown_r": round(float(dd_r.min()), 2),
        "avg_hold_minutes": int(t["hold_minutes"].mean()),
        "total_r": round(float(r.sum()), 2),
        "by_side": group("side"),
        "by_regime": group("regime"),
        "by_exit_reason": group("exit_reason"),
        "by_hour": group("hour"),
        "equity": [{"time": et, "pnl": round(float(v), 2), "r": round(float(rr), 2)} for et, v, rr in zip(t["exit_time"], eq, eq_r)],
    }
