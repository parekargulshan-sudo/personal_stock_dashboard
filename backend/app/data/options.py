"""Option contract selection, Black-Scholes pricing and Indian transaction charges."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, datetime, time

import numpy as np
import pandas as pd
# Scalar normal distribution, equivalent to scipy.stats.norm for option pricing.
class _Normal:
    @staticmethod
    def cdf(x):
        return 0.5 * math.erfc(-x / math.sqrt(2.0))

    @staticmethod
    def pdf(x):
        return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

norm = _Normal()

from .instruments import instruments
from .symbols import is_index, normalize

MARKET_CLOSE = time(15, 30)
RISK_FREE = 0.065
TRADING_MINUTES_PER_DAY = 375


# ----- expiry / strike selection ------------------------------------------------------------------
def _month_code(d: date) -> str:
    return d.strftime("%b").upper()


def build_trading_symbol(underlying: str, expiry: date, strike: float, opt_type: str) -> str:
    """Best-effort NSE/Groww style trading symbol when the instrument master has no row (future expiries)."""
    k = int(strike) if float(strike).is_integer() else strike
    return f"{normalize(underlying)}{expiry:%y}{_month_code(expiry)}{k}{opt_type}"


def groww_symbol(underlying: str, expiry: date, strike: float, opt_type: str) -> str:
    k = int(strike) if float(strike).is_integer() else strike
    return f"NSE-{normalize(underlying)}-{expiry:%d%b%y}-{k}-{opt_type}"


def _fallback_expiries(underlying: str, on: date) -> list[date]:
    """Used only when the instrument master is unavailable: NIFTY weekly (Tuesday), everything else monthly (last Tuesday)."""
    out: list[date] = []
    d = on
    u = normalize(underlying)
    for _ in range(120):
        if d.weekday() == 1:  # Tuesday
            if u == "NIFTY":
                out.append(d)
            else:
                nxt = d + pd.Timedelta(days=7)
                if nxt.month != d.month:
                    out.append(d)
        d = d + pd.Timedelta(days=1)
        if len(out) >= 6:
            break
    return out


def pick_expiry(underlying: str, on: datetime, hold_days: int = 1, min_dte: int | None = None) -> date | None:
    """Nearest expiry that still has enough life for the planned hold.

    min_dte: minimum calendar days to expiry at entry. Default: hold_days (intraday -> 1, so an
    expiry-day contract is skipped after 11:00 because gamma/theta make it a lottery ticket).
    """
    on_date = on.date()
    # The instrument master only lists contracts that exist *today*, so for historical dates we merge in a
    # synthetic calendar (NIFTY weekly on Tuesday, others monthly) and take the earliest usable expiry.
    listed = instruments.expiries(underlying, on_date)
    synthetic = _fallback_expiries(underlying, on_date)
    exps = sorted(set(listed) | set(synthetic))
    if listed:
        # a listed expiry within 8 days of a synthetic one is the holiday-shifted real date; drop the synthetic twin
        exps = [e for e in exps if e in listed or not any(0 < (e - l).days <= 3 for l in listed)]
    if not exps:
        return None
    min_dte = hold_days if min_dte is None else min_dte
    for e in exps:
        dte = (e - on_date).days
        if dte == 0 and on.time() < time(11, 0) and hold_days <= 1:
            return e  # morning of expiry day is still tradeable intraday
        if dte >= min_dte:
            return e
    return exps[-1]


def pick_strike(underlying: str, spot: float, opt_type: str, moneyness: str = "ATM", expiry: date | None = None) -> float:
    step = instruments.strike_step(underlying, spot)
    ladder = instruments.strikes(underlying, expiry) if expiry else []
    if ladder:
        atm = min(ladder, key=lambda k: abs(k - spot))
        i = ladder.index(atm)
        shift = {"ATM": 0, "ITM1": -1 if opt_type == "CE" else 1, "OTM1": 1 if opt_type == "CE" else -1,
                 "ITM2": -2 if opt_type == "CE" else 2}[moneyness]
        return float(ladder[max(0, min(len(ladder) - 1, i + shift))])
    atm = round(spot / step) * step
    shift = {"ATM": 0, "ITM1": -1 if opt_type == "CE" else 1, "OTM1": 1 if opt_type == "CE" else -1,
             "ITM2": -2 if opt_type == "CE" else 2}[moneyness]
    return float(atm + shift * step)


@dataclass
class OptionPick:
    underlying: str
    opt_type: str
    strike: float
    expiry: str
    dte: int
    trading_symbol: str
    groww_symbol: str
    lot_size: int | None
    moneyness: str
    source: str  # "instrument_master" | "derived"

    def to_dict(self) -> dict:
        return asdict(self)


def select_option(underlying: str, spot: float, opt_type: str, on: datetime, hold_days: int = 1, moneyness: str = "ATM") -> OptionPick | None:
    expiry = pick_expiry(underlying, on, hold_days)
    if expiry is None:
        return None
    strike = pick_strike(underlying, spot, opt_type, moneyness, expiry)
    row = instruments.contract(underlying, expiry, strike, opt_type)
    return OptionPick(
        underlying=normalize(underlying),
        opt_type=opt_type,
        strike=strike,
        expiry=expiry.isoformat(),
        dte=(expiry - on.date()).days,
        trading_symbol=row["trading_symbol"] if row else build_trading_symbol(underlying, expiry, strike, opt_type),
        groww_symbol=row["groww_symbol"] if row else groww_symbol(underlying, expiry, strike, opt_type),
        lot_size=row["lot_size"] if row else instruments.lot_size(underlying),
        moneyness=moneyness,
        source="instrument_master" if row else "derived",
    )


# ----- pricing ------------------------------------------------------------------------------------
def time_to_expiry_years(now: datetime, expiry: date) -> float:
    """Trading-time fraction: counts only market minutes, 252 sessions a year. Never below ~5 minutes."""
    expiry_close = datetime.combine(expiry, MARKET_CLOSE)
    if now >= expiry_close:
        return 5 / TRADING_MINUTES_PER_DAY / 252
    days = np.busday_count(now.date(), expiry)  # whole sessions between now's date and expiry date
    mins_today = max(0.0, (datetime.combine(now.date(), MARKET_CLOSE) - now).total_seconds() / 60)
    mins_today = min(mins_today, TRADING_MINUTES_PER_DAY)
    total_minutes = days * TRADING_MINUTES_PER_DAY + mins_today
    return max(total_minutes, 5) / TRADING_MINUTES_PER_DAY / 252


def bs_price(spot: float, strike: float, t_years: float, iv: float, opt_type: str, r: float = RISK_FREE) -> float:
    if t_years <= 0 or iv <= 0:
        return max(0.0, spot - strike) if opt_type == "CE" else max(0.0, strike - spot)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / (iv * math.sqrt(t_years))
    d2 = d1 - iv * math.sqrt(t_years)
    if opt_type == "CE":
        return spot * norm.cdf(d1) - strike * math.exp(-r * t_years) * norm.cdf(d2)
    return strike * math.exp(-r * t_years) * norm.cdf(-d2) - spot * norm.cdf(-d1)


def bs_greeks(spot: float, strike: float, t_years: float, iv: float, opt_type: str, r: float = RISK_FREE) -> dict:
    if t_years <= 0 or iv <= 0:
        return {"delta": 1.0 if (opt_type == "CE") == (spot > strike) else 0.0, "theta_per_day": 0.0, "gamma": 0.0}
    sq = math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / (iv * sq)
    d2 = d1 - iv * sq
    pdf = norm.pdf(d1)
    delta = norm.cdf(d1) if opt_type == "CE" else norm.cdf(d1) - 1
    gamma = pdf / (spot * iv * sq)
    if opt_type == "CE":
        theta = -(spot * pdf * iv) / (2 * sq) - r * strike * math.exp(-r * t_years) * norm.cdf(d2)
    else:
        theta = -(spot * pdf * iv) / (2 * sq) + r * strike * math.exp(-r * t_years) * norm.cdf(-d2)
    return {"delta": round(delta, 3), "gamma": round(gamma, 5), "theta_per_day": round(theta / 252, 2)}


def realized_vol(close: pd.Series, bars_per_day: int = 75, lookback_days: int = 10) -> float:
    """Annualised close-to-close volatility from intraday bars; a stand-in for implied vol."""
    rets = np.log(close).diff().dropna()
    if len(rets) < bars_per_day:
        return 0.15
    rets = rets.tail(bars_per_day * lookback_days)
    return float(rets.std() * math.sqrt(bars_per_day * 252))


def implied_vol_guess(underlying: str, close: pd.Series, vix: float | None) -> float:
    """IV used when no option chain is available. NIFTY -> India VIX; stocks -> realised vol with an options premium."""
    if normalize(underlying) == "NIFTY" and vix:
        return vix / 100
    rv = realized_vol(close)
    if is_index(underlying):
        return max(0.10, rv * 1.1)
    return max(0.18, rv * 1.15)


# ----- charges (NSE options, buy side) ------------------------------------------------------------
@dataclass
class Charges:
    brokerage_per_order: float = 20.0
    stt_sell_pct: float = 0.1  # % of sell-side premium (since Oct 2024)
    exchange_txn_pct: float = 0.0353  # NSE options, % of premium
    sebi_pct: float = 0.0001
    stamp_buy_pct: float = 0.003
    gst_pct: float = 18.0
    ipft_pct: float = 0.0005

    def round_trip(self, buy_premium: float, sell_premium: float, qty: int) -> float:
        buy_val = buy_premium * qty
        sell_val = sell_premium * qty
        turnover = buy_val + sell_val
        brokerage = 2 * self.brokerage_per_order
        txn = turnover * (self.exchange_txn_pct + self.sebi_pct + self.ipft_pct) / 100
        stt = sell_val * self.stt_sell_pct / 100
        stamp = buy_val * self.stamp_buy_pct / 100
        gst = (brokerage + txn) * self.gst_pct / 100
        return round(brokerage + txn + stt + stamp + gst, 2)


CHARGES = Charges()
