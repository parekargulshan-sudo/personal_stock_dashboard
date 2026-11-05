import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, fmt, type BacktestResponse, type GroupStat, type Trade } from '../api'
import type { WhatIfPrefill } from '../App'
import EquityCurve from '../components/EquityCurve'
import { Badge, Card, ErrorBox, Field, Spinner, Stat, pnlTone, sideTone } from '../components/ui'

const EXIT_LABEL: Record<string, string> = {
  TARGET: 'Target hit',
  STOP: 'Stop hit',
  BREAKEVEN: 'Breakeven stop',
  TRAIL_STOP: 'Trailing stop',
  TIME_EXIT: 'Time exit (EOD)',
  DAY2_EXIT: 'Day-2 exit',
  ST_FLIP: 'Supertrend flipped',
  OPEN: 'Still open',
}

export default function BacktestPage({ onWhatIf }: { onWhatIf: (p: WhatIfPrefill) => void }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({
    symbol: 'NIFTY',
    days: 55,
    strategy: 'pullback',
    hold_mode: 'intraday',
    min_score: 75,
    target_rr: 1.5,
    sl_atr_mult: 1,
    trail_mode: 'none',
    scale_out: true,
    lots: 2,
    moneyness: 'ATM',
    entry_start: '09:30',
    entry_end: '14:30',
  })
  const [result, setResult] = useState<BacktestResponse | null>(null)
  const [opt, setOpt] = useState<any | null>(null)
  const [filterReason, setFilterReason] = useState<string>('')

  const run = useMutation({
    mutationFn: () => {
      const { symbol, days, ...config } = form
      return api.backtest({ symbol, days, config })
    },
    onSuccess: setResult,
  })
  const optimize = useMutation({
    mutationFn: () => {
      const { symbol, days, ...config } = form
      return api.optimize({ symbol, days, config, price_options: true })
    },
    onSuccess: setOpt,
  })
  const apply = useMutation({
    mutationFn: (params: Record<string, unknown>) => api.saveStrategySettings({ ...form, ...params }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['strategy-settings'] }),
  })

  const set = (k: keyof typeof form, v: string | number | boolean) => setForm((f) => ({ ...f, [k]: v }))
  const isPullback = form.strategy === 'pullback'
  const s = result?.stats
  const trades = (result?.trades ?? []).filter((t) => !filterReason || t.exit_reason === filterReason)

  return (
    <div className="space-y-4">
      <Card title="Backtest parameters">
        <form
          className="flex flex-wrap gap-3 items-end"
          onSubmit={(e) => {
            e.preventDefault()
            run.mutate()
          }}
        >
          <Field label="Symbol">
            <input className="input w-32" value={form.symbol} onChange={(e) => set('symbol', e.target.value.toUpperCase())} />
          </Field>
          <Field label="Days">
            <input className="input w-20" type="number" min={5} max={400} value={form.days} onChange={(e) => set('days', Number(e.target.value))} />
          </Field>
          <Field label="Strategy">
            <select className="input" value={form.strategy} onChange={(e) => set('strategy', e.target.value)}>
              <option value="pullback">Pullback-to-value (high win rate)</option>
              <option value="confluence">Confluence breakout (3R runner)</option>
            </select>
          </Field>
          <Field label="Hold">
            <select className="input" value={form.hold_mode} onChange={(e) => set('hold_mode', e.target.value)}>
              <option value="intraday">Intraday</option>
              <option value="two_day">Up to 2 days</option>
            </select>
          </Field>
          {!isPullback && (
            <Field label="Min score">
              <input className="input w-20" type="number" min={0} max={100} value={form.min_score} onChange={(e) => set('min_score', Number(e.target.value))} />
            </Field>
          )}
          <Field label="Scale-out ½ at 1R">
            <select className="input" value={String(form.scale_out)} onChange={(e) => set('scale_out', e.target.value === 'true')}>
              <option value="true">On (needs ≥ 2 lots)</option>
              <option value="false">Off</option>
            </select>
          </Field>
          <Field label="Target (R)">
            <input className="input w-20" type="number" step={0.5} min={0.5} value={form.target_rr} onChange={(e) => set('target_rr', Number(e.target.value))} />
          </Field>
          {!isPullback && (
            <Field label="SL (ATR x)">
              <input className="input w-20" type="number" step={0.25} min={0.25} value={form.sl_atr_mult} onChange={(e) => set('sl_atr_mult', Number(e.target.value))} />
            </Field>
          )}
          <Field label="Trail">
            <select className="input" value={form.trail_mode} onChange={(e) => set('trail_mode', e.target.value)}>
              <option value="none">None</option>
              <option value="breakeven">Breakeven at 1R</option>
              <option value="supertrend">Supertrend</option>
            </select>
          </Field>
          {!isPullback && (
            <Field label="Entry window">
              <div className="flex gap-1">
                <input className="input w-20" value={form.entry_start} onChange={(e) => set('entry_start', e.target.value)} />
                <input className="input w-20" value={form.entry_end} onChange={(e) => set('entry_end', e.target.value)} />
              </div>
            </Field>
          )}
          <Field label="Moneyness">
            <select className="input" value={form.moneyness} onChange={(e) => set('moneyness', e.target.value)}>
              <option value="ATM">ATM</option>
              <option value="ITM1">1 strike ITM</option>
              <option value="OTM1">1 strike OTM</option>
            </select>
          </Field>
          <Field label="Lots">
            <input className="input w-16" type="number" min={1} value={form.lots} onChange={(e) => set('lots', Number(e.target.value))} />
          </Field>
          <button className="btn" type="submit" disabled={run.isPending}>
            Run backtest
          </button>
          <button className="btn-ghost" type="button" disabled={optimize.isPending} onClick={() => optimize.mutate()} title="Grid search over stop / target / score / trailing with a 70/30 train-validate split. Takes a few minutes.">
            Optimize parameters
          </button>
          {(run.isPending || optimize.isPending) && <Spinner label={optimize.isPending ? 'optimizing (2-4 min)…' : 'running…'} />}
        </form>
        {run.error && <div className="mt-2"><ErrorBox error={run.error} /></div>}
        {optimize.error && <div className="mt-2"><ErrorBox error={optimize.error} /></div>}
      </Card>

      {result && s && (
        <>
          <div className="text-xs text-[var(--muted)]">
            {result.symbol} · {result.from} → {result.to} · {result.sessions} sessions · {result.signals} signals · option prices from{' '}
            <b>{result.price_source === 'groww_candles' ? 'Groww option candles' : 'Black-Scholes estimate (VIX / realised vol)'}</b>
            {s.note && <span className="text-[var(--warn)]"> · {s.note}</span>}
          </div>
          {s.trades === 0 ? (
            <Card title="Result">
              <div className="text-sm">No trades were generated with these parameters.</div>
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-2">
                <Stat label="Trades" value={s.trades} hint={`${s.wins}W / ${s.losses}L`} />
                <Stat label="Win rate" value={fmt.pct(s.win_rate)} />
                <Stat label="Avg R" value={s.avg_r?.toFixed(2)} tone={pnlTone(s.avg_r)} hint={`win ${s.avg_win_r} / loss ${s.avg_loss_r}`} />
                <Stat label="Profit factor" value={s.profit_factor ?? '∞'} tone={(s.profit_factor ?? 9) >= 1.3 ? 'ce' : (s.profit_factor ?? 0) < 1 ? 'pe' : 'warn'} />
                <Stat label="Net P&L" value={fmt.inr(s.net_pnl)} tone={pnlTone(s.net_pnl)} hint={`charges ${fmt.inr(s.charges)}`} />
                <Stat label="Max drawdown" value={fmt.inr(s.max_drawdown)} tone="pe" hint={`${s.max_drawdown_r}R`} />
                <Stat label="Avg hold" value={`${s.avg_hold_minutes} min`} />
                <Stat label="Best / worst" value={<span className="text-sm">{fmt.inr(s.best_trade)} / {fmt.inr(s.worst_trade)}</span>} />
              </div>
              <div className="grid grid-cols-1 xl:grid-cols-[1fr_1fr] gap-4">
                <Card title="Cumulative net P&L (1 lot)">
                  <EquityCurve points={s.equity ?? []} />
                </Card>
                <div className="grid grid-cols-2 gap-3">
                  <Breakdown title="By exit reason" data={s.by_exit_reason} labels={EXIT_LABEL} />
                  <Breakdown title="By CPR regime" data={s.by_regime} />
                  <Breakdown title="By side" data={s.by_side} />
                  <Breakdown title="By entry hour" data={s.by_hour} />
                </div>
              </div>
              <Card
                title={`Trades (${trades.length})`}
                right={
                  <select className="input text-xs" value={filterReason} onChange={(e) => setFilterReason(e.target.value)}>
                    <option value="">All exits</option>
                    {Object.keys(s.by_exit_reason ?? {}).map((k) => (
                      <option key={k} value={k}>
                        {EXIT_LABEL[k] ?? k}
                      </option>
                    ))}
                  </select>
                }
              >
                <div className="overflow-auto max-h-[520px] -mx-2">
                  <table className="data text-xs">
                    <thead>
                      <tr>
                        <th>Entry</th>
                        <th>Side</th>
                        <th>Score</th>
                        <th>CPR</th>
                        <th>Entry</th>
                        <th>SL</th>
                        <th>Target</th>
                        <th>Exit</th>
                        <th>Reason</th>
                        <th>Pts</th>
                        <th>R</th>
                        <th>Option</th>
                        <th>Prem in → out</th>
                        <th>Net P&L</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {trades.map((t) => (
                        <TradeRow key={t.entry_time + t.side} t={t} onWhatIf={onWhatIf} />
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </>
          )}
        </>
      )}

      {opt && (
        <Card title={`Optimizer · ${opt.symbol} · train ${opt.train_sessions} sessions → validate ${opt.validate_sessions} (split ${opt.split_day})`}>
          {opt.error ? (
            <ErrorBox error={opt.error} />
          ) : (
            <>
              <p className="text-xs text-[var(--muted)] mb-2">
                Ranked by: positive avg R on both train and validate first, then overall avg R and profit factor. A parameter set that only wins in the
                train period is curve-fit; prefer rows where validate avg R is also positive. Click Apply to make a row the live strategy settings.
              </p>
              <div className="overflow-auto max-h-[420px] -mx-2">
                <table className="data text-xs">
                  <thead>
                    <tr>
                      <th>Params</th>
                      <th>Trades</th>
                      <th>Win %</th>
                      <th>Avg R</th>
                      <th>PF</th>
                      <th>Net P&L</th>
                      <th>Max DD</th>
                      <th>Train avg R</th>
                      <th>Validate avg R</th>
                      <th>Validate P&L</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {opt.results.map((r: any, i: number) => (
                      <tr key={i}>
                        <td className="mono">{Object.entries(r.params).map(([k, v]) => `${k}=${v}`).join(' ')}</td>
                        <td className="mono">{r.all.trades}</td>
                        <td className="mono">{fmt.pct(r.all.win_rate)}</td>
                        <td className="mono" style={{ color: r.all.avg_r > 0 ? 'var(--ce)' : 'var(--pe)' }}>{r.all.avg_r}</td>
                        <td className="mono">{r.all.profit_factor ?? '–'}</td>
                        <td className="mono">{fmt.inr(r.all.net_pnl)}</td>
                        <td className="mono">{fmt.inr(r.all.max_drawdown)}</td>
                        <td className="mono">{r.train.avg_r ?? '–'}</td>
                        <td className="mono" style={{ color: (r.validate.avg_r ?? 0) > 0 ? 'var(--ce)' : 'var(--pe)' }}>{r.validate.avg_r ?? '–'}</td>
                        <td className="mono">{fmt.inr(r.validate.net_pnl)}</td>
                        <td>
                          <button className="btn-ghost text-[11px] py-0.5" onClick={() => apply.mutate(r.params)}>
                            Apply
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {apply.isSuccess && <div className="text-xs text-[var(--ce)] mt-2">Saved as the live strategy settings.</div>}
            </>
          )}
        </Card>
      )}
    </div>
  )
}

function TradeRow({ t, onWhatIf }: { t: Trade; onWhatIf: (p: WhatIfPrefill) => void }) {
  return (
    <tr>
      <td className="mono">{fmt.dateTime(t.entry_time)}</td>
      <td>
        <Badge tone={sideTone(t.side)}>{t.side}</Badge>
      </td>
      <td className="mono">{Math.round(t.score)}</td>
      <td>{t.regime}</td>
      <td className="mono">{fmt.num(t.entry)}</td>
      <td className="mono">{fmt.num(t.stop_loss)}</td>
      <td className="mono">{fmt.num(t.target)}</td>
      <td className="mono">
        {t.partial_exit != null && <span className="text-[var(--muted)]">½ {fmt.num(t.partial_exit)} · </span>}
        {fmt.num(t.exit)} <span className="text-[var(--muted)]">{fmt.time(t.exit_time)}</span>
      </td>
      <td>{EXIT_LABEL[t.exit_reason] ?? t.exit_reason}</td>
      <td className="mono" style={{ color: t.pnl_points >= 0 ? 'var(--ce)' : 'var(--pe)' }}>
        {t.pnl_points > 0 ? '+' : ''}
        {fmt.num(t.pnl_points)}
      </td>
      <td className="mono">{t.r_multiple.toFixed(2)}</td>
      <td className="mono">{t.option?.trading_symbol ?? '–'}</td>
      <td className="mono">
        {fmt.num(t.premium_entry)} → {fmt.num(t.premium_exit)}
      </td>
      <td className="mono font-semibold" style={{ color: (t.net_pnl ?? 0) >= 0 ? 'var(--ce)' : 'var(--pe)' }}>
        {fmt.inr(t.net_pnl)}
      </td>
      <td>
        <button className="btn-ghost text-[11px] py-0.5" onClick={() => onWhatIf({ symbol: t.symbol, at: t.signal_time, side: t.side })}>
          what-if
        </button>
      </td>
    </tr>
  )
}

function Breakdown({ title, data, labels }: { title: string; data?: Record<string, GroupStat>; labels?: Record<string, string> }) {
  if (!data) return null
  return (
    <Card title={title} className="p-3">
      <table className="data text-xs">
        <thead>
          <tr>
            <th></th>
            <th>N</th>
            <th>Win%</th>
            <th>Avg R</th>
            <th>Net</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(data).map(([k, v]) => (
            <tr key={k}>
              <td>{labels?.[k] ?? (title === 'By entry hour' ? `${k}:00` : k)}</td>
              <td className="mono">{v.trades}</td>
              <td className="mono">{fmt.pct(v.win_rate, 0)}</td>
              <td className="mono" style={{ color: v.avg_r > 0 ? 'var(--ce)' : v.avg_r < 0 ? 'var(--pe)' : undefined }}>
                {v.avg_r.toFixed(2)}
              </td>
              <td className="mono">{fmt.inr(v.net_pnl)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
