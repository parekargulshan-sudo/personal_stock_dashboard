from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BacktestRequest(BaseModel):
    symbol: str = "NIFTY"
    days: int = Field(default=55, ge=5, le=400)
    config: dict[str, Any] | None = None  # partial StrategyConfig overrides
    include_paths: bool = False


class OptimizeRequest(BaseModel):
    symbol: str = "NIFTY"
    days: int = Field(default=55, ge=10, le=400)
    config: dict[str, Any] | None = None
    grid: dict[str, list[Any]] | None = None
    train_fraction: float = Field(default=0.7, ge=0.5, le=0.9)
    price_options: bool = True


class WhatIfRequest(BaseModel):
    symbol: str = "NIFTY"
    at: datetime
    side: str | None = None  # CE | PE | None (auto)
    config: dict[str, Any] | None = None


class WatchlistAdd(BaseModel):
    symbol: str


class PaperOpen(BaseModel):
    symbol: str
    side: str | None = None  # CE | PE | None -> use the active strategy setup
    lots: int | None = None


class PaperSettings(BaseModel):
    capital: float | None = None
    auto_trade: bool | None = None
    lots: int | None = None
    max_open: int | None = None


class ProviderUpdate(BaseModel):
    data_provider: str | None = None  # yahoo | groww
    groww_access_token: str | None = None
    groww_api_key: str | None = None
    groww_api_secret: str | None = None
    groww_totp_token: str | None = None
    groww_totp_secret: str | None = None


class AlertSettings(BaseModel):
    desktop: bool | None = None  # Windows toast from the backend process
    signals: bool | None = None  # alert on new watchlist signals
    paper: bool | None = None  # alert on paper trade open / fill / close
    symbols: str | None = None  # comma-separated filter, empty = every watchlist symbol
