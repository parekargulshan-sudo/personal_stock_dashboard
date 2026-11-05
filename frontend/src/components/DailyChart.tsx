import { useEffect, useRef } from 'react'
import { CandlestickSeries, ColorType, LineSeries, LineStyle, createChart, createSeriesMarkers, type IChartApi, type SeriesMarker, type Time } from 'lightweight-charts'
import type { DailyBar, SwingActive, SwingTrade } from '../api'

const C = { up: '#22c55e', down: '#ef4444', text: '#9ca3af', grid: 'rgba(148,163,184,0.12)', ema20: '#60a5fa', ema50: '#f59e0b', ema200: '#e5e7eb', stop: '#ef4444', target: '#22c55e', entry: '#60a5fa' }

export default function DailyChart({ bars, trades, active, extraLevels }: { bars: DailyBar[]; trades?: SwingTrade[]; active?: SwingActive | null; extraLevels?: { label: string; price: number; color?: string }[] }) {
  const ref = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)

  useEffect(() => {
    if (!ref.current || !bars.length) return
    const chart = createChart(ref.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: C.text, fontSize: 11 },
      grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, rightOffset: 4 },
      crosshair: { mode: 0 },
    })
    chartRef.current = chart
    const candles = chart.addSeries(CandlestickSeries, { upColor: C.up, downColor: C.down, borderVisible: false, wickUpColor: C.up, wickDownColor: C.down })
    candles.setData(bars.map((b) => ({ time: b.time as Time, open: b.open, high: b.high, low: b.low, close: b.close })))
    const line = (key: keyof DailyBar, color: string, width: 1 | 2) => {
      const s = chart.addSeries(LineSeries, { color, lineWidth: width, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      s.setData(bars.filter((b) => b[key] != null).map((b) => ({ time: b.time as Time, value: b[key] as number })))
    }
    line('ema20', C.ema20, 1)
    line('ema50', C.ema50, 1)
    line('ema200', C.ema200, 2)

    const times = new Set(bars.map((b) => b.time))
    const markers: SeriesMarker<Time>[] = []
    for (const t of trades ?? []) {
      if (times.has(t.entry_date)) markers.push({ time: t.entry_date as Time, position: 'belowBar', color: C.up, shape: 'arrowUp', text: `BUY ${t.entry}` })
      if (t.exit_reason !== 'OPEN' && times.has(t.exit_date))
        markers.push({ time: t.exit_date as Time, position: 'aboveBar', color: t.net_pct >= 0 ? C.up : C.down, shape: 'arrowDown', text: `${t.exit_reason} ${t.net_pct >= 0 ? '+' : ''}${t.net_pct.toFixed(1)}%` })
    }
    if (active && (active.status === 'FRESH' || active.status === 'RUNNING') && times.has(active.signal_date) && !markers.some((m) => m.time === active.signal_date))
      markers.push({ time: active.signal_date as Time, position: 'belowBar', color: C.entry, shape: 'arrowUp', text: active.status })
    markers.sort((a, b) => String(a.time).localeCompare(String(b.time)))
    if (markers.length) createSeriesMarkers(candles, markers)

    if (active && (active.status === 'FRESH' || active.status === 'RUNNING')) {
      candles.createPriceLine({ price: active.entry, color: C.entry, lineWidth: 1, lineStyle: LineStyle.Dashed, title: 'entry' })
      candles.createPriceLine({ price: active.stop, color: C.stop, lineWidth: 1, lineStyle: LineStyle.Dashed, title: 'stop' })
      candles.createPriceLine({ price: active.target, color: C.target, lineWidth: 1, lineStyle: LineStyle.Dashed, title: 'target' })
    }
    for (const l of extraLevels ?? []) candles.createPriceLine({ price: l.price, color: l.color ?? C.text, lineWidth: 1, lineStyle: LineStyle.Dotted, title: l.label })

    requestAnimationFrame(() => chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, bars.length - 160), to: bars.length + 3 }))
    return () => {
      chart.remove()
      chartRef.current = null
    }
  }, [bars, trades, active, extraLevels])

  return (
    <div>
      <div ref={ref} className="w-full" style={{ height: 380 }} />
      <div className="flex gap-4 text-[11px] text-[var(--muted)] mt-1">
        <span style={{ color: C.ema20 }}>— EMA 20</span>
        <span style={{ color: C.ema50 }}>— EMA 50</span>
        <span style={{ color: C.ema200 }}>— EMA 200</span>
        <span>▲ rule entries · ▼ exits (dashed lines: current setup)</span>
      </div>
    </div>
  )
}
