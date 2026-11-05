"""Groww's public instrument master (no token needed). Gives real lot sizes, strike ladders and expiry dates."""
from __future__ import annotations

import logging
import threading
import time
from datetime import date

import httpx
import pandas as pd

from ..config import settings
from .symbols import normalize

log = logging.getLogger(__name__)

INSTRUMENT_CSV_URL = "https://growwapi-assets.groww.in/instruments/instrument.csv"

# Fallbacks used until the instrument master has loaded.
_FALLBACK_LOT = {"NIFTY": 65, "BANKNIFTY": 30, "FINNIFTY": 65, "MIDCPNIFTY": 120, "SENSEX": 20}
_FALLBACK_STEP = {"NIFTY": 50, "BANKNIFTY": 100, "FINNIFTY": 50, "MIDCPNIFTY": 25, "SENSEX": 100}


class InstrumentMaster:
    def __init__(self) -> None:
        self._df: pd.DataFrame | None = None
        self._by_underlying: dict[str, pd.DataFrame] = {}
        self._expiry_cache: dict[str, list[date]] = {}
        self._strike_cache: dict[tuple, list[float]] = {}
        self._loaded_at: float = 0
        self._lock = threading.Lock()

    # ----- loading ------------------------------------------------------------------------
    def _load(self) -> None:
        path = settings.instruments_cache
        fresh = path.exists() and (time.time() - path.stat().st_mtime) < 12 * 3600
        if not fresh:
            try:
                r = httpx.get(INSTRUMENT_CSV_URL, timeout=90)
                r.raise_for_status()
                path.write_bytes(r.content)
            except Exception as exc:
                log.warning("instrument master download failed: %s", exc)
        if path.exists():
            df = pd.read_csv(path, low_memory=False)
            df = df[df["exchange"] == "NSE"]
            opts = df[df["instrument_type"].isin(["CE", "PE", "FUT"])].copy()
            opts["expiry_date"] = pd.to_datetime(opts["expiry_date"]).dt.date
            self._df = opts
            self._by_underlying = {u: g for u, g in opts[opts["instrument_type"].isin(["CE", "PE"])].groupby("underlying_symbol")}
            self._expiry_cache = {}
            self._strike_cache = {}
            self._loaded_at = time.time()
            log.info("instrument master loaded: %d FNO rows", len(opts))

    def ensure_loaded(self) -> None:
        with self._lock:
            if self._df is None or time.time() - self._loaded_at > 12 * 3600:
                self._load()

    def load_async(self) -> None:
        threading.Thread(target=self.ensure_loaded, daemon=True).start()

    @property
    def loaded(self) -> bool:
        return self._df is not None

    # ----- lookups ------------------------------------------------------------------------
    def _opts(self, underlying: str) -> pd.DataFrame:
        return self._by_underlying.get(normalize(underlying), pd.DataFrame())

    def has_options(self, underlying: str) -> bool:
        return not self._opts(underlying).empty

    def lot_size(self, underlying: str) -> int | None:
        o = self._opts(underlying)
        if not o.empty:
            nearest = o[o["expiry_date"] >= date.today()]
            src = nearest if not nearest.empty else o
            return int(src.sort_values("expiry_date").iloc[0]["lot_size"])
        return _FALLBACK_LOT.get(normalize(underlying))

    def expiries(self, underlying: str, on: date | None = None) -> list[date]:
        u = normalize(underlying)
        on = on or date.today()
        if u not in self._expiry_cache:
            o = self._opts(u)
            self._expiry_cache[u] = sorted(o["expiry_date"].unique()) if not o.empty else []
        return [d for d in self._expiry_cache[u] if d >= on]

    def strikes(self, underlying: str, expiry: date) -> list[float]:
        key = (normalize(underlying), expiry)
        if key not in self._strike_cache:
            o = self._opts(underlying)
            self._strike_cache[key] = sorted(o[o["expiry_date"] == expiry]["strike_price"].unique().tolist()) if not o.empty else []
        return self._strike_cache[key]

    def strike_step(self, underlying: str, price: float | None = None) -> float:
        u = normalize(underlying)
        exps = self.expiries(u)
        if exps:
            ks = self.strikes(u, exps[0])
            if price is not None and len(ks) > 2:
                ks = [k for k in ks if abs(k - price) < price * 0.08] or ks
            if len(ks) > 1:
                diffs = pd.Series(sorted(ks)).diff().dropna()
                return float(diffs.mode().iloc[0])
        if u in _FALLBACK_STEP:
            return _FALLBACK_STEP[u]
        if price is None:
            return 1.0
        for lim, step in [(50, 1), (100, 2.5), (250, 5), (500, 10), (1000, 20), (2500, 50), (5000, 100), (10000, 250)]:
            if price < lim:
                return step
        return 500.0

    def contract(self, underlying: str, expiry: date, strike: float, opt_type: str) -> dict | None:
        o = self._opts(underlying)
        if o.empty:
            return None
        row = o[(o["expiry_date"] == expiry) & (o["strike_price"] == strike) & (o["instrument_type"] == opt_type)]
        if row.empty:
            return None
        r = row.iloc[0]
        return {
            "trading_symbol": r["trading_symbol"],
            "groww_symbol": r["groww_symbol"],
            "lot_size": int(r["lot_size"]),
            "exchange_token": str(r["exchange_token"]),
            "tick_size": float(r["tick_size"]),
        }


instruments = InstrumentMaster()
