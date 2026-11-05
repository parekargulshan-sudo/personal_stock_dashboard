"""Groww Trade API provider (https://groww.in/trade-api/docs). Needs an active API subscription."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd

from ..config import settings
from .base import DataProvider, clean_candles, empty_candles
from .symbols import normalize, to_groww

log = logging.getLogger(__name__)

_INTERVAL_CONST = {
    "1m": "CANDLE_INTERVAL_MIN_1",
    "5m": "CANDLE_INTERVAL_MIN_5",
    "15m": "CANDLE_INTERVAL_MIN_15",
    "30m": "CANDLE_INTERVAL_MIN_30",
    "60m": "CANDLE_INTERVAL_HOUR_1",
    "1d": "CANDLE_INTERVAL_DAY",
}
# Max days per request, from the Groww backtesting docs.
_MAX_DAYS = {"1m": 30, "5m": 30, "15m": 90, "30m": 90, "60m": 180, "1d": 180}


def _make_token() -> str:
    from growwapi import GrowwAPI

    if settings.groww_access_token:
        return settings.groww_access_token
    if settings.groww_api_key and settings.groww_api_secret:
        return GrowwAPI.get_access_token(api_key=settings.groww_api_key, secret=settings.groww_api_secret)
    if settings.groww_totp_token and settings.groww_totp_secret:
        import pyotp

        totp = pyotp.TOTP(settings.groww_totp_secret).now()
        return GrowwAPI.get_access_token(api_key=settings.groww_totp_token, totp=totp)
    raise RuntimeError("No Groww credentials configured (see backend/.env.example)")


class GrowwProvider(DataProvider):
    name = "groww"

    def __init__(self) -> None:
        from growwapi import GrowwAPI

        self._api = GrowwAPI(_make_token())
        self._error: str | None = None
        self._blocked_until: datetime | None = None  # set when Groww answers "forbidden": skip calls for a while

    BLOCK_MINUTES = 10

    def _blocked(self) -> bool:
        return self._blocked_until is not None and datetime.now() < self._blocked_until

    def _note_error(self, exc: Exception) -> None:
        self._error = str(exc)
        msg = str(exc).lower()
        if "forbidden" in msg or "403" in msg or "unauthor" in msg or "401" in msg:
            self._blocked_until = datetime.now() + timedelta(minutes=self.BLOCK_MINUTES)

    # ----- candles -------------------------------------------------------------------------
    def _fetch_chunk(self, groww_symbol: str, segment: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        api = self._api
        resp = api.get_historical_candles(
            exchange=api.EXCHANGE_NSE,
            segment=segment,
            groww_symbol=groww_symbol,
            start_time=start.strftime("%Y-%m-%d %H:%M:%S"),
            end_time=end.strftime("%Y-%m-%d %H:%M:%S"),
            candle_interval=getattr(api, _INTERVAL_CONST[interval]),
        )
        candles = (resp or {}).get("candles") or []
        if not candles:
            return empty_candles()
        rows = []
        for c in candles:
            ts = c[0]
            if isinstance(ts, (int, float)):
                ts = pd.Timestamp(ts, unit="s") + pd.Timedelta(hours=5, minutes=30)
            else:
                ts = pd.Timestamp(ts)
            rows.append((ts, c[1], c[2], c[3], c[4], c[5] or 0.0))
        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"]).set_index("ts")
        return clean_candles(df)

    def _fetch_range(self, groww_symbol: str, segment: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        if self._blocked():
            return empty_candles()
        chunks = []
        step = timedelta(days=_MAX_DAYS[interval])
        cur = start
        while cur < end:
            nxt = min(cur + step, end)
            try:
                chunks.append(self._fetch_chunk(groww_symbol, segment, interval, cur, nxt))
                self._error = None
                self._blocked_until = None
            except Exception as exc:
                log.warning("groww candles failed %s %s-%s: %s", groww_symbol, cur, nxt, exc)
                self._note_error(exc)
                if self._blocked():
                    break
            cur = nxt
        if not chunks:
            return empty_candles()
        return clean_candles(pd.concat(chunks))

    def get_candles(self, symbol: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        return self._fetch_range(to_groww(symbol), self._api.SEGMENT_CASH, interval, start, end)

    def get_option_candles(self, groww_symbol: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        return self._fetch_range(groww_symbol, self._api.SEGMENT_FNO, interval, start, end)

    # ----- live ----------------------------------------------------------------------------
    def get_ltp(self, symbols: list[str]) -> dict[str, float]:
        api = self._api
        keys = tuple(f"NSE_{normalize(s)}" for s in symbols)
        out: dict[str, float] = {}
        if self._blocked():
            return out
        for i in range(0, len(keys), 50):
            try:
                resp = api.get_ltp(exchange_trading_symbols=keys[i : i + 50], segment=api.SEGMENT_CASH)
                for k, v in (resp or {}).items():
                    out[k.replace("NSE_", "")] = float(v)
            except Exception as exc:
                log.warning("groww ltp failed: %s", exc)
                self._note_error(exc)
                if self._blocked():
                    break
        return out

    def get_option_chain(self, underlying: str, expiry: str) -> dict | None:
        try:
            return self._api.get_option_chain(exchange=self._api.EXCHANGE_NSE, underlying=normalize(underlying), expiry_date=expiry)
        except Exception as exc:
            log.warning("groww option chain failed: %s", exc)
            return None

    def status(self) -> dict:
        out = {"provider": self.name, "connected": self._error is None, "error": self._error}
        if self._error:
            out["fallback"] = "yahoo"
            out["note"] = ("Groww login works but data requests are refused (" + self._error.rstrip(".")
                           + "). Charts, scans and backtests use Yahoo until Groww allows data access.")
        return out
