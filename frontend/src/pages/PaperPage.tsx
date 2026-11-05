import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fmt, type PaperTrade, type Side } from '../api'
import type { WhatIfPrefill } from '../App'
import EquityCurve from '../components/EquityCurve'
import { Badge, Card, ErrorBox, Field, Spinner, Stat, pnlTone, sideTone } from '../components/ui'

const EXIT_LABEL: Record<string, string> = {
  TARGET: 'Target hit',
  STOP: 'Stop hit',
  BREAKEVEN: 'Breakeven stop',
  TRAIL_STOP: 'Trailing stop',
  TIME_EXIT: 'Time exit',
  DAY2_EXIT: 'Day-2 exit',
  ST_FLIP: 'Supertrend flipped',
  MANUAL: 'Closed manually',
  CANCELLED: 'Cancelled',
}

export default function PaperPage({ onWhatIf }: { onWhatIf: (p: WhatIfPrefill) => void }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['paper'], queryFn: api.paper, refetchInterval: 30_000 })
  const invalidate = () => qc.invalidateQueries({ queryKey: ['paper'] })
  const [form, setForm] = useState<{ symbol: string; side: '' | Side; lots: string }>({ symbol: 'NIFTY', side: '', lots: '' })
  const [settings, setSettings] = useState({ capital: 200000, auto_trade: false, lots: 2, max_open: 3 })
  useEffect(() => {
    if (q.data) setSettings(q.data.settings)
  }, [q.data])

  const open = useMutation({
    mutationFn: () => api.paperOpen({ symbol: form.symbol.trim().toUpperCase(), side: form.side || null, lots: form.lots ? Number(form.lots) : null }),
    onSuccess: invalidate,
  })
  const close = useMutation({ mutationFn: api.paperClose, onSuccess: invalidate })
  const mtm = useMutation({ mutationFn: api.paperMtm, onSuccess: invalidate })
  const save = useMutation({ mutationFn: () => api.paperSettings(settings), onSuccess: invalidate })
  const reset = useMutation({ mutationFn: api.paperReset, onSuccess: invalidate })

  const d = q.data
  return (
    <div className="space-y-4">
      {d && (
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
          <Stat label="Paper equity" value={fmt.inr(d.equity_value)} hint={`capital ${fmt.inr(d.capital)}`} />
          <Stat label="Realized P&L" value={fmt.inr(d.realized_pnl)} tone={pnlTone(d.realized_pnl)} hint={`${d.closed_trades} closed`} />
          <Stat label="Unrealized P&L" value={fmt.inr(d.unrealized_pnl)} tone={pnlTone(d.unrealized_pnl)} hint={`${d.open.length} open`} />
          <Stat label="Win rate" value={d.win_rate != null ? fmt.pct(d.win_rate) : '–'} />
          <Stat label="Avg R" value={d.avg_r ?? '–'} tone={pnlTone(d.avg_r)} />
          <Stat label="Auto-trade" value={<Badge tone={d.settings.auto_trade ? 'ce' : 'neutral'}>{d.settings.auto_trade ? 'ON' : 'OFF'}</Badge>} hint="takes fresh watchlist signals" />
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Card title="Take a paper trade">
          <form
            className="flex flex-wrap gap-3 items-end"
            onSubmit={(e) => {
              e.preventDefault()
              open.mutate()
            }}
          >
            <Field label="Symbol">
              <input className="input w-32" value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })} />
            </Field>
            <Field label="Direction">
              <select className="input" value={form.side} onChange={(e) => setForm({ ...form, side: e.target.value as '' | Side })}>
                <option value="">Strategy's active setup</option>
                <option value="CE">Buy CE (call)</option>
                <option value="PE">Buy PE (put)</option>
              </select>
            </Field>
            <Field label="Lots">
              <input className="input w-20" type="number" min={1} placeholder={String(d?.settings.lots ?? 2)} value={form.lots} onChange={(e) => setForm({ ...form, lots: e.target.value })} />
            </Field>
            <button className="btn" type="submit" disabled={open.isPending}>
              Take trade
            </button>
            {open.isPending && <Spinner />}
          </form>
          <p className="text-xs text-[var(--muted)] mt-2">
            Fills at the latest price while the market is open; otherwise it is queued and filled at the next session's 09:15 open. The trade is then
            managed every minute with the saved strategy rules (stop, target, scale-out, Supertrend flip, 15:15 square-off). With "Strategy's active setup"
            the symbol must currently show a BUY signal; choosing CE/PE forces a trade with ATR-based levels.
          </p>
          {open.error && <div className="mt-2"><ErrorBox error={open.error} /></div>}
        </Card>

        <Card
          title="Paper account settings"
          right={
            <div className="flex gap-2">
              <button className="btn-ghost text-xs" onClick={() => mtm.mutate()} disabled={mtm.isPending}>
                {mtm.isPending ? 'updating…' : 'Mark to market now'}
              </button>
              <button
                className="btn-ghost text-xs"
                onClick={() => {
                  if (confirm('Delete all paper trades?')) reset.mutate()
                }}
              >
                Reset account
              </button>
            </div>
          }
        >
          <div className="flex flex-wrap gap-3 items-end">
            <Field label="Capital (₹)">
              <input className="input w-32" type="number" value={settings.capital} onChange={(e) => setSettings({ ...settings, capital: Number(e.target.value) })} />
            </Field>
            <Field label="Default lots">
              <input className="input w-20" type="number" min={1} value={settings.lots} onChange={(e) => setSettings({ ...settings, lots: Number(e.target.value) })} />
            </Field>
            <Field label="Max open trades">
              <input className="input w-20" type="number" min={1} value={settings.max_open} onChange={(e) => setSettings({ ...settings, max_open: Number(e.target.value) })} />
            </Field>
            <Field label="Auto-trade watchlist signals">
              <select className="input" value={String(settings.auto_trade)} onChange={(e) => setSettings({ ...settings, auto_trade: e.target.value === 'true' })}>
                <option value="false">Off</option>
                <option value="true">On</option>
              </select>
            </Field>
            <button className="btn" onClick={() => save.mutate()} disabled={save.isPending}>
              Save
            </button>
            {save.isSuccess && <span className="text-xs text-[var(--ce)]">saved</span>}
          </div>
          <p className="text-xs text-[var(--muted)] mt-2">
            Auto-trade opens a paper trade for every fresh BUY signal on the watchlist during market hours (one per symbol, up to the max open). Nothing is ever
            sent to a broker.
          </p>
        </Card>
      </div>

      {q.error && <ErrorBox error={q.error} />}
      {d && (
        <>
          <Card title={`Open positions (${d.open.length})`} right={d.market_open ? <Badge tone="ce">live · updates every minute</Badge> : <Badge>market closed</Badge>}>
            {d.open.length === 0 ? (
              <div className="text-sm text-[var(--muted)]">No open paper trades.</div>
            ) : (
              <div className="overflow-auto -mx-2">
                <table className="data text-xs">
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Status</th>
                      <th>Option</th>
                      <th>Qty</th>
                      <th>Filled</th>
                      <th>Entry spot</th>
                      <th>Spot now</th>
                      <th>Stop</th>
                      <th>Target</th>
                      <th>Scale-out</th>
                      <th>Premium in → now</th>
                      <th>Unrealized</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.open.map((t) => (
                      <tr key={t.id} style={{ background: t.side === 'CE' ? 'var(--ce-soft)' : 'var(--pe-soft)' }}>
                        <td className="font-semibold">{t.symbol}</td>
                        <td>
                          <Badge tone={sideTone(t.side)}>{t.side}</Badge>
                        </td>
                        <td>
                          <Badge tone={t.status === 'OPEN' ? 'accent' : 'warn'}>{t.status}</Badge>
                          {t.note && <div className="text-[10px] text-[var(--muted)]">{t.note}</div>}
                        </td>
                        <td className="mono">{t.option?.trading_symbol}</td>
                        <td className="mono">{t.qty}</td>
                        <td className="mono">{fmt.dateTime(t.fill_time)}</td>
                        <td className="mono">{fmt.num(t.entry_spot)}</td>
                        <td className="mono">{fmt.num(t.last_spot)}</td>
                        <td className="mono" style={{ color: 'var(--pe)' }}>{fmt.num(t.stop_spot)}</td>
                        <td className="mono" style={{ color: 'var(--ce)' }}>{fmt.num(t.target_spot)}</td>
                        <td className="mono">{t.scale_out ? (t.partial_exit != null ? `½ booked @ ${fmt.num(t.partial_exit)}` : t.scale_out_level != null ? `½ @ ${fmt.num(t.scale_out_level)}` : '½ at 1R') : '–'}</td>
                        <td className="mono">
                          {fmt.num(t.premium_entry)} → {fmt.num(t.premium_now)}
                        </td>
                        <td className="mono font-semibold" style={{ color: (t.unrealized_pnl ?? 0) >= 0 ? 'var(--ce)' : 'var(--pe)' }}>
                          {fmt.inr(t.unrealized_pnl)}
                        </td>
                        <td>
                          <button className="btn-ghost text-[11px] py-0.5" onClick={() => close.mutate(t.id)}>
                            {t.status === 'PENDING' ? 'cancel' : 'close'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <div className="grid grid-cols-1 xl:grid-cols-[1fr_1fr] gap-4">
            <Card title="Paper equity curve (realized)">
              <EquityCurve points={d.equity} height={200} />
            </Card>
            <Card title={`Closed trades (${d.closed.length})`}>
              {d.closed.length === 0 ? (
                <div className="text-sm text-[var(--muted)]">Nothing closed yet.</div>
              ) : (
                <div className="overflow-auto max-h-[320px] -mx-2">
                  <table className="data text-xs">
                    <thead>
                      <tr>
                        <th>Symbol</th>
                        <th>Side</th>
                        <th>Filled</th>
                        <th>Exit</th>
                        <th>Reason</th>
                        <th>Pts</th>
                        <th>R</th>
                        <th>Premium</th>
                        <th>Net P&L</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.closed.map((t) => (
                        <ClosedRow key={t.id} t={t} onWhatIf={onWhatIf} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

function ClosedRow({ t, onWhatIf }: { t: PaperTrade; onWhatIf: (p: WhatIfPrefill) => void }) {
  return (
    <tr>
      <td className="font-semibold">{t.symbol}</td>
      <td>
        <Badge tone={sideTone(t.side)}>{t.side}</Badge>
      </td>
      <td className="mono">{fmt.dateTime(t.fill_time)}</td>
      <td className="mono">{fmt.dateTime(t.exit_time)}</td>
      <td>{EXIT_LABEL[t.exit_reason ?? ''] ?? t.exit_reason}</td>
      <td className="mono">{t.pnl_points != null ? fmt.num(t.pnl_points) : '–'}</td>
      <td className="mono">{t.r_multiple ?? '–'}</td>
      <td className="mono">
        {fmt.num(t.premium_entry)} → {fmt.num(t.premium_now)}
      </td>
      <td className="mono font-semibold" style={{ color: (t.net_pnl ?? 0) >= 0 ? 'var(--ce)' : 'var(--pe)' }}>
        {fmt.inr(t.net_pnl)}
      </td>
      <td>
        {t.fill_time && (
          <button className="btn-ghost text-[11px] py-0.5" onClick={() => onWhatIf({ symbol: t.symbol, at: t.fill_time!, side: t.side })}>
            replay
          </button>
        )}
      </td>
    </tr>
  )
}
