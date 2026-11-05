"""Forward-return validation of the swing engine, independent of any exit model.

1. Does a rule's signal day have better forward returns than an average day? (entry edge)
2. Do composite scores rank stocks? Forward returns by score quintile for the short / medium /
   long-term scores, by year. A tip system is only useful if the top bucket beats the bottom bucket.

    backend/.venv/Scripts/python.exe research/swing_forward.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.store import get_candles  # noqa: E402
from app.swing.backtest import apply_filters  # noqa: E402
from app.swing.indicators import compute_daily_features  # noqa: E402
from app.swing.scores import lt_tech_score_vec, mt_score_vec, st_score_vec  # noqa: E402
from app.swing.strategies import RULES, SwingConfig  # noqa: E402
from research.swing_candidates import DAYS, UNIVERSE  # noqa: E402

HORIZONS = {"fwd10": 10, "fwd21": 21, "fwd63": 63, "fwd126": 126}


def add_forward(f: pd.DataFrame) -> pd.DataFrame:
    o, c = f["open"], f["close"]
    nxt_open = o.shift(-1)
    for k, n in HORIZONS.items():
        f[k] = (c.shift(-n) / nxt_open - 1) * 100
    return f


def fmt(v: pd.Series) -> str:
    v = v.dropna()
    return f"{len(v):5d} {v.mean():+5.2f}% {((v > 0).mean() * 100):3.0f}%" if len(v) else "    -"


def main() -> None:
    t0 = time.time()
    bench = get_candles("NIFTY", "1d", DAYS)
    frames = []
    for s in UNIVERSE:
        df = get_candles(s, "1d", DAYS)
        if len(df) < 600:
            continue
        f = compute_daily_features(df, bench)
        f = add_forward(f).iloc[210:]
        f["symbol"] = s
        f["st_score"] = st_score_vec(f)
        f["mt_score"] = mt_score_vec(f)
        f["lt_score"] = lt_tech_score_vec(f)
        cfg = SwingConfig()
        for name, rule in RULES.items():
            sig = rule(f, cfg)
            lo, sh = apply_filters(f, cfg, sig["long"], sig["short"])
            f[f"sig_{name}"] = lo
            f[f"sigs_{name}"] = sh
        frames.append(f)
    allf = pd.concat(frames)
    allf["year"] = allf.index.year
    print(f"{len(frames)} stocks, {len(allf)} stock-days, loaded in {time.time() - t0:.0f}s\n")

    print("=== baseline: every day (n, mean fwd %, hit rate) ===")
    print(f"{'':28s}" + "".join(f"{h:>20s}" for h in HORIZONS))
    print(f"{'all days':28s}" + "".join(f"{fmt(allf[h]):>20s}" for h in HORIZONS))
    for y in sorted(allf.year.unique()):
        d = allf[allf.year == y]
        print(f"{str(y):28s}" + "".join(f"{fmt(d[h]):>20s}" for h in HORIZONS))

    print("\n=== rule signal days (long), fwd returns vs baseline ===")
    for name in RULES:
        d = allf[allf[f"sig_{name}"]]
        print(f"{name + ' long':28s}" + "".join(f"{fmt(d[h]):>20s}" for h in HORIZONS))
        d = allf[allf[f"sigs_{name}"]]
        print(f"{name + ' short':28s}" + "".join(f"{fmt(d[h]):>20s}" for h in HORIZONS) + "   (short: want negative)")
    print("\nlong signals with NIFTY above 200-DMA and stock RS(63) > 0:")
    filt = (allf["bench_above_200"] == 1) & (allf["rs_63"] > 0)
    for name in RULES:
        d = allf[allf[f"sig_{name}"] & filt]
        print(f"{name + ' long+f':28s}" + "".join(f"{fmt(d[h]):>20s}" for h in HORIZONS))

    for score, horizons in (("st_score", ["fwd10", "fwd21"]), ("mt_score", ["fwd21", "fwd63"]), ("lt_score", ["fwd63", "fwd126"])):
        print(f"\n=== {score}: forward returns by score bucket ===")
        allf["bucket"] = pd.cut(allf[score], [-1, 30, 45, 55, 70, 101], labels=["<=30", "31-45", "46-55", "56-70", ">70"])
        print(f"{'bucket':28s}" + "".join(f"{h:>20s}" for h in horizons))
        for b, d in allf.groupby("bucket", observed=True):
            print(f"{str(b):28s}" + "".join(f"{fmt(d[h]):>20s}" for h in horizons))
        print("  top bucket minus bottom bucket, by year:")
        for y in sorted(allf.year.unique()):
            d = allf[allf.year == y]
            top, bot = d[d[score] > 70], d[d[score] <= 30]
            cells = []
            for h in horizons:
                t, b = top[h].dropna(), bot[h].dropna()
                cells.append(f"{(t.mean() - b.mean()) if len(t) and len(b) else float('nan'):+6.2f}% (n {len(t)}/{len(b)})")
            print(f"    {y}: " + "   ".join(cells))
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
