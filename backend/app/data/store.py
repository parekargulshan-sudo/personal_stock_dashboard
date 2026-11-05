"""Candle access layer: provider selection, in-memory TTL cache and SQLite persistence.

Call `get_candles(symbol, interval, days)` from anywhere. It merges whatever the live provider
returns with candles already stored in SQLite, so history accumulates beyond Yahoo's rolling window.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import delete, select

from ..config import settings
from ..db.models import Candle
from ..db.session import SessionLocal
from .base import DataProvider, clean_candles, empty_candles
from .symbols import normalize
from .yahoo import YahooProvider

log = logging.getLogger(__name__)

_provider: DataProvider | None = None
_yahoo_fallback: YahooProvider | None = None
_provider_lock = threading.Lock()
_mem: dict[tuple, tuple[float, pd.DataFrame]] = {}
_mem_lock = threading.Lock()

MEM_TTL_SECONDS = 45


def get_provider() -> DataProvider:
    global _provider
    with _provider_lock:
        if _provider is None:
            if settings.data_provider.lower() == "groww":
                try:
                    from .groww import GrowwProvider

                    _provider = GrowwProvider()
                    log.info("using Groww data provider")
                except Exception as exc:
                    log.error("Groww provider unavailable (%s); falling back to Yahoo", exc)
                    _provider = YahooProvider()
                    _provider.status = lambda: {"provider": "yahoo", "connected": True, "note": f"Groww init failed: {exc}"}  # type: ignore[method-assign]
            else:
                _provider = YahooProvider()
        return _provider


def _fallback() -> YahooProvider:
    global _yahoo_fallback
    if _yahoo_fallback is None:
        _yahoo_fallback = YahooProvider()
    return _yahoo_fallback


def reset_provider() -> None:
    global _provider
    with _provider_lock:
        _provider = None
    with _mem_lock:
        _mem.clear()


# ----- sqlite persistence ----------------------------------------------------------------------
def _load_db(symbol: str, interval: str, start: datetime) -> pd.DataFrame:
    with SessionLocal() as db:
        rows = db.execute(
            select(Candle.ts, Candle.open, Candle.high, Candle.low, Candle.close, Candle.volume)
            .where(Candle.symbol == symbol, Candle.interval == interval, Candle.ts >= start)
            .order_by(Candle.ts)
        ).all()
    if not rows:
        return empty_candles()
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"]).set_index("ts")
    df.index = pd.DatetimeIndex(df.index)
    return clean_candles(df)


def _save_db(symbol: str, interval: str, df: pd.DataFrame) -> None:
    if df.empty:
        return
    with SessionLocal() as db:
        existing = set(
            db.execute(
                select(Candle.ts).where(Candle.symbol == symbol, Candle.interval == interval, Candle.ts >= df.index.min().to_pydatetime())
            ).scalars()
        )
        new = df[~df.index.isin(existing)]
        if interval != "1d":
            # the last candle of the latest session may still be forming: drop it so we never persist a partial bar
            last_day = df.index[-1].date()
            today = datetime.now().date()
            if last_day == today and datetime.now().time() < pd.Timestamp("15:35").time():
                new = new[new.index < df.index[-1]]
        if new.empty:
            return
        db.add_all(
            Candle(symbol=symbol, interval=interval, ts=ts.to_pydatetime(), open=float(r.open), high=float(r.high),
                   low=float(r.low), close=float(r.close), volume=float(r.volume))
            for ts, r in new.iterrows()
        )
        db.commit()


def clear_db(symbol: str | None = None) -> int:
    with SessionLocal() as db:
        stmt = delete(Candle) if symbol is None else delete(Candle).where(Candle.symbol == normalize(symbol))
        n = db.execute(stmt).rowcount
        db.commit()
        return n


# ----- public API ------------------------------------------------------------------------------
def get_candles(symbol: str, interval: str = "5m", days: int = 30, persist: bool = True, end: datetime | None = None) -> pd.DataFrame:
    """Candles for the last `days` calendar days ending now (or `end`)."""
    symbol = normalize(symbol)
    end = end or datetime.now()
    start = end - timedelta(days=days)
    key = (symbol, interval, days, end.strftime("%Y%m%d%H%M") if end else None)
    with _mem_lock:
        hit = _mem.get(key)
        if hit and time.time() - hit[0] < MEM_TTL_SECONDS:
            return hit[1]

    prov = get_provider()
    live = prov.get_candles(symbol, interval, start, end)
    if live.empty and prov.name != "yahoo":
        # e.g. Groww login works but the account has no data access: keep the dashboard usable
        try:
            live = _fallback().get_candles(symbol, interval, start, end)
        except Exception as exc:
            log.warning("yahoo fallback failed for %s: %s", symbol, exc)
    stored = _load_db(symbol, interval, start) if persist else empty_candles()
    if not live.empty and persist:
        try:
            _save_db(symbol, interval, live)
        except Exception as exc:
            log.warning("candle persist failed for %s: %s", symbol, exc)
    if live.empty and stored.empty:
        df = empty_candles()
    elif stored.empty:
        df = live
    else:
        df = clean_candles(pd.concat([stored, live]))  # live wins on duplicate timestamps
    df = df[(df.index >= pd.Timestamp(start)) & (df.index <= pd.Timestamp(end))]
    with _mem_lock:
        _mem[key] = (time.time(), df)
    return df


def get_daily(symbol: str, days: int = 400) -> pd.DataFrame:
    return get_candles(symbol, "1d", days)


def get_vix_series(days: int = 120) -> pd.Series:
    """India VIX daily closes (used as the implied-volatility input for NIFTY option pricing)."""
    try:
        df = get_candles("INDIAVIX", "1d", days, persist=True)
        return df["close"] if not df.empty else pd.Series(dtype=float)
    except Exception as exc:
        log.warning("VIX fetch failed: %s", exc)
        return pd.Series(dtype=float)


def get_ltp(symbols: list[str]) -> dict[str, float]:
    syms = [normalize(s) for s in symbols]
    prov = get_provider()
    out = prov.get_ltp(syms)
    missing = [s for s in syms if s not in out]
    if missing and prov.name != "yahoo":
        try:
            out.update(_fallback().get_ltp(missing))
        except Exception as exc:
            log.warning("yahoo ltp fallback failed: %s", exc)
    return out
