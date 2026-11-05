from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from .. import settings_store
from ..config import BASE_DIR, settings
from ..data import options as opt
from ..data.instruments import instruments
from ..data.store import get_candles, get_provider, reset_provider
from ..data.symbols import is_index, normalize
from ..db.models import ScanState, SignalLog, Watchlist
from ..db.session import SessionLocal
from ..market_hours import is_market_open
from ..scanner import analyze_symbol, scan_once
from ..strategy.backtest import run_backtest
from ..strategy.engine import StrategyConfig, compute_features, generate_signals, latest_state
from ..strategy.optimize import DEFAULT_GRID, optimize
from ..strategy.whatif import simulate_what_if
from .. import notify, paper
from .schemas import AlertSettings, BacktestRequest, OptimizeRequest, PaperOpen, PaperSettings, ProviderUpdate, WatchlistAdd, WhatIfRequest

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _ts(ts: pd.Timestamp) -> int:
    """Epoch seconds of the IST wall-clock time *as if UTC*, which is what lightweight-charts needs to label bars in IST."""
    return int(ts.value // 10**9)


def _clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    return v


# ----- status ---------------------------------------------------------------------------------------
@router.get("/status")
def status():
    prov = get_provider().status()
    return {
        "server_time": datetime.now().isoformat(),
        "market_open": is_market_open(),
        "provider": prov,
        "instruments_loaded": instruments.loaded,
        "nifty_lot_size": instruments.lot_size("NIFTY"),
        "nifty_expiries": [d.isoformat() for d in instruments.expiries("NIFTY")[:4]],
        "scan_interval_seconds": settings.scan_interval_seconds,
    }


# ----- live analysis ----------------------------------------------------------------------------
@router.get("/analyze")
def analyze(symbol: str = "NIFTY", days: int = Query(default=10, ge=2, le=60), interval: str = "5m"):
    symbol = normalize(symbol)
    cfg = settings_store.get_config({"interval": interval})
    df = get_candles(symbol, cfg.interval, days + 2)
    if df.empty or len(df) < 60:
        raise HTTPException(404, f"No candle data for {symbol}. Check the symbol (e.g. NIFTY, BANKNIFTY, RELIANCE).")
    f = compute_features(df, cfg)
    f, signals = generate_signals(f, cfg)
    state = latest_state(f, cfg)
    if state["active"]:
        a = state["active"]
        pick = opt.select_option(symbol, a["entry"], a["side"], datetime.fromisoformat(a["signal_time"]), cfg.hold_days, cfg.moneyness)
        a["option"] = pick.to_dict() if pick else None
        a["suggested_qty"] = (pick.lot_size or 0) * cfg.lots if pick else None
    cols = ["open", "high", "low", "close", "volume", "st", "st_dir", "vwap", "ema_f", "ema_s", "atr", "rsi", "pivot", "bc", "tc",
            "r1", "r2", "s1", "s2", "or_high", "or_low", "score_CE", "score_PE", "ok_CE", "ok_PE"]
    bars = []
    for ts, r in f[cols].iterrows():
        d = {"time": _ts(ts), "iso": ts.isoformat()}
        for c in cols:
            v = r[c]
            d[c] = None if pd.isna(v) else (bool(v) if c.startswith("ok_") else round(float(v), 2))
        bars.append(d)
    sig = []
    for s in (signals.to_dict("records") if not signals.empty else []):
        sig.append({**{k: (v.isoformat() if hasattr(v, "isoformat") else _clean(v)) for k, v in s.items()}, "t": _ts(s["time"])})
    last_day = f.index[-1].normalize()
    day_f = f[f["day"] == last_day]
    cpr_today = {k: _clean(round(float(day_f.iloc[0][k]), 2)) if pd.notna(day_f.iloc[0][k]) else None
                 for k in ("pivot", "bc", "tc", "r1", "r2", "r3", "s1", "s2", "s3", "prev_high", "prev_low", "prev_close")}
    return {
        "symbol": symbol,
        "interval": interval,
        "config": cfg.model_dump(),
        "state": state,
        "cpr_today": cpr_today,
        "bars": bars,
        "signals": sig,
        "lot_size": instruments.lot_size(symbol),
        "has_options": instruments.has_options(symbol),
        "stale": (datetime.now() - f.index[-1].to_pydatetime()).total_seconds() > 20 * 60,
    }


@router.get("/option/pick")
def option_pick(symbol: str, side: str, spot: float, moneyness: str = "ATM", hold_days: int = 1):
    pick = opt.select_option(normalize(symbol), spot, side.upper(), datetime.now(), hold_days, moneyness)
    if not pick:
        raise HTTPException(404, "no option contract found")
    return pick.to_dict()


# ----- backtest / optimize / what-if ------------------------------------------------------------
@router.post("/backtest")
def backtest(req: BacktestRequest):
    cfg = settings_store.get_config(req.config)
    try:
        return run_backtest(normalize(req.symbol), req.days, cfg, include_paths=req.include_paths)
    except Exception as exc:
        log.exception("backtest failed")
        raise HTTPException(500, str(exc))


@router.post("/backtest/optimize")
def backtest_optimize(req: OptimizeRequest):
    cfg = settings_store.get_config(req.config)
    try:
        return optimize(normalize(req.symbol), req.days, cfg, req.grid, req.train_fraction, req.price_options)
    except Exception as exc:
        log.exception("optimize failed")
        raise HTTPException(500, str(exc))


@router.get("/backtest/optimize/grid")
def default_grid():
    return DEFAULT_GRID


@router.post("/whatif")
def whatif(req: WhatIfRequest):
    cfg = settings_store.get_config(req.config)
    try:
        return simulate_what_if(normalize(req.symbol), req.at.replace(tzinfo=None), req.side.upper() if req.side else None, cfg)
    except Exception as exc:
        log.exception("what-if failed")
        raise HTTPException(500, str(exc))


# ----- watchlist --------------------------------------------------------------------------------
@router.get("/watchlist")
def watchlist():
    with SessionLocal() as db:
        rows = db.execute(select(Watchlist).order_by(Watchlist.added_at)).scalars().all()
        states = {s.symbol: s for s in db.execute(select(ScanState)).scalars().all()}
    out = []
    for w in rows:
        s = states.get(w.symbol)
        out.append(
            {
                "symbol": w.symbol,
                "enabled": w.enabled,
                "added_at": w.added_at.isoformat(),
                "state": s.state if s else "PENDING",
                "scanned_at": s.scanned_at.isoformat() if s else None,
                "error": s.error if s else None,
                "data": s.payload if s else {},
            }
        )
    return {"market_open": is_market_open(), "items": out}


@router.post("/watchlist")
def watchlist_add(req: WatchlistAdd):
    sym = normalize(req.symbol)
    if not re.fullmatch(r"[A-Z0-9&\-]{1,20}", sym):
        raise HTTPException(400, "invalid symbol")
    with SessionLocal() as db:
        if db.execute(select(Watchlist).where(Watchlist.symbol == sym)).scalar():
            raise HTTPException(409, f"{sym} already in watchlist")
        db.add(Watchlist(symbol=sym))
        db.commit()
    # evaluate immediately so the row is not blank
    from ..scanner import _store_state, evaluate_symbol

    try:
        st, state, _kind = evaluate_symbol(sym, settings_store.get_config())
        _store_state(sym, st, state, None)
    except Exception as exc:
        _store_state(sym, "ERROR", {}, str(exc))
    return {"ok": True, "symbol": sym}


@router.delete("/watchlist/{symbol}")
def watchlist_remove(symbol: str):
    sym = normalize(symbol)
    with SessionLocal() as db:
        row = db.execute(select(Watchlist).where(Watchlist.symbol == sym)).scalar()
        if not row:
            raise HTTPException(404, "not in watchlist")
        db.delete(row)
        st = db.get(ScanState, sym)
        if st:
            db.delete(st)
        db.commit()
    return {"ok": True}


@router.post("/watchlist/scan")
def watchlist_scan():
    return scan_once(force=True)


@router.get("/signals")
def signal_log(limit: int = 100, symbol: str | None = None):
    with SessionLocal() as db:
        q = select(SignalLog).order_by(SignalLog.signal_time.desc()).limit(limit)
        if symbol:
            q = q.where(SignalLog.symbol == normalize(symbol))
        rows = db.execute(q).scalars().all()
    return [
        {"id": r.id, "symbol": r.symbol, "signal_time": r.signal_time.isoformat(), "side": r.side, "score": r.score, "entry": r.entry,
         "stop_loss": r.stop_loss, "target": r.target, "option_symbol": r.option_symbol, "payload": r.payload}
        for r in rows
    ]


# ----- stocks (daily swing / positional engine) ---------------------------------------------------
@router.get("/stock")
def stock_analysis(symbol: str, strategy: str | None = None, target_rr: float | None = None, max_hold_days: int | None = None,
                   exit_mode: str | None = None, refresh: bool = False):
    from ..swing.analyze import analyze_stock, get_swing_config
    from ..swing.strategies import RULES

    sym = normalize(symbol)
    if is_index(sym):
        raise HTTPException(400, f"{sym} is an index: use the Live Signal tab for the intraday options strategy")
    if strategy and strategy not in RULES:
        raise HTTPException(400, f"unknown strategy {strategy}; choose from {list(RULES)}")
    cfg = get_swing_config({"strategy": strategy, "target_rr": target_rr, "max_hold_days": max_hold_days, "exit_mode": exit_mode})
    try:
        return analyze_stock(sym, cfg, use_cache=not refresh)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    except Exception as exc:
        log.exception("stock analysis failed")
        raise HTTPException(500, str(exc))


@router.get("/stock/strategies")
def stock_strategies():
    from ..swing.strategies import REGIMES, RULE_NOTES, RULES

    return {"short_term": {k: RULE_NOTES.get(k, "") for k in RULES}, "regimes": list(REGIMES)}


@router.get("/settings/swing")
def get_swing_settings():
    from ..swing.analyze import get_swing_config
    from ..swing.strategies import SwingConfig

    return {"config": get_swing_config().model_dump(), "defaults": SwingConfig().model_dump()}


@router.put("/settings/swing")
def put_swing_settings(values: dict):
    from ..swing.analyze import save_swing_config

    try:
        return save_swing_config(values).model_dump()
    except Exception as exc:
        raise HTTPException(400, str(exc))


# ----- paper trading ----------------------------------------------------------------------------
@router.get("/paper")
def paper_summary():
    return paper.summary()


@router.post("/paper/open")
def paper_open(req: PaperOpen):
    try:
        return paper.open_trade(normalize(req.symbol), req.side.upper() if req.side else None, req.lots)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        log.exception("paper open failed")
        raise HTTPException(500, str(exc))


@router.post("/paper/close/{trade_id}")
def paper_close(trade_id: int):
    try:
        return paper.close_trade(trade_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@router.post("/paper/mtm")
def paper_mtm():
    return paper.mark_to_market()


@router.put("/paper/settings")
def paper_put_settings(req: PaperSettings):
    return paper.save_paper_settings(req.model_dump())


@router.delete("/paper")
def paper_reset():
    return {"deleted": paper.delete_all()}


# ----- alerts -----------------------------------------------------------------------------------
@router.get("/alerts")
def alerts(after: int = 0, limit: int = Query(default=50, ge=1, le=500)):
    return {"settings": notify.alert_settings(), "items": notify.recent(after, limit)}


@router.put("/alerts/settings")
def put_alert_settings(req: AlertSettings):
    return notify.save_alert_settings(req.model_dump())


@router.post("/alerts/test")
def alert_test():
    """Fires a sample alert so the desktop toast, browser notification and sound can be checked."""
    return notify.push("test", "NIFTY", "NIFTY: BUY CALL signal (test)",
                       "Entry 25,000.00 · SL 24,950.00 · Target 25,075.00\nNIFTY25NOV25000CE · 10:35",
                       side="CE", payload={"test": True}, force=True)


@router.delete("/alerts")
def alerts_clear():
    return {"deleted": notify.clear()}


# ----- settings ---------------------------------------------------------------------------------
@router.get("/settings/strategy")
def get_strategy_settings():
    return {"config": settings_store.get_config().model_dump(), "defaults": StrategyConfig().model_dump()}


@router.put("/settings/strategy")
def put_strategy_settings(values: dict):
    try:
        cfg = settings_store.save_config(values)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    return cfg.model_dump()


@router.delete("/settings/strategy")
def reset_strategy_settings():
    return settings_store.reset_config().model_dump()


@router.get("/settings/provider")
def get_provider_settings():
    return {
        "data_provider": settings.data_provider,
        "has_access_token": bool(settings.groww_access_token),
        "has_api_key": bool(settings.groww_api_key and settings.groww_api_secret),
        "has_totp": bool(settings.groww_totp_token and settings.groww_totp_secret),
        "status": get_provider().status(),
    }


@router.put("/settings/provider")
def put_provider_settings(req: ProviderUpdate):
    """Writes credentials to backend/.env (local only) and re-initialises the provider."""
    env_path: Path = BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updates = {k.upper(): v for k, v in req.model_dump().items() if v is not None}
    for key, val in updates.items():
        setattr(settings, key.lower(), val)
        pattern = re.compile(rf"^{key}=")
        lines = [l for l in lines if not pattern.match(l)]
        lines.append(f"{key}={val}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    reset_provider()
    return get_provider_settings()
