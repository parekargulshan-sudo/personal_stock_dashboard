"""Background watchlist scanner. Every `scan_interval_seconds` during market hours it re-evaluates the
strategy for each watchlist symbol, stores the state for the UI and logs every new signal."""
from __future__ import annotations

import logging
import threading
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import settings
from .data import options as opt
from .data.store import get_candles
from .data.symbols import is_index
from .db.models import ScanState, SignalLog, Watchlist
from .db.session import SessionLocal
from .market_hours import is_market_open
from .settings_store import get_config
from .strategy.engine import StrategyConfig, compute_features, generate_signals, latest_state

log = logging.getLogger(__name__)
_lock = threading.Lock()


def analyze_symbol(symbol: str, cfg: StrategyConfig, days: int = 12) -> dict:
    """Full strategy evaluation for one symbol: latest state + option pick + today's signals."""
    df = get_candles(symbol, cfg.interval, days)
    if df.empty or len(df) < 60:
        raise ValueError(f"not enough candles for {symbol}")
    f = compute_features(df, cfg)
    f, signals = generate_signals(f, cfg)
    state = latest_state(f, cfg)
    if state["active"]:
        a = state["active"]
        pick = opt.select_option(symbol, a["entry"], a["side"], datetime.fromisoformat(a["signal_time"]), cfg.hold_days, cfg.moneyness)
        a["option"] = pick.to_dict() if pick else None
        if pick:
            a["suggested_qty"] = (pick.lot_size or 0) * cfg.lots
    today = f.index[-1].normalize()
    todays = signals[signals["time"] >= today] if not signals.empty else signals
    state["today_signals"] = [
        {**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in s.items()}} for s in todays.to_dict("records")
    ]
    state["bars"] = int(len(f))
    state["last_candle"] = f.index[-1].isoformat()
    state["stale"] = (datetime.now() - f.index[-1].to_pydatetime()).total_seconds() > 20 * 60
    return state


def evaluate_symbol(symbol: str, cfg: StrategyConfig) -> tuple[str, dict, str]:
    """(state, payload, kind). Indices run the intraday options strategy, stocks the daily swing engine."""
    if is_index(symbol):
        state = analyze_symbol(symbol, cfg)
        active = state.get("active")
        if active and active["status"] in ("FRESH", "RUNNING"):
            st = f"{active['side']}_BUY"
        elif active:
            st = f"{active['side']}_{active['status']}"
        elif state["regime"] == "wide" and cfg.block_wide_cpr:
            st = "AVOID"
        else:
            st = "NONE"
        state["kind"] = "index"
        return st, state, "index"
    from .swing.analyze import analyze_stock

    a = analyze_stock(symbol, include_bars=False, include_trades=False)
    a["kind"] = "equity"
    st_sig, mt_sig, lt_sig = a["short_term"]["signal"], a["medium_term"]["signal"], a["long_term"]["signal"]
    if st_sig == "BUY":
        st = "SWING_BUY"
    elif mt_sig == "BUY" or lt_sig == "BUY":
        st = "MT_BUY" if mt_sig == "BUY" else "LT_BUY"
    elif "REDUCE" in (mt_sig, lt_sig):
        st = "REDUCE"
    elif st_sig == "WAIT":
        st = "WAIT"
    elif "HOLD" in (mt_sig, lt_sig):
        st = "HOLD"
    else:
        st = "NONE"
    return st, a, "equity"


def scan_once(force: bool = False) -> dict:
    if not force and not settings.scan_outside_market_hours and not is_market_open():
        return {"skipped": "market closed"}
    if not _lock.acquire(blocking=False):
        return {"skipped": "scan already running"}
    try:
        cfg = get_config()
        with SessionLocal() as db:
            symbols = [w.symbol for w in db.execute(select(Watchlist).where(Watchlist.enabled == True)).scalars()]  # noqa: E712
        results = {}
        for sym in symbols:
            try:
                st, state, kind = evaluate_symbol(sym, cfg)
                _store_state(sym, st, state, None)
                if kind == "equity":
                    _handle_swing_signal(sym, state)
                else:
                    active = state.get("active")
                    if active:
                        new_signal = _log_signal(sym, active)
                        if new_signal and st.endswith("_BUY") and active["status"] == "FRESH" and _is_live_signal(active):
                            _notify_signal(sym, active)
                            _auto_paper_trade(sym, active)
                results[sym] = st
            except Exception as exc:
                log.warning("scan failed for %s: %s", sym, exc)
                _store_state(sym, "ERROR", {}, str(exc))
                results[sym] = "ERROR"
        return {"scanned_at": datetime.now().isoformat(), "results": results}
    finally:
        _lock.release()


def _store_state(symbol: str, state: str, payload: dict, error: str | None) -> None:
    with SessionLocal() as db:
        row = db.get(ScanState, symbol)
        if row is None:
            row = ScanState(symbol=symbol)
            db.add(row)
        row.scanned_at = datetime.now()
        row.state = state
        row.payload = payload
        row.error = error
        db.commit()


def _is_live_signal(active: dict, max_age_minutes: int = 30) -> bool:
    """Only a signal from the last few bars is worth an alert / auto trade; the first scan after a restart
    also logs older signals from the stored history, and those must stay silent."""
    try:
        age = (datetime.now() - datetime.fromisoformat(active["signal_time"])).total_seconds() / 60
    except Exception:
        return False
    return 0 <= age <= max_age_minutes or settings.scan_outside_market_hours


def _notify_signal(symbol: str, active: dict) -> None:
    from . import notify

    try:
        notify.signal_alert(symbol, active)
    except Exception as exc:
        log.warning("signal alert failed for %s: %s", symbol, exc)


def _auto_paper_trade(symbol: str, active: dict) -> None:
    from . import paper

    try:
        if not paper.paper_settings().get("auto_trade"):
            return
        paper.open_trade(symbol, active["side"], None, source="auto", signal_time=datetime.fromisoformat(active["signal_time"]),
                         levels={"stop_loss": active["stop_loss"], "target": active["target"]})
        log.info("auto paper trade opened for %s %s", symbol, active["side"])
    except Exception as exc:
        log.info("auto paper trade skipped for %s: %s", symbol, exc)


def _handle_swing_signal(symbol: str, a: dict) -> None:
    """Log a fresh daily swing signal once and alert on it."""
    act = a["short_term"].get("active")
    if not act or act["status"] != "FRESH":
        return
    with SessionLocal() as db:
        try:
            db.add(SignalLog(symbol=symbol, signal_time=datetime.fromisoformat(act["signal_date"] + "T15:30:00"), side=act["side"],
                             score=float(a["short_term"]["confidence"]), entry=act["entry"], stop_loss=act["stop"], target=act["target"],
                             option_symbol=None, payload={"kind": "swing", "strategy": a["short_term"]["strategy"], "horizon": a["short_term"]["horizon"],
                                                          "reasons": a["short_term"]["reasons"], "medium": a["medium_term"]["signal"], "long": a["long_term"]["signal"]}))
            db.commit()
        except IntegrityError:
            db.rollback()
            return
    from . import notify

    try:
        notify.swing_alert(symbol, a)
    except Exception as exc:
        log.warning("swing alert failed for %s: %s", symbol, exc)


def _log_signal(symbol: str, active: dict) -> bool:
    """Insert the signal if it is new. Returns True when it was not logged before."""
    with SessionLocal() as db:
        try:
            db.add(
                SignalLog(
                    symbol=symbol,
                    signal_time=datetime.fromisoformat(active["signal_time"]),
                    side=active["side"],
                    score=active["score"],
                    entry=active["entry"],
                    stop_loss=active["stop_loss"],
                    target=active["target"],
                    option_symbol=(active.get("option") or {}).get("trading_symbol"),
                    payload={k: v for k, v in active.items() if k != "reasons"} | {"reasons": active.get("reasons", [])},
                )
            )
            db.commit()
            return True
        except IntegrityError:
            db.rollback()  # already logged
            return False


def _paper_mtm():
    if settings.scan_outside_market_hours or is_market_open():
        from . import paper

        try:
            paper.mark_to_market()
        except Exception as exc:
            log.warning("paper mark-to-market failed: %s", exc)


def start_scheduler():
    from apscheduler.schedulers.background import BackgroundScheduler

    sched = BackgroundScheduler(timezone="Asia/Kolkata")
    sched.add_job(scan_once, "interval", seconds=settings.scan_interval_seconds, id="watchlist_scan", max_instances=1, coalesce=True)
    sched.add_job(_paper_mtm, "interval", seconds=settings.scan_interval_seconds, id="paper_mtm", max_instances=1, coalesce=True)
    sched.add_job(lambda: scan_once(force=True), "date", run_date=datetime.now(), id="initial_scan")
    sched.start()
    return sched
