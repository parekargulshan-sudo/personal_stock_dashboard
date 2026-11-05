import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, fmt } from '../api'
import type { WhatIfPrefill } from '../App'
import PriceChart, { type LevelLine } from '../components/PriceChart'
import SignalCard from '../components/SignalCard'
import { Badge, Card, ErrorBox, Spinner, sideTone } from '../components/ui'

export default function LivePage({ onWhatIf }: { onWhatIf: (p: WhatIfPrefill) => void }) {
  const [symbolInput, setSymbolInput] = useState('NIFTY')
  const [symbol, setSymbol] = useState('NIFTY')
  const [days, setDays] = useState(5)
  const q = useQuery({ queryKey: ['analyze', symbol, days], queryFn: () => api.analyze(symbol, days), refetchInterval: 60_000 })

  const levels = useMemo<LevelLine[]>(() => {
    const a = q.data?.state.active
    if (!a) return []
    return [
      { price: a.entry, label: 'entry', color: '#60a5fa' },
      { price: a.stop_loss, label: 'SL', color: '#f43f5e', dashed: true },
      { price: a.target, label: 'target', color: '#22c55e', dashed: true },
    ]
  }, [q.data])

  const todaySignals = q.data?.state.today_signals ?? q.data?.signals.filter((s) => s.time.slice(0, 10) === q.data?.state.time.slice(0, 10)) ?? []

  return (
    <div className="space-y-4">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          setSymbol(symbolInput.trim().toUpperCase())
        }}
      >
        <label className="text-xs text-[var(--text-2)] flex flex-col gap-1">
          Symbol
          <input className="input w-40" value={symbolInput} onChange={(e) => setSymbolInput(e.target.value)} placeholder="NIFTY, BANKNIFTY, RELIANCE" />
        </label>
        <label className="text-xs text-[var(--text-2)] flex flex-col gap-1">
          History
          <select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[2, 3, 5, 10, 20].map((d) => (
              <option key={d} value={d}>
                {d} days
              </option>
            ))}
          </select>
        </label>
        <button className="btn" type="submit">
          Analyze
        </button>
        <div className="flex gap-1 ml-2">
          {['NIFTY', 'BANKNIFTY', 'FINNIFTY'].map((s) => (
            <button key={s} type="button" className="btn-ghost text-xs" onClick={() => (setSymbolInput(s), setSymbol(s))}>
              {s}
            </button>
          ))}
        </div>
        {q.isFetching && <Spinner label="updating…" />}
      </form>

      {q.error && <ErrorBox error={q.error} />}

      {q.data && (
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4">
          <div className="space-y-4">
            <Card
              title={`${q.data.symbol} · 5 min`}
              right={
                <div className="flex gap-3 text-xs text-[var(--muted)]">
                  <span><i className="inline-block w-3 h-[2px] align-middle" style={{ background: '#f59e0b' }} /> VWAP</span>
                  <span><i className="inline-block w-3 h-[2px] align-middle" style={{ background: '#22c55e' }} /> Supertrend</span>
                  <span><i className="inline-block w-3 h-[2px] align-middle" style={{ background: '#60a5fa' }} /> EMA 9/21</span>
                  <span><i className="inline-block w-3 h-[1px] align-middle border-t border-dotted border-[var(--text-2)]" /> CPR</span>
                </div>
              }
            >
              <PriceChart bars={q.data.bars} signals={q.data.signals} levels={levels} />
            </Card>
            <Card title="Today's CPR levels">
              <div className="grid grid-cols-3 md:grid-cols-6 gap-2 text-sm">
                {(['r2', 'r1', 'tc', 'pivot', 'bc', 's1', 's2'] as const).map((k) => (
                  <div key={k} className="card p-2">
                    <div className="text-xs text-[var(--muted)] uppercase">{k}</div>
                    <div className="mono">{fmt.num(q.data!.cpr_today[k])}</div>
                  </div>
                ))}
                <div className="card p-2">
                  <div className="text-xs text-[var(--muted)]">Prev H / L / C</div>
                  <div className="mono text-xs">
                    {fmt.num(q.data.cpr_today.prev_high)} / {fmt.num(q.data.cpr_today.prev_low)} / {fmt.num(q.data.cpr_today.prev_close)}
                  </div>
                </div>
              </div>
            </Card>
          </div>
          <div className="space-y-4">
            <SignalCard state={q.data.state} symbol={q.data.symbol} />
            <Card title="Signals in loaded history">
              {q.data.signals.length === 0 ? (
                <div className="text-sm text-[var(--muted)]">No signals in this window.</div>
              ) : (
                <div className="max-h-[420px] overflow-auto -mx-2">
                  <table className="data text-xs">
                    <thead>
                      <tr>
                        <th>Time</th>
                        <th>Side</th>
                        <th>Score</th>
                        <th>Entry</th>
                        <th>SL</th>
                        <th>Target</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...q.data.signals].reverse().map((s) => (
                        <tr key={s.time + s.side} className={todaySignals.some((t) => t.time === s.time) ? 'font-semibold' : ''}>
                          <td className="mono">{fmt.dateTime(s.time)}</td>
                          <td>
                            <Badge tone={sideTone(s.side)}>{s.side}</Badge>
                          </td>
                          <td className="mono">{Math.round(s.score)}</td>
                          <td className="mono">{fmt.num(s.entry)}</td>
                          <td className="mono">{fmt.num(s.stop_loss)}</td>
                          <td className="mono">{fmt.num(s.target)}</td>
                          <td>
                            <button className="btn-ghost text-[11px] py-0.5" onClick={() => onWhatIf({ symbol: q.data!.symbol, at: s.time, side: s.side })}>
                              what-if
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
