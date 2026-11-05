"""Paper trading: simulated option positions managed with the live strategy rules.

- open_trade: fills at the latest price during market hours, otherwise queues for the next session's open
- mark_to_market: replays every PENDING/OPEN trade over the candles since its fill with the same
  stop / target / scale-out / time-exit logic as the backtester, prices the option leg, and closes
  trades whose rules have triggered
- auto mode: the scanner opens a paper trade for every fresh watchlist signal
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, time, timedelta

import pandas as pd
from sqlalchemy import select

from .data import options as opt
from .data.store import get_candles, get_vix_series
from .db.models import PaperTrade
from .db.session import SessionLocal
from .market_hours import is_market_open
from . import notify
from .settings_store import get_config, get_kv, set_kv
from .strategy.backtest import price_option_leg, simulate_trade
from .strategy.engine import StrategyConfig, _levels, compute_features, generate_signals, latest_state

log = logging.getLogger(__name__)
_lock = threading.Lock()
PAPER_KEY = "paper_settings"
DEFAULTS = {"capital": 200000.0, "auto_trade": False, "lots": 2, "max_open": 3}


def paper_settings() -> dict:
    return {**DEFAULTS, **get_kv(PAPER_KEY)}


def save_paper_settings(values: dict) -> dict:
    cur = paper_settings()
    cur.update({k: v for k, v in values.items() if k in DEFAULTS and v is not None})
    set_kv(PAPER_KEY, cur)
    return cur


# ----- opening ---------------------------------------------------------------------------------------
def open_trade(symbol: str, side: str | None, lots: int | None, source: str = "manual", signal_time: datetime | None = None,
               levels: dict | None = None) -> dict:
    """Create a paper trade. If `levels` (entry/stop/target from a signal) is not given, the current
    strategy state for the symbol is used; with side=None the strategy's active setup decides the direction."""
    cfg = get_config()
    ps = paper_settings()
    lots = int(lots or ps["lots"])
    with SessionLocal() as db:
        open_count = db.execute(select(PaperTrade).where(PaperTrade.status.in_(["PENDING", "OPEN"]))).scalars().all()
        if any(t.symbol == symbol for t in open_count):
            raise ValueError(f"{symbol} already has an open paper trade")
        if len(open_count) >= int(ps["max_open"]):
            raise ValueError(f"max open paper trades ({ps['max_open']}) reached")

    df = get_candles(symbol, cfg.interval, 12)
    if df.empty:
        raise ValueError(f"no candles for {symbol}")
    f = compute_features(df, cfg)
    f, _ = generate_signals(f, cfg)
    state = latest_state(f, cfg)
    last = f.iloc[-1]
    spot = float(last["close"])

    if levels is None:
        active = state.get("active")
        if side is None:
            if not active or active["status"] not in ("FRESH", "RUNNING"):
                raise ValueError("no active strategy setup for this symbol; choose CE or PE explicitly")
            side = active["side"]
        if active and active["side"] == side and active["status"] in ("FRESH", "RUNNING"):
            levels = {k: active[k] for k in ("stop_loss", "target")}
            signal_time = signal_time or datetime.fromisoformat(active["signal_time"])
        else:
            lv = _levels(last, side, cfg, entry=spot)
            levels = {"stop_loss": lv["stop_loss"], "target": lv["target"]}
    side = side.upper()
    now = datetime.now()
    market_open = is_market_open(now)
    if market_open:
        fill_time, entry_spot, status = now, spot, "OPEN"
    else:
        # queue for the next session open; filled by mark_to_market at that bar's open
        nxt = now.replace(hour=9, minute=15, second=0, microsecond=0)
        if now.time() > time(9, 15):
            nxt += timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        fill_time, entry_spot, status = nxt, None, "PENDING"
    pick = opt.select_option(symbol, spot, side, fill_time, cfg.hold_days, cfg.moneyness)
    if pick is None:
        raise ValueError("no option contract found")
    scale_out = cfg.scale_out and lots >= 2
    snapshot = cfg.model_copy(update={"lots": lots, "scale_out": scale_out, "fill": "close"}).model_dump()
    with SessionLocal() as db:
        t = PaperTrade(
            symbol=symbol, side=side, status=status, source=source, requested_at=now, signal_time=signal_time,
            fill_time=fill_time if status == "OPEN" else fill_time, entry_spot=entry_spot,
            stop_spot=float(levels["stop_loss"]), target_spot=float(levels["target"]),
            lots=lots, qty=(pick.lot_size or 0) * lots, option=pick.to_dict(), config=snapshot,
            note=None if market_open else f"market closed: queued for {fill_time:%Y-%m-%d} 09:15 open",
        )
        db.add(t)
        db.commit()
        tid = t.id
        _alert("paper_open", t)
    mark_to_market()
    with SessionLocal() as db:
        return _row(db.get(PaperTrade, tid))


# ----- mark to market --------------------------------------------------------------------------------
def _replay(t: PaperTrade, f: pd.DataFrame, cfg: StrategyConfig, vix) -> dict | None:
    """Re-simulate the trade from its fill bar over the candles seen so far."""
    fill = pd.Timestamp(t.fill_time)
    if t.status == "PENDING":
        later = f.index[f.index >= fill]
        if len(later) == 0:
            return None
        i = f.index.get_loc(later[0])
        entry = float(f["open"].iloc[i])
        fill_time = later[0].to_pydatetime()
        # levels were computed against the pre-fill spot: shift them by the gap so risk is preserved
        gap = entry - (t.entry_spot if t.entry_spot else entry)
        stop, target = t.stop_spot + gap, t.target_spot + gap
    else:
        bars_before = f.index[f.index <= fill]
        if len(bars_before) == 0:
            return None
        i = f.index.get_loc(bars_before[-1])
        entry, fill_time, stop, target = float(t.entry_spot), t.fill_time, t.stop_spot, t.target_spot
    tr = simulate_trade(f, i, t.side, cfg, stop=stop, target=target, entry=entry, fixed_levels=True)
    if tr is None:
        return None
    tr["symbol"] = t.symbol
    tr["entry_time"] = fill_time.isoformat()
    tr.update(price_option_leg(t.symbol, tr, cfg, f, vix))
    tr.pop("_i_entry", None)
    tr.pop("_i_exit", None)
    tr["path"] = tr.get("path", [])[-80:]
    tr["fill_time"] = fill_time.isoformat()
    tr["entry"] = round(entry, 2)
    tr["stop_loss"], tr["target"] = round(stop, 2), round(target, 2)
    return tr


def mark_to_market() -> dict:
    if not _lock.acquire(blocking=False):
        return {"skipped": "mtm running"}
    try:
        with SessionLocal() as db:
            trades = db.execute(select(PaperTrade).where(PaperTrade.status.in_(["PENDING", "OPEN"]))).scalars().all()
            feats: dict[str, pd.DataFrame] = {}
            vix_cache = {}
            updated = 0
            events: list[tuple[str, PaperTrade]] = []
            for t in trades:
                cfg = StrategyConfig(**t.config)
                if t.symbol not in feats:
                    df = get_candles(t.symbol, cfg.interval, 12)
                    if df.empty:
                        continue
                    ff = compute_features(df, cfg)
                    ff, _ = generate_signals(ff, cfg)
                    feats[t.symbol] = ff
                if t.symbol == "NIFTY" and "vix" not in vix_cache:
                    vix_cache["vix"] = get_vix_series(30)
                try:
                    res = _replay(t, feats[t.symbol], cfg, vix_cache.get("vix") if t.symbol == "NIFTY" else None)
                except Exception as exc:
                    log.warning("paper replay failed for %s: %s", t.symbol, exc)
                    continue
                if res is None:
                    continue
                filled = closed = False
                if t.status == "PENDING":
                    t.status = "OPEN"
                    t.fill_time = datetime.fromisoformat(res["fill_time"])
                    t.entry_spot, t.stop_spot, t.target_spot = res["entry"], res["stop_loss"], res["target"]
                    t.note = "filled at next session open"
                    filled = True
                t.result = res
                if res["exit_reason"] == "OPEN":
                    t.unrealized_pnl = res.get("net_pnl")
                else:
                    t.status = "CLOSED"
                    t.exit_time = datetime.fromisoformat(res["exit_time"])
                    t.exit_reason = res["exit_reason"]
                    t.net_pnl = res.get("net_pnl")
                    t.unrealized_pnl = None
                    closed = True
                updated += 1
                if filled:
                    events.append(("paper_fill", t))
                if closed:
                    events.append(("paper_close", t))
            db.commit()
            for kind, t in events:  # after commit: the alert insert needs the SQLite write lock
                _alert(kind, t)
        return {"updated": updated, "at": datetime.now().isoformat()}
    finally:
        _lock.release()


def _alert(kind: str, t: PaperTrade) -> None:
    try:
        notify.paper_alert(kind, t)
    except Exception as exc:
        log.warning("paper alert failed: %s", exc)


def close_trade(trade_id: int, reason: str = "MANUAL") -> dict:
    mark_to_market()
    with SessionLocal() as db:
        t = db.get(PaperTrade, trade_id)
        if t is None:
            raise ValueError("trade not found")
        if t.status == "CLOSED":
            return _row(t)
        if t.status == "PENDING":
            t.status = "CLOSED"
            t.exit_reason = "CANCELLED"
            t.net_pnl = 0.0
            db.commit()
            return _row(t)
        res = dict(t.result or {})
        res["exit_reason"] = reason
        res["exit_time"] = datetime.now().isoformat()
        t.status = "CLOSED"
        t.exit_time = datetime.now()
        t.exit_reason = reason
        t.net_pnl = res.get("net_pnl")
        t.unrealized_pnl = None
        t.result = res
        db.commit()
        return _row(t)


def delete_all() -> int:
    with SessionLocal() as db:
        n = db.query(PaperTrade).delete()
        db.commit()
        return n


# ----- reporting -------------------------------------------------------------------------------------
def _row(t: PaperTrade) -> dict:
    r = t.result or {}
    return {
        "id": t.id, "symbol": t.symbol, "side": t.side, "status": t.status, "source": t.source,
        "requested_at": t.requested_at.isoformat(), "signal_time": t.signal_time.isoformat() if t.signal_time else None,
        "fill_time": t.fill_time.isoformat() if t.fill_time else None, "entry_spot": t.entry_spot,
        "stop_spot": t.stop_spot, "target_spot": t.target_spot, "lots": t.lots, "qty": t.qty, "option": t.option,
        "exit_time": t.exit_time.isoformat() if t.exit_time else None, "exit_reason": t.exit_reason,
        "net_pnl": t.net_pnl, "unrealized_pnl": t.unrealized_pnl, "note": t.note, "updated_at": t.updated_at.isoformat(),
        "last_spot": r.get("exit"), "premium_entry": r.get("premium_entry"), "premium_now": r.get("premium_exit"),
        "partial_exit": r.get("partial_exit"), "premium_partial": r.get("premium_partial"), "scale_out_level": r.get("scale_out_level"),
        "pnl_points": r.get("pnl_points"), "r_multiple": r.get("r_multiple"), "charges": r.get("charges"), "gross_pnl": r.get("gross_pnl"),
        "price_source": r.get("price_source"), "iv_used": r.get("iv_used"), "mfe_points": r.get("mfe_points"), "mae_points": r.get("mae_points"),
        "scale_out": bool((t.config or {}).get("scale_out")), "path": r.get("path", []),
    }


def summary() -> dict:
    ps = paper_settings()
    with SessionLocal() as db:
        rows = db.execute(select(PaperTrade).order_by(PaperTrade.requested_at.desc())).scalars().all()
        items = [_row(t) for t in rows]
    closed = [i for i in items if i["status"] == "CLOSED" and i["net_pnl"] is not None]
    open_ = [i for i in items if i["status"] in ("OPEN", "PENDING")]
    realized = sum(i["net_pnl"] for i in closed)
    unreal = sum(i["unrealized_pnl"] or 0 for i in open_)
    wins = [i for i in closed if i["net_pnl"] > 0]
    equity = []
    cum = 0.0
    for i in sorted(closed, key=lambda x: x["exit_time"] or ""):
        cum += i["net_pnl"]
        equity.append({"time": i["exit_time"], "pnl": round(cum, 2), "r": 0})
    return {
        "settings": ps,
        "market_open": is_market_open(),
        "capital": ps["capital"],
        "realized_pnl": round(realized, 2),
        "unrealized_pnl": round(unreal, 2),
        "equity_value": round(ps["capital"] + realized + unreal, 2),
        "closed_trades": len(closed),
        "win_rate": round(len(wins) / len(closed) * 100, 1) if closed else None,
        "avg_r": round(sum(i["r_multiple"] or 0 for i in closed) / len(closed), 2) if closed else None,
        "open": open_,
        "closed": closed,
        "equity": equity,
    }
