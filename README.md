# Options Strategy Dashboard (NIFTY + any NSE stock)

Local dashboard that runs an intraday options-buying strategy on 5-minute candles, tells you which option
to buy with entry / stop-loss / target, backtests it, replays "what if I had taken that trade", and watches
a watchlist for live triggers. Two strategies are built in: a high-win-rate **pullback-to-value** strategy
(default) and the original Supertrend + VWAP + CPR **confluence** breakout.

Strategy details and backtest findings: [STRATEGY.md](STRATEGY.md).

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| API + strategy | Python 3.11, FastAPI, pandas/numpy/scipy | Indicator math, backtesting and the Groww SDK are all Python-native |
| Data | Groww Trade API (`growwapi`) when a token is present, Yahoo Finance otherwise | Yahoo gives free delayed data and 60 days of 5-min history, enough to develop and backtest until the Groww token arrives |
| Database | SQLite (`backend/dashboard.db`, created automatically) | Yes, you need one, but nothing to install: it stores the watchlist, every signal fired, the scanner state, your strategy settings, and every 5-minute candle seen so history accumulates past the provider's window |
| UI | React 19 + Vite + TypeScript + Tailwind, TradingView lightweight-charts | Fast local dev server, proper candlestick chart |
| Scheduler | APScheduler in the API process | Scans the watchlist every 60 s during market hours |

Everything runs on localhost: API on `http://127.0.0.1:8000` (OpenAPI docs at `/docs`), UI on `http://localhost:5173`.

## Setup (once)

Requirements: Python 3.11, Node 20+, and optionally `uv`.

```powershell
.\setup.ps1
```

This creates `backend/.venv`, installs Python deps, copies `backend/.env.example` to `backend/.env`, and runs `npm install` for the UI.

## Run

Double-click `start.bat` (or run it from any terminal), or from PowerShell:

```powershell
.\start.ps1
```

Either one opens two windows (API + UI) and the browser on the dashboard. Stop them by closing the windows.

Manual equivalent:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --app-dir backend
```

```powershell
npm --prefix frontend run dev
```

## Connecting Groww (when the token arrives)

Either edit `backend/.env`:

```
DATA_PROVIDER=groww
GROWW_ACCESS_TOKEN=...        # or GROWW_API_KEY + GROWW_API_SECRET, or GROWW_TOTP_TOKEN + GROWW_TOTP_SECRET
```

or use **Settings -> Data provider** in the UI, which writes the same file and reconnects without a restart.
The header badge switches from `data: YAHOO` to `data: GROWW`. If Groww initialisation fails the app falls
back to Yahoo and shows the error in Settings.

With Groww connected:

- candles come from `get_historical_candles` (5-min, up to 3 months back, chunked automatically),
- backtests and what-if price the option leg from the **actual option contract candles** instead of Black-Scholes,
- the instrument master (already used without a token) supplies lot sizes, strikes and expiries.

## Tabs

- **Live Signal**: chart with Supertrend, VWAP, EMA 9/21, CPR band and signal arrows. The right card shows
  the current setup (BUY CE / BUY PE), entry, stop, target, the exact option symbol, lot size and quantity, and
  the score breakdown. Works for any symbol (NIFTY, BANKNIFTY, FINNIFTY, RELIANCE, ...).
- **Watchlist**: add symbols. Indices run the intraday options strategy: rows turn green (BUY CALL) or red
  (BUY PUT) with target, stop and option; "AVOID" marks wide-CPR range days. Stocks run the **daily engine**
  instead: a short-term (2-4 week) dip-reversal BUY with entry / stop / target, a medium-term (1-3 month)
  BUY / HOLD / REDUCE and a long-term (3-12 month) BUY / HOLD / REDUCE, each with the backtest evidence behind it.
  Expand a row for the full three-horizon view. The signal log below keeps every trigger.
- **Stocks**: daily chart (EMA 20/50/200, rule entries and exits, current setup levels), the three horizon cards
  with every condition's universe evidence and the stock's own history, fundamentals, and the rule's trade list
  on that stock. Pick another short-term rule from the dropdown to compare. See [STRATEGY.md](STRATEGY.md) for
  how the rules were chosen (and why the engine buys weakness, not strength).
- **Backtest**: run the strategy over up to 60 days (Yahoo) or 90 days (Groww); stats, equity curve, breakdowns
  by exit reason / CPR regime / side / hour, full trade list with option premiums and net P&L after charges.
  **Optimize parameters** grid-searches stop, target, score and trailing with a train/validate split; Apply saves a row as the live settings.
- **What-If**: pick a symbol, date-time and direction (or let the strategy decide) and see exactly what would
  have happened: exit reason, spot move, premium in/out, net P&L, max loss / gain planned, and a replay chart.
- **Paper Trading**: a simulated account. Take a trade from the Live card, a watchlist row, or the form (strategy's
  active setup, or a forced CE/PE). It fills at the latest price during market hours, otherwise queues for the next
  09:15 open, then is managed every minute with the saved strategy rules (stop, target, scale-out, Supertrend flip,
  15:15 square-off) and priced like the backtester. Auto-trade mode takes every fresh watchlist signal. Nothing is
  ever sent to a broker.
- **Settings**: provider credentials and every strategy parameter and score weight (persisted in SQLite).

## Alerts (bell icon in the header)

Every new watchlist signal and every paper-trade event (opened, queued, filled, closed with P&L) raises an alert:

- a **Windows toast** from the backend process (works even if the browser is closed; click it to open the dashboard),
- a **browser notification** (tick the box once to grant permission) plus a short **chime** and an in-page toast,
- a flashing tab title and a badge on the bell; the dropdown lists the history.

Options in the dropdown: turn each channel on or off, limit alerts to certain symbols (e.g. `NIFTY,BANKNIFTY`),
and **Send test** to check that toast, notification and sound all work. Alerts fire only for signals from the
last 30 minutes, so the first scan after a restart does not replay old history.

## Project layout

```
backend/app
  config.py           env settings
  data/               providers (yahoo.py, groww.py), store.py (cache + SQLite), instruments.py, options.py (pricing, selection, charges)
  strategy/           indicators.py, engine.py (scoring + signals), backtest.py, whatif.py, optimize.py
  scanner.py          watchlist scheduler
  api/routes.py       REST endpoints
frontend/src          React UI (pages/, components/)
```

## Caveats

- Yahoo data is delayed by about 15 minutes and NIFTY spot has no volume (VWAP falls back to a time-weighted typical price).
- Without Groww, option P&L is a Black-Scholes estimate (India VIX for NIFTY, realised vol for stocks); the UI labels the source.
- The weekly expiry calendar for historical dates assumes Tuesday expiries (NSE rule since Sept 2025); live dates use the real instrument master.
- This is a research tool. It never places orders.
