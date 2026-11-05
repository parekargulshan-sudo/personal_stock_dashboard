import { useMutation } from '@tanstack/react-query'
import type { ActiveSetup, StrategyState } from '../api'
import { api, fmt } from '../api'
import { Badge, ErrorBox, sideTone } from './ui'

export function PaperButton({ symbol, side }: { symbol: string; side: 'CE' | 'PE' }) {
  const m = useMutation({ mutationFn: () => api.paperOpen({ symbol, side }) })
  return (
    <div className="flex items-center gap-2">
      <button className="btn text-xs" onClick={() => m.mutate()} disabled={m.isPending || m.isSuccess}>
        {m.isSuccess ? 'Paper trade opened' : m.isPending ? 'opening…' : 'Paper trade this'}
      </button>
      {m.error && <ErrorBox error={m.error} />}
    </div>
  )
}

export function RegimeBadge({ state }: { state: StrategyState }) {
  const tone = state.regime === 'narrow' ? 'ce' : state.regime === 'wide' ? 'pe' : 'neutral'
  const label = state.regime === 'narrow' ? 'NARROW CPR · trend day' : state.regime === 'wide' ? 'WIDE CPR · range day, avoid buying' : state.regime === 'normal' ? 'NORMAL CPR' : 'CPR n/a'
  return (
    <Badge tone={tone}>
      {label}
      {state.cpr_width_pct != null ? ` (${state.cpr_width_pct.toFixed(2)}%)` : ''}
    </Badge>
  )
}

export function SetupDetails({ a, lotNote }: { a: ActiveSetup; lotNote?: string }) {
  const o = a.option
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        <div className="card p-2">
          <div className="text-xs text-[var(--muted)]">Entry (spot)</div>
          <div className="mono font-semibold">{fmt.num(a.entry)}</div>
        </div>
        <div className="card p-2" style={{ borderColor: 'var(--pe)' }}>
          <div className="text-xs text-[var(--muted)]">Stop loss</div>
          <div className="mono font-semibold" style={{ color: 'var(--pe)' }}>
            {fmt.num(a.stop_loss)}
          </div>
          <div className="text-[11px] text-[var(--muted)]">risk {fmt.num(a.risk_points)} pts</div>
        </div>
        <div className="card p-2" style={{ borderColor: 'var(--ce)' }}>
          <div className="text-xs text-[var(--muted)]">Target</div>
          <div className="mono font-semibold" style={{ color: 'var(--ce)' }}>
            {fmt.num(a.target)}
          </div>
          <div className="text-[11px] text-[var(--muted)]">
            +{fmt.num(a.reward_points)} pts{a.cpr_target ? ` · CPR lvl ${fmt.num(a.cpr_target)}` : ''}
          </div>
          {a.scale_out_level != null && <div className="text-[11px] text-[var(--muted)]">book ½ at {fmt.num(a.scale_out_level)}, stop → entry</div>}
        </div>
      </div>
      {o ? (
        <div className="card p-3 bg-[var(--surface-2)]">
          <div className="text-xs text-[var(--muted)] mb-1">Option to buy</div>
          <div className="font-semibold text-base mono">{o.trading_symbol}</div>
          <div className="text-xs text-[var(--text-2)] mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5">
            <span>Strike {fmt.num(o.strike, 0)} {o.opt_type} ({o.moneyness})</span>
            <span>
              Expiry {o.expiry} · {o.dte} DTE
            </span>
            <span>Lot {o.lot_size ?? '?'}</span>
            <span>Qty {a.suggested_qty ?? '–'}</span>
          </div>
          {o.source !== 'instrument_master' && <div className="text-[11px] text-[var(--warn)] mt-1">symbol derived (contract not in instrument master)</div>}
          {lotNote && <div className="text-[11px] text-[var(--muted)] mt-1">{lotNote}</div>}
        </div>
      ) : (
        <div className="text-xs text-[var(--warn)]">No option contract found for this symbol (not in F&amp;O?)</div>
      )}
      <ul className="text-xs text-[var(--text-2)] space-y-0.5">
        {a.reasons.map((r) => (
          <li key={r} className={r.startsWith('-') ? 'text-[var(--pe)]' : ''}>
            {r}
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function SignalCard({ state, symbol }: { state: StrategyState; symbol: string }) {
  const a = state.active
  return (
    <div className="card p-4 space-y-3" style={a ? { borderColor: a.side === 'CE' ? 'var(--ce)' : 'var(--pe)', borderWidth: 2 } : undefined}>
      <div className="flex items-center justify-between">
        <div className="font-semibold">{symbol}</div>
        <div className="flex gap-2">
          <RegimeBadge state={state} />
          <Badge tone={state.supertrend_dir === 1 ? 'ce' : 'pe'}>ST {state.supertrend_dir === 1 ? 'BULL' : 'BEAR'}</Badge>
        </div>
      </div>
      <div className="text-xs text-[var(--muted)]">
        Last bar {fmt.dateTime(state.time)} · close {fmt.num(state.close)} · VWAP {fmt.num(state.vwap)}
        {state.stale && <span className="text-[var(--warn)]"> · stale data</span>}
      </div>
      {a ? (
        <>
          <div className="flex items-center gap-2">
            <Badge tone={sideTone(a.side)}>{a.side === 'CE' ? 'BUY CALL (CE)' : 'BUY PUT (PE)'}</Badge>
            <Badge tone={a.status === 'STOPPED' ? 'pe' : a.status === 'TARGET_DONE' ? 'ce' : a.status === 'FRESH' ? 'accent' : 'neutral'}>{a.status}</Badge>
            <span className="text-xs text-[var(--text-2)]">
              since {fmt.time(a.signal_time)} · score {Math.round(a.score)}
            </span>
          </div>
          {a.status === 'STOPPED' && <div className="text-xs text-[var(--pe)]">Stop was already hit after this signal; do not chase.</div>}
          {a.status === 'TARGET_DONE' && <div className="text-xs text-[var(--ce)]">Target already reached; wait for a fresh signal.</div>}
          <SetupDetails a={a} />
          {(a.status === 'FRESH' || a.status === 'RUNNING') && <PaperButton symbol={symbol} side={a.side} />}
        </>
      ) : (
        <div className="space-y-2">
          <div className="text-sm text-[var(--text-2)]">No trade setup on the latest bar.</div>
          <div className="grid grid-cols-2 gap-2">
            <ScoreBar label="CE score" value={state.score_CE} tone="ce" />
            <ScoreBar label="PE score" value={state.score_PE} tone="pe" />
          </div>
          {!state.in_window && <div className="text-xs text-[var(--muted)]">Outside the entry window (new entries only between the configured start/end times).</div>}
        </div>
      )}
    </div>
  )
}

export function ScoreBar({ label, value, tone }: { label: string; value: number; tone: 'ce' | 'pe' }) {
  return (
    <div>
      <div className="flex justify-between text-xs text-[var(--muted)]">
        <span>{label}</span>
        <span className="mono">{Math.round(value)}</span>
      </div>
      <div className="h-2 rounded bg-[var(--surface-2)] mt-1 overflow-hidden">
        <div className="h-full rounded" style={{ width: `${Math.min(100, value)}%`, background: tone === 'ce' ? 'var(--ce)' : 'var(--pe)' }} />
      </div>
    </div>
  )
}
