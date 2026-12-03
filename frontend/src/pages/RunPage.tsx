import { useCallback, useMemo, useRef, useState } from 'react'
import type { RunDetail, RunEvent } from '../api'
import { api } from '../api'
import { DecisionPanel } from '../components/DecisionPanel'
import { DocumentView } from '../components/DocumentView'
import { RoutingSlip, type StageView } from '../components/RoutingSlip'
import { RunTabs } from '../components/RunTabs'
import { inr } from '../format'
import { useDebounced, useEventStream, useJson } from '../hooks'

const STAGE_KEYS = ['intake', 'read', 'understand', 'validate', 'match', 'risk', 'decide', 'act']
const TITLES: Record<string, string> = {
  intake: 'Intake', read: 'Read', understand: 'Understand', validate: 'Validate', match: 'Match',
  risk: 'Risk & duplicates', decide: 'Decide', act: 'Act',
}
// Where each finding lives on the page, so the document shows *why* without a click.
const FOCUS: Record<string, string[]> = {
  'RSK-01': ['bank_account_number', 'bank_ifsc'], 'DUP-02': ['invoice_number'], 'DUP-03': ['total'],
  'VEN-01': ['vendor_gstin'], 'VEN-02': ['vendor_gstin'], 'VEN-03': ['vendor_gstin'], 'DOC-01': ['invoice_number'],
  'DOC-04': ['total', 'subtotal'], 'TAX-01': ['cgst', 'sgst', 'igst'], 'TAX-03': ['cgst', 'sgst', 'igst'],
  'PO-03': ['line:*'], 'PO-04': ['line:*'], 'PO-05': ['line:*'], 'GRN-01': ['line:*'], 'SVC-02': ['line:*'],
}
const VERBS: Record<string, string> = { 'confirm-po': 'confirmed', approve: 'approved', reject: 'rejected', 'request-info': 'asked the vendor for information' }

/** 'Meera: confirm-po PO-2026-1077' -> 'Meera confirmed PO-2026-1077' */
function humanLine(s: string) {
  const m = s.match(/^(.*?): (confirm-po|approve|reject|request-info)(?: (PO-\S+))?(?: - “(.*)”)?$/)
  if (!m) return s
  return `${m[1]} ${VERBS[m[2]]}${m[3] ? ` ${m[3]}` : ''}${m[4] ? `: “${m[4]}”` : ''}`
}

const PACE_MS = 280 // live runs: reveal stage completions at a readable pace (real durations are shown per stage)

const blank = (): Record<string, StageView> =>
  Object.fromEntries(STAGE_KEYS.map(k => [k, { key: k, title: TITLES[k], status: 'pending', summary: '', ms: null, checks: [], progress: [] }]))

export function RunPage({ id, actor }: { id: number; actor: string }) {
  const { data: detail, error, reload } = useJson<RunDetail>(() => api.run(id), [id])
  const [stages, setStages] = useState<Record<string, StageView>>(blank)
  const [humanNotes, setHumanNotes] = useState<string[]>([])
  const [live, setLive] = useState(false)        // a stage event arrived live in this session
  const [landed, setLanded] = useState(false)    // the decision arrived live: animate the stamp once
  const [hover, setHover] = useState<string | null>(null)
  const queue = useRef<RunEvent[]>([])
  const pumping = useRef(false)
  const fresh = useRef(false)   // the run started moments ago: play its history at live pace
  const reloadSoon = useDebounced(reload, 150)


  const apply = useCallback((ev: RunEvent) => {
    if (ev.stage === 'human') {
      setHumanNotes(n => [...n, humanLine(ev.summary)])
      return
    }
    if (ev.stage === 'run' && ev.type === 'started') { setStages(blank()); return }
    if (!STAGE_KEYS.includes(ev.stage)) return
    setStages(prev => {
      const s = { ...prev[ev.stage] }
      if (ev.type === 'started') Object.assign(s, { status: 'running', summary: '', checks: [], progress: [], ms: null })
      else if (ev.type === 'progress') s.progress = [...s.progress, ev.summary]
      else if (['completed', 'skipped', 'failed'].includes(ev.type)) {
        Object.assign(s, { status: ev.status ?? 'pass', summary: ev.summary, ms: ev.payload?.ms ?? null, checks: ev.payload?.checks ?? [] })
      }
      return { ...prev, [ev.stage]: s }
    })
    if (!ev.replay && ev.type === 'completed' && ['read', 'decide', 'act'].includes(ev.stage)) {
      if (ev.stage === 'decide') setLanded(true)
      reloadSoon()
    }
  }, [reloadSoon])

  const pump = useCallback(() => {
    if (pumping.current) return
    pumping.current = true
    const step = () => {
      const ev = queue.current.shift()
      if (!ev) { pumping.current = false; return }
      apply(ev)
      const isCompletion = ['completed', 'skipped', 'failed'].includes(ev.type) && STAGE_KEYS.includes(ev.stage)
      window.setTimeout(step, isCompletion ? PACE_MS : 0)
    }
    step()
  }, [apply])

  const onEvent = useCallback((ev: RunEvent) => {
    // Digital invoices finish in ~100 ms, often before this page has connected. If the run began in the last
    // few seconds, its (real) events are revealed at a readable pace instead of all at once.
    if (ev.replay && ev.stage === 'run' && ev.type === 'started' && ev.ts) {
      fresh.current = Date.now() - Date.parse(ev.ts) < 10_000
    }
    if (ev.replay && fresh.current) ev = { ...ev, replay: false }
    if (ev.replay) { apply(ev); return }
    setLive(true)
    queue.current.push(ev)
    pump()
  }, [apply, pump])

  useEventStream(`/api/runs/${id}/stream`, onEvent)

  const run = detail?.run
  const working = !!run && (run.status === 'queued' || run.status === 'running' || (live && !detail?.decision))
  const reading = working && stages.read.status !== 'pass' && stages.read.status !== 'warn'

  const focus = useMemo(() => {
    const keys = new Set<string>()
    const code = detail?.decision?.primary_code
    if (code && FOCUS[code]) FOCUS[code].forEach(k => keys.add(k))
    return keys
  }, [detail?.decision?.primary_code])

  if (error) return <p className="panel px-5 py-4 text-reject-ink" role="alert">Couldn't load run #{id}: {error}</p>
  if (!detail || !run) return <p className="flex items-center gap-2 text-ink-2"><span className="spinner" /> Loading run #{id}…</p>

  // While a run is being revealed live, show each result only once its stage has reported.
  const revealed = (k: string) => !live || ['pass', 'warn', 'fail', 'skip'].includes(stages[k].status)
  const orderedStages = STAGE_KEYS.map(k => stages[k])
  const anyStage = orderedStages.some(s => s.status !== 'pending')
  const shown = anyStage ? orderedStages : detail.stages.map(s => ({ ...s, status: s.status ?? 'pending', progress: [] } as StageView))

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div className="min-w-0">
          <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[13px] text-ink-2">
            <a href="#/" className="underline decoration-rule underline-offset-4 hover:text-ink">Invoices</a>
            <span aria-hidden className="text-ink-3">/</span>
            <span>Run {run.id}{run.is_seed ? ', from history' : ''}</span>
          </nav>
          <h1 className="mt-1 text-[26px] leading-tight font-semibold break-all">{run.file}</h1>
          <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-[13.5px]">
            {run.vendor && <div className="flex gap-1.5"><dt className="text-ink-3">Vendor</dt><dd className="font-medium">{run.vendor}</dd></div>}
            {run.invoice_number && <div className="flex gap-1.5"><dt className="text-ink-3">Invoice</dt><dd className="font-medium tabular-nums">{run.invoice_number}</dd></div>}
            {run.total && <div className="flex gap-1.5"><dt className="text-ink-3">Total</dt><dd className="font-semibold tabular-nums">{inr(run.total)}</dd></div>}
          </dl>
        </div>
        {detail.demo && (
          <p className="max-w-md rounded-[6px] border border-violet/20 bg-violet-soft/70 px-3.5 py-2.5 text-[13.5px] leading-snug text-ink-2">
            <span className="font-semibold text-violet-dark">Demo scenario</span><br />{detail.demo.scenario}
          </p>
        )}
      </header>

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1.08fr)_minmax(0,1fr)]">
        <div className="lg:sticky lg:top-[76px]">
          <DocumentView runId={run.id} extraction={revealed('read') ? detail.extraction : null} active={revealed('decide') ? focus : new Set()}
            hover={hover} onHover={setHover} reading={reading || (live && !revealed('read'))}
            stamp={revealed('decide') && detail.decision ? { decision: detail.decision.decision, animate: landed } : null}
            skipped={shown.find(s => s.key === 'read')?.status === 'skip'} />
        </div>
        <div className="space-y-5">
          <DecisionPanel runId={run.id} decision={revealed('decide') ? detail.decision : null}
            actions={revealed('act') ? detail.available_actions : []} working={working || !revealed('decide')}
            animate={landed} actor={actor} whoCanAct={detail.who_can_act} onDone={reload} />
          <RoutingSlip stages={shown} humanNotes={humanNotes} totalMs={run.duration_ms} />
          <RunTabs detail={detail} hover={hover} onHover={setHover} />
        </div>
      </div>
    </div>
  )
}
