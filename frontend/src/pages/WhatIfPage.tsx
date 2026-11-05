import { useEffect, useMemo, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api, fmt, type Side, type Trade } from '../api'
import type { WhatIfPrefill } from '../App'
import PriceChart, { type LevelLine } from '../components/PriceChart'
import { Badge, Card, ErrorBox, Field, Spinner, Stat, pnlTone, sideTone } from '../components/ui'

function toLocalInput(iso: string) {
  return iso.slice(0, 16)
}

function istEpoch(iso: string): number {
  // IST wall-clock treated as UTC, matching the backend's chart timestamps
  return Math.floor(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10), +iso.slice(11, 13), +iso.slice(14, 16)) / 1000)
}

export default function WhatIfPage({ prefill }: { prefill: WhatIfPrefill | null }) {
  const [symbol, setSymbol] = useState(prefill?.symbol ?? 'NIFTY')
  const [at, setAt] = useState(prefill ? toLocalInput(prefill.at) : defaultAt())
  const [side, setSide] = useState<'' | Side>(prefill?.side ?? '')
  const [lots, setLots] = useState(1)
  const run = useMutation({ mutationFn: () => api.whatif({ symbol, at, side: side || null, config: { lots } }) })

  useEffect(() => {
    if (prefill) {
      setSymbol(prefill.symbol)
      setAt(toLocalInput(prefill.at))
      setSide(prefill.side ?? '')
      setTimeout(() => run.mutate(), 0)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefill])

  const r = run.data
  const t: Trade | undefined = r?.trade
  const bars = useMemo(
    () =>
      (r?.bars ?? []).map((b: any) => ({
        time: istEpoch(b.time),
        iso: b.time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: 0,
        st: null, st_dir: null, vwap: null, ema_f: null, ema_s: null, atr: null, rsi: null, pivot: null, bc: null, tc: null,
        r1: null, r2: null, s1: null, s2: null, or_high: null, or_low: null, score_CE: null, score_PE: null, ok_CE: null, ok_PE: null,
      })),
    [r],
  )
  const levels = useMemo<LevelLine[]>(
    () =>
      t
        ? [
            { price: t.entry, label: `entry ${fmt.time(t.entry_time)}`, color: '#60a5fa' },
            { price: t.stop_loss, label: 'SL', color: '#f43f5e', dashed: true },
            { price: t.target, label: 'target', color: '#22c55e', dashed: true },
            { price: t.exit, label: `exit ${fmt.time(t.exit_time)}`, color: '#e6edf3' },
          ]
        : [],
    [t],
  )
  const markers = useMemo(() => (r?.day_signals ?? []).map((s: any) => ({ ...s, t: istEpoch(s.time) })), [r])

  return (
    <div className="space-y-4">
      <Card title="If I had taken the trade…">
        <form
          className="flex flex-wrap gap-3 items-end"
          onSubmit={(e) => {
            e.preventDefault()
            run.mutate()
          }}
        >
          <Field label="Symbol">
            <input className="input w-32" value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} />
          </Field>
          <Field label="Entry time (IST)">
            <input className="input" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />
          </Field>
          <Field label="Direction">
            <select className="input" value={side} onChange={(e) => setSide(e.target.value as '' | Side)}>
              <option value="">Auto (what the strategy said)</option>
              <option value="CE">Buy CE (call)</option>
              <option value="PE">Buy PE (put)</option>
            </select>
          </Field>
          <Field label="Lots">
            <input className="input w-16" type="number" min={1} value={lots} onChange={(e) => setLots(Number(e.target.value))} />
          </Field>
          <button className="btn" type="submit" disabled={run.isPending}>
            Simulate
          </button>
          {run.isPending && <Spinner />}
        </form>
        <p className="text-xs text-[var(--muted)] mt-2">
          Uses the saved strategy settings for stop, target, trailing and time exit. Entry is filled at the close of the chosen 5-minute bar. Option P&amp;L
          uses real option candles when Groww is connected, otherwise a Black-Scholes estimate (India VIX for NIFTY, realised volatility for stocks).
        </p>
        {run.error && <div className="mt-2"><ErrorBox error={run.error} /></div>}
        {r?.error && <div className="mt-2"><ErrorBox error={r.error} /></div>}
      </Card>

      {t && (
        <>
          {r.note && <div className="text-xs text-[var(--warn)]">{r.note}</div>}
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-2">
            <Stat label="Direction" value={<Badge tone={sideTone(t.side)}>{t.side === 'CE' ? 'BUY CE' : 'BUY PE'}</Badge>} />
            <Stat label="Entry → Exit (spot)" value={<span className="text-base">{fmt.num(t.entry)} → {fmt.num(t.exit)}</span>} hint={`${fmt.time(t.entry_time)} → ${fmt.time(t.exit_time)} (${t.hold_minutes} min)`} />
            <Stat label="Exit reason" value={<span className="text-base">{t.exit_reason.replace('_', ' ')}</span>} />
            <Stat label="Spot move" value={`${t.pnl_points > 0 ? '+' : ''}${fmt.num(t.pnl_points)}`} tone={pnlTone(t.pnl_points)} hint={`${t.r_multiple}R · MFE +${t.mfe_points} / MAE ${t.mae_points}`} />
            <Stat label="Option" value={<span className="text-sm">{t.option?.trading_symbol ?? '–'}</span>} hint={t.option ? `${t.option.dte} DTE · lot ${t.option.lot_size} · qty ${t.qty}` : undefined} />
            <Stat label="Premium in → out" value={<span className="text-base">{fmt.num(t.premium_entry)} → {fmt.num(t.premium_exit)}</span>} hint={`IV ${t.iv_used}% · ${t.price_source === 'groww_candles' ? 'actual' : 'estimated'}`} />
            <Stat label="Net P&L" value={fmt.inr(t.net_pnl)} tone={pnlTone(t.net_pnl)} hint={`gross ${fmt.inr(t.gross_pnl)} − charges ${fmt.inr(t.charges)}`} />
            <Stat label="Risk / reward planned" value={<span className="text-base">{fmt.inr(t.max_loss_at_stop)} / {fmt.inr(t.gain_at_target)}</span>} hint="at stop / at target (premium terms)" />
          </div>
          <div className="grid grid-cols-1 xl:grid-cols-[1fr_340px] gap-4">
            <Card title="Session replay">
              <PriceChart bars={bars} signals={markers} levels={levels} showIndicators={false} height={380} focusFrom={bars[0]?.time} />
            </Card>
            <div className="space-y-4">
              <Card title="Alternative: hold to close">
                <div className="text-sm">
                  Exit {fmt.num(r.hold_to_close.exit)} at {fmt.time(r.hold_to_close.exit_time)} ·{' '}
                  <span style={{ color: r.hold_to_close.pnl_points >= 0 ? 'var(--ce)' : 'var(--pe)' }} className="mono font-semibold">
                    {r.hold_to_close.pnl_points > 0 ? '+' : ''}
                    {fmt.num(r.hold_to_close.pnl_points)} pts
                  </span>
                </div>
              </Card>
              <Card title="Strategy state at entry">
                <div className="text-xs space-y-1 text-[var(--text-2)]">
                  <div>
                    CPR regime: <b>{r.strategy_state_at_entry.regime}</b> ({r.strategy_state_at_entry.cpr_width_pct}%)
                  </div>
                  <div>
                    Supertrend: <b>{r.strategy_state_at_entry.supertrend_dir === 1 ? 'bullish' : 'bearish'}</b> · VWAP {fmt.num(r.strategy_state_at_entry.vwap)}
                  </div>
                  <div>
                    Score CE {Math.round(r.strategy_state_at_entry.score_CE)} · PE {Math.round(r.strategy_state_at_entry.score_PE)}
                  </div>
                  {t.greeks_at_entry && (
                    <div>
                      Delta {t.greeks_at_entry.delta} · theta {t.greeks_at_entry.theta_per_day}/day
                    </div>
                  )}
                </div>
              </Card>
              <Card title="Strategy signals that day">
                {r.day_signals.length === 0 ? (
                  <div className="text-xs text-[var(--muted)]">None</div>
                ) : (
                  <ul className="text-xs space-y-1">
                    {r.day_signals.map((s: any) => (
                      <li key={s.time + s.side} className="flex gap-2 items-center">
                        <span className="mono">{fmt.time(s.time)}</span>
                        <Badge tone={sideTone(s.side)}>{s.side}</Badge>
                        <span className="mono">score {Math.round(s.score)} · {fmt.num(s.entry)} / SL {fmt.num(s.stop_loss)} / T {fmt.num(s.target)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

function defaultAt() {
  const d = new Date()
  const day = d.getDay()
  if (day === 0) d.setDate(d.getDate() - 2)
  if (day === 6) d.setDate(d.getDate() - 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T10:15`
}
