"""Free fallback provider using Yahoo Finance. 5-minute history is limited to the last 60 days."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf

from .base import DataProvider, clean_candles, empty_candles
from .symbols import normalize, to_yahoo

log = logging.getLogger(__name__)

_INTERVAL_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "60m": "60m", "1d": "1d"}


class YahooProvider(DataProvider):
    name = "yahoo"

    def get_candles(self, symbol: str, interval: str, start: datetime, end: datetime) -> pd.DataFrame:
        yf_interval = _INTERVAL_MAP[interval]
        # Yahoo intraday windows are capped (5m: 60 days, 1m: 7 days).
        if interval == "1m":
            start = max(start, datetime.now() - timedelta(days=7))
        elif interval != "1d":
            start = max(start, datetime.now() - timedelta(days=59))
        try:
            raw = yf.download(
                to_yahoo(symbol),
                start=start.date(),
                end=(end + timedelta(days=1)).date(),
                interval=yf_interval,
                progress=False,
                auto_adjust=interval == "1d",  # daily history split/dividend adjusted for the swing engine
                threads=False,
            )
        except Exception as exc:  # network errors etc.
            log.warning("yahoo download failed for %s: %s", symbol, exc)
            return empty_candles()
        if raw is None or raw.empty:
            return empty_candles()
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = [c[0] for c in raw.columns]
        df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
        idx = pd.DatetimeIndex(df.index)
        if idx.tz is not None:
            idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
        df.index = idx
        df = clean_candles(df)
        if interval != "1d":
            # keep only the regular session; Yahoo sometimes emits a stray closing-print candle
            df = df[(df.index.time >= pd.Timestamp("09:15").time()) & (df.index.time <= pd.Timestamp("15:29").time())]
        return df[(df.index >= pd.Timestamp(start)) & (df.index <= pd.Timestamp(end))]

    def get_ltp(self, symbols: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in symbols:
            try:
                hist = yf.Ticker(to_yahoo(s)).history(period="1d", interval="1m")
                if not hist.empty:
                    out[normalize(s)] = float(hist["Close"].iloc[-1])
            except Exception as exc:
                log.warning("yahoo ltp failed for %s: %s", s, exc)
        return out

    def status(self) -> dict:
        return {"provider": self.name, "connected": True, "note": "Yahoo Finance: delayed data, 60 days of 5-min history"}
