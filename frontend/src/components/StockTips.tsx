import type { ConditionRow, Expected, LongTerm, MediumTerm, ShortTerm, StockAnalysis, TipSignal } from '../api'
import { fmt } from '../api'
import { Badge } from './ui'

export function tipTone(sig: string | undefined): 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' {
  switch (sig) {
    case 'BUY':
      return 'ce'
    case 'REDUCE':
    case 'SELL':
      return 'pe'
    case 'HOLD':
      return 'accent'
    case 'WAIT':
      return 'warn'
    default:
      return 'neutral'
  }
}

export function biasTone(bias: string): 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' {
  if (bias.includes('BULLISH')) return 'ce'
  if (bias === 'REDUCE' || bias.includes('BEARISH')) return 'pe'
  return 'neutral'
}

const SIG_LABEL: Record<string, string> = { BUY: 'BUY', HOLD: 'HOLD', REDUCE: 'REDUCE / BOOK PROFIT', NEUTRAL: 'NO EDGE', WAIT: 'WAIT FOR REVERSAL', SELL: 'SELL' }

export function tipLabel(sig: TipSignal | string) {
  return SIG_LABEL[sig] ?? sig
}

function Reasons({ items }: { items: string[] }) {
  return (
    <ul className="text-xs space-y-0.5 text-[var(--text-2)]">
      {items.map((r, i) => (
        <li key={i} className={r.startsWith('+') ? 'text-[var(--ce)]' : r.startsWith('-') ? 'text-[var(--pe)]' : ''}>
          {r}
        </li>
      ))}
    </ul>
  )
}

function ScoreBar({ label, value, tone }: { label: string; value: number; tone: 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' }) {
  const color = tone === 'ce' ? 'var(--ce)' : tone === 'pe' ? 'var(--pe)' : tone === 'warn' ? 'var(--warn)' : 'var(--accent)'
  return (
    <div>
      <div className="flex justify-between text-[11px] text-[var(--muted)]">
        <span>{label}</span>
        <span className="mono">{value}</span>
      </div>
      <div className="h-1.5 rounded bg-[var(--surface-2)] mt-0.5 overflow-hidden">
        <div className="h-full rounded" style={{ width: `${Math.min(100, value)}%`, background: color }} />
      </div>
    </div>
  )
}

function Levels({ entry, stop, target }: { entry: number | null | undefined; stop: number | null | undefined; target: number | null | undefined }) {
  if (entry == null && stop == null && target == null) return null
  const pct = (v: number | null | undefined) => (entry && v ? `${((v / entry - 1) * 100).toFixed(1)}%` : '')
  return (
    <div className="grid grid-cols-3 gap-1.5">
      <div className="card p-1.5">
        <div className="text-[10px] text-[var(--muted)]">Entry</div>
        <div className="mono text-sm font-semibold">{fmt.num(entry)}</div>
      </div>
      <div className="card p-1.5" style={{ borderColor: 'var(--pe)' }}>
        <div className="text-[10px] text-[var(--muted)]">Stop</div>
        <div className="mono text-sm font-semibold" style={{ color: 'var(--pe)' }}>
          {fmt.num(stop)}
        </div>
        <div className="text-[10px] text-[var(--muted)]">{pct(stop)}</div>
      </div>
      <div className="card p-1.5" style={{ borderColor: 'var(--ce)' }}>
        <div className="text-[10px] text-[var(--muted)]">Target</div>
        <div className="mono text-sm font-semibold" style={{ color: 'var(--ce)' }}>
          {fmt.num(target)}
        </div>
        <div className="text-[10px] text-[var(--muted)]">{pct(target)}</div>
      </div>
    </div>
  )
}

function ExpectedBox({ e, label }: { e: Expected | null | undefined; label: string }) {
  if (!e || e.fwd == null) return null
  return (
    <div className="text-[11px] text-[var(--text-2)] rounded-md bg-[var(--surface-2)] px-2 py-1.5">
      <div>
        <span className="text-[var(--muted)]">{label}:</span> <span className="mono">{e.fwd >= 0 ? '+' : ''}{e.fwd}%</span> avg over {e.horizon} trading days,{' '}
        <span className="mono">{e.hit}%</span> positive{e.years ? ` · beat the baseline in ${e.years} years` : ''}
      </div>
      {e.own && (
        <div className="text-[var(--muted)]">
          this stock: {e.own.n} cases, <span className="mono">{e.own.fwd >= 0 ? '+' : ''}{e.own.fwd}%</span> avg, <span className="mono">{e.own.hit}%</span> positive
        </div>
      )}
    </div>
  )
}

export function ConditionTable({ rows, horizonKey }: { rows: ConditionRow[]; horizonKey: 'fwd21' | 'fwd63' | 'fwd126' }) {
  const hitKey = horizonKey.replace('fwd', 'hit')
  return (
    <table className="data text-[11px] w-full">
      <thead>
        <tr>
          <th>condition</th>
          <th>now</th>
          <th>universe ({horizonKey.replace('fwd', '')}d)</th>
          <th>this stock</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} style={r.active ? { background: 'var(--surface-2)' } : undefined}>
            <td>{r.label}</td>
            <td>{r.active ? <Badge tone="accent">active</Badge> : <span className="text-[var(--muted)]">–</span>}</td>
            <td className="mono">
              {r.universe?.[horizonKey] != null ? `${r.universe[horizonKey] >= 0 ? '+' : ''}${r.universe[horizonKey]}% · ${r.universe[hitKey]}%${r.universe.years ? ` · ${r.universe.years}y` : ''}` : '–'}
            </td>
            <td className="mono">{r.own ? `${r.own.n}× · ${r.own.fwd >= 0 ? '+' : ''}${r.own.fwd}% · ${r.own.hit}%` : '–'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function ShortCard({ s, compact }: { s: ShortTerm; compact: boolean }) {
  const a = s.active
  const showLevels = a && (a.status === 'FRESH' || a.status === 'RUNNING')
  return (
    <div className="card p-3 space-y-2" style={s.signal === 'BUY' ? { borderColor: 'var(--ce)' } : undefined}>
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--text-2)] uppercase tracking-wide">Short term · {s.horizon}</div>
        <Badge tone={tipTone(s.signal)}>{tipLabel(s.signal)}</Badge>
      </div>
      {s.signal === 'BUY' && <ScoreBar label="confidence" value={s.confidence} tone="ce" />}
      {showLevels && <Levels entry={a!.entry} stop={a!.stop} target={a!.target} />}
      {showLevels && (
        <div className="text-[11px] text-[var(--muted)]">
          {a!.status === 'FRESH' ? 'signal on the last close: buy at the next open' : `running since ${a!.signal_date} · ${a!.open_pct >= 0 ? '+' : ''}${a!.open_pct}% so far`} · risk {s.risk_pct}% · reward {s.reward_pct}% · exit after {s.horizon}
        </div>
      )}
      <div className="text-xs text-[var(--text-2)] italic">{s.setup_note}</div>
      <Reasons items={s.reasons} />
      {s.universe_stats && (
        <div className="text-[11px] text-[var(--muted)]">
          rule backtest, 44 stocks 2021-26: {s.universe_stats.n} trades · {s.universe_stats.win_rate}% win · PF {s.universe_stats.profit_factor} · {s.universe_stats.avg_pct >= 0 ? '+' : ''}
          {s.universe_stats.avg_pct}% per trade · positive {s.universe_stats.years} years
          {s.stats?.trades ? ` · this stock: ${s.stats.trades} trades, ${s.stats.win_rate}% win, ${s.stats.avg_pct >= 0 ? '+' : ''}${s.stats.avg_pct}% avg` : ' · this stock: no past trades'}
        </div>
      )}
      {!compact && <ConditionTable rows={s.conditions} horizonKey="fwd21" />}
    </div>
  )
}

function MediumCard({ m, compact }: { m: MediumTerm; compact: boolean }) {
  return (
    <div className="card p-3 space-y-2" style={m.signal === 'BUY' ? { borderColor: 'var(--ce)' } : m.signal === 'REDUCE' ? { borderColor: 'var(--pe)' } : undefined}>
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--text-2)] uppercase tracking-wide">Medium term · {m.horizon}</div>
        <Badge tone={tipTone(m.signal)}>{tipLabel(m.signal)}</Badge>
      </div>
      <ScoreBar label="score" value={m.score} tone={tipTone(m.signal) === 'neutral' ? 'accent' : tipTone(m.signal)} />
      {m.signal === 'BUY' && <Levels entry={m.entry} stop={m.stop} target={m.target} />}
      {m.signal === 'REDUCE' && m.stop != null && <div className="text-xs text-[var(--text-2)]">Trail: hold while above the 50 EMA ({fmt.num(m.stop)}), reduce below it.</div>}
      <ExpectedBox e={m.expected} label="historical outcome" />
      <Reasons items={m.reasons} />
      {!compact && <ConditionTable rows={m.conditions} horizonKey="fwd63" />}
    </div>
  )
}

function fundRow(f: Record<string, any>) {
  const pct = (v: number | null | undefined, d = 0) => (v == null ? '–' : `${(v * 100).toFixed(d)}%`)
  const items: [string, string][] = [
    ['P/E', f.trailingPE != null ? f.trailingPE.toFixed(1) : '–'],
    ['Fwd P/E', f.forwardPE != null ? f.forwardPE.toFixed(1) : '–'],
    ['P/B', f.priceToBook != null ? f.priceToBook.toFixed(1) : '–'],
    ['ROE', pct(f.returnOnEquity, 1)],
    ['Debt/Eq', f.debtToEquity != null ? `${f.debtToEquity.toFixed(0)}%` : '–'],
    ['Rev growth', pct(f.revenueGrowth)],
    ['EPS growth', pct(f.earningsGrowth)],
    ['Margin', pct(f.profitMargins, 1)],
    ['Div yield', f.dividendYield != null ? `${f.dividendYield.toFixed(2)}%` : '–'],
    ['Mkt cap', f.marketCap != null ? `₹${(f.marketCap / 1e7).toLocaleString('en-IN', { maximumFractionDigits: 0 })} Cr` : '–'],
  ]
  return items
}

function LongCard({ l, compact }: { l: LongTerm; compact: boolean }) {
  return (
    <div className="card p-3 space-y-2" style={l.signal === 'BUY' ? { borderColor: 'var(--ce)' } : l.signal === 'REDUCE' ? { borderColor: 'var(--pe)' } : undefined}>
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold text-[var(--text-2)] uppercase tracking-wide">Long term · {l.horizon}</div>
        <Badge tone={tipTone(l.signal)}>{tipLabel(l.signal)}</Badge>
      </div>
      <div className="grid grid-cols-3 gap-2">
        <ScoreBar label="score" value={l.score} tone={tipTone(l.signal) === 'neutral' ? 'accent' : tipTone(l.signal)} />
        <ScoreBar label="technical" value={l.tech_score} tone="accent" />
        <ScoreBar label="fundamentals" value={l.fund_score ?? 0} tone="accent" />
      </div>
      <div className="text-[11px] text-[var(--muted)]">{l.stage}</div>
      {l.signal === 'BUY' && <Levels entry={l.entry} stop={l.stop} target={l.target} />}
      {l.signal === 'BUY' && <div className="text-[11px] text-[var(--muted)]">stop = re-evaluate if 15% below entry; target = 52-week high or the historical 6-month outcome</div>}
      <ExpectedBox e={l.expected} label="historical outcome" />
      <Reasons items={l.reasons} />
      {l.fundamentals && (
        <div className="grid grid-cols-5 gap-x-3 gap-y-1 text-[11px]">
          {fundRow(l.fundamentals).map(([k, v]) => (
            <div key={k}>
              <span className="text-[var(--muted)]">{k} </span>
              <span className="mono">{v}</span>
            </div>
          ))}
          {l.fundamentals.sector && (
            <div className="col-span-5 text-[var(--muted)]">
              {l.fundamentals.sector} · {l.fundamentals.industry}
            </div>
          )}
        </div>
      )}
      {!compact && <ConditionTable rows={l.conditions} horizonKey="fwd126" />}
    </div>
  )
}

export default function StockTips({ a, compact = false }: { a: StockAnalysis; compact?: boolean }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={biasTone(a.summary.bias)}>{a.summary.bias}</Badge>
        <span className="text-sm">{a.summary.headline}</span>
        <span className="ml-auto text-xs text-[var(--muted)]">
          {a.name ? `${a.name} · ` : ''}close {fmt.num(a.close)} · as of {a.as_of}
        </span>
      </div>
      <div className={`grid gap-3 ${compact ? 'grid-cols-1 lg:grid-cols-3' : 'grid-cols-1 xl:grid-cols-3'}`}>
        <ShortCard s={a.short_term} compact={compact} />
        <MediumCard m={a.medium_term} compact={compact} />
        <LongCard l={a.long_term} compact={compact} />
      </div>
      {!compact && <div className="text-[11px] text-[var(--muted)]">{a.universe_note}</div>}
    </div>
  )
}
