import { useEffect, useRef } from 'react'
import {
  CandlestickSeries,
  ColorType,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { Bar, Signal } from '../api'

export interface LevelLine {
  price: number
  label: string
  color: string
  dashed?: boolean
}

interface Props {
  bars: Bar[]
  signals?: Signal[]
  levels?: LevelLine[]
  height?: number
  showIndicators?: boolean
  focusFrom?: number // epoch of first bar to show (IST-as-UTC)
}

const COLORS = {
  up: '#22c55e',
  down: '#f43f5e',
  vwap: '#f59e0b',
  emaF: '#60a5fa',
  emaS: '#a78bfa',
  text: '#9fb0c3',
  grid: '#1a2330',
}

export default function PriceChart({ bars, signals = [], levels = [], height = 460, showIndicators = true, focusFrom }: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const seriesRef = useRef<{ candles: ISeriesApi<'Candlestick'>; lines: ISeriesApi<'Line'>[] } | null>(null)

  useEffect(() => {
    if (!ref.current) return
    const chart = createChart(ref.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: COLORS.text, fontSize: 11 },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      rightPriceScale: { borderColor: COLORS.grid },
      timeScale: { borderColor: COLORS.grid, timeVisible: true, secondsVisible: false, rightOffset: 4 },
      crosshair: { mode: 0 },
    })
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: COLORS.up,
      downColor: COLORS.down,
      borderVisible: false,
      wickUpColor: COLORS.up,
      wickDownColor: COLORS.down,
    })
    chartRef.current = chart
    seriesRef.current = { candles, lines: [] }
    return () => {
      chart.remove()
      chartRef.current = null
      seriesRef.current = null
    }
  }, [])

  useEffect(() => {
    const chart = chartRef.current
    const s = seriesRef.current
    if (!chart || !s) return
    // reset indicator lines
    s.lines.forEach((l) => chart.removeSeries(l))
    s.lines = []

    const t = (b: Bar) => b.time as UTCTimestamp
    s.candles.setData(bars.map((b) => ({ time: t(b), open: b.open, high: b.high, low: b.low, close: b.close })))

    if (showIndicators && bars.length) {
      const stBull = chart.addSeries(LineSeries, { color: COLORS.up, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      const stBear = chart.addSeries(LineSeries, { color: COLORS.down, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      stBull.setData(bars.map((b) => (b.st != null && b.st_dir === 1 ? { time: t(b), value: b.st } : { time: t(b) })))
      stBear.setData(bars.map((b) => (b.st != null && b.st_dir === -1 ? { time: t(b), value: b.st } : { time: t(b) })))
      const vwap = chart.addSeries(LineSeries, { color: COLORS.vwap, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      // VWAP resets daily: break the line between sessions with whitespace
      vwap.setData(
        bars.map((b, i) => {
          const prev = bars[i - 1]
          const newDay = !prev || b.iso.slice(0, 10) !== prev.iso.slice(0, 10)
          return b.vwap != null && !newDay ? { time: t(b), value: b.vwap } : { time: t(b) }
        }),
      )
      const emaF = chart.addSeries(LineSeries, { color: COLORS.emaF, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      const emaS = chart.addSeries(LineSeries, { color: COLORS.emaS, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      emaF.setData(bars.map((b) => (b.ema_f != null ? { time: t(b), value: b.ema_f } : { time: t(b) })))
      emaS.setData(bars.map((b) => (b.ema_s != null ? { time: t(b), value: b.ema_s } : { time: t(b) })))
      // CPR band as step lines (changes per day)
      const tc = chart.addSeries(LineSeries, { color: 'rgba(159,176,195,0.7)', lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      const bc = chart.addSeries(LineSeries, { color: 'rgba(159,176,195,0.7)', lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      const pv = chart.addSeries(LineSeries, { color: 'rgba(230,237,243,0.8)', lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
      tc.setData(bars.map((b) => (b.tc != null ? { time: t(b), value: b.tc } : { time: t(b) })))
      bc.setData(bars.map((b) => (b.bc != null ? { time: t(b), value: b.bc } : { time: t(b) })))
      pv.setData(bars.map((b) => (b.pivot != null ? { time: t(b), value: b.pivot } : { time: t(b) })))
      s.lines.push(stBull, stBear, vwap, emaF, emaS, tc, bc, pv)
    }

    const markers: SeriesMarker<UTCTimestamp>[] = signals
      .filter((sg) => sg.t != null)
      .map((sg) => ({
        time: sg.t as UTCTimestamp,
        position: sg.side === 'CE' ? 'belowBar' : 'aboveBar',
        color: sg.side === 'CE' ? COLORS.up : COLORS.down,
        shape: sg.side === 'CE' ? 'arrowUp' : 'arrowDown',
        text: `${sg.side} ${Math.round(sg.score)}`,
      }))
    createSeriesMarkers(s.candles, markers)

    const priceLines = levels.map((lv) =>
      s.candles.createPriceLine({
        price: lv.price,
        color: lv.color,
        lineWidth: 1,
        lineStyle: lv.dashed ? LineStyle.Dashed : LineStyle.Solid,
        axisLabelVisible: true,
        title: lv.label,
      }),
    )

    if (bars.length) {
      const fromIdx = focusFrom != null ? Math.max(0, bars.findIndex((b) => b.time >= focusFrom)) : Math.max(0, bars.length - 150)
      requestAnimationFrame(() => chart.timeScale().setVisibleLogicalRange({ from: fromIdx - 1, to: bars.length + 4 }))
    }
    return () => {
      priceLines.forEach((pl) => s.candles.removePriceLine(pl))
    }
  }, [bars, signals, levels, showIndicators, focusFrom])

  return <div ref={ref} style={{ height }} className="w-full" />
}
