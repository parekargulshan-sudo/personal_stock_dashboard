import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import { Badge, Card, ErrorBox, Field, Spinner } from '../components/ui'

const ENUMS: Record<string, string[]> = {
  strategy: ['pullback', 'confluence'],
  hold_mode: ['intraday', 'two_day'],
  trail_mode: ['none', 'breakeven', 'supertrend'],
  moneyness: ['ATM', 'ITM1', 'OTM1', 'ITM2'],
  fill: ['next_open', 'close'],
}

const FIELD_HELP: Record<string, string> = {
  strategy: 'pullback = trend + pullback-to-value + reclaim candle (higher win rate). confluence = Supertrend/VWAP/CPR breakout score (fewer, bigger winners).',
  scale_out: 'Book scale_out_fraction of the position at scale_out_r and move the stop to breakeven for the rest. Needs >= 2 lots.',
  pb_min_bars_beyond_vwap: 'Pullback mode: price must have closed on the right side of VWAP for this many consecutive bars.',
  pb_min_adx: 'Pullback mode: ADX(14) must exceed this (trend strength).',
  pb_lookback: 'Pullback mode: bars to look back for the pullback low/high (also the stop).',
  pb_max_ext_atr: 'Pullback mode: skip entries further than this many ATR from EMA21.',
  pb_entry_start: 'Pullback mode entry window start.',
  pb_entry_end: 'Pullback mode entry window end.',
  min_score: 'Confluence score (0-100) required to fire a signal. Higher = fewer, cleaner trades.',
  target_rr: 'Target as a multiple of the risk (entry to stop).',
  sl_atr_mult: 'Stop distance in ATR(14) multiples; the Supertrend line is used instead when it is closer.',
  min_risk_atr: 'Never let the stop be tighter than this many ATR (avoids noise stops).',
  max_risk_atr: 'Never let the stop be wider than this many ATR.',
  trail_mode: 'none | breakeven (move stop to entry after breakeven_at_r) | supertrend (trail with the ST line after breakeven).',
  hold_mode: 'intraday (square off at exit_time) or two_day (carry overnight if in profit >= overnight_min_r and trend intact).',
  cpr_narrow_pct: 'CPR width (% of pivot) below which the day is treated as a trend day.',
  cpr_wide_pct: 'CPR width above which the day is treated as a range day (option buying blocked when block_wide_cpr is on).',
  entry_start: 'No new entries before this time (skips the opening noise).',
  entry_end: 'No new entries after this time.',
  exit_time: 'Intraday square-off time.',
  moneyness: 'ATM | ITM1 | OTM1 | ITM2 strike selection.',
  fill: 'next_open (realistic) or close (signal bar close) for backtest fills.',
  require_full_candle_beyond_vwap: 'Require the whole candle (low for CE / high for PE) to be beyond VWAP, not just the close.',
}

export default function SettingsPage() {
  const qc = useQueryClient()
  const strategy = useQuery({ queryKey: ['strategy-settings'], queryFn: api.strategySettings })
  const provider = useQuery({ queryKey: ['provider-settings'], queryFn: api.providerSettings })
  const [form, setForm] = useState<Record<string, any>>({})
  const [prov, setProv] = useState<Record<string, string>>({ data_provider: 'yahoo', groww_access_token: '', groww_api_key: '', groww_api_secret: '', groww_totp_token: '', groww_totp_secret: '' })

  useEffect(() => {
    if (strategy.data) setForm(strategy.data.config)
  }, [strategy.data])
  useEffect(() => {
    if (provider.data) setProv((p) => ({ ...p, data_provider: provider.data.data_provider }))
  }, [provider.data])

  const save = useMutation({ mutationFn: () => api.saveStrategySettings(form), onSuccess: () => qc.invalidateQueries({ queryKey: ['strategy-settings'] }) })
  const reset = useMutation({ mutationFn: api.resetStrategySettings, onSuccess: () => qc.invalidateQueries({ queryKey: ['strategy-settings'] }) })
  const saveProv = useMutation({
    mutationFn: () => api.saveProviderSettings(Object.fromEntries(Object.entries(prov).filter(([k, v]) => k === 'data_provider' || v))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['provider-settings'] })
      qc.invalidateQueries({ queryKey: ['status'] })
    },
  })

  const weights = form.weights ?? {}
  const scalar = Object.entries(form).filter(([k]) => k !== 'weights')

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      <Card
        title="Data provider"
        right={provider.data && <Badge tone={provider.data.status?.connected ? 'ce' : 'pe'}>{provider.data.status?.provider} {provider.data.status?.connected ? 'connected' : 'error'}</Badge>}
      >
        {provider.data?.status?.error && <ErrorBox error={provider.data.status.error} />}
        {provider.data?.status?.note && <div className="text-xs text-[var(--muted)] mb-2">{provider.data.status.note}</div>}
        <div className="grid grid-cols-1 gap-3">
          <Field label="Provider">
            <select className="input" value={prov.data_provider} onChange={(e) => setProv({ ...prov, data_provider: e.target.value })}>
              <option value="yahoo">Yahoo Finance (free, delayed, 60-day 5-min history)</option>
              <option value="groww">Groww Trade API (needs subscription + token)</option>
            </select>
          </Field>
          <div className="text-xs text-[var(--text-2)]">
            Groww credentials: fill ONE of the three. Stored locally in <code>backend/.env</code>.
            {provider.data && (
              <span className="ml-2">
                token {provider.data.has_access_token ? '✓' : '–'} · key/secret {provider.data.has_api_key ? '✓' : '–'} · TOTP {provider.data.has_totp ? '✓' : '–'}
              </span>
            )}
          </div>
          <Field label="Access token (expires daily)">
            <input className="input" type="password" value={prov.groww_access_token} onChange={(e) => setProv({ ...prov, groww_access_token: e.target.value })} placeholder="leave blank to keep" />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="API key">
              <input className="input" type="password" value={prov.groww_api_key} onChange={(e) => setProv({ ...prov, groww_api_key: e.target.value })} />
            </Field>
            <Field label="API secret">
              <input className="input" type="password" value={prov.groww_api_secret} onChange={(e) => setProv({ ...prov, groww_api_secret: e.target.value })} />
            </Field>
            <Field label="TOTP token">
              <input className="input" type="password" value={prov.groww_totp_token} onChange={(e) => setProv({ ...prov, groww_totp_token: e.target.value })} />
            </Field>
            <Field label="TOTP secret">
              <input className="input" type="password" value={prov.groww_totp_secret} onChange={(e) => setProv({ ...prov, groww_totp_secret: e.target.value })} />
            </Field>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn" onClick={() => saveProv.mutate()} disabled={saveProv.isPending}>
              Save &amp; reconnect
            </button>
            {saveProv.isPending && <Spinner />}
            {saveProv.isSuccess && <span className="text-xs text-[var(--ce)]">saved</span>}
            {saveProv.error && <ErrorBox error={saveProv.error} />}
          </div>
        </div>
      </Card>

      <Card
        title="Strategy parameters"
        right={
          <div className="flex gap-2">
            <button className="btn-ghost text-xs" onClick={() => reset.mutate()}>
              Reset to defaults
            </button>
            <button className="btn text-xs" onClick={() => save.mutate()} disabled={save.isPending}>
              Save
            </button>
          </div>
        }
      >
        {strategy.isLoading && <Spinner />}
        {save.error && <ErrorBox error={save.error} />}
        {save.isSuccess && <div className="text-xs text-[var(--ce)] mb-2">Saved. Live signals, scanner, backtests and what-if now use these values.</div>}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          {scalar.map(([k, v]) => (
            <Field key={k} label={k}>
              {ENUMS[k] ? (
                <select className="input" value={String(v)} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                  {ENUMS[k].map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
              ) : typeof v === 'boolean' ? (
                <select className="input" value={String(v)} onChange={(e) => setForm({ ...form, [k]: e.target.value === 'true' })}>
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              ) : typeof v === 'number' ? (
                <input className="input" type="number" step="any" value={v} onChange={(e) => setForm({ ...form, [k]: Number(e.target.value) })} />
              ) : (
                <input className="input" value={String(v)} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
              )}
              {FIELD_HELP[k] && <span className="text-[10px] text-[var(--muted)] leading-tight">{FIELD_HELP[k]}</span>}
            </Field>
          ))}
        </div>
        <h3 className="text-xs font-semibold text-[var(--text-2)] uppercase tracking-wide mt-4 mb-2">Score weights</h3>
        <div className="grid grid-cols-3 md:grid-cols-4 gap-3">
          {Object.entries(weights).map(([k, v]) => (
            <Field key={k} label={k}>
              <input className="input" type="number" step="any" value={v as number} onChange={(e) => setForm({ ...form, weights: { ...weights, [k]: Number(e.target.value) } })} />
            </Field>
          ))}
        </div>
      </Card>
    </div>
  )
}
