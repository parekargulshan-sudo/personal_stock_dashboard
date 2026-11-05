import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, fmt } from './api'
import { Badge } from './components/ui'
import LivePage from './pages/LivePage'
import BacktestPage from './pages/BacktestPage'
import WhatIfPage from './pages/WhatIfPage'
import WatchlistPage from './pages/WatchlistPage'
import SettingsPage from './pages/SettingsPage'
import PaperPage from './pages/PaperPage'
import AlertBell from './components/AlertBell'
import StocksPage from './pages/StocksPage'

export type Tab = 'live' | 'backtest' | 'whatif' | 'watchlist' | 'stocks' | 'paper' | 'settings'
export interface WhatIfPrefill {
  symbol: string
  at: string
  side?: 'CE' | 'PE' | null
}

const TABS: { id: Tab; label: string }[] = [
  { id: 'live', label: 'Live Signal' },
  { id: 'watchlist', label: 'Watchlist' },
  { id: 'stocks', label: 'Stocks' },
  { id: 'backtest', label: 'Backtest' },
  { id: 'whatif', label: 'What-If' },
  { id: 'paper', label: 'Paper Trading' },
  { id: 'settings', label: 'Settings' },
]

export default function App() {
  const [tab, setTab] = useState<Tab>('live')
  const [prefill, setPrefill] = useState<WhatIfPrefill | null>(null)
  const [stockSymbol, setStockSymbol] = useState<string | null>(null)
  const status = useQuery({ queryKey: ['status'], queryFn: api.status, refetchInterval: 30_000 })

  const openWhatIf = (p: WhatIfPrefill) => {
    setPrefill(p)
    setTab('whatif')
  }
  const openStock = (symbol: string) => {
    setStockSymbol(symbol)
    setTab('stocks')
  }

  return (
    <div className="min-h-full flex flex-col">
      <header className="border-b border-[var(--border)] bg-[var(--surface)]">
        <div className="max-w-[1500px] mx-auto px-4 py-3 flex items-center gap-6">
          <div>
            <div className="font-semibold text-base">Options Strategy Dashboard</div>
            <div className="text-xs text-[var(--muted)]">Intraday options on indices · daily swing / positional tips on stocks</div>
          </div>
          <nav className="flex gap-1 ml-4">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`px-3 py-1.5 rounded-md text-sm ${tab === t.id ? 'bg-[var(--surface-2)] text-white font-semibold' : 'text-[var(--text-2)] hover:text-white'}`}
              >
                {t.label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2 text-xs text-[var(--text-2)]">
            {status.data ? (
              <>
                <Badge tone={status.data.market_open ? 'ce' : 'neutral'}>{status.data.market_open ? 'MARKET OPEN' : 'MARKET CLOSED'}</Badge>
                <span title={status.data.provider?.note ?? status.data.provider?.error ?? ''}>
                  <Badge tone={status.data.provider?.provider === 'groww' && !status.data.provider?.fallback ? 'accent' : 'warn'}>
                    data: {status.data.provider?.provider?.toUpperCase()}
                    {status.data.provider?.fallback ? ' → YAHOO (Groww refused data)' : ''}
                  </Badge>
                </span>
                <span>NIFTY lot {status.data.nifty_lot_size ?? '?'}</span>
                <span className="mono">{fmt.dateTime(status.data.server_time)}</span>
              </>
            ) : (
              <span>connecting…</span>
            )}
            <AlertBell />
          </div>
        </div>
      </header>
      <main className="flex-1 max-w-[1500px] w-full mx-auto px-4 py-4">
        {tab === 'live' && <LivePage onWhatIf={openWhatIf} />}
        {tab === 'watchlist' && <WatchlistPage onWhatIf={openWhatIf} onStock={openStock} />}
        {tab === 'stocks' && <StocksPage initialSymbol={stockSymbol} />}
        {tab === 'backtest' && <BacktestPage onWhatIf={openWhatIf} />}
        {tab === 'whatif' && <WhatIfPage prefill={prefill} />}
        {tab === 'paper' && <PaperPage onWhatIf={openWhatIf} />}
        {tab === 'settings' && <SettingsPage />}
      </main>
    </div>
  )
}
