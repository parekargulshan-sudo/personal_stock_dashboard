"""Alerts: every event worth telling the user about (new signal, paper trade opened / filled / closed)
is stored in the `alerts` table so the UI can poll it, and optionally shown as a Windows toast
notification from this process so it is seen even when the browser is closed."""
from __future__ import annotations

import logging
import platform
import threading
from datetime import datetime

from sqlalchemy import select

from .db.models import Alert
from .db.session import SessionLocal
from .settings_store import get_kv, set_kv

log = logging.getLogger(__name__)
ALERT_KEY = "alert_settings"
DEFAULTS = {"desktop": True, "signals": True, "paper": True, "symbols": ""}
APP_ID = "Options Dashboard"
DASHBOARD_URL = "http://localhost:5173"


def alert_settings() -> dict:
    return {**DEFAULTS, **get_kv(ALERT_KEY)}


def save_alert_settings(values: dict) -> dict:
    cur = alert_settings()
    cur.update({k: v for k, v in values.items() if k in DEFAULTS and v is not None})
    set_kv(ALERT_KEY, cur)
    return cur


def _symbol_allowed(symbol: str, cfg: dict) -> bool:
    wanted = [s.strip().upper() for s in str(cfg.get("symbols") or "").replace(";", ",").split(",") if s.strip()]
    return not wanted or symbol.upper() in wanted


def push(kind: str, symbol: str, title: str, body: str, side: str | None = None, payload: dict | None = None,
         force: bool = False) -> dict | None:
    """Store an alert and show a desktop toast. `kind` is signal | paper_open | paper_fill | paper_close | test.
    Returns the stored row, or None when the alert settings filtered it out."""
    cfg = alert_settings()
    if not force:
        if kind in ("signal", "swing") and not cfg.get("signals"):
            return None
        if kind.startswith("paper") and not cfg.get("paper"):
            return None
        if not _symbol_allowed(symbol, cfg):
            return None
    with SessionLocal() as db:
        row = Alert(kind=kind, symbol=symbol, side=side, title=title, body=body, payload=payload or {})
        db.add(row)
        db.commit()
        out = _row(row)
    log.info("ALERT %s: %s - %s", kind, title, body)
    if cfg.get("desktop") or force:
        threading.Thread(target=_toast, args=(title, body, kind), daemon=True).start()
    return out


def _toast(title: str, body: str, kind: str) -> None:
    if platform.system() != "Windows":
        return
    try:
        from winotify import Notification, audio

        n = Notification(app_id=APP_ID, title=title, msg=body, duration="long", launch=DASHBOARD_URL)
        n.set_audio(audio.Reminder if kind in ("signal", "swing", "paper_open", "paper_fill") else audio.Default, loop=False)
        n.add_actions(label="Open dashboard", launch=DASHBOARD_URL)
        n.show()
    except Exception as exc:  # never let a notification failure break the scanner
        log.warning("desktop toast failed: %s", exc)


def recent(after_id: int = 0, limit: int = 50) -> list[dict]:
    with SessionLocal() as db:
        q = select(Alert).order_by(Alert.id.desc()).limit(limit)
        if after_id:
            q = q.where(Alert.id > after_id)
        return [_row(r) for r in db.execute(q).scalars().all()]


def clear() -> int:
    with SessionLocal() as db:
        n = db.query(Alert).delete()
        db.commit()
        return n


def _row(r: Alert) -> dict:
    return {"id": r.id, "time": r.created_at.isoformat(), "kind": r.kind, "symbol": r.symbol, "side": r.side,
            "title": r.title, "body": r.body, "payload": r.payload or {}}


# ----- message builders ------------------------------------------------------------------------------
def _inr(v: float | None) -> str:
    if v is None:
        return "–"
    return ("-" if v < 0 else "+") + "₹" + f"{abs(v):,.0f}"


def signal_alert(symbol: str, active: dict) -> dict | None:
    side = active["side"]
    opt_sym = (active.get("option") or {}).get("trading_symbol")
    title = f"{symbol}: BUY {'CALL' if side == 'CE' else 'PUT'} signal"
    body = (f"Entry {active['entry']:.2f} · SL {active['stop_loss']:.2f} · Target {active['target']:.2f}"
            + (f"\n{opt_sym}" if opt_sym else "") + f" · {active['signal_time'][11:16]}")
    return push("signal", symbol, title, body, side=side, payload={k: active.get(k) for k in ("entry", "stop_loss", "target", "signal_time", "score")}
                | {"option": opt_sym})


def swing_alert(symbol: str, a: dict) -> dict | None:
    st = a["short_term"]
    act = st["active"]
    side = act["side"]
    title = f"{symbol}: swing {side} ({st['strategy']}, {st['horizon']})"
    body = (f"Entry ~{act['entry']:.2f} · SL {act['stop']:.2f} · Target {act['target']:.2f} · confidence {st['confidence']}%"
            f"\nmedium-term {a['medium_term']['signal']} · long-term {a['long_term']['signal']}")
    return push("swing", symbol, title, body, side=side,
                payload={"entry": act["entry"], "stop": act["stop"], "target": act["target"], "signal_date": act["signal_date"], "confidence": st["confidence"]})


def paper_alert(kind: str, t) -> dict | None:
    """kind: paper_open | paper_fill | paper_close, t: PaperTrade row."""
    opt_sym = (t.option or {}).get("trading_symbol") or f"{t.symbol} {t.side}"
    if kind == "paper_open":
        title = f"Paper trade {'opened' if t.status == 'OPEN' else 'queued'}: {t.symbol} {t.side}"
        body = (f"{opt_sym} × {t.qty}" + (f" @ spot {t.entry_spot:.2f}" if t.entry_spot else f", fills at {t.fill_time:%d %b} 09:15 open")
                + f"\nSL {t.stop_spot:.2f} · Target {t.target_spot:.2f}")
    elif kind == "paper_fill":
        title = f"Paper trade filled: {t.symbol} {t.side}"
        body = f"{opt_sym} × {t.qty} @ spot {t.entry_spot:.2f}\nSL {t.stop_spot:.2f} · Target {t.target_spot:.2f}"
    else:
        r = t.result or {}
        title = f"Paper trade closed: {t.symbol} {t.side} {t.exit_reason} {_inr(t.net_pnl)}"
        body = (f"{opt_sym} · spot {t.entry_spot:.2f} → {r.get('exit', 0):.2f}"
                + (f" · premium {r['premium_entry']:.2f} → {r['premium_exit']:.2f}" if r.get("premium_entry") and r.get("premium_exit") else "")
                + f"\nnet {_inr(t.net_pnl)} after charges")
    return push(kind, t.symbol, title, body, side=t.side, payload={"trade_id": t.id, "status": t.status, "exit_reason": t.exit_reason, "net_pnl": t.net_pnl})
