"""Forward returns after specific oversold / overbought / stabilisation conditions, by horizon and year.
Used to choose the evidence-based BUY / SELL conditions for each horizon.

    backend/.venv/Scripts/python.exe research/swing_conditions.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.store import get_candles  # noqa: E402
from app.swing.indicators import compute_daily_features  # noqa: E402
from research.swing_candidates import DAYS, UNIVERSE  # noqa: E402
from research.swing_forward import HORIZONS, add_forward, fmt  # noqa: E402


def conditions(f: pd.DataFrame) -> dict[str, pd.Series]:
    c, rsi, ext = f["close"], f["rsi14"], f["ext_atr"]
    p52 = f["pct_from_52h"]
    bench_up = f["bench_above_200"] == 1
    stabilising = (c > c.shift(1)) & (rsi > rsi.shift(3))  # turning up
    return {
        # --- oversold / dip buys (short-term) ---
        "rsi14<30": rsi < 30,
        "rsi14<35 & turning up": (rsi < 35) & stabilising,
        "ext<-2 ATR": ext < -2,
        "ret5<-6%": f["ret_5"] < -6,
        "ret5<-6% & close>prev high": (f["ret_5"].shift(1) < -6) & (c > f["high"].shift(1)),
        "rsi2<5 above 200": (f["rsi2"] < 5) & (c > f["sma200"]),
        "rsi2<5 any": f["rsi2"] < 5,
        "3 down days & uptrend": (f["down_days"] >= 3) & f["uptrend"],
        "5 down days": f["down_days"] >= 5,
        "pullback to 50EMA in uptrend": f["uptrend"] & (f["low"] <= f["ema50"] * 1.01) & (c > f["ema50"]),
        # --- overbought (potential SELL / take profit) ---
        "rsi14>75": rsi > 75,
        "ext>2.5 ATR": ext > 2.5,
        "ret5>8%": f["ret_5"] > 8,
        "ret20>20%": f["ret_20"] > 20,
        "at 52w high & rsi>70": (p52 > -1) & (rsi > 70),
        "5 up days": f["up_days"] >= 5,
        # --- medium / long-term value vs momentum ---
        "pct52h<-25": p52 < -25,
        "pct52h<-25 & rsi>45": (p52 < -25) & (rsi > 45),
        "pct52h<-25 & c>ema20": (p52 < -25) & (c > f["ema20"]),
        "pct52h<-35": p52 < -35,
        "below 200 & 200 falling": (c < f["sma200"]) & (f["sma200_slope"] < 0),
        "below 200 & crosses above ema50": (c < f["sma200"]) & (c > f["ema50"]) & (c.shift(1) <= f["ema50"].shift(1)),
        "rs126<-15": f["rs_126"] < -15,
        "rs126<-15 & rs20>0": (f["rs_126"] < -15) & (f["rs_20"] > 0),
        "rs126>15": f["rs_126"] > 15,
        "stage2 (above rising 200, rs126>0)": (c > f["sma200"]) & (f["sma200_slope"] > 0) & (f["rs_126"] > 0),
        "near 52w high (>-5%)": p52 > -5,
        "ret252<-10": f["ret_252"] < -10,
        "ret252>40": f["ret_252"] > 40,
        # --- market regime interactions ---
        "NIFTY above 200": bench_up,
        "NIFTY below 200": ~bench_up,
        "NIFTY below 200 & rsi14<35 turning": (~bench_up) & (rsi < 35) & stabilising,
        "NIFTY above 200 & rsi14<35 turning": bench_up & (rsi < 35) & stabilising,
    }


def main() -> None:
    t0 = time.time()
    bench = get_candles("NIFTY", "1d", DAYS)
    frames = []
    for s in UNIVERSE:
        df = get_candles(s, "1d", DAYS)
        if len(df) < 600:
            continue
        f = add_forward(compute_daily_features(df, bench)).iloc[210:]
        for k, v in conditions(f).items():
            f["c:" + k] = v.fillna(False)
        frames.append(f)
    allf = pd.concat(frames)
    allf["year"] = allf.index.year
    print(f"{len(frames)} stocks loaded in {time.time() - t0:.0f}s\n")
    print(f"{'condition':40s}" + "".join(f"{h:>20s}" for h in HORIZONS) + "   years with fwd21 > baseline")
    base = {h: allf[h].mean() for h in HORIZONS}
    base_y = {y: allf[allf.year == y]["fwd21"].mean() for y in sorted(allf.year.unique())}
    print(f"{'ALL DAYS':40s}" + "".join(f"{fmt(allf[h]):>20s}" for h in HORIZONS))
    for col in [c for c in allf.columns if c.startswith("c:")]:
        d = allf[allf[col]]
        better = sum(1 for y, b in base_y.items() if len(d[d.year == y]) >= 20 and d[d.year == y]["fwd21"].mean() > b)
        total = sum(1 for y in base_y if len(d[d.year == y]) >= 20)
        print(f"{col[2:]:40s}" + "".join(f"{fmt(d[h]):>20s}" for h in HORIZONS) + f"   {better}/{total}")
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
