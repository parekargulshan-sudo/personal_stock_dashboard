import { useMemo, useState } from 'react'
import { fmt } from '../api'

interface Point {
  time: string
  pnl: number
  r: number
}

/** Single-series line chart of cumulative net P&L, with crosshair tooltip. */
export default function EquityCurve({ points, height = 220 }: { points: Point[]; height?: number }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 800
  const H = height
  const pad = { l: 56, r: 12, t: 12, b: 28 }
  const geo = useMemo(() => {
    if (!points.length) return null
    const ys = [0, ...points.map((p) => p.pnl)]
    const minY = Math.min(...ys)
    const maxY = Math.max(...ys)
    const span = maxY - minY || 1
    const x = (i: number) => pad.l + (i / Math.max(1, points.length - 1)) * (W - pad.l - pad.r)
    const y = (v: number) => pad.t + (1 - (v - minY) / span) * (H - pad.t - pad.b)
    const d = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(p.pnl).toFixed(1)}`).join(' ')
    const area = `${d} L${x(points.length - 1).toFixed(1)},${y(0).toFixed(1)} L${x(0).toFixed(1)},${y(0).toFixed(1)} Z`
    const ticks = [minY, minY + span / 2, maxY]
    return { x, y, d, area, ticks, minY, maxY }
  }, [points, H])

  if (!geo) return <div className="text-sm text-[var(--muted)]">No trades.</div>
  const last = points[points.length - 1]
  const hp = hover != null ? points[hover] : null
  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        style={{ height }}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = (e.currentTarget as SVGSVGElement).getBoundingClientRect()
          const px = ((e.clientX - rect.left) / rect.width) * W
          const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (points.length - 1))
          setHover(Math.max(0, Math.min(points.length - 1, i)))
        }}
      >
        {geo.ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={geo.y(t)} y2={geo.y(t)} stroke="var(--border)" strokeWidth={1} />
            <text x={pad.l - 6} y={geo.y(t) + 4} fontSize={11} textAnchor="end" fill="var(--muted)">
              {fmt.inr(t)}
            </text>
          </g>
        ))}
        <line x1={pad.l} x2={W - pad.r} y1={geo.y(0)} y2={geo.y(0)} stroke="var(--text-2)" strokeDasharray="3 3" strokeWidth={1} />
        <path d={geo.area} fill={last.pnl >= 0 ? 'var(--ce-soft)' : 'var(--pe-soft)'} />
        <path d={geo.d} fill="none" stroke={last.pnl >= 0 ? 'var(--ce)' : 'var(--pe)'} strokeWidth={2} strokeLinejoin="round" />
        <text x={pad.l} y={H - 8} fontSize={11} fill="var(--muted)">
          {points[0].time.slice(0, 10)}
        </text>
        <text x={W - pad.r} y={H - 8} fontSize={11} fill="var(--muted)" textAnchor="end">
          {last.time.slice(0, 10)}
        </text>
        {hp && hover != null && (
          <g>
            <line x1={geo.x(hover)} x2={geo.x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--text-2)" strokeWidth={1} />
            <circle cx={geo.x(hover)} cy={geo.y(hp.pnl)} r={4} fill="var(--bg)" stroke={hp.pnl >= 0 ? 'var(--ce)' : 'var(--pe)'} strokeWidth={2} />
          </g>
        )}
      </svg>
      {hp && (
        <div className="absolute top-2 right-3 card px-2 py-1 text-xs mono">
          {fmt.dateTime(hp.time)} · {fmt.inr(hp.pnl)} · {hp.r.toFixed(1)}R
        </div>
      )}
    </div>
  )
}
