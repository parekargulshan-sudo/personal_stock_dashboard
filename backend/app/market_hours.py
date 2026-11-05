from __future__ import annotations

from datetime import datetime, time

OPEN = time(9, 15)
CLOSE = time(15, 30)


def is_market_open(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    return now.weekday() < 5 and OPEN <= now.time() <= CLOSE
