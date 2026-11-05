"""Three-horizon analysis of one stock on daily candles.

short_term  : the backtested dip-reversal rule (entry / stop / target, 2-4 weeks)
medium_term : drawdown / recovery conditions with 1-3 month forward-return evidence
long_term   : value-after-drawdown + fundamentals quality (3-12 months)

Every condition carries two sets of numbers: what happened across the 44-stock research universe
(conditions.UNIVERSE_EVIDENCE) and what happened on this stock's own history (own_history)."""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

import numpy as np
import pandas as pd

from ..data.store import get_candles
from ..settings_store import get_kv, set_kv
from .backtest import run_rule, simulate, stats
from .conditions import UNIVERSE_EVIDENCE, conditions, own_history
from .indicators import compute_daily_features
from .strategies import RULE_NOTES, RULES, SwingConfig

log = logging.getLogger(__name__)
SWING_KEY = "swing_config"
ANALYSIS_TTL = 15 * 60
FUND_TTL = 24 * 3600
_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def get_swing_config(overrides: dict | None = None) -> SwingConfig:
    stored = get_kv(SWING_KEY)
    if overrides:
        stored.update({k: v for k, v in overrides.items() if v is not None})
    return SwingConfig(**stored)


def save_swing_config(values: dict) -> SwingConfig:
    cfg = SwingConfig(**values)
    set_kv(SWING_KEY, cfg.model_dump())
    with _cache_lock:
        _cache.clear()
    return cfg


# ----- fundamentals (Yahoo, cached one day) ---------------------------------------------------------
_FUND_KEYS = ["longName", "sector", "industry", "marketCap", "trailingPE", "forwardPE", "priceToBook", "returnOnEquity", "debtToEquity",
              "revenueGrowth", "earningsGrowth", "earningsQuarterlyGrowth", "profitMargins", "dividendYield", "targetMeanPrice",
              "recommendationKey", "numberOfAnalystOpinions", "beta"]


def fundamentals(symbol: str) -> dict | None:
    key = f"fund:{symbol}"
    cached = get_kv(key)
    if cached and time.time() - cached.get("_at", 0) < FUND_TTL:
        return cached
    try:
        import yfinance as yf

        from ..data.symbols import to_yahoo

        info = yf.Ticker(to_yahoo(symbol)).info or {}
        out = {k: info.get(k) for k in _FUND_KEYS}
        out["_at"] = time.time()
        set_kv(key, out)
        return out
    except Exception as exc:
        log.info("fundamentals unavailable for %s: %s", symbol, exc)
        return cached or None


# ----- main entry --------------------------------------------------------------------------------------
def analyze_stock(symbol: str, cfg: SwingConfig | None = None, include_bars: bool = True, include_trades: bool = True,
                  use_cache: bool = True) -> dict:
    cfg = cfg or get_swing_config()
    ckey = f"{symbol}|{cfg.model_dump_json()}"
    if use_cache:
        with _cache_lock:
            hit = _cache.get(ckey)
        if hit and time.time() - hit[0] < ANALYSIS_TTL:
            return _strip(hit[1], include_bars, include_trades)

    days = 365 * 5
    bench = get_candles("NIFTY", "1d", days)
    df = get_candles(symbol, "1d", days)
    if df.empty or len(df) < 260:
        raise ValueError(f"not enough daily history for {symbol} ({len(df)} bars)")
    f = compute_daily_features(df, bench)
    cond = conditions(f)
    fund = fundamentals(symbol) or {}
    out = {
        "symbol": symbol, "name": fund.get("longName"), "kind": "equity", "as_of": f.index[-1].strftime("%Y-%m-%d"),
        "close": round(float(f["close"].iloc[-1]), 2), "config": cfg.model_dump(), "strategy_note": RULE_NOTES.get(cfg.strategy, ""),
        "levels": _levels(f),
        "short_term": _short_term(f, cond, cfg),
        "medium_term": _medium_term(f, cond),
        "long_term": _long_term(f, cond, fund),
        "universe_note": "Evidence: 44 NSE large caps, Sep 2021 - Nov 2026, daily candles; forward returns measured from the next open. "
                         "Today's large caps are survivors, which flatters buy-the-dip statistics somewhat.",
    }
    out["summary"] = _summary(out)
    out["bars"] = _bars(f)  # always cached; _strip drops them for callers that do not need them
    with _cache_lock:
        _cache[ckey] = (time.time(), out)
    return _strip(out, include_bars, include_trades)


def _strip(out: dict, include_bars: bool, include_trades: bool) -> dict:
    o = dict(out)
    if not include_bars:
        o.pop("bars", None)
    if not include_trades:
        o["short_term"] = {k: v for k, v in o["short_term"].items() if k != "trades"}
    return o


def _f(v, d=2):
    try:
        return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), d)
    except Exception:
        return None


def _levels(f: pd.DataFrame) -> dict:
    l = f.iloc[-1]
    keys = ("ema20", "ema50", "ema200", "sma200", "atr", "atr_pct", "high52", "low52", "dc20_high", "dc20_low", "rsi14", "rsi2", "adx",
            "pct_from_52h", "pct_from_52l", "ret_5", "ret_20", "ret_63", "ret_126", "ret_252", "rs_20", "rs_63", "rs_126", "rs_252", "vol_ratio", "ext_atr")
    out = {k: _f(l[k]) for k in keys}
    out["bench_above_200"] = bool(l["bench_above_200"] == 1)
    out["uptrend"], out["downtrend"] = bool(l["uptrend"]), bool(l["downtrend"])
    return out


def _cond_row(key: str, cond: dict, f: pd.DataFrame, horizon: int, evidence_key: str | None = None, label: str | None = None) -> dict:
    ev = UNIVERSE_EVIDENCE.get(evidence_key or key, {})
    return {"key": key, "label": label or ev.get("label", key), "active": bool(cond[key].iloc[-1]),
            "universe": ev or None, "own": own_history(f, cond[key], horizon), "horizon": horizon}


# ----- short term ---------------------------------------------------------------------------------------
def _short_term(f: pd.DataFrame, cond: dict, cfg: SwingConfig) -> dict:
    trades = run_rule(f, cfg)
    st_all = stats(trades)
    sig = RULES[cfg.strategy](f, cfg)
    n = len(f)
    last = f.iloc[-1]
    active = None
    for i in range(n - 1, max(n - cfg.max_hold_days - 2, 0), -1):
        if sig["long"].iloc[i] or (cfg.allow_short and sig["short"].iloc[i]):
            side = "long" if sig["long"].iloc[i] else "short"
            stop = float(sig[f"stop_{side}"].iloc[i])
            sgn = 1 if side == "long" else -1
            if i == n - 1:
                entry = float(last["close"])  # fills at tomorrow's open; approximated by today's close
                risk = (entry - stop) * sgn
                target = entry + sgn * cfg.target_rr * risk
                if cfg.exit_mode == "ema20":
                    target = max(target, float(last["ema20"])) if side == "long" else min(target, float(last["ema20"]))
                active = {"side": "BUY" if side == "long" else "SELL", "status": "FRESH", "signal_date": f.index[i].strftime("%Y-%m-%d"),
                          "entry": round(entry, 2), "stop": round(stop, 2), "target": round(target, 2), "bars_since": 0, "open_pct": 0.0, "exit_reason": None}
            else:
                t = simulate(f, i, side, cfg, stop)
                if t is None:
                    continue
                status = ("RUNNING" if t["exit_reason"] == "OPEN" else
                          {"STOP": "STOPPED", "TARGET": "TARGET_DONE", "TIME": "TIME_DONE"}.get(t["exit_reason"], "CLOSED"))
                active = {"side": t["side"], "status": status, "signal_date": t["signal_date"], "entry": t["entry"], "stop": t["stop"],
                          "target": t["target"], "bars_since": n - 1 - i, "exit_reason": None if status == "RUNNING" else t["exit_reason"],
                          "open_pct": round((float(last["close"]) - t["entry"]) / t["entry"] * 100 * sgn, 2)}
            break

    rows = [
        _cond_row("dip_reversal", cond, f, 21),
        _cond_row("sharp_drop", cond, f, 21),
        _cond_row("rsi_oversold", cond, f, 21),
        _cond_row("rsi2_dip", cond, f, 21),
        _cond_row("five_down", cond, f, 21),
    ]
    dd15 = bool(last["pct_from_52h"] < -15)
    if active and active["status"] in ("FRESH", "RUNNING"):
        signal = active["side"]
    elif cond["sharp_drop"].iloc[-1] and dd15:
        signal = "WAIT"
    else:
        signal = "NEUTRAL"
    conf = _st_confidence(f, st_all, rows, signal) if signal == "BUY" else 0
    risk_pct = reward_pct = None
    if active:
        risk_pct = round(abs(active["entry"] - active["stop"]) / active["entry"] * 100, 2)
        reward_pct = round(abs(active["target"] - active["entry"]) / active["entry"] * 100, 2)
    return {
        "signal": signal, "strategy": cfg.strategy, "horizon": "2-4 weeks", "confidence": conf, "active": active,
        "risk_pct": risk_pct, "reward_pct": reward_pct, "rr": cfg.target_rr,
        "reasons": _short_reasons(f, cfg, active, signal), "setup_note": _setup_note(f, cond, cfg, signal),
        "conditions": rows, "stats": st_all, "trades": trades[-40:],
        "universe_stats": UNIVERSE_EVIDENCE.get("dip_reversal_trades") if cfg.strategy == "dip_reversal" else None,
    }


def _st_confidence(f: pd.DataFrame, st_all: dict, rows: list[dict], signal: str) -> int:
    l = f.iloc[-1]
    score = 55.0  # universe win rate of the rule is ~62%; start a little below it
    own = st_all.get("win_rate")
    if own is not None and st_all.get("trades", 0) >= 5:
        score += (own - 60) * 0.3
    own_dip = next((r["own"] for r in rows if r["key"] == "dip_reversal"), None)
    if own_dip and own_dip["n"] >= 4:
        score += 6 if own_dip["hit"] >= 60 else -6 if own_dip["hit"] < 45 else 0
    if l["bench_above_200"] == 0:
        score += 6  # dips during NIFTY corrections recovered better in the research
    if l["pct_from_52h"] < -30:
        score += 4
    if l["rsi14"] < 30:
        score += 3
    if l["vol_ratio"] > 1.5:
        score += 3  # capitulation volume on the reversal day
    return int(max(10, min(90, round(score))))


def _short_reasons(f: pd.DataFrame, cfg: SwingConfig, active: dict | None, signal: str) -> list[str]:
    l = f.iloc[-1]
    r = []
    if active:
        if active["status"] == "FRESH":
            r.append(f"+ {cfg.strategy} triggered on {active['signal_date']}: buy at the next open, stop {active['stop']:.2f}, target {active['target']:.2f}")
        elif active["status"] == "RUNNING":
            r.append(f"+ {cfg.strategy} setup from {active['signal_date']} still open ({active['open_pct']:+.1f}% so far, day {active['bars_since']} of {cfg.max_hold_days})")
        elif active["status"] == "STOPPED":
            r.append(f"- last setup ({active['signal_date']}) was stopped out; wait for a fresh reversal day")
        elif active["status"] == "TARGET_DONE":
            r.append(f"+ last setup ({active['signal_date']}) reached its target; no new entry until the next washout")
        elif active["status"] == "TIME_DONE":
            r.append(f"· last setup ({active['signal_date']}) timed out at {cfg.max_hold_days} days")
    r.append(f"· 5-day move {l['ret_5']:+.1f}%, RSI(14) {l['rsi14']:.0f}, {l['ext_atr']:+.1f} ATR from the 20 EMA")
    r.append(f"{'+' if l['pct_from_52h'] < -15 else '-'} {abs(l['pct_from_52h']):.0f}% below the 52-week high "
             f"({'drawdown context present' if l['pct_from_52h'] < -15 else 'rule needs 15%+: stock too close to its high'})")
    r.append(f"{'+' if l['bench_above_200'] == 0 else '·'} NIFTY {'below' if l['bench_above_200'] == 0 else 'above'} its 200-DMA "
             f"({'dips recovered best in corrections' if l['bench_above_200'] == 0 else 'neutral'})")
    if l["vol_ratio"] > 1.5:
        r.append(f"+ volume {l['vol_ratio']:.1f}x the 20-day average")
    return r


def _setup_note(f: pd.DataFrame, cond: dict, cfg: SwingConfig, signal: str) -> str:
    l = f.iloc[-1]
    if signal == "BUY":
        return "Buy at the next open. Exit at the stop, the target, or after %d trading days, whichever comes first." % cfg.max_hold_days
    if signal == "WAIT":
        return "Sharp drop in progress. The rule buys only the first close above the previous day's high (%.2f): do not catch the knife." % l["high"]
    if cond["extended_now"].iloc[-1]:
        return "Extended (RSI %.0f, %.1f ATR above the 20 EMA): no edge in chasing; the research found strength does not persist." % (l["rsi14"], l["ext_atr"])
    if l["pct_from_52h"] > -15:
        return "Within 15%% of the 52-week high: the short-term rule only fires after a sharp drop in a stock already 15%%+ off its high."
    return "No setup. Watching for a 5-day drop of 6%+ followed by a reversal day."


# ----- medium term ------------------------------------------------------------------------------------
def _medium_term(f: pd.DataFrame, cond: dict) -> dict:
    l = f.iloc[-1]
    rows = [
        _cond_row("drawdown25", cond, f, 63),
        _cond_row("drawdown25_stable", cond, f, 63),
        _cond_row("recovery_ema50", cond, f, 63),
        _cond_row("year_negative", cond, f, 63),
        _cond_row("extended_year", cond, f, 63),
        _cond_row("stage2", cond, f, 63),
        _cond_row("near_high", cond, f, 63),
    ]
    recent_recovery = bool(cond["recovery_ema50"].iloc[-5:].any())
    stabilising = bool(l["rsi14"] > 45 or l["close"] > l["ema20"])
    value = bool(cond["drawdown25"].iloc[-1] or cond["year_negative"].iloc[-1])
    extended = bool(cond["extended_year"].iloc[-1] and (cond["near_high"].iloc[-1] or cond["extended_now"].iloc[-1]))
    if value and (stabilising or recent_recovery):
        signal, key = "BUY", ("drawdown25_stable" if cond["drawdown25"].iloc[-1] else "recovery_ema50" if recent_recovery else "year_negative")
    elif extended:
        signal, key = "REDUCE", "extended_year"
    elif l["uptrend"]:
        signal, key = "HOLD", "stage2"
    elif value:
        signal, key = "NEUTRAL", "drawdown25"  # falling knife: wait for stabilisation
    else:
        signal, key = "NEUTRAL", None
    ev = UNIVERSE_EVIDENCE.get(key, {}) if key else {}
    own = next((r["own"] for r in rows if r["key"] == key), None) if key else None
    close = round(float(l["close"]), 2)
    stop = target = None
    if signal == "BUY":
        stop = round(float(f["low"].tail(20).min()) - 1.0 * float(l["atr"]), 2)
        exp = ev.get("fwd63") or 6.0
        # a natural level (200-DMA, 20-day high, 52-week high) within 3-15% above price makes a better target than a bare %
        levels = [v for v in (float(l["sma200"]), float(l["dc20_high"]), float(l["high52"])) if np.isfinite(v) and close * 1.03 < v < close * 1.15]
        target = round(max(close * (1 + exp / 100), max(levels)) if levels else close * (1 + exp / 100), 2)
    elif signal == "REDUCE":
        stop = round(float(l["ema50"]), 2)  # trail: hold while above the 50 EMA, else exit
    score = _mt_score(l, cond, signal)
    reasons = _mt_reasons(f, cond, signal, recent_recovery, stabilising)
    return {
        "signal": signal, "horizon": "1-3 months", "score": score, "matched": key, "entry": close if signal in ("BUY", "REDUCE") else None,
        "stop": stop, "target": target,
        "expected": {"fwd": ev.get("fwd63"), "hit": ev.get("hit63"), "horizon": 63, "years": ev.get("years"), "own": own} if ev else None,
        "reasons": reasons, "conditions": rows, "since": _since(cond[key]) if key and cond[key].iloc[-1] else None,
    }


def _mt_score(l: pd.Series, cond: dict, signal: str) -> int:
    s = 50
    if cond["drawdown25"].iloc[-1]:
        s += 12
    if cond["year_negative"].iloc[-1]:
        s += 8
    if cond["recovery_ema50"].iloc[-5:].any():
        s += 8
    if l["rsi14"] > 45 and l["pct_from_52h"] < -25:
        s += 6
    if l["close"] > l["ema20"]:
        s += 4
    if l["bench_above_200"] == 0:
        s += 5
    if cond["extended_year"].iloc[-1]:
        s -= 12
    if cond["near_high"].iloc[-1]:
        s -= 6
    if cond["extended_now"].iloc[-1]:
        s -= 6
    if l["pct_from_52h"] < -25 and l["rsi14"] < 35 and l["close"] < l["ema20"]:
        s -= 8  # still falling
    return int(max(0, min(100, s)))


def _mt_reasons(f: pd.DataFrame, cond: dict, signal: str, recent_recovery: bool, stabilising: bool) -> list[str]:
    l = f.iloc[-1]
    r = []
    p = l["pct_from_52h"]
    r.append(f"{'+' if p < -25 else '·' if p < -15 else '-'} {abs(p):.0f}% below the 52-week high"
             + (" (25%+ drawdowns recovered +6.4% avg over 3 months, 68% positive)" if p < -25 else ""))
    if pd.notna(l["ret_252"]):
        r.append(f"{'+' if l['ret_252'] < -10 else '-' if l['ret_252'] > 40 else '·'} 12-month return {l['ret_252']:+.0f}%"
                 + (" (negative years were followed by above-average returns in 6/6 years)" if l["ret_252"] < -10 else
                    " (40%+ years underperformed afterwards)" if l["ret_252"] > 40 else ""))
    if recent_recovery:
        r.append("+ crossed back above the 50 EMA from below the 200-DMA within the last 5 days (recovery trigger, 5/5 years)")
    r.append(f"{'+' if stabilising else '-'} {'stabilising' if stabilising else 'still weak'}: RSI(14) {l['rsi14']:.0f}, close {'above' if l['close'] > l['ema20'] else 'below'} the 20 EMA")
    r.append(f"{'·'} 3-month return {l['ret_63']:+.1f}%" + (f", vs NIFTY {l['rs_63']:+.1f}%" if pd.notna(l["rs_63"]) else ""))
    if l["uptrend"]:
        r.append("· uptrend (50 > 200 EMA): fine to hold, but strength did not predict outperformance in the research")
    return r


# ----- long term ---------------------------------------------------------------------------------------
def _long_term(f: pd.DataFrame, cond: dict, fund: dict) -> dict:
    l = f.iloc[-1]
    rows = [
        _cond_row("drawdown25", cond, f, 126, evidence_key="drawdown25_lt"),
        _cond_row("year_negative", cond, f, 126, evidence_key="year_negative_lt"),
        _cond_row("bench_bear", cond, f, 126, evidence_key="bench_bear_lt"),
        _cond_row("extended_year", cond, f, 126),
        _cond_row("stage2", cond, f, 126),
        _cond_row("near_high", cond, f, 126),
    ]
    fscore, freasons = _fund_score(fund)
    quality = (fscore if fscore is not None else 50) >= 50
    value = bool(cond["drawdown25"].iloc[-1] or cond["year_negative"].iloc[-1])
    stabilising = bool(l["rsi14"] > 40 or l["close"] > l["ema20"])
    pe = fund.get("trailingPE")
    if value and quality and stabilising:
        signal, key = "BUY", ("drawdown25_lt" if cond["drawdown25"].iloc[-1] else "year_negative_lt")
    elif cond["extended_year"].iloc[-1] and cond["near_high"].iloc[-1] and ((pe and pe > 45) or not quality):
        signal, key = "REDUCE", "extended_year"
    elif cond["stage2"].iloc[-1] and quality:
        signal, key = "HOLD", "stage2"
    elif value and not quality:
        signal, key = "NEUTRAL", "drawdown25_lt"
    else:
        signal, key = "NEUTRAL", None
    ev = UNIVERSE_EVIDENCE.get(key, {}) if key else {}
    own = next((r["own"] for r in rows if r["key"] == (key or "").replace("_lt", "")), None) if key else None
    tech = _lt_tech_score(l, cond)
    score = int(round(tech * 0.6 + (fscore if fscore is not None else 50) * 0.4))
    stage = ("stage 2 (advancing)" if cond["stage2"].iloc[-1] else
             "stage 4 (declining)" if (l["close"] < l["sma200"] and l["sma200_slope"] < 0 and not stabilising) else
             "stage 1 (basing)" if l["close"] < l["sma200"] else "stage 3 (topping)")
    close = round(float(l["close"]), 2)
    treasons = [
        f"{'+' if value else '·'} {'value entry: ' if value else ''}{abs(l['pct_from_52h']):.0f}% below the 52-week high, 12-month return {l['ret_252']:+.0f}%" if pd.notna(l["ret_252"]) else "",
        f"{'+' if l['close'] > l['sma200'] else '-'} price {'above' if l['close'] > l['sma200'] else 'below'} the 200-DMA ({l['sma200']:.0f}), "
        f"200-DMA {'rising' if l['sma200_slope'] > 0 else 'falling'}",
        f"{'+' if l['bench_above_200'] == 0 else '·'} NIFTY {'below' if l['bench_above_200'] == 0 else 'above'} its 200-DMA"
        + (" (stocks bought during index corrections returned +10.4% over 6 months, 75% positive)" if l["bench_above_200"] == 0 else ""),
        f"· 6-month relative strength vs NIFTY {l['rs_126']:+.1f}%, 12-month {l['rs_252']:+.1f}%" if pd.notna(l["rs_126"]) and pd.notna(l["rs_252"]) else "",
    ]
    return {
        "signal": signal, "horizon": "3-12 months", "score": score, "tech_score": tech, "fund_score": fscore, "stage": stage, "matched": key,
        "entry": close if signal == "BUY" else None, "stop": round(close * 0.85, 2) if signal == "BUY" else None,
        "target": round(max(close * (1 + (ev.get("fwd126") or 9) / 100), float(l["high52"]) if close < l["high52"] < close * 1.35 else 0), 2) if signal == "BUY" else None,
        "expected": {"fwd": ev.get("fwd126"), "hit": ev.get("hit126"), "horizon": 126, "years": ev.get("years"), "own": own} if ev else None,
        "reasons": [x for x in treasons if x] + freasons, "conditions": rows,
        "fundamentals": {k: fund.get(k) for k in _FUND_KEYS if fund.get(k) is not None} if fund else None,
    }


def _lt_tech_score(l: pd.Series, cond: dict) -> int:
    s = 50
    if cond["drawdown25"].iloc[-1]:
        s += 12
    if cond["year_negative"].iloc[-1]:
        s += 8
    if l["bench_above_200"] == 0:
        s += 6
    if l["rsi14"] > 40 or l["close"] > l["ema20"]:
        s += 6
    if cond["extended_year"].iloc[-1]:
        s -= 10
    if cond["near_high"].iloc[-1]:
        s -= 5
    if l["close"] < l["sma200"] and l["sma200_slope"] < 0 and l["rsi14"] < 35:
        s -= 8
    return int(max(0, min(100, s)))


def _fund_score(fund: dict) -> tuple[int | None, list[str]]:
    if not fund or (fund.get("trailingPE") is None and fund.get("returnOnEquity") is None):
        return None, ["· fundamentals not available from Yahoo for this symbol"]
    s, r = 50, []
    pe = fund.get("trailingPE")
    if pe is not None:
        s += 8 if pe < 25 else 0 if pe < 45 else -8
        r.append(f"{'+' if pe < 25 else '·' if pe < 45 else '-'} P/E {pe:.1f}" + (f" (forward {fund['forwardPE']:.1f})" if fund.get("forwardPE") else ""))
    roe = fund.get("returnOnEquity")
    if roe is not None:
        s += 10 if roe > 0.15 else 0 if roe > 0.08 else -10
        r.append(f"{'+' if roe > 0.15 else '·' if roe > 0.08 else '-'} ROE {roe * 100:.1f}%")
    de = fund.get("debtToEquity")
    if de is not None:
        s += 5 if de < 60 else 0 if de < 150 else -8
        r.append(f"{'+' if de < 60 else '·' if de < 150 else '-'} debt/equity {de:.0f}%")
    eg = fund.get("earningsGrowth")
    if eg is not None:
        s += 10 if eg > 0.10 else 3 if eg > 0 else -10
        r.append(f"{'+' if eg > 0.10 else '·' if eg > 0 else '-'} earnings growth {eg * 100:+.0f}%")
    rg = fund.get("revenueGrowth")
    if rg is not None:
        s += 5 if rg > 0.08 else 0 if rg > 0 else -5
        r.append(f"{'+' if rg > 0.08 else '·' if rg > 0 else '-'} revenue growth {rg * 100:+.0f}%")
    pm = fund.get("profitMargins")
    if pm is not None:
        s += 4 if pm > 0.12 else 0 if pm > 0.04 else -4
    rec, n_an = fund.get("recommendationKey"), fund.get("numberOfAnalystOpinions")
    if rec and n_an:
        s += {"strong_buy": 6, "buy": 4, "hold": 0, "underperform": -4, "sell": -6}.get(rec, 0)
        r.append(f"· analysts ({n_an}): {rec.replace('_', ' ')}" + (f", mean target {fund['targetMeanPrice']:.0f}" if fund.get("targetMeanPrice") else ""))
    return int(max(0, min(100, s))), r


# ----- summary / chart ---------------------------------------------------------------------------------
def _since(mask: pd.Series) -> str | None:
    m = mask.to_numpy()
    if not m[-1]:
        return None
    i = len(m) - 1
    while i > 0 and m[i - 1]:
        i -= 1
    return mask.index[i].strftime("%Y-%m-%d")


def _summary(out: dict) -> dict:
    st, mt, lt = out["short_term"]["signal"], out["medium_term"]["signal"], out["long_term"]["signal"]
    buys = sum(1 for s in (st, mt, lt) if s == "BUY")
    reduces = sum(1 for s in (mt, lt) if s == "REDUCE")
    if buys >= 2:
        bias = "BULLISH"
    elif buys == 1:
        bias = "MILDLY BULLISH"
    elif reduces >= 1:
        bias = "REDUCE"
    else:
        bias = "NEUTRAL"
    parts = []
    if st == "BUY":
        parts.append("short-term BUY (dip reversal)")
    elif st == "WAIT":
        parts.append("short-term: dip in progress, wait for the reversal day")
    if mt == "BUY":
        parts.append("medium-term BUY (recovery from drawdown)")
    elif mt == "REDUCE":
        parts.append("medium-term REDUCE (extended)")
    elif mt == "HOLD":
        parts.append("medium-term HOLD")
    if lt == "BUY":
        parts.append("long-term BUY (value + quality)")
    elif lt == "REDUCE":
        parts.append("long-term REDUCE")
    elif lt == "HOLD":
        parts.append("long-term HOLD")
    return {"bias": bias, "short": st, "medium": mt, "long": lt, "headline": "; ".join(parts) or "no actionable setup on any horizon"}


def _bars(f: pd.DataFrame, n: int = 320) -> list[dict]:
    rows = []
    for ts, r in f.tail(n).iterrows():
        rows.append({"time": ts.strftime("%Y-%m-%d"), "open": _f(r["open"]), "high": _f(r["high"]), "low": _f(r["low"]), "close": _f(r["close"]),
                     "volume": _f(r["volume"], 0), "ema20": _f(r["ema20"]), "ema50": _f(r["ema50"]), "ema200": _f(r["ema200"]),
                     "sma200": _f(r["sma200"]), "rsi14": _f(r["rsi14"], 1)})
    return rows
