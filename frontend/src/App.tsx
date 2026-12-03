import { useRef, useState } from 'react'
import type { Person } from './api'
import { api } from './api'
import { StampFilter } from './components/Stamp'
import { go, useDebounced, useEventStream, useJson, useRoute } from './hooks'
import { DashboardPage } from './pages/DashboardPage'
import { InvoicesPage } from './pages/InvoicesPage'
import { PolicyPage } from './pages/PolicyPage'
import { RunPage } from './pages/RunPage'

const ACTOR_KEY = 'papertrail.actor'

function savedActor() {
  try { return localStorage.getItem(ACTOR_KEY) || 'Meera' } catch { return 'Meera' }
}

export default function App() {
  const [actor, setActorState] = useState(savedActor)
  const setActor = (name: string) => {
    setActorState(name)
    try { localStorage.setItem(ACTOR_KEY, name) } catch { /* private mode: keep it for this tab only */ }
  }
  const route = useRoute()
  const health = useJson(() => api.health(), [])
  const refresh = useDebounced(health.reload, 500)
  useEventStream('/api/stream', ev => { if (ev.stage === 'system') refresh() })
  const page = route[0] ?? ''
  const runId = page === 'runs' && route[1] ? Number(route[1]) : null

  return (
    <div className="min-h-screen">
      <StampFilter />
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:bg-paper focus:px-3 focus:py-2">Skip to content</a>
      <TopBar page={page} reader={health.data?.reader} providers={health.data?.providers ?? []} version={health.data?.policy_version}
        offline={!!health.error} people={health.data?.people ?? []} actor={actor} onActor={setActor} />
      <main id="main" className="mx-auto max-w-[1440px] px-5 py-6 lg:px-8">
        {runId ? <RunPage key={runId} id={runId} actor={actor} />
          : page === 'dashboard' ? <DashboardPage />
          : page === 'policy' ? <PolicyPage />
          : <InvoicesPage />}
      </main>
    </div>
  )
}

interface TopBarProps {
  page: string; reader?: string; providers: string[]; version?: string; offline: boolean
  people: Person[]; actor: string; onActor: (name: string) => void
}

function TopBar({ page, reader, providers, version, offline, people, actor, onActor }: TopBarProps) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const upload = async (list: FileList | null) => {
    const files = [...(list ?? [])]
    if (!files.length) return
    setBusy(true)
    try {
      const created = await api.upload(files)
      go(created.length === 1 ? `/runs/${created[0].id}` : '/')
    } catch (e) {
      alert(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }
  const nav = [['', 'Invoices'], ['dashboard', 'Dashboard'], ['policy', 'Policy']] as const
  const names = providers.map(p => p.split('/')[0] === 'anthropic' ? 'Claude' : 'Gemini')
  const ai = reader === 'llm'
  const readerLabel = offline ? 'Server not reachable'
    : ai ? `AI reader: ${names[0] ?? 'on'}`
    : reader === 'oracle' ? 'Test mode: ground truth' : 'Built-in reader (no AI key)'
  const readerHint = offline ? 'The page cannot reach the server. Start it with: make serve'
    : ai ? `${names[0]} reads each invoice${names[1] ? `, with ${names[1]} as the backup` : ''}. Every value it returns is still checked against the page.`
    : reader === 'oracle' ? 'Values come from the ground-truth files. For tests only.'
    : 'No AI key is set, so layout rules and OCR read each invoice. Add ANTHROPIC_API_KEY or GEMINI_API_KEY to .env and restart to use the AI reader.'
  const dot = offline ? 'bg-hold' : ai ? 'bg-[#7fe39a]' : 'bg-white/55'
  return (
    <header className="sticky top-0 z-30 bg-ledger text-white">
      <div className="mx-auto flex min-h-[58px] max-w-[1440px] flex-wrap items-center gap-x-6 px-5 lg:px-8">
        <a href="#/" className="flex items-center gap-2 text-[18px] font-bold tracking-tight">
          <svg viewBox="0 0 32 32" className="size-6" aria-hidden><rect x="3" y="3" width="26" height="26" rx="5" fill="#fff" /><path d="M9 17l5 5 9-11" fill="none" stroke="#4338A8" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
          PaperTrail
        </a>
        <nav aria-label="Main" className="order-3 -mx-3 flex h-[44px] w-full items-stretch gap-1 overflow-x-auto text-[14px] md:order-none md:mx-0 md:h-[58px] md:w-auto">
          {nav.map(([key, label]) => {
            const active = page === key || (key === '' && page === 'runs')
            return (
              <a key={key} href={`#/${key}`} aria-current={active ? 'page' : undefined}
                className={`flex items-center border-b-[3px] px-3 ${active ? 'border-white font-semibold' : 'border-transparent text-white/80 hover:text-white'}`}>
                {label}
              </a>
            )
          })}
        </nav>
        <div className="ml-auto flex h-[58px] items-center gap-4 text-[13px]">
          <span title={readerHint} aria-label={`${readerLabel}. ${readerHint}`}
            className={`hidden cursor-help items-center gap-2 rounded-full px-3 py-1 md:inline-flex ${offline ? 'bg-hold/20 font-semibold text-white' : 'bg-white/10 text-white/90'}`}>
            <span aria-hidden className={`size-2 rounded-full ${dot} ${ai ? 'shadow-[0_0_0_3px_rgba(127,227,154,0.25)]' : ''}`} />
            {readerLabel}
          </span>
          {version && <a href="#/policy" className="hidden rounded-full border border-white/25 px-3 py-[3px] text-white/85 hover:border-white/60 hover:text-white lg:inline">Policy {version}</a>}
          <input ref={input} type="file" accept="application/pdf,.pdf" multiple className="sr-only" onChange={e => upload(e.target.files)} />
          <button type="button" onClick={() => input.current?.click()} disabled={busy}
            className="rounded-[4px] bg-white px-3.5 py-1.5 text-[14px] font-semibold text-ledger-dark hover:bg-violet-soft disabled:opacity-60">
            {busy ? 'Uploading…' : 'Upload invoices'}
          </button>
          <label className="relative hidden items-center sm:flex" title="Demo users, no login: switch to see who may act on what">
            <span className="sr-only">Acting as</span>
            <span aria-hidden className="pointer-events-none absolute left-1 grid size-7 place-items-center rounded-full bg-white text-[12px] font-bold text-ledger-dark">{actor[0]}</span>
            <select value={actor} onChange={e => onActor(e.target.value)}
              className="cursor-pointer appearance-none rounded-full border border-white/25 bg-white/10 py-1 pr-7 pl-10 text-[13px] text-white hover:border-white/60">
              {(people.length ? people : [{ name: actor, title: '', roles: [] }]).map(p => (
                <option key={p.name} value={p.name} className="text-ink">{p.name}{p.title ? `, ${p.title}` : ''}</option>
              ))}
            </select>
            <svg aria-hidden viewBox="0 0 10 6" className="pointer-events-none absolute right-2.5 size-2.5"><path d="M1 1l4 4 4-4" stroke="#fff" strokeWidth="1.6" fill="none" /></svg>
          </label>
        </div>
      </div>
    </header>
  )
}
