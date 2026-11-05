import type { ReactNode } from 'react'

export function Card({ title, children, right, className = '' }: { title?: ReactNode; children: ReactNode; right?: ReactNode; className?: string }) {
  return (
    <section className={`card p-4 ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-semibold text-[var(--text-2)] uppercase tracking-wide">{title}</h2>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, tone, hint }: { label: string; value: ReactNode; tone?: 'ce' | 'pe' | 'warn' | 'neutral'; hint?: string }) {
  const color = tone === 'ce' ? 'var(--ce)' : tone === 'pe' ? 'var(--pe)' : tone === 'warn' ? 'var(--warn)' : 'var(--text)'
  return (
    <div className="card p-3 min-w-[120px]">
      <div className="text-xs text-[var(--muted)]">{label}</div>
      <div className="text-xl font-semibold mono mt-1" style={{ color }}>
        {value}
      </div>
      {hint && <div className="text-xs text-[var(--muted)] mt-1">{hint}</div>}
    </div>
  )
}

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' }) {
  const styles: Record<string, { bg: string; fg: string }> = {
    ce: { bg: 'var(--ce-soft)', fg: 'var(--ce)' },
    pe: { bg: 'var(--pe-soft)', fg: 'var(--pe)' },
    warn: { bg: 'var(--warn-soft)', fg: 'var(--warn)' },
    accent: { bg: 'rgba(96,165,250,0.14)', fg: 'var(--accent)' },
    neutral: { bg: 'var(--surface-2)', fg: 'var(--text-2)' },
  }
  const s = styles[tone]
  return (
    <span className="inline-flex items-center rounded-md px-2 py-0.5 text-xs font-semibold" style={{ background: s.bg, color: s.fg }}>
      {children}
    </span>
  )
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-[var(--text-2)] text-sm">
      <span className="inline-block h-4 w-4 rounded-full border-2 border-[var(--border)] border-t-[var(--accent)] animate-spin" />
      {label ?? 'Loading…'}
    </div>
  )
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error)
  return <div className="rounded-md border border-[var(--pe)] bg-[var(--pe-soft)] text-[var(--pe)] px-3 py-2 text-sm">{msg}</div>
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-[var(--text-2)]">
      {label}
      {children}
    </label>
  )
}

export function sideTone(side: string | undefined): 'ce' | 'pe' | 'neutral' {
  return side === 'CE' ? 'ce' : side === 'PE' ? 'pe' : 'neutral'
}

export function pnlTone(v: number | null | undefined): 'ce' | 'pe' | 'neutral' {
  if (v == null) return 'neutral'
  return v > 0 ? 'ce' : v < 0 ? 'pe' : 'neutral'
}
