import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fmt, isEquity, type StockAnalysis, type StrategyState, type WatchItem } from '../api'
import type { WhatIfPrefill } from '../App'
import { PaperButton, SetupDetails } from '../components/SignalCard'
import StockTips, { tipLabel, tipTone } from '../components/StockTips'
import { Badge, Card, ErrorBox, Spinner } from '../components/ui'

const DEFAULT_SUGGESTIONS = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'TRENT']

function stateTone(state: string): 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' {
  if (state === 'CE_BUY' || state === 'SWING_BUY' || state === 'MT_BUY' || state === 'LT_BUY') return 'ce'
  if (state === 'PE_BUY' || state === 'REDUCE') return 'pe'
  if (state === 'HOLD') return 'accent'
  if (state === 'AVOID' || state === 'ERROR' || state === 'WAIT' || state.endsWith('STOPPED')) return 'warn'
  return 'neutral'
}

function stateLabel(state: string) {
  switch (state) {
    case 'CE_BUY':
      return 'BUY CALL'
    case 'PE_BUY':
      return 'BUY PUT'
    case 'SWING_BUY':
      return 'BUY · 2-4 wk'
    case 'MT_BUY':
      return 'BUY · 1-3 mo'
    case 'LT_BUY':
      return 'BUY · long term'
    case 'REDUCE':
      return 'REDUCE'
    case 'HOLD':
      return 'HOLD'
    case 'WAIT':
      return 'dip · wait'
    case 'AVOID':
      return 'AVOID (wide CPR)'
    case 'NONE':
      return 'no setup'
    case 'PENDING':
      return 'pending scan'
    default:
      return state.replace('_', ' ')
  }
}

export default function WatchlistPage({ onWhatIf, onStock }: { onWhatIf: (p: WhatIfPrefill) => void; onStock: (symbol: string) => void }) {
  const qc = useQueryClient()
  const [input, setInput] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const list = useQuery({ queryKey: ['watchlist'], queryFn: api.watchlist, refetchInterval: 30_000 })
  const signals = useQuery({ queryKey: ['signals'], queryFn: () => api.signals(40), refetchInterval: 60_000 })
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['watchlist'] })
    qc.invalidateQueries({ queryKey: ['signals'] })
  }
  const add = useMutation({ mutationFn: api.watchlistAdd, onSuccess: () => (setInput(''), invalidate()) })
  const remove = useMutation({ mutationFn: api.watchlistRemove, onSuccess: invalidate })
  const scan = useMutation({ mutationFn: api.watchlistScan, onSuccess: invalidate })

  const items = list.data?.items ?? []
  const triggered = items.filter((i) => ['CE_BUY', 'PE_BUY', 'SWING_BUY', 'MT_BUY', 'LT_BUY', 'REDUCE'].includes(i.state))

  return (
    <div className="space-y-4">
      <Card
        title="Watchlist"
        right={
          <div className="flex items-center gap-2">
            {list.data && <Badge tone={list.data.market_open ? 'ce' : 'neutral'}>{list.data.market_open ? 'scanning every 60s' : 'market closed · last session state'}</Badge>}
            <button className="btn-ghost text-xs" onClick={() => scan.mutate()} disabled={scan.isPending}>
              {scan.isPending ? 'scanning…' : 'Scan now'}
            </button>
          </div>
        }
      >
        <form
          className="flex gap-2 items-center"
          onSubmit={(e) => {
            e.preventDefault()
            if (input.trim()) add.mutate(input.trim().toUpperCase())
          }}
        >
          <input className="input w-48" placeholder="Add symbol (e.g. RELIANCE)" value={input} onChange={(e) => setInput(e.target.value)} list="sugg" />
          <datalist id="sugg">
            {DEFAULT_SUGGESTIONS.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
          <button className="btn" type="submit" disabled={add.isPending}>
            Add
          </button>
          {add.isPending && <Spinner label="evaluating…" />}
          {add.error && <ErrorBox error={add.error} />}
        </form>
        <div className="text-[11px] text-[var(--muted)] mt-2">
          Indices (NIFTY, BANKNIFTY, …) run the intraday options strategy. Stocks run the daily engine: short-term dip-reversal, medium-term drawdown recovery, long-term value + quality.
        </div>

        {triggered.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            {triggered.map((i) => (
              <Badge key={i.symbol} tone={stateTone(i.state)}>
                {i.symbol}: {stateLabel(i.state)}
              </Badge>
            ))}
          </div>
        )}

        <div className="overflow-auto -mx-2 mt-3">
          <table className="data text-sm">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Signal</th>
                <th>Score / horizons</th>
                <th>Since</th>
                <th>Spot</th>
                <th>Entry</th>
                <th>Stop loss</th>
                <th>Target</th>
                <th>Option / horizon</th>
                <th>Qty</th>
                <th>Regime</th>
                <th>Scanned</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && (
                <tr>
                  <td colSpan={13} className="text-[var(--muted)]">
                    Watchlist is empty. Add NIFTY and a few stocks.
                  </td>
                </tr>
              )}
              {items.map((i) =>
                isEquity(i.data) ? (
                  <StockRow key={i.symbol} item={i} a={i.data} open={open === i.symbol} onToggle={() => setOpen(open === i.symbol ? null : i.symbol)} onRemove={() => remove.mutate(i.symbol)} onStock={onStock} />
                ) : (
                  <IndexRow key={i.symbol} item={i} open={open === i.symbol} onToggle={() => setOpen(open === i.symbol ? null : i.symbol)} onRemove={() => remove.mutate(i.symbol)} onWhatIf={onWhatIf} />
                ),
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Signal log (every signal the scanner has fired)">
        {signals.data?.length ? (
          <div className="overflow-auto max-h-[360px] -mx-2">
            <table className="data text-xs">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Symbol</th>
                  <th>Side</th>
                  <th>Score</th>
                  <th>Entry</th>
                  <th>SL</th>
                  <th>Target</th>
                  <th>Option / rule</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {signals.data.map((s) => {
                  const swing = s.payload?.kind === 'swing'
                  return (
                    <tr key={s.id}>
                      <td className="mono">{swing ? s.signal_time.slice(0, 10) : fmt.dateTime(s.signal_time)}</td>
                      <td>{s.symbol}</td>
                      <td>
                        <Badge tone={s.side === 'CE' || s.side === 'BUY' ? 'ce' : 'pe'}>{s.side}</Badge>
                      </td>
                      <td className="mono">{Math.round(s.score)}</td>
                      <td className="mono">{fmt.num(s.entry)}</td>
                      <td className="mono">{fmt.num(s.stop_loss)}</td>
                      <td className="mono">{fmt.num(s.target)}</td>
                      <td className="mono">{swing ? `${s.payload.strategy} · ${s.payload.horizon}` : (s.option_symbol ?? '–')}</td>
                      <td>
                        {swing ? (
                          <button className="btn-ghost text-[11px] py-0.5" onClick={() => onStock(s.symbol)}>
                            analysis
                          </button>
                        ) : (
                          <button className="btn-ghost text-[11px] py-0.5" onClick={() => onWhatIf({ symbol: s.symbol, at: s.signal_time, side: s.side })}>
                            what-if
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-sm text-[var(--muted)]">No signals logged yet. They appear here as the scanner fires them during market hours.</div>
        )}
      </Card>
    </div>
  )
}

function IndexRow({ item, open, onToggle, onRemove, onWhatIf }: { item: WatchItem; open: boolean; onToggle: () => void; onRemove: () => void; onWhatIf: (p: WhatIfPrefill) => void }) {
  const d = item.data as StrategyState
  const a = d?.active ?? null
  const buy = item.state === 'CE_BUY' || item.state === 'PE_BUY'
  const rowStyle = buy ? { background: item.state === 'CE_BUY' ? 'var(--ce-soft)' : 'var(--pe-soft)' } : undefined
  return (
    <>
      <tr style={rowStyle} className="cursor-pointer" onClick={onToggle}>
        <td className="font-semibold">
          {item.symbol} <span className="text-[10px] text-[var(--muted)]">index · intraday</span>
        </td>
        <td>
          <Badge tone={stateTone(item.state)}>{stateLabel(item.state)}</Badge>
        </td>
        <td className="mono">{a ? Math.round(a.score) : d?.score_CE != null ? `${Math.round(d.score_CE)} / ${Math.round(d.score_PE)}` : '–'}</td>
        <td className="mono">{a ? fmt.time(a.signal_time) : '–'}</td>
        <td className="mono">{fmt.num(d?.close)}</td>
        <td className="mono">{a ? fmt.num(a.entry) : '–'}</td>
        <td className="mono" style={{ color: a ? 'var(--pe)' : undefined }}>
          {a ? fmt.num(a.stop_loss) : '–'}
        </td>
        <td className="mono" style={{ color: a ? 'var(--ce)' : undefined }}>
          {a ? fmt.num(a.target) : '–'}
        </td>
        <td className="mono">{a?.option?.trading_symbol ?? '–'}</td>
        <td className="mono">{a?.suggested_qty ?? '–'}</td>
        <td>{d?.regime ?? '–'}</td>
        <td className="mono text-xs text-[var(--muted)]">{fmt.time(item.scanned_at)}</td>
        <td className="flex gap-1">
          {a && (
            <button className="btn-ghost text-[11px] py-0.5" onClick={(e) => (e.stopPropagation(), onWhatIf({ symbol: item.symbol, at: a.signal_time, side: a.side }))}>
              what-if
            </button>
          )}
          <button className="btn-ghost text-[11px] py-0.5" onClick={(e) => (e.stopPropagation(), onRemove())}>
            remove
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={13} className="bg-[var(--surface-2)]">
            {item.error ? (
              <ErrorBox error={item.error} />
            ) : a ? (
              <div className="max-w-[560px] space-y-2">
                <SetupDetails a={a} />
                {buy && <PaperButton symbol={item.symbol} side={a.side} />}
              </div>
            ) : (
              <div className="text-xs text-[var(--muted)]">
                No active setup. Last bar {fmt.dateTime(d?.time)} · ST {d?.supertrend_dir === 1 ? 'bull' : 'bear'} · VWAP {fmt.num(d?.vwap)} · CE score {Math.round(d?.score_CE ?? 0)} · PE score{' '}
                {Math.round(d?.score_PE ?? 0)}
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  )
}

function StockRow({ item, a, open, onToggle, onRemove, onStock }: { item: WatchItem; a: StockAnalysis; open: boolean; onToggle: () => void; onRemove: () => void; onStock: (s: string) => void }) {
  const st = a.short_term
  const act = st.active && (st.active.status === 'FRESH' || st.active.status === 'RUNNING') ? st.active : null
  const mt = a.medium_term
  const lv = act ? { entry: act.entry, stop: act.stop, target: act.target, horizon: st.horizon } : mt.signal === 'BUY' ? { entry: mt.entry, stop: mt.stop, target: mt.target, horizon: mt.horizon } : null
  const rowStyle = item.state === 'SWING_BUY' || item.state === 'MT_BUY' || item.state === 'LT_BUY' ? { background: 'var(--ce-soft)' } : item.state === 'REDUCE' ? { background: 'var(--pe-soft)' } : undefined
  return (
    <>
      <tr style={rowStyle} className="cursor-pointer" onClick={onToggle}>
        <td className="font-semibold">
          {item.symbol} <span className="text-[10px] text-[var(--muted)]">stock · daily</span>
        </td>
        <td>
          <Badge tone={stateTone(item.state)}>{stateLabel(item.state)}</Badge>
        </td>
        <td>
          <div className="flex gap-1 flex-wrap">
            <Badge tone={tipTone(a.summary.short)}>ST {a.summary.short === 'NEUTRAL' ? '–' : tipLabel(a.summary.short).split(' ')[0]}</Badge>
            <Badge tone={tipTone(a.summary.medium)}>MT {a.summary.medium === 'NEUTRAL' ? '–' : tipLabel(a.summary.medium).split(' ')[0]}</Badge>
            <Badge tone={tipTone(a.summary.long)}>LT {a.summary.long === 'NEUTRAL' ? '–' : tipLabel(a.summary.long).split(' ')[0]}</Badge>
          </div>
        </td>
        <td className="mono">{act ? act.signal_date.slice(5) : mt.since ? mt.since.slice(5) : '–'}</td>
        <td className="mono">{fmt.num(a.close)}</td>
        <td className="mono">{lv ? fmt.num(lv.entry) : '–'}</td>
        <td className="mono" style={{ color: lv ? 'var(--pe)' : undefined }}>
          {lv ? fmt.num(lv.stop) : '–'}
        </td>
        <td className="mono" style={{ color: lv ? 'var(--ce)' : undefined }}>
          {lv ? fmt.num(lv.target) : '–'}
        </td>
        <td className="text-xs">{lv ? lv.horizon : '–'}</td>
        <td className="mono">–</td>
        <td className="text-xs">{a.long_term.stage.split(' (')[0]}</td>
        <td className="mono text-xs text-[var(--muted)]">{fmt.time(item.scanned_at)}</td>
        <td className="flex gap-1">
          <button className="btn-ghost text-[11px] py-0.5" onClick={(e) => (e.stopPropagation(), onStock(item.symbol))}>
            analysis
          </button>
          <button className="btn-ghost text-[11px] py-0.5" onClick={(e) => (e.stopPropagation(), onRemove())}>
            remove
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={13} className="bg-[var(--surface-2)]">
            {item.error ? <ErrorBox error={item.error} /> : <StockTips a={a} compact />}
          </td>
        </tr>
      )}
    </>
  )
}
