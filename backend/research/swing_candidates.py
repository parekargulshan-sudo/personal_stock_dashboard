"""Research harness for the daily (swing / positional) engine.

Runs every short-term rule x exit variant over a universe of liquid NSE stocks on ~5 years of daily
candles, with a train / validate split, and every regime rule for the medium / long-term horizons.
Writes research/swing_results.csv and prints the ranking.

    backend/.venv/Scripts/python.exe research/swing_candidates.py
"""
from __future__ import annotations

import itertools
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.store import get_candles  # noqa: E402
from app.swing.backtest import run_regime, run_rule, stats  # noqa: E402
from app.swing.indicators import compute_daily_features  # noqa: E402
from app.swing.strategies import REGIMES, RULES, SwingConfig  # noqa: E402

UNIVERSE = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "AXISBANK", "KOTAKBANK", "LT", "ITC",
    "HINDUNILVR", "BHARTIARTL", "BAJFINANCE", "MARUTI", "TATAMOTORS", "TATASTEEL", "SUNPHARMA", "TITAN",
    "ASIANPAINT", "ULTRACEMCO", "NTPC", "POWERGRID", "ONGC", "WIPRO", "HCLTECH", "TECHM", "ADANIENT",
    "ADANIPORTS", "JSWSTEEL", "HINDALCO", "COALINDIA", "DRREDDY", "CIPLA", "M&M", "BAJAJFINSV", "GRASIM",
    "INDUSINDBK", "EICHERMOT", "HEROMOTOCO", "NESTLEIND", "BPCL", "TATACONSUM", "APOLLOHOSP", "DLF", "TRENT",
]
DAYS = 365 * 6
SPLIT = datetime(2024, 7, 1)  # train before, validate from here


def load(symbol: str, bench: pd.DataFrame) -> pd.DataFrame | None:
    df = get_candles(symbol, "1d", DAYS)
    if df.empty or len(df) < 600:
        print(f"  skip {symbol}: {len(df)} bars")
        return None
    return compute_daily_features(df, bench)


def main() -> None:
    t0 = time.time()
    bench = get_candles("NIFTY", "1d", DAYS)
    feats: dict[str, pd.DataFrame] = {}
    for s in UNIVERSE:
        f = load(s, bench)
        if f is not None:
            feats[s] = f
    print(f"loaded {len(feats)} stocks in {time.time() - t0:.0f}s")

    rows = []
    variants = list(itertools.product(RULES.keys(), [1.5, 2.0, 3.0], ["target", "trail_ema20"], [15, 30]))
    variants += [("rsi2", 2.0, "sma5", 10)]
    for rule, rr, exit_mode, hold in variants:
        if rule == "rsi2" and exit_mode != "sma5":
            continue
        cfg = SwingConfig(strategy=rule, target_rr=rr, exit_mode=exit_mode, max_hold_days=hold)
        train, valid, per_stock_pos = [], [], 0
        for s, f in feats.items():
            trades = run_rule(f, cfg)
            tr = [t for t in trades if t["entry_date"] < SPLIT.strftime("%Y-%m-%d")]
            va = [t for t in trades if t["entry_date"] >= SPLIT.strftime("%Y-%m-%d")]
            train += tr
            valid += va
            if va and sum(t["net_pct"] for t in va) > 0:
                per_stock_pos += 1
        st, sv = stats(train), stats(valid)
        rows.append({
            "rule": rule, "rr": rr, "exit": exit_mode, "hold": hold,
            "train_trades": st.get("trades", 0), "train_win": st.get("win_rate"), "train_avg_r": st.get("avg_r"), "train_pf": st.get("profit_factor"),
            "valid_trades": sv.get("trades", 0), "valid_win": sv.get("win_rate"), "valid_avg_r": sv.get("avg_r"), "valid_pf": sv.get("profit_factor"),
            "valid_avg_pct": sv.get("avg_pct"), "valid_total_pct": sv.get("total_pct"), "valid_stocks_pos": per_stock_pos,
            "valid_buy_win": (sv.get("by_side", {}).get("BUY") or {}).get("win_rate"), "valid_buy_avg_r": (sv.get("by_side", {}).get("BUY") or {}).get("avg_r"),
            "valid_sell_win": (sv.get("by_side", {}).get("SELL") or {}).get("win_rate"), "valid_sell_avg_r": (sv.get("by_side", {}).get("SELL") or {}).get("avg_r"),
        })
        print(f"{rule:12s} rr={rr} {exit_mode:11s} hold={hold:2d} | train n={st.get('trades',0):4d} win={st.get('win_rate')} R={st.get('avg_r')} "
              f"| valid n={sv.get('trades',0):4d} win={sv.get('win_rate')} R={sv.get('avg_r')} pf={sv.get('profit_factor')} +stocks={per_stock_pos}/{len(feats)}")
    out = pd.DataFrame(rows)
    out.to_csv(Path(__file__).with_name("swing_results.csv"), index=False)

    print("\n=== top short-term variants by validate avg R (min 150 validate trades) ===")
    top = out[out.valid_trades >= 150].sort_values("valid_avg_r", ascending=False).head(12)
    print(top.to_string(index=False))

    print("\n=== regime rules (medium / long term), validate period ===")
    for rule in REGIMES:
        longs, shorts, bh, tim = [], [], [], []
        for s, f in feats.items():
            r = run_regime(f, rule, start=SPLIT)
            longs += [p for p in r["positions"] if p["side"] == "BUY" and not p["open"]]
            shorts += [p for p in r["positions"] if p["side"] == "SELL" and not p["open"]]
            bh.append(r["buy_hold_pct"])
            tim.append(r["time_in_market_pct"])
        lp = pd.Series([p["net_pct"] for p in longs])
        sp = pd.Series([p["net_pct"] for p in shorts])
        print(f"{rule:18s} long: n={len(lp)} win={round((lp>0).mean()*100,1) if len(lp) else None} avg={round(lp.mean(),2) if len(lp) else None} "
              f"total={round(lp.sum(),1) if len(lp) else None} | short: n={len(sp)} win={round((sp>0).mean()*100,1) if len(sp) else None} avg={round(sp.mean(),2) if len(sp) else None} "
              f"| buy&hold avg {round(sum(bh)/len(bh),1)}% · time in mkt {round(sum(tim)/len(tim),0)}%")
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
