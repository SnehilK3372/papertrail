import { useMemo, useRef, useState } from 'react'
import type { DemoItem, ReaderChoice, RunSummary } from '../api'
import { api } from '../api'
import { DecisionChip } from '../components/Stamp'
import { DECISION_TONE, initials, inr } from '../format'
import { go, useDebounced, useEventStream, useJson } from '../hooks'

type Filter = 'all' | 'waiting' | 'approved' | 'rejected'

// Plain-language names for the prepared invoices. They say what is on the page, never what the outcome should be.
const DEMO_META: Record<string, { title: string; about: string; group?: 'chairs' }> = {
  '01_happy_apex': { title: 'A clean invoice', about: 'Digital PDF that quotes its PO. Intra-state, so CGST + SGST.' },
  '02_happy_nimbus': { title: 'Laptop priced a little above the PO', about: 'Inter-state (IGST). The unit price is 0.8% over the PO price.' },
  '03_brightclean_nov': { title: 'Same amount as last month', about: 'Monthly cleaning service, billed at exactly October’s amount.' },
  '04_ergoform_a': { title: 'Chairs, delivery 1', about: 'First invoice against a PO for 100 chairs: 60 delivered.', group: 'chairs' },
  '05_ergoform_b': { title: 'Chairs, delivery 2', about: 'One bundled line: the remaining 40 chairs plus installation.', group: 'chairs' },
  '06_ergoform_c': { title: 'Chairs, delivery 3', about: '15 more chairs billed against the same PO.', group: 'chairs' },
  '07_lakshmi_scan': { title: 'Phone photo, no PO number', about: 'A skewed photo of a paper invoice. Prices include GST.' },
  '08_brightclean_oct_resend': { title: 'October’s invoice, sent again', about: 'Same service month, new invoice-number format and date.' },
  '09_apex_newbank': { title: 'New bank details', about: 'Matches its PO and receipt, but asks to be paid into a new account.' },
  '10_nimbus_no_number': { title: 'No invoice number', about: 'Everything is there except the invoice number.' },
  '11_apex_short_receipt': { title: 'Billed for more than arrived', about: 'Bills 50 units; the goods receipt records 40.' },
  '12_ergoform_quotation': { title: 'A quotation, not an invoice', about: 'The vendor sent a price quote to the invoices inbox.' },
}

export function InvoicesPage({ reader }: { reader: ReaderChoice }) {
  const runs = useJson(() => api.runs(), [])
  const demo = useJson(() => api.demo(), [])
  const refresh = useDebounced(() => { runs.reload(); demo.reload() }, 300)
  useEventStream('/api/stream', ev => {
    if ((ev.stage === 'run' && ev.type !== 'progress') || ev.stage === 'human' || ev.stage === 'system' || ev.stage === 'decide') refresh()
  })
  const [filter, setFilter] = useState<Filter>('all')

  const rows = useMemo(() => runs.data ?? [], [runs.data])
  const counts = useMemo(() => ({
    all: rows.length,
    waiting: rows.filter(r => r.decision === 'NEEDS_REVIEW' || r.decision === 'ON_HOLD').length,
    approved: rows.filter(r => r.decision === 'APPROVED').length,
    rejected: rows.filter(r => r.decision === 'REJECTED').length,
  }), [rows])
  const shown = rows.filter(r =>
    filter === 'all' ? true : filter === 'waiting' ? r.decision === 'NEEDS_REVIEW' || r.decision === 'ON_HOLD'
      : filter === 'approved' ? r.decision === 'APPROVED' : r.decision === 'REJECTED')

  return (
    <div className="space-y-6">
      <DropZone reader={reader} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1fr)_372px]">
        <section aria-label="Invoice log" className="panel overflow-hidden">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-5 py-3.5">
            <div>
              <h1 className="text-[18px] font-semibold">Invoices</h1>
              <p className="text-[13px] text-ink-2">
                {counts.waiting === 0 ? 'Nothing is waiting on a person.' : `${counts.waiting} waiting on a person.`} Newest first.
              </p>
            </div>
            <div role="group" aria-label="Filter" className="flex flex-wrap gap-0.5 rounded-full bg-desk p-[3px] text-[13px]">
              {([['all', 'All'], ['waiting', 'Waiting on a person'], ['approved', 'Approved'], ['rejected', 'Rejected']] as [Filter, string][]).map(([k, label]) => (
                <button key={k} type="button" onClick={() => setFilter(k)} aria-pressed={filter === k}
                  className={`rounded-full px-3 py-1 transition-colors ${filter === k ? 'bg-paper font-semibold text-ink shadow-[0_1px_2px_rgba(29,42,38,0.18)]' : 'text-ink-2 hover:text-ink'}`}>
                  {label} <span className={`ml-0.5 tabular-nums ${filter === k ? 'text-ink-2' : 'text-ink-3'}`}>{counts[k]}</span>
                </button>
              ))}
            </div>
          </header>
          {runs.error && <p role="alert" className="px-5 py-4 text-reject-ink">Couldn't load invoices: {runs.error}. Is the server running?</p>}
          {!runs.error && rows.length === 0 && !runs.loading && (
            <p className="px-5 py-12 text-center text-[14px] text-ink-2">No invoices yet. Drop a PDF above, or run one of the demo invoices.</p>
          )}
          {rows.length > 0 && shown.length === 0 && (
            <p className="px-5 py-12 text-center text-[14px] text-ink-2">No invoices in this view.</p>
          )}
          {shown.length > 0 && <RunTable rows={shown} />}
        </section>
        <DemoTray items={demo.data ?? []} onChange={refresh} reader={reader} />
      </div>
    </div>
  )
}

function RunTable({ rows }: { rows: RunSummary[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[13.5px]">
        <thead>
          <tr className="border-b border-rule bg-desk/40 text-left text-[12.5px] text-ink-3">
            <th className="py-2 pr-2 pl-5 text-right font-normal">Run</th>
            <th className="px-3 py-2 font-normal">Invoice</th>
            <th className="px-3 py-2 text-right font-normal">Amount</th>
            <th className="px-3 py-2 font-normal">Decision</th>
            <th className="px-3 py-2 font-normal">Why</th>
            <th className="py-2 pr-5 pl-3 text-right font-normal">When</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => {
            const edge = r.decision ? DECISION_TONE[r.decision].edge : 'transparent'
            return (
              <tr key={r.id} onClick={() => go(`/runs/${r.id}`)} className="group cursor-pointer border-b border-rule-soft align-top transition-colors hover:bg-violet-soft/40">
                <td className="py-3 pr-2 pl-5 text-right text-ink-3 tabular-nums" style={{ boxShadow: `inset 3px 0 0 ${edge}` }}>{r.id}</td>
                <td className="max-w-[300px] px-3 py-2.5">
                  <div className="flex items-start gap-2.5">
                    <span aria-hidden className={`mt-0.5 grid size-8 shrink-0 place-items-center rounded-[7px] text-[11.5px] font-bold tracking-wide ${r.is_seed ? 'bg-rule-soft text-ink-3' : 'bg-ledger/10 text-ledger'}`}>
                      {initials(r.vendor)}
                    </span>
                    <span className="min-w-0">
                      <span className="flex items-center gap-1.5">
                        <a href={`#/runs/${r.id}`} className="truncate font-medium group-hover:text-violet-dark hover:underline" onClick={e => e.stopPropagation()}>{r.file}</a>
                        {r.reader && (
                          <span title={r.reader.startsWith('llm') ? 'Read by the AI reader' : 'Read by the built-in reader (layout rules + Tesseract OCR)'}
                            className={`shrink-0 rounded-full px-1.5 py-px text-[10.5px] font-semibold ${r.reader.startsWith('llm') ? 'bg-violet-soft text-violet-dark' : 'bg-rule-soft text-ink-3'}`}>
                            {r.reader.startsWith('llm') ? 'AI' : 'Built-in'}
                          </span>
                        )}
                      </span>
                      <span className="block truncate text-[12.5px] text-ink-2">
                        {r.vendor ?? (r.status === 'done' ? 'Unknown vendor' : '')}{r.is_seed && <span className="text-ink-3"> (history)</span>}
                      </span>
                    </span>
                  </div>
                </td>
                <td className="px-3 py-3 text-right font-medium whitespace-nowrap tabular-nums">{inr(r.total)}</td>
                <td className="px-3 py-2.5">
                  {r.status === 'queued' || r.status === 'running'
                    ? <span className="inline-flex items-center gap-1.5 rounded-full bg-violet-soft py-1 pr-2.5 pl-2 text-[13px] text-violet-dark"><span className="spinner" aria-hidden />{r.status === 'queued' ? 'In line' : 'Working'}</span>
                    : <DecisionChip decision={r.decision} pill />}
                </td>
                <td className="max-w-[420px] px-3 py-3 text-ink-2"><span className="line-clamp-2">{r.decision === 'APPROVED' ? (r.po ? `Matched ${r.po}` : 'All checks passed') : r.headline}</span></td>
                <td className="py-3 pr-5 pl-3 text-right whitespace-nowrap text-ink-3">{r.age}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Three sheets in an in-tray; the top one lifts when a file is dragged over. */
function TrayArt() {
  return (
    <svg viewBox="0 0 76 64" className="h-[58px] w-[68px] shrink-0" aria-hidden>
      <g className="tray-sheet">
        <rect x="16" y="6" width="44" height="40" rx="2" fill="#fff" stroke="#c4cfca" />
      </g>
      <g className="tray-sheet tray-sheet-mid">
        <rect x="13" y="9" width="44" height="38" rx="2" fill="#fff" stroke="#c4cfca" />
      </g>
      <g className="tray-sheet tray-sheet-top">
        <rect x="18" y="4" width="42" height="42" rx="2" fill="#fff" stroke="#9fb0a9" />
        <rect x="23" y="10" width="16" height="3" rx="1" fill="#2e5e4e" />
        <rect x="23" y="17" width="30" height="2" rx="1" fill="#d3dcd8" />
        <rect x="23" y="22" width="30" height="2" rx="1" fill="#d3dcd8" />
        <rect x="23" y="27" width="22" height="2" rx="1" fill="#d3dcd8" />
        <rect x="41" y="34" width="13" height="4" rx="1" fill="#ffdd33" opacity="0.85" />
      </g>
      <path d="M4 38h14l4 8h32l4-8h14v20a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3z" fill="#2e5e4e" />
      <path d="M4 38h14l4 8h32l4-8h14" fill="none" stroke="#234a3d" strokeWidth="1.5" />
    </svg>
  )
}

function DropZone({ reader }: { reader: ReaderChoice }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [state, setState] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null })
  const send = async (list: FileList | null) => {
    const files = [...(list ?? [])].filter(f => f.name.toLowerCase().endsWith('.pdf'))
    if (!files.length) { setState({ busy: false, error: 'Only PDF invoices can be processed.' }); return }
    setState({ busy: true, error: null })
    try {
      const created = await api.upload(files, reader)
      setState({ busy: false, error: null })
      if (created.length === 1) go(`/runs/${created[0].id}`)
    } catch (e) {
      setState({ busy: false, error: e instanceof Error ? e.message : String(e) })
    }
  }
  return (
    <div
      onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={e => { e.preventDefault(); setOver(false); send(e.dataTransfer.files) }}
      className={`flex flex-wrap items-center gap-x-5 gap-y-3 rounded-[8px] border-2 border-dashed px-5 py-4 transition-colors ${over ? 'tray-over border-violet bg-violet-soft' : 'border-ledger/25 bg-paper/80 hover:border-ledger/45'}`}>
      <TrayArt />
      <div className="min-w-[220px] flex-1">
        <p className="text-[17px] font-semibold">{over ? 'Let go to drop them in the tray' : 'Drop invoice PDFs here'}</p>
        <p className="text-[13.5px] text-ink-2">Digital PDFs or phone scans. Each one is read, checked against its PO and goods receipt, and decided in seconds.</p>
        <p className="mt-0.5 text-[12.5px] text-ink-3">Read with the {reader === 'llm' ? 'AI reader' : 'built-in reader (layout rules + Tesseract OCR)'}; change it with Reader in the top bar.</p>
        {state.error && <p role="alert" className="mt-1 text-[13px] text-reject-ink">{state.error}</p>}
      </div>
      <input ref={input} type="file" accept="application/pdf,.pdf" multiple className="sr-only" onChange={e => send(e.target.files)} />
      <button type="button" onClick={() => input.current?.click()} disabled={state.busy}
        className="rounded-[6px] bg-violet px-4 py-2 text-[14px] font-semibold text-white shadow-[0_1px_0_rgba(0,0,0,0.12)] hover:bg-violet-dark disabled:opacity-60">
        {state.busy ? 'Uploading…' : 'Choose files'}
      </button>
    </div>
  )
}

function DemoTray({ items, onChange, reader }: { items: DemoItem[]; onChange: () => void; reader: ReaderChoice }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [confirmReset, setConfirmReset] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const act = async (key: string, fn: () => Promise<unknown>, after?: (r: unknown) => void) => {
    setBusy(key); setError(null)
    try { const r = await fn(); after?.(r); onChange() } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(null) }
  }
  const done = items.filter(d => d.last_run).length
  return (
    <aside aria-label="Demo invoices" className="panel overflow-hidden">
      <header className="border-b border-rule bg-ledger px-5 pt-4 pb-4 text-white">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="text-[16px] font-semibold">Demo invoices</h2>
          {items.length > 0 && <span className="text-[12.5px] text-white/75 tabular-nums">{done} of {items.length} run</span>}
        </div>
        <p className="mt-0.5 text-[13px] text-white/80">Twelve prepared invoices. Run them in order: later ones build on earlier ones.</p>
        {items.length > 0 && (
          <div className="mt-3 flex h-[5px] gap-[2px]" aria-hidden>
            {items.map(d => (
              <span key={d.id} className={`flex-1 rounded-full ${d.last_run?.decision ? DECISION_TONE[d.last_run.decision].fill : 'bg-white/20'}`} />
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" disabled={!!busy} onClick={() => act('all', () => api.runAllDemo(reader))}
            className="rounded-[6px] bg-white px-3 py-1.5 text-[13px] font-semibold text-ledger-dark hover:bg-violet-soft disabled:opacity-60">
            {busy === 'all' ? 'Queuing…' : 'Run all 12 in order'}
          </button>
          <button type="button" disabled={!!busy}
            onClick={() => confirmReset ? act('reset', api.reset, () => setConfirmReset(false)) : setConfirmReset(true)}
            onBlur={() => setConfirmReset(false)}
            className={`rounded-[6px] border px-3 py-1.5 text-[13px] font-medium disabled:opacity-60 ${confirmReset ? 'border-reject bg-reject-soft text-reject-ink' : 'border-white/35 text-white hover:border-white/70'}`}>
            {busy === 'reset' ? 'Resetting…' : confirmReset ? 'Click again to wipe all runs' : 'Reset demo'}
          </button>
        </div>
        {error && <p role="alert" className="mt-2 rounded-[4px] bg-paper px-2 py-1 text-[13px] text-reject-ink">{error}</p>}
      </header>
      <ol>
        {items.map((d, i) => {
          const meta = DEMO_META[d.id]
          const prev = i > 0 ? DEMO_META[items[i - 1].id]?.group : undefined
          const next = i < items.length - 1 ? DEMO_META[items[i + 1].id]?.group : undefined
          const g = meta?.group
          return (
            <li key={d.id} className="relative grid grid-cols-[28px_1fr_auto] items-start gap-x-3 border-b border-rule-soft px-5 py-3 last:border-b-0">
              {g && prev === g && <span aria-hidden className="absolute top-0 left-[33px] h-3 w-[2px] bg-ledger/30" />}
              {g && next === g && <span aria-hidden className="absolute top-[38px] bottom-0 left-[33px] w-[2px] bg-ledger/30" />}
              <span className={`relative grid size-7 place-items-center rounded-full text-[12.5px] font-semibold tabular-nums ${d.last_run ? 'bg-ledger text-white' : 'border border-rule bg-paper text-ink-2'}`}>{i + 1}</span>
              <div className="min-w-0">
                <p className="text-[14px] leading-snug font-semibold">{meta?.title ?? d.scenario}</p>
                <p className="mt-0.5 text-[13px] leading-snug text-ink-2">{meta?.about ?? ''}</p>
                <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-ink-3">
                  <span>{d.file}</span>
                  {d.scan && <span className="rounded-full bg-hl/45 px-2 py-px font-medium text-ink">Phone scan</span>}
                </p>
                {d.last_run && (
                  <a href={`#/runs/${d.last_run.id}`} className="mt-1.5 inline-flex items-center gap-1.5 text-[12.5px] text-ink-2 hover:underline">
                    Run {d.last_run.id} <DecisionChip decision={d.last_run.decision} pill />
                  </a>
                )}
              </div>
              <button type="button" disabled={!!busy} onClick={() => act(d.id, () => api.runDemo(d.id, reader), r => go(`/runs/${(r as { id: number }).id}`))}
                aria-label={`Run demo invoice ${i + 1}: ${meta?.title ?? d.file}`}
                className="inline-flex items-center gap-1.5 rounded-[6px] border border-rule px-2.5 py-1 text-[13px] font-medium hover:border-violet hover:bg-violet-soft hover:text-violet-dark disabled:opacity-60">
                <svg viewBox="0 0 10 10" className="size-2.5" aria-hidden><path d="M2 1.2v7.6L8.6 5z" fill="currentColor" /></svg>
                {busy === d.id ? '…' : 'Run'}
              </button>
            </li>
          )
        })}
      </ol>
    </aside>
  )
}
