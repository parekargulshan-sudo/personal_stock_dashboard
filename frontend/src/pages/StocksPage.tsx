import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, fmt } from '../api'
import DailyChart from '../components/DailyChart'
import StockTips from '../components/StockTips'
import { Badge, Card, ErrorBox, Spinner } from '../components/ui'

const SUGGESTIONS = ['RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'AXISBANK', 'KOTAKBANK', 'LT', 'ITC', 'BHARTIARTL', 'BAJFINANCE', 'MARUTI', 'TITAN', 'TRENT', 'ASIANPAINT', 'SUNPHARMA', 'TATASTEEL']

export default function StocksPage({ initialSymbol }: { initialSymbol?: string | null }) {
  const [input, setInput] = useState(initialSymbol ?? 'RELIANCE')
  const [symbol, setSymbol] = useState(initialSymbol ?? 'RELIANCE')
  const [strategy, setStrategy] = useState<string>('')
  const [refreshKey, setRefreshKey] = useState(0)
  useEffect(() => {
    if (initialSymbol) {
      setInput(initialSymbol)
      setSymbol(initialSymbol)
    }
  }, [initialSymbol])
  const strategies = useQuery({ queryKey: ['stock-strategies'], queryFn: api.stockStrategies, staleTime: Infinity })
  const q = useQuery({
    queryKey: ['stock', symbol, strategy, refreshKey],
    queryFn: () => api.stock(symbol, { strategy: strategy || undefined, refresh: refreshKey > 0 }),
    refetchInterval: 15 * 60_000,
  })
  const a = q.data
  const trades = useMemo(() => a?.short_term.trades ?? [], [a])
  const bars = useMemo(() => a?.bars ?? [], [a])
  const extraLevels = useMemo(
    () => (a ? [{ label: '52w high', price: a.levels.high52 as number }, { label: '52w low', price: a.levels.low52 as number }].filter((l) => l.price != null) : []),
    [a],
  )
  const closed = trades.filter((t) => t.exit_reason !== 'OPEN')

  return (
    <div className="space-y-4">
      <Card
        title="Stock analysis (daily candles · short / medium / long term)"
        right={
          <div className="flex items-center gap-2 text-xs">
            {a && <Badge tone="neutral">{a.short_term.strategy}</Badge>}
            <button className="btn-ghost text-xs" onClick={() => setRefreshKey((k) => k + 1)} disabled={q.isFetching}>
              {q.isFetching ? 'updating…' : 'Refresh'}
            </button>
          </div>
        }
      >
        <form
          className="flex flex-wrap gap-2 items-center"
          onSubmit={(e) => {
            e.preventDefault()
            if (input.trim()) setSymbol(input.trim().toUpperCase())
          }}
        >
          <input className="input w-44" value={input} onChange={(e) => setInput(e.target.value)} list="stock-sugg" placeholder="NSE symbol (e.g. RELIANCE)" />
          <datalist id="stock-sugg">
            {SUGGESTIONS.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
          <button className="btn" type="submit">
            Analyze
          </button>
          <label className="text-xs text-[var(--text-2)] flex items-center gap-1 ml-2">
            short-term rule
            <select className="input py-1 text-xs" value={strategy} onChange={(e) => setStrategy(e.target.value)}>
              <option value="">default (dip_reversal · best in research)</option>
              {Object.entries(strategies.data?.short_term ?? {}).map(([k, note]) => (
                <option key={k} value={k} title={note}>
                  {k}
                </option>
              ))}
            </select>
          </label>
          {SUGGESTIONS.slice(0, 6).map((s) => (
            <button key={s} type="button" className="btn-ghost text-xs" onClick={() => (setInput(s), setSymbol(s))}>
              {s}
            </button>
          ))}
        </form>
        <div className="text-[11px] text-[var(--muted)] mt-2">
          Equities are not run through the intraday options strategy. The tips below come from the daily engine: a backtested dip-reversal rule for 2-4 weeks, drawdown-recovery
          conditions for 1-3 months, and value-plus-quality for 3-12 months. {a?.strategy_note ? `Rule: ${a.strategy_note}.` : ''}
        </div>
      </Card>

      {q.isLoading && <Spinner label={`analysing ${symbol}…`} />}
      {q.error && <ErrorBox error={q.error} />}

      {a && (
        <>
          <Card title={`${a.symbol} · daily`}>
            <DailyChart bars={bars} trades={trades} active={a.short_term.active} extraLevels={extraLevels} />
            <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-2 mt-3 text-xs">
              {[
                ['RSI(14)', fmt.num(a.levels.rsi14 as number, 0)],
                ['ADX', fmt.num(a.levels.adx as number, 0)],
                ['ATR %', fmt.num(a.levels.atr_pct as number, 1)],
                ['from 52w high', `${fmt.num(a.levels.pct_from_52h as number, 1)}%`],
                ['5d / 20d', `${fmt.num(a.levels.ret_5 as number, 1)}% / ${fmt.num(a.levels.ret_20 as number, 1)}%`],
                ['3m / 12m', `${fmt.num(a.levels.ret_63 as number, 1)}% / ${fmt.num(a.levels.ret_252 as number, 1)}%`],
                ['RS vs NIFTY 3m / 6m', `${fmt.num(a.levels.rs_63 as number, 1)}% / ${fmt.num(a.levels.rs_126 as number, 1)}%`],
                ['200-DMA', fmt.num(a.levels.sma200 as number, 0)],
              ].map(([k, v]) => (
                <div key={k} className="card p-2">
                  <div className="text-[10px] text-[var(--muted)]">{k}</div>
                  <div className="mono">{v}</div>
                </div>
              ))}
            </div>
          </Card>

          <StockTips a={a} />

          <Card title={`${a.short_term.strategy} trades on ${a.symbol} (last ${trades.length})`}>
            {closed.length ? (
              <>
                <div className="flex flex-wrap gap-4 text-xs text-[var(--text-2)] mb-2">
                  <span>
                    {a.short_term.stats.trades} trades · win {a.short_term.stats.win_rate}% · avg R {a.short_term.stats.avg_r} · PF {a.short_term.stats.profit_factor ?? '–'} · avg {a.short_term.stats.avg_pct}% · total{' '}
                    {a.short_term.stats.total_pct}% · max DD {a.short_term.stats.max_dd_pct}% · avg hold {a.short_term.stats.avg_hold} days
                  </span>
                </div>
                <div className="overflow-auto max-h-[320px] -mx-2">
                  <table className="data text-xs">
                    <thead>
                      <tr>
                        <th>Signal</th>
                        <th>Entry</th>
                        <th>Exit</th>
                        <th>Entry px</th>
                        <th>Stop</th>
                        <th>Target</th>
                        <th>Exit px</th>
                        <th>Reason</th>
                        <th>Days</th>
                        <th>Net %</th>
                        <th>R</th>
                        <th>MFE / MAE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...trades].reverse().map((t) => (
                        <tr key={t.signal_date}>
                          <td className="mono">{t.signal_date}</td>
                          <td className="mono">{t.entry_date}</td>
                          <td className="mono">{t.exit_reason === 'OPEN' ? 'open' : t.exit_date}</td>
                          <td className="mono">{fmt.num(t.entry)}</td>
                          <td className="mono">{fmt.num(t.stop)}</td>
                          <td className="mono">{fmt.num(t.target)}</td>
                          <td className="mono">{fmt.num(t.exit)}</td>
                          <td>
                            <Badge tone={t.exit_reason === 'TARGET' ? 'ce' : t.exit_reason === 'STOP' ? 'pe' : 'neutral'}>{t.exit_reason}</Badge>
                          </td>
                          <td className="mono">{t.hold_days}</td>
                          <td className="mono" style={{ color: t.net_pct > 0 ? 'var(--ce)' : t.net_pct < 0 ? 'var(--pe)' : undefined }}>
                            {t.net_pct > 0 ? '+' : ''}
                            {t.net_pct.toFixed(2)}%
                          </td>
                          <td className="mono">{t.r_multiple.toFixed(2)}</td>
                          <td className="mono text-[var(--muted)]">
                            +{t.mfe_pct.toFixed(1)} / -{t.mae_pct.toFixed(1)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <div className="text-xs text-[var(--muted)]">The rule has not fired on this stock in the last five years.</div>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
