from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .session import Base


class Watchlist(Base):
    __tablename__ = "watchlist"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class ScanState(Base):
    """Latest strategy state per watchlist symbol, refreshed by the scanner."""

    __tablename__ = "scan_state"
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    state: Mapped[str] = mapped_column(String(16), default="NONE")  # NONE | CE_BUY | PE_BUY | AVOID
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class SignalLog(Base):
    """Every signal the scanner has ever fired, so it can be reviewed with the what-if simulator later."""

    __tablename__ = "signal_log"
    __table_args__ = (UniqueConstraint("symbol", "signal_time", "side", name="uq_signal"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    signal_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    side: Mapped[str] = mapped_column(String(4))  # CE | PE
    score: Mapped[float] = mapped_column(Float)
    entry: Mapped[float] = mapped_column(Float)
    stop_loss: Mapped[float] = mapped_column(Float)
    target: Mapped[float] = mapped_column(Float)
    option_symbol: Mapped[str | None] = mapped_column(String(48), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Candle(Base):
    """Persistent 5-minute candle store. Grows every day the scanner runs, so backtests
    eventually cover more history than Yahoo's rolling 60-day window."""

    __tablename__ = "candles"
    __table_args__ = (UniqueConstraint("symbol", "interval", "ts", name="uq_candle"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    interval: Mapped[str] = mapped_column(String(8), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0.0)


class PaperTrade(Base):
    """A simulated option trade managed with the live strategy rules."""

    __tablename__ = "paper_trades"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(4))  # CE | PE
    status: Mapped[str] = mapped_column(String(12), default="PENDING", index=True)  # PENDING | OPEN | CLOSED
    source: Mapped[str] = mapped_column(String(12), default="manual")  # manual | auto
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    signal_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fill_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    entry_spot: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_spot: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_spot: Mapped[float | None] = mapped_column(Float, nullable=True)
    lots: Mapped[int] = mapped_column(Integer, default=1)
    qty: Mapped[int] = mapped_column(Integer, default=0)
    option: Mapped[dict] = mapped_column(JSON, default=dict)
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # strategy config snapshot at open
    result: Mapped[dict] = mapped_column(JSON, default=dict)  # latest simulation + pricing output
    exit_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    net_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class Alert(Base):
    """Notification feed: new signals and paper-trade events, polled by the UI and shown as desktop toasts."""

    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # signal | paper_open | paper_fill | paper_close | test
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str | None] = mapped_column(String(4), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)


class KeyValue(Base):
    """Small JSON settings store (strategy parameters etc.)."""

    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
