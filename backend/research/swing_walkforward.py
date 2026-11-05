"""Walk-forward view of the swing engine: per-calendar-year stats for the most promising short-term variants,
with and without the NIFTY-trend and relative-strength filters, plus a random-entry baseline and the
regime rules by year.

    backend/.venv/Scripts/python.exe research/swing_walkforward.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.store import get_candles  # noqa: E402
from app.swing.backtest import run_random, run_regime, run_rule  # noqa: E402
from app.swing.indicators import compute_daily_features  # noqa: E402
from app.swing.strategies import REGIMES, SwingConfig  # noqa: E402
from research.swing_candidates import DAYS, UNIVERSE  # noqa: E402

YEARS = ["2021", "2022", "2023", "2024", "2025", "2026"]

VARIANTS = {
    "random 2atr 2R": ("random", dict(target_rr=2.0, exit_mode="target", max_hold_days=15)),
    "pullback 2R": ("pullback", dict(target_rr=2.0, exit_mode="target", max_hold_days=15)),
    "pullback 2R +bench": ("pullback", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True)),
    "pullback 2R +bench+rs": ("pullback", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
    "rsi_reclaim 1.5R": ("rsi_reclaim", dict(target_rr=1.5, exit_mode="target", max_hold_days=15)),
    "rsi_reclaim 1.5R +bench": ("rsi_reclaim", dict(target_rr=1.5, exit_mode="target", max_hold_days=15, require_bench_trend=True)),
    "rsi_reclaim 1.5R +bench+rs": ("rsi_reclaim", dict(target_rr=1.5, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
    "rsi_reclaim 2R +bench+rs": ("rsi_reclaim", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
    "ema_cross trail": ("ema_cross", dict(target_rr=2.0, exit_mode="trail_ema20", max_hold_days=30)),
    "ema_cross trail +bench": ("ema_cross", dict(target_rr=2.0, exit_mode="trail_ema20", max_hold_days=30, require_bench_trend=True)),
    "ema_cross trail +bench+rs": ("ema_cross", dict(target_rr=2.0, exit_mode="trail_ema20", max_hold_days=30, require_bench_trend=True, require_rs=True)),
    "rsi2 sma5": ("rsi2", dict(target_rr=2.0, exit_mode="sma5", max_hold_days=10)),
    "rsi2 sma5 +bench": ("rsi2", dict(target_rr=2.0, exit_mode="sma5", max_hold_days=10, require_bench_trend=True)),
    "inside_break 2R +bench+rs": ("inside_break", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
    "breakout20 2R +bench+rs": ("breakout20", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
    "macd 2R +bench+rs": ("macd", dict(target_rr=2.0, exit_mode="target", max_hold_days=15, require_bench_trend=True, require_rs=True)),
}


def yearly(trades: list[dict], key: str = "r_multiple") -> dict:
    out = {}
    for y in YEARS:
        ts = [t for t in trades if t["entry_date"].startswith(y) and t.get("exit_reason") != "OPEN" and not t.get("open")]
        if not ts:
            out[y] = "   -   "
            continue
        v = np.array([t[key] for t in ts])
        out[y] = f"{len(ts):3d}/{(v > 0).mean() * 100:2.0f}%/{v.mean():+.2f}"
    return out


def main() -> None:
    t0 = time.time()
    bench = get_candles("NIFTY", "1d", DAYS)
    feats = {}
    for s in UNIVERSE:
        df = get_candles(s, "1d", DAYS)
        if len(df) >= 600:
            feats[s] = compute_daily_features(df, bench)
    print(f"{len(feats)} stocks loaded in {time.time() - t0:.0f}s   (cells: trades / win% / avg R)\n")
    header = f"{'variant':30s}" + "".join(f"{y:>16s}" for y in YEARS) + f"{'ALL':>18s}"
    print(header)
    rows = []
    for name, (rule, kw) in VARIANTS.items():
        cfg = SwingConfig(strategy=rule if rule != "random" else "pullback", **kw)
        trades = []
        for f in feats.values():
            trades += run_random(f, cfg) if rule == "random" else run_rule(f, cfg)
        y = yearly(trades)
        closed = [t for t in trades if t["exit_reason"] != "OPEN"]
        r = np.array([t["r_multiple"] for t in closed]) if closed else np.array([0.0])
        buy = np.array([t["r_multiple"] for t in closed if t["side"] == "BUY"]) if closed else np.array([0.0])
        allc = f"{len(closed):4d}/{(r > 0).mean() * 100:2.0f}%/{r.mean():+.2f}"
        print(f"{name:30s}" + "".join(f"{y[yy]:>16s}" for yy in YEARS) + f"{allc:>18s}   buy-only R {buy.mean():+.2f} (n={len(buy)})")
        rows.append({"variant": name, **{yy: y[yy] for yy in YEARS}, "all": allc})
    pd.DataFrame(rows).to_csv(Path(__file__).with_name("swing_walkforward.csv"), index=False)

    print("\nregime rules, long positions by entry year (positions / win% / avg net %):")
    for rule in REGIMES:
        pos = []
        for f in feats.values():
            pos += [p for p in run_regime(f, rule)["positions"] if p["side"] == "BUY" and not p["open"]]
        y = yearly(pos, key="net_pct")
        print(f"{rule:30s}" + "".join(f"{y[yy]:>16s}" for yy in YEARS))
    # buy & hold by year for reference
    print("\nbuy & hold, average stock return per calendar year:")
    for yy in YEARS:
        rets = []
        for f in feats.values():
            d = f[f.index.year == int(yy)]
            if len(d) > 20:
                rets.append((d["close"].iloc[-1] / d["open"].iloc[0] - 1) * 100)
        print(f"  {yy}: {np.mean(rets):+.1f}%  (NIFTY {((bench[bench.index.year == int(yy)]['close'].iloc[-1] / bench[bench.index.year == int(yy)]['open'].iloc[0] - 1) * 100):+.1f}%)")
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
