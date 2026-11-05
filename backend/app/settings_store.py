"""Persisted strategy configuration (SQLite kv table) merged over the code defaults."""
from __future__ import annotations

from sqlalchemy import select

from .db.models import KeyValue
from .db.session import SessionLocal
from .strategy.engine import StrategyConfig

KEY = "strategy_config"


def get_config(overrides: dict | None = None) -> StrategyConfig:
    with SessionLocal() as db:
        row = db.get(KeyValue, KEY)
        stored = dict(row.value) if row else {}
    if overrides:
        stored.update({k: v for k, v in overrides.items() if v is not None})
    return StrategyConfig(**stored)


def save_config(values: dict) -> StrategyConfig:
    cfg = StrategyConfig(**values)  # validate
    with SessionLocal() as db:
        row = db.get(KeyValue, KEY)
        if row is None:
            row = KeyValue(key=KEY, value=cfg.model_dump())
            db.add(row)
        else:
            row.value = cfg.model_dump()
        db.commit()
    return cfg


def reset_config() -> StrategyConfig:
    with SessionLocal() as db:
        row = db.get(KeyValue, KEY)
        if row:
            db.delete(row)
            db.commit()
    return StrategyConfig()


def get_kv(key: str, default: dict | None = None) -> dict:
    with SessionLocal() as db:
        row = db.get(KeyValue, key)
        return dict(row.value) if row else (default or {})


def set_kv(key: str, value: dict) -> None:
    with SessionLocal() as db:
        row = db.get(KeyValue, key)
        if row is None:
            db.add(KeyValue(key=key, value=value))
        else:
            row.value = value
        db.commit()
