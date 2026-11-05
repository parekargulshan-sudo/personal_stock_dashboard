import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fmt, type Alert } from '../api'
import { Badge } from './ui'

const LS_LAST = 'alerts.lastSeenId'
const LS_SOUND = 'alerts.sound'
const LS_BROWSER = 'alerts.browser'

function lsGet(key: string, fallback: string) {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}
function lsSet(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* ignore */
  }
}

/** Short two-tone chime via the Web Audio API, so no audio asset is needed. */
function chime(kind: string) {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext
    const ctx = new Ctx()
    const notes = kind === 'paper_close' ? [660, 440] : [880, 1175, 880]
    notes.forEach((freq, i) => {
      const o = ctx.createOscillator()
      const g = ctx.createGain()
      o.type = 'sine'
      o.frequency.value = freq
      g.gain.value = 0.0001
      o.connect(g)
      g.connect(ctx.destination)
      const t = ctx.currentTime + i * 0.18
      o.start(t)
      g.gain.exponentialRampToValueAtTime(0.25, t + 0.02)
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.16)
      o.stop(t + 0.18)
    })
    setTimeout(() => ctx.close(), 1500)
  } catch {
    /* audio not available */
  }
}

function kindTone(kind: string, side: string | null): 'ce' | 'pe' | 'warn' | 'neutral' | 'accent' {
  if (kind === 'paper_close') return 'accent'
  if (kind === 'test') return 'warn'
  return side === 'CE' ? 'ce' : side === 'PE' ? 'pe' : 'neutral'
}

function kindLabel(kind: string) {
  return { signal: 'SIGNAL', paper_open: 'PAPER OPEN', paper_fill: 'PAPER FILL', paper_close: 'PAPER CLOSE', test: 'TEST' }[kind] ?? kind.toUpperCase()
}

export default function AlertBell() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [toasts, setToasts] = useState<Alert[]>([])
  const [sound, setSound] = useState(lsGet(LS_SOUND, '1') === '1')
  const [browser, setBrowser] = useState(lsGet(LS_BROWSER, '1') === '1')
  const [perm, setPerm] = useState<NotificationPermission | 'unsupported'>(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)
  const lastSeen = useRef<number>(Number(lsGet(LS_LAST, '0')) || 0)
  const primed = useRef(false)

  const q = useQuery({ queryKey: ['alerts'], queryFn: () => api.alerts(0, 40), refetchInterval: 15_000 })
  const save = useMutation({ mutationFn: api.saveAlertSettings, onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }) })
  const test = useMutation({ mutationFn: api.alertTest, onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }) })
  const clear = useMutation({ mutationFn: api.alertsClear, onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }) })

  const items = q.data?.items ?? []
  const settings = q.data?.settings
  const unread = items.filter((a) => a.id > lastSeen.current).length

  // fire sound / browser notification / in-page toast for alerts that arrived after the page was loaded
  useEffect(() => {
    if (!items.length) return
    const maxId = Math.max(...items.map((a) => a.id))
    if (!primed.current) {
      // first load: do not replay history, just remember where we are (unless the user never saw them)
      primed.current = true
      if (!lastSeen.current) {
        lastSeen.current = maxId
        lsSet(LS_LAST, String(maxId))
      }
      return
    }
    const fresh = items.filter((a) => a.id > lastSeen.current && !toasts.some((t) => t.id === a.id)).slice(0, 5)
    if (!fresh.length) return
    setToasts((cur) => [...fresh.reverse(), ...cur].slice(0, 5))
    const ids = fresh.map((a) => a.id)
    setTimeout(() => setToasts((cur) => cur.filter((t) => !ids.includes(t.id))), 30_000)
    if (sound) chime(fresh[0].kind)
    if (browser && perm === 'granted') {
      for (const a of fresh) {
        try {
          const n = new Notification(a.title, { body: a.body, tag: `alert-${a.id}`, requireInteraction: a.kind === 'signal' })
          n.onclick = () => (window.focus(), n.close())
        } catch {
          /* ignore */
        }
      }
    }
    if (fresh.some((a) => a.kind.startsWith('paper'))) qc.invalidateQueries({ queryKey: ['paper'] })
    if (fresh.some((a) => a.kind === 'signal')) {
      qc.invalidateQueries({ queryKey: ['watchlist'] })
      qc.invalidateQueries({ queryKey: ['signals'] })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items])

  // flash the tab title while there are unread alerts
  useEffect(() => {
    const base = 'Options Strategy Dashboard'
    if (!unread) {
      document.title = base
      return
    }
    let on = false
    const id = setInterval(() => {
      on = !on
      document.title = on ? `(${unread}) ${items.find((a) => a.id > lastSeen.current)?.title ?? 'alert'}` : base
    }, 1200)
    return () => {
      clearInterval(id)
      document.title = base
    }
  }, [unread, items])

  const markSeen = () => {
    if (!items.length) return
    const maxId = Math.max(...items.map((a) => a.id))
    lastSeen.current = maxId
    lsSet(LS_LAST, String(maxId))
    qc.setQueryData(['alerts'], q.data) // re-render with the new ref value
  }

  const toggleBrowser = async () => {
    if (perm === 'unsupported') return
    if (!browser) {
      let p = perm
      if (p !== 'granted') {
        p = await Notification.requestPermission()
        setPerm(p)
      }
      if (p !== 'granted') return
      setBrowser(true)
      lsSet(LS_BROWSER, '1')
    } else {
      setBrowser(false)
      lsSet(LS_BROWSER, '0')
    }
  }

  return (
    <div className="relative">
      <button
        className="relative btn-ghost px-2 py-1 text-base leading-none"
        title="Alerts"
        onClick={() => {
          setOpen(!open)
          if (!open) markSeen()
        }}
      >
        🔔
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 min-w-[16px] h-4 rounded-full bg-[var(--pe)] text-white text-[10px] font-bold flex items-center justify-center px-1">
            {unread}
          </span>
        )}
      </button>

      {/* in-page toasts */}
      <div className={`fixed top-16 right-4 z-40 space-y-2 w-[340px] pointer-events-none ${open ? 'hidden' : ''}`}>
        {toasts.map((a) => (
          <div key={a.id} className="card p-3 shadow-lg pointer-events-auto border-l-4" style={{ borderLeftColor: a.side === 'PE' ? 'var(--pe)' : 'var(--ce)' }}>
            <div className="flex items-start justify-between gap-2">
              <div className="font-semibold text-sm">{a.title}</div>
              <button className="text-[var(--muted)] text-xs" onClick={() => setToasts((c) => c.filter((t) => t.id !== a.id))}>
                ✕
              </button>
            </div>
            <div className="text-xs text-[var(--text-2)] whitespace-pre-line mt-1">{a.body}</div>
            <div className="text-[10px] text-[var(--muted)] mt-1">{fmt.dateTime(a.time)}</div>
          </div>
        ))}
      </div>

      {open && (
        <div className="absolute right-0 mt-2 w-[420px] card p-3 z-50 shadow-xl">
          <div className="flex items-center justify-between mb-2">
            <div className="text-sm font-semibold">Alerts</div>
            <div className="flex gap-1">
              <button className="btn-ghost text-[11px] py-0.5" onClick={() => test.mutate()} disabled={test.isPending}>
                {test.isPending ? 'sending…' : 'Send test'}
              </button>
              <button className="btn-ghost text-[11px] py-0.5" onClick={() => clear.mutate()}>
                clear
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs mb-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={browser && perm === 'granted'} onChange={toggleBrowser} disabled={perm === 'unsupported' || perm === 'denied'} />
              Browser notification
              {perm === 'denied' && <span className="text-[var(--warn)]">(blocked in browser)</span>}
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={sound} onChange={(e) => (setSound(e.target.checked), lsSet(LS_SOUND, e.target.checked ? '1' : '0'))} />
              Sound
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={!!settings?.desktop} onChange={(e) => save.mutate({ desktop: e.target.checked })} />
              Windows toast (from server)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={!!settings?.signals} onChange={(e) => save.mutate({ signals: e.target.checked })} />
              New signals
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={!!settings?.paper} onChange={(e) => save.mutate({ paper: e.target.checked })} />
              Paper trade events
            </label>
            <label className="flex items-center gap-2">
              only
              <input
                className="input py-0.5 text-xs flex-1"
                placeholder="all symbols (e.g. NIFTY,BANKNIFTY)"
                defaultValue={settings?.symbols ?? ''}
                onBlur={(e) => e.target.value !== (settings?.symbols ?? '') && save.mutate({ symbols: e.target.value.toUpperCase() })}
              />
            </label>
          </div>

          <div className="max-h-[360px] overflow-auto space-y-1">
            {items.length === 0 && <div className="text-xs text-[var(--muted)]">No alerts yet. They appear here when a watchlist signal fires or a paper trade opens, fills or closes.</div>}
            {items.map((a) => (
              <div key={a.id} className="rounded-md px-2 py-1.5 bg-[var(--surface-2)]">
                <div className="flex items-center gap-2">
                  <Badge tone={kindTone(a.kind, a.side)}>{kindLabel(a.kind)}</Badge>
                  <span className="text-xs font-semibold">{a.title}</span>
                  <span className="ml-auto text-[10px] mono text-[var(--muted)]">{fmt.dateTime(a.time)}</span>
                </div>
                <div className="text-[11px] text-[var(--text-2)] whitespace-pre-line mt-0.5">{a.body}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
