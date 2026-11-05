# Strategy notes

Two strategies are built in and selectable in Settings / Backtest (`strategy`):

| | `pullback` (default) | `confluence` |
|---|---|---|
| Idea | Trend + pullback to value (EMA21 / VWAP / CPR top) + reclaim candle | Supertrend flip / VWAP / CPR breakout scored 0-100 |
| Trades | few (about 1 per 2-3 sessions per instrument) | many (2-3 per session) |
| Win rate | 55-67% across 5 instruments | 30-40% |
| Payoff | 1.5R target, half booked at 1R, stop to breakeven | 3R target, stop to breakeven at 1R |
| Works on | NIFTY, BANKNIFTY, RELIANCE, HDFCBANK, INFY all profitable in the sample | NIFTY and RELIANCE only; loses on BANKNIFTY, HDFCBANK, INFY |

## How the pullback strategy was chosen

`backend/research/candidates.py` runs eight candidate entry logics through the same simulator, option
pricing and charges, on five instruments over 40 sessions, with a 70/30 train/validate split, for targets of
1 / 1.5 / 2 / 3 R and three trade-management styles (none, breakeven, scale-out). Candidates: the confluence
score, simple pullback, pullback-to-value v2, confluence+pullback, RSI(3) dip in trend, opening-range breakout,
CPR bounce, VWAP reclaim. Results are in `backend/research/candidates_results.csv`.

Pullback-to-value v2 with a 1.5R target and scale-out was the only configuration that was profitable on every
instrument with a positive validate-period average R on every instrument:

| Instrument | Trades | Win rate | Avg R | Profit factor | Net (1 lot-equivalent) | Validate win rate |
|---|---|---|---|---|---|---|
| NIFTY | 17 | 64.7% | +0.40 | 1.37 | +2,620 | 80% |
| BANKNIFTY | 20 | 60.0% | +0.28 | 1.11 | +1,405 | 50% |
| RELIANCE | 9 | 66.7% | +0.50 | 1.73 | +1,773 | 75% |
| HDFCBANK | 14 | 57.1% | +0.34 | 1.41 | +1,267 | 67% |
| INFY | 18 | 55.6% | +0.18 | 1.12 | +547 | 67% |

Honest reading: the win rate is high and consistent, but the edge per trade is small (about +0.3R) and the
trade count is low, so absolute P&L per instrument is modest. The strategy earns by being applied across a
watchlist of liquid F&O names, not by trading NIFTY alone. The confluence strategy makes more money on NIFTY
in this sample (about +15,600 at 3R) at a 30% win rate with deeper drawdowns and fails on other instruments.

### Pullback rules (CE; PE is the mirror)

1. Trend: Supertrend up, EMA9 > EMA21, close above VWAP for at least 6 consecutive bars, ADX(14) > 20, VWAP rising.
2. Pullback: within the last 6 bars the low reached the value zone (between EMA21/VWAP minus 0.1 ATR and the
   highest of EMA21 / VWAP / CPR top plus 0.1 ATR).
3. Trigger: a bullish candle whose body is at least 30% of its range, closing above EMA9 and above the previous bar's high.
4. Not extended: close within 1.2 ATR of EMA21. Entry window 10:00-14:00. No wide-CPR days.
5. Stop: the pullback low minus 0.1 ATR (clamped to 0.4-2.0 ATR). Target 1.5R. Half the position is booked at
   1R and the stop moves to entry for the rest, so a trade that reaches 1R cannot lose.

Scale-out needs at least 2 lots. With 1 lot, turn `scale_out` off (win rate drops to about 54%, avg R rises to about +0.37).

## What the engine does

All analysis runs on the **underlying** (NIFTY spot, or the stock), on 5-minute candles. Option charts
are not used for signals: an option's own VWAP/Supertrend is dominated by theta and strike effects and
whipsaws constantly. The underlying gives the direction and the risk; the option leg is then chosen
and priced from it.

### Indicators

| Indicator | Setting | Role |
|---|---|---|
| Supertrend | 10, 3 | Trend direction + structural stop |
| VWAP | session, resets daily | Institutional bias filter (for the index, a time-weighted typical-price VWAP, which is what charting apps draw for NIFTY spot) |
| CPR | previous day's H/L/C | Day-type forecast (narrow = trend, wide = range) and support/resistance |
| EMA 9 / 21 | | Momentum confirmation |
| Opening range | 09:15-09:30 | Breakout confirmation |
| ATR 14 | | Stop and target sizing |
| RSI 14 | | Over-extension penalty |

### Why a score instead of the raw rules

The raw "Supertrend buy + candle above VWAP" rule fires 3-5 times a day on NIFTY and most of those are
chop. Every ingredient is therefore a weighted component of a 0-100 **confluence score**, and a signal
only fires when the hard filters pass AND the score clears `min_score`.

Hard filters (must all be true):

- Supertrend aligned with the trade direction
- whole candle beyond VWAP (low above for CE, high below for PE)
- price not on the wrong side of the CPR band
- inside the entry window (default 09:30-14:30)
- not a wide-CPR day (configurable)

Score components (defaults, editable in Settings):

| Component | CE condition | Weight |
|---|---|---|
| Supertrend fresh flip (<= 4 bars) | direction just turned up | +25 (else +15 if already up) |
| Whole candle beyond VWAP | low > VWAP | +20 (close-only +10) |
| Beyond CPR band | close > TC | +15 (above pivot but inside band +5) |
| EMA 9 > 21 | | +10 |
| CPR regime | narrow / normal / wide | +15 / +5 / -15 |
| Opening range broken | close > OR high | +10 |
| RSI 50-70 | | +5 (RSI > 75: -10) |
| VWAP rising | | +5 |

PE is the mirror image.

A signal is **edge-triggered**: it fires on the first bar where everything becomes true, not on every bar
while it stays true. The scanner reports a setup as FRESH (<= 4 bars old), RUNNING, STOPPED (stop already
hit since the signal, do not chase) or TARGET_DONE.

### Stop, target, exits

- Stop (CE) = the higher of the Supertrend line and `entry - sl_atr_mult x ATR`, clamped to
  `[min_risk_atr, max_risk_atr] x ATR` (default 0.4-1.5 ATR). On NIFTY this is typically 20-45 points.
- Target = `target_rr x risk` (default 3R). The nearest CPR/floor-pivot level is shown as a reference.
- Trailing: `breakeven` moves the stop to entry after +1R (default), `supertrend` then trails the ST line.
- Exit on Supertrend flip against the trade (default on).
- Time exit at 15:15 for intraday. In `two_day` mode a trade is carried overnight only if it is >= 0.5R in
  profit at the close and the trend is intact, and is closed by 15:15 the next day.

### Option selection

- Expiry: nearest expiry with enough life for the hold. On expiry day the contract is only used before 11:00;
  after that the next expiry is picked. Real expiry dates, strikes and lot sizes come from Groww's public
  instrument master (no token needed); historical dates use a synthetic weekly-Tuesday / monthly calendar.
- Strike: ATM by default (ITM1 recommended for two-day holds to reduce the theta share).
- Quantity: `lot_size x lots`.

### Option P&L

With Groww connected, backtests and what-if use the actual 5-minute option candles. Without it, premiums
are estimated with Black-Scholes using India VIX (NIFTY) or realised volatility x 1.15 (stocks), and time
to expiry measured in trading minutes, so theta decay inside the day is modelled. NSE/SEBI charges, STT
(0.1% on the sell side), stamp duty, GST and Rs 20 brokerage per order are deducted.

## Confluence strategy backtest (Yahoo data, Black-Scholes premiums)

NIFTY, 40 sessions (Sep 10 - Nov 4 2026), 1 lot (65), intraday, `strategy=confluence`, min_score 75, 3R,
breakeven trail:

| Metric | Value |
|---|---|
| Trades | 95 |
| Win rate | 30.5% |
| Average R | +0.42 |
| Profit factor | 1.32 |
| Net P&L | about Rs 15,600 |

(An earlier run reported about Rs 31,500; that run had a bug that silently disabled the opening-range
component of the score. The numbers above are after the fix.)

Findings from the parameter sweep (70/30 train-validate split):

- `min_score` 75 beat 65 and 55 on both halves; `target_rr` 3 beat 2 and 1.5. The edge is in being selective
  and letting winners run, not in a tighter stop.
- Trades entered between 09:30 and 10:00 had the weakest average R; 12:00-14:00 the strongest.
- Narrow-CPR days produced more signals but no better average R than normal days in this sample.
- `two_day` mode made no difference: the 3R target or the stop resolves almost every trade intraday.
- It does not transfer: BANKNIFTY, HDFCBANK and INFY all lost money with it, which is why it is no longer the default.

Treat these as a baseline, not proof: 40 sessions is a small sample, Yahoo index data has no volume,
and the premiums are modelled.

## Plan once the Groww token is active

1. Settings -> Data provider -> Groww, paste the token (or key/secret, or TOTP) -> Save & reconnect.
2. Backtest tab -> run NIFTY for 90 days. The trade table will say "Groww option candles" as the price source,
   so P&L is from real premiums including real theta and IV moves.
3. Backtest tab -> Optimize. Apply only a row whose validate avg R is positive too.
4. Repeat on BANKNIFTY and your stock watchlist; stock option liquidity (bid-ask) is the next thing to check.
5. The candle store (`backend/dashboard.db`) keeps every 5-minute bar it sees, so the backtest window grows
   beyond Groww's 3-month intraday history the longer the app runs.

Ideas worth testing next, in order of expected value: an IV-rank filter (skip buying when VIX is in its top
decile), NIFTY futures volume for a real VWAP, OI change confirmation from the option chain, and a
premium-based stop (25-30% of premium) as an alternative to the spot stop.

## Stocks: daily swing / positional engine (added 2026-11-04)

Equities on the watchlist are **not** run through the intraday options strategy. They get three tips from
`backend/app/swing/`: short term (2-4 weeks), medium term (1-3 months), long term (3-12 months).

### How it was chosen (research/swing_*.py, 44 NSE large caps, daily candles Sep 2021 - Nov 2026)

1. **Eight classic entry rules** (EMA pullback, 20/55-day breakouts, MACD cross, RSI-50 reclaim, 20/50 EMA
   cross, inside-day break, RSI(2) mean reversion) x 3 targets x 2 exits x 2 holds, train / validate split.
   **None beat a random-entry baseline** (random: 47% win, +0.05 R). Trend-following regime rules
   (EMA stack, weekly Supertrend, stage 2, golden cross) made money only in the 2021-2023 bull years and lost
   in 2024-2026.
2. **Forward-return test by condition** (`swing_conditions.py`): the return 10 / 21 / 63 / 126 trading days after
   every day a condition was true, vs. the all-days baseline (+0.95% / 21d, +3.3% / 63d, +7.2% / 126d).

   | condition | 21d | 63d | 126d | years better than baseline |
   |---|---|---|---|---|
   | 5-day drop > 6% | +1.4% / 55% | +5.4% / 64% | +8.8% / 68% | 6/6 |
   | ... then close above previous day's high | +2.5% / 60% | +5.1% / 61% | +9.1% / 68% | 5/6 |
   | 25%+ below 52-week high | +2.4% / 60% | +6.4% / 68% | +9.6% / 73% | 5/6 |
   | below 200-DMA, crosses back above 50 EMA | +2.2% / 60% | +4.2% / 64% | +6.4% / 68% | 5/5 |
   | 12-month return < -10% | +2.0% / 60% | +4.8% / 65% | +7.2% / 70% | 6/6 |
   | NIFTY below its 200-DMA (any stock) | +1.5% / 56% | +5.2% / 64% | +10.4% / 75% | 4/5 |
   | stage 2 (above rising 200-DMA, RS > 0) | +0.7% / 53% | +3.1% / 58% | +7.7% / 63% | 1/6 |
   | within 5% of 52-week high | +0.7% / 53% | +3.0% / 56% | +8.0% / 64% | 1/6 |
   | 12-month return > 40% | +0.7% / 52% | +2.4% / 53% | +5.5% / 54% | 3/6 |

   In this universe and period **weakness was bought and strength faded**: every momentum / strength condition
   underperformed the baseline, every drawdown / washout condition beat it, in nearly every year.
3. **Short-term rule = `dip_reversal`**: 5-day drop > 6% in a stock already 15%+ below its 52-week high, then
   the first close above the previous day's high. Buy next open; stop = 5-day low - 1.5 ATR (a tight stop
   turned the 60%-positive condition into a 45% win rate); target = max(20 EMA, 1.5R); exit after 21 days.
   Simulated with charges, stop-before-target on the same day: **192 trades, 62.5% win, avg R +0.20,
   profit factor 1.72, +2.1% per trade, positive in 6/6 years** (2024 was flat). Long only: no short-side
   rule had an edge.
4. **Medium term**: BUY when 25%+ below the 52-week high or a negative 12-month return, once the stock is
   stabilising (RSI > 45 or close above the 20 EMA) or has crossed back above the 50 EMA; REDUCE when the
   12-month return is > 40% and price is at the high / extended; HOLD in an uptrend; otherwise no edge.
5. **Long term**: the same value-after-drawdown entry plus a fundamentals quality score from Yahoo (P/E, ROE,
   debt/equity, earnings and revenue growth, margins, analyst view); REDUCE on extended + expensive or weak
   fundamentals; HOLD in stage 2 with good fundamentals.

Every tip shows the universe evidence and the stock's own history for the same condition.

### Caveats

- The universe is today's large caps, i.e. survivors. Buy-the-dip statistics are flattered by stocks that fell
  and recovered; the ones that fell and never came back are not in the sample. Treat the numbers as upper
  bounds and the ranking (dips > strength) as the robust finding.
- 2021-2026 contains one long bull run and one long correction. Rerun `research/swing_conditions.py` after
  adding more history or symbols before trusting any single percentage.
- Fundamentals are a current snapshot and could not be backtested.
