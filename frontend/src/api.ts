export type Side = 'CE' | 'PE'

export interface OptionPick {
  underlying: string
  opt_type: Side
  strike: number
  expiry: string
  dte: number
  trading_symbol: string
  groww_symbol: string
  lot_size: number | null
  moneyness: string
  source: string
}

export interface Levels {
  entry: number
  stop_loss: number
  target: number
  risk_points: number
  reward_points: number
  cpr_target: number | null
  atr: number
  supertrend_line: number
  scale_out_level?: number | null
}

export interface ActiveSetup extends Levels {
  side: Side
  signal_time: string
  bars_since_signal: number
  score: number
  reasons: string[]
  stop_hit: boolean
  target_hit: boolean
  status: 'FRESH' | 'RUNNING' | 'STOPPED' | 'TARGET_DONE'
  option?: OptionPick | null
  suggested_qty?: number | null
}

export interface StrategyState {
  time: string
  close: number
  regime: 'narrow' | 'normal' | 'wide' | 'unknown'
  cpr_width_pct: number | null
  supertrend_dir: 1 | -1
  vwap: number
  score_CE: number
  score_PE: number
  in_window: boolean
  active: ActiveSetup | null
  today_signals?: Signal[]
  stale?: boolean
  last_candle?: string
}

export interface Signal extends Levels {
  time: string
  t?: number
  side: Side
  score: number
  regime: string
  cpr_width_pct: number | null
  reasons: string[]
}

export interface Bar {
  time: number
  iso: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  st: number | null
  st_dir: number | null
  vwap: number | null
  ema_f: number | null
  ema_s: number | null
  atr: number | null
  rsi: number | null
  pivot: number | null
  bc: number | null
  tc: number | null
  r1: number | null
  r2: number | null
  s1: number | null
  s2: number | null
  or_high: number | null
  or_low: number | null
  score_CE: number | null
  score_PE: number | null
  ok_CE: boolean | null
  ok_PE: boolean | null
}

export interface AnalyzeResponse {
  symbol: string
  interval: string
  config: Record<string, unknown>
  state: StrategyState
  cpr_today: Record<string, number | null>
  bars: Bar[]
  signals: Signal[]
  lot_size: number | null
  has_options: boolean
  stale: boolean
}

export interface Trade {
  symbol: string
  side: Side
  signal_time: string
  entry_time: string
  exit_time: string
  entry: number
  stop_loss: number
  target: number
  exit: number
  exit_reason: string
  partial_exit?: number | null
  partial_exit_time?: string | null
  partial_fraction?: number | null
  premium_partial?: number | null
  risk_points: number
  pnl_points: number
  r_multiple: number
  mfe_points: number
  mae_points: number
  hold_minutes: number
  regime: string
  score: number
  reasons?: string[]
  option?: OptionPick | null
  iv_used?: number
  price_source?: string
  premium_entry?: number
  premium_exit?: number
  premium_at_stop?: number
  premium_at_target?: number
  greeks_at_entry?: { delta: number; gamma: number; theta_per_day: number }
  qty?: number
  lots?: number
  gross_pnl?: number
  charges?: number
  net_pnl?: number
  max_loss_at_stop?: number
  gain_at_target?: number
  path?: { time: string; close: number; pnl_points: number; stop: number }[]
}

export interface GroupStat {
  trades: number
  win_rate: number
  avg_r: number
  net_pnl: number
}

export interface BacktestStats {
  trades: number
  wins?: number
  losses?: number
  win_rate?: number
  avg_r?: number
  expectancy_r?: number
  avg_win_r?: number
  avg_loss_r?: number
  profit_factor?: number | null
  net_pnl?: number
  gross_pnl?: number | null
  charges?: number | null
  avg_pnl?: number
  best_trade?: number
  worst_trade?: number
  max_drawdown?: number
  max_drawdown_r?: number
  avg_hold_minutes?: number
  total_r?: number
  note?: string
  by_side?: Record<string, GroupStat>
  by_regime?: Record<string, GroupStat>
  by_exit_reason?: Record<string, GroupStat>
  by_hour?: Record<string, GroupStat>
  equity?: { time: string; pnl: number; r: number }[]
}

export interface BacktestResponse {
  symbol: string
  from?: string
  to?: string
  sessions?: number
  signals?: number
  trades: Trade[]
  stats: BacktestStats
  price_source?: string | null
  error?: string
}

export interface WatchItem {
  symbol: string
  enabled: boolean
  added_at: string
  state: string
  scanned_at: string | null
  error: string | null
  data: (StrategyState & { kind?: 'index' }) | StockAnalysis | Record<string, never>
}

// ----- daily swing / positional engine (equities) -----
export type TipSignal = 'BUY' | 'HOLD' | 'REDUCE' | 'NEUTRAL' | 'WAIT' | 'SELL'

export interface OwnHistory {
  n: number
  fwd: number
  hit: number
  horizon: number
}

export interface ConditionRow {
  key: string
  label: string
  active: boolean
  universe: Record<string, any> | null
  own: OwnHistory | null
  horizon: number
}

export interface SwingActive {
  side: 'BUY' | 'SELL'
  status: 'FRESH' | 'RUNNING' | 'STOPPED' | 'TARGET_DONE' | 'TIME_DONE' | 'CLOSED'
  signal_date: string
  entry: number
  stop: number
  target: number
  bars_since: number
  open_pct: number
  exit_reason: string | null
}

export interface SwingTrade {
  side: 'BUY' | 'SELL'
  signal_date: string
  entry_date: string
  exit_date: string
  entry: number
  stop: number
  target: number
  exit: number
  exit_reason: string
  hold_days: number
  risk_pct: number
  gross_pct: number
  net_pct: number
  r_multiple: number
  mfe_pct: number
  mae_pct: number
}

export interface Expected {
  fwd: number | null
  hit: number | null
  horizon: number
  years: string | null
  own: OwnHistory | null
}

export interface ShortTerm {
  signal: TipSignal
  strategy: string
  horizon: string
  confidence: number
  active: SwingActive | null
  risk_pct: number | null
  reward_pct: number | null
  rr: number
  reasons: string[]
  setup_note: string
  conditions: ConditionRow[]
  stats: Record<string, any>
  trades?: SwingTrade[]
  universe_stats: Record<string, any> | null
}

export interface MediumTerm {
  signal: TipSignal
  horizon: string
  score: number
  matched: string | null
  entry: number | null
  stop: number | null
  target: number | null
  expected: Expected | null
  reasons: string[]
  conditions: ConditionRow[]
  since: string | null
}

export interface LongTerm extends Omit<MediumTerm, 'since'> {
  tech_score: number
  fund_score: number | null
  stage: string
  fundamentals: Record<string, any> | null
}

export interface DailyBar {
  time: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  ema20: number | null
  ema50: number | null
  ema200: number | null
  sma200: number | null
  rsi14: number | null
}

export interface StockAnalysis {
  symbol: string
  name: string | null
  kind: 'equity'
  as_of: string
  close: number
  config: Record<string, any>
  strategy_note: string
  levels: Record<string, number | boolean | null>
  short_term: ShortTerm
  medium_term: MediumTerm
  long_term: LongTerm
  universe_note: string
  summary: { bias: string; short: TipSignal; medium: TipSignal; long: TipSignal; headline: string }
  bars?: DailyBar[]
}

export function isEquity(d: WatchItem['data']): d is StockAnalysis {
  return (d as StockAnalysis)?.kind === 'equity'
}

async function http<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...init })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = j.detail ?? JSON.stringify(j)
    } catch {
      /* ignore */
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export interface PaperTrade {
  id: number
  symbol: string
  side: Side
  status: 'PENDING' | 'OPEN' | 'CLOSED'
  source: string
  requested_at: string
  signal_time: string | null
  fill_time: string | null
  entry_spot: number | null
  stop_spot: number | null
  target_spot: number | null
  lots: number
  qty: number
  option: OptionPick
  exit_time: string | null
  exit_reason: string | null
  net_pnl: number | null
  unrealized_pnl: number | null
  note: string | null
  updated_at: string
  last_spot: number | null
  premium_entry: number | null
  premium_now: number | null
  partial_exit: number | null
  premium_partial: number | null
  scale_out_level: number | null
  pnl_points: number | null
  r_multiple: number | null
  charges: number | null
  gross_pnl: number | null
  price_source: string | null
  iv_used: number | null
  scale_out: boolean
}

export interface PaperSummary {
  settings: { capital: number; auto_trade: boolean; lots: number; max_open: number }
  market_open: boolean
  capital: number
  realized_pnl: number
  unrealized_pnl: number
  equity_value: number
  closed_trades: number
  win_rate: number | null
  avg_r: number | null
  open: PaperTrade[]
  closed: PaperTrade[]
  equity: { time: string; pnl: number; r: number }[]
}

export interface Alert {
  id: number
  time: string
  kind: 'signal' | 'paper_open' | 'paper_fill' | 'paper_close' | 'test' | string
  symbol: string
  side: Side | null
  title: string
  body: string
  payload: Record<string, unknown>
}

export interface AlertSettings {
  desktop: boolean
  signals: boolean
  paper: boolean
  symbols: string
}

export const api = {
  stock: (symbol: string, params: { strategy?: string; target_rr?: number; max_hold_days?: number; exit_mode?: string; refresh?: boolean } = {}) => {
    const q = new URLSearchParams({ symbol })
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
    return http<StockAnalysis>(`/api/stock?${q.toString()}`)
  },
  stockStrategies: () => http<{ short_term: Record<string, string>; regimes: string[] }>('/api/stock/strategies'),
  swingSettings: () => http<{ config: Record<string, any>; defaults: Record<string, any> }>('/api/settings/swing'),
  saveSwingSettings: (values: Record<string, unknown>) => http<any>('/api/settings/swing', { method: 'PUT', body: JSON.stringify(values) }),
  alerts: (after = 0, limit = 50) => http<{ settings: AlertSettings; items: Alert[] }>(`/api/alerts?after=${after}&limit=${limit}`),
  saveAlertSettings: (values: Partial<AlertSettings>) => http<AlertSettings>('/api/alerts/settings', { method: 'PUT', body: JSON.stringify(values) }),
  alertTest: () => http<Alert>('/api/alerts/test', { method: 'POST' }),
  alertsClear: () => http<any>('/api/alerts', { method: 'DELETE' }),
  paper: () => http<PaperSummary>('/api/paper'),
  paperOpen: (body: { symbol: string; side?: Side | null; lots?: number | null }) => http<PaperTrade>('/api/paper/open', { method: 'POST', body: JSON.stringify(body) }),
  paperClose: (id: number) => http<PaperTrade>(`/api/paper/close/${id}`, { method: 'POST' }),
  paperMtm: () => http<any>('/api/paper/mtm', { method: 'POST' }),
  paperSettings: (values: Record<string, unknown>) => http<any>('/api/paper/settings', { method: 'PUT', body: JSON.stringify(values) }),
  paperReset: () => http<any>('/api/paper', { method: 'DELETE' }),
  status: () => http<any>('/api/status'),
  analyze: (symbol: string, days: number) => http<AnalyzeResponse>(`/api/analyze?symbol=${encodeURIComponent(symbol)}&days=${days}`),
  backtest: (body: { symbol: string; days: number; config?: Record<string, unknown>; include_paths?: boolean }) =>
    http<BacktestResponse>('/api/backtest', { method: 'POST', body: JSON.stringify(body) }),
  optimize: (body: { symbol: string; days: number; config?: Record<string, unknown>; price_options?: boolean }) =>
    http<any>('/api/backtest/optimize', { method: 'POST', body: JSON.stringify(body) }),
  whatif: (body: { symbol: string; at: string; side?: Side | null; config?: Record<string, unknown> }) =>
    http<any>('/api/whatif', { method: 'POST', body: JSON.stringify(body) }),
  watchlist: () => http<{ market_open: boolean; items: WatchItem[] }>('/api/watchlist'),
  watchlistAdd: (symbol: string) => http<any>('/api/watchlist', { method: 'POST', body: JSON.stringify({ symbol }) }),
  watchlistRemove: (symbol: string) => http<any>(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: 'DELETE' }),
  watchlistScan: () => http<any>('/api/watchlist/scan', { method: 'POST' }),
  signals: (limit = 50) => http<any[]>(`/api/signals?limit=${limit}`),
  strategySettings: () => http<{ config: Record<string, any>; defaults: Record<string, any> }>('/api/settings/strategy'),
  saveStrategySettings: (values: Record<string, unknown>) => http<any>('/api/settings/strategy', { method: 'PUT', body: JSON.stringify(values) }),
  resetStrategySettings: () => http<any>('/api/settings/strategy', { method: 'DELETE' }),
  providerSettings: () => http<any>('/api/settings/provider'),
  saveProviderSettings: (values: Record<string, unknown>) => http<any>('/api/settings/provider', { method: 'PUT', body: JSON.stringify(values) }),
}

export const fmt = {
  num: (v: number | null | undefined, d = 2) => (v == null || Number.isNaN(v) ? '–' : v.toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d })),
  int: (v: number | null | undefined) => (v == null ? '–' : v.toLocaleString('en-IN', { maximumFractionDigits: 0 })),
  inr: (v: number | null | undefined) => (v == null ? '–' : (v < 0 ? '-' : '') + '₹' + Math.abs(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })),
  time: (iso: string | null | undefined) => (iso ? iso.slice(11, 16) : '–'),
  dateTime: (iso: string | null | undefined) => (iso ? iso.slice(0, 10) + ' ' + iso.slice(11, 16) : '–'),
  pct: (v: number | null | undefined, d = 1) => (v == null ? '–' : v.toFixed(d) + '%'),
}
