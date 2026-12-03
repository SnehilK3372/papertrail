import { useState } from 'react'
import type { Decision } from '../api'
import { api } from '../api'
import { DecisionChip } from '../components/Stamp'
import { DECISION_LABEL, DECISION_TONE, inr, inrShort } from '../format'
import { go, useDebounced, useEventStream, useJson } from '../hooks'

/* eslint-disable @typescript-eslint/no-explicit-any */

export function DashboardPage() {
  const { data: d, error, reload } = useJson<any>(() => api.dashboard(), [])
  const refresh = useDebounced(reload, 400)
  useEventStream('/api/stream', ev => {
    if (ev.stage === 'run' || ev.stage === 'human' || ev.stage === 'system' || (ev.stage === 'act' && ev.type === 'completed')) refresh()
  })
  if (error) return <p role="alert" className="panel px-5 py-4 text-reject-ink">Couldn't load the dashboard: {error}</p>
  if (!d) return <p className="flex items-center gap-2 text-ink-2"><span className="spinner" /> Loading…</p>
  if (d.processed === 0) {
    return (
      <section className="panel px-6 py-10 text-center">
        <h1 className="text-[20px] font-semibold">Nothing processed yet</h1>
        <p className="mt-1 text-ink-2">Run the demo invoices or drop a PDF on the Invoices page, and this fills in as they're decided.</p>
        <a href="#/" className="mt-4 inline-block rounded-[4px] bg-violet px-4 py-2 font-semibold text-white">Go to invoices</a>
      </section>
    )
  }
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Dashboard</h1>
      <StatStrip d={d} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Queue rows={d.queue} />
        <Reasons rows={d.reasons} />
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
        <Mix mix={d.mix} total={d.processed} />
        <Ledger rows={d.ledger} />
      </div>
      <Payments rows={d.payment_queue} />
    </div>
  )
}

function StatStrip({ d }: { d: any }) {
  const stopped = d.stopped.by.map((s: any) => s.label.toLowerCase()).join(', ')
  const stats = [
    { value: String(d.processed), label: 'invoices processed', sub: d.history ? `including ${d.history} from history` : '' },
    { value: `${Math.round((d.touchless_rate ?? 0) * 100)}%`, label: 'approved with no one touching them', sub: `${d.touchless} of ${d.processed}` },
    { value: String(d.open.count), label: 'waiting on a person', sub: `${inrShort(d.open.value)} not yet payable` },
    { value: inrShort(d.stopped.value), label: 'kept from being paid', sub: d.stopped.count ? `${d.stopped.count} invoices: ${stopped}` : 'nothing stopped yet', hero: true },
    { value: d.median_ms === null ? '—' : d.median_ms < 1000 ? `${d.median_ms} ms` : `${(d.median_ms / 1000).toFixed(1)} s`, label: 'median time per invoice', sub: `about ${Math.round(d.minutes_saved / 60 * 10) / 10} h of keying saved (10 min each, assumed)` },
  ]
  return (
    <section aria-label="Key numbers" className="grid grid-cols-2 gap-3 md:grid-cols-5">
      {stats.map(s => (
        <div key={s.label} className={`rounded-[6px] px-5 py-4 ${s.hero ? 'bg-ledger text-white shadow-[0_10px_24px_-14px_rgba(29,42,38,0.6)]' : 'panel'}`}>
          <p className={`numeral text-[40px] leading-none ${s.hero ? 'text-white' : 'text-ledger-dark'}`}>{s.value}</p>
          <p className="mt-2 text-[14px] font-medium leading-snug">{s.label}</p>
          {s.sub && <p className={`mt-0.5 text-[12.5px] leading-snug ${s.hero ? 'text-white/75' : 'text-ink-3'}`}>{s.sub}</p>}
        </div>
      ))}
    </section>
  )
}

function Queue({ rows }: { rows: any[] }) {
  return (
    <section aria-label="Waiting on a person" className="panel">
      <header className="border-b border-rule px-5 py-3">
        <h2 className="text-[16px] font-semibold">Waiting on a person</h2>
        <p className="text-[13px] text-ink-2">Oldest first. Each one says who has it and what they need to do.</p>
      </header>
      {rows.length === 0 ? <p className="px-5 py-8 text-center text-ink-2">Nobody is waiting on anything. Every decided invoice is approved or closed.</p> : (
        <ul className="divide-y divide-rule-soft">
          {rows.map(r => (
            <li key={r.id}>
              <button type="button" onClick={() => go(`/runs/${r.id}`)} className="grid w-full grid-cols-[1fr_auto] gap-x-3 gap-y-1 px-5 py-3 text-left hover:bg-desk/50 sm:grid-cols-[132px_1fr_auto]">
                <span className="col-span-2 pt-0.5 sm:col-span-1"><DecisionChip decision={r.decision} pill /></span>
                <span className="min-w-0">
                  <span className="block text-[14px] font-medium">{r.file} <span className="font-normal text-ink-2">from {r.vendor}</span></span>
                  <span className="block text-[13px] leading-snug text-ink-2"><span className="font-medium text-ink">{r.owner}:</span> {r.next_action}</span>
                </span>
                <span className="text-right text-[13px] whitespace-nowrap tabular-nums">{inr(r.total)}<span className="block text-ink-3">{r.age}</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Reasons({ rows }: { rows: any[] }) {
  const [hover, setHover] = useState<string | null>(null)
  const total = Math.max(1, rows.reduce((n, r) => n + r.count, 0))   // bars show each reason's share of all stops
  return (
    <section aria-label="Why invoices stopped" className="panel">
      <header className="border-b border-rule px-5 py-3">
        <h2 className="text-[16px] font-semibold">Why invoices stopped</h2>
        <p className="text-[13px] text-ink-2">The main reason behind every invoice that wasn't approved automatically, coloured by where it ended up.</p>
      </header>
      {rows.length === 0 ? <p className="px-5 py-8 text-center text-ink-2">Every invoice so far was approved automatically.</p> : (
        <ul className="space-y-3 px-5 py-4">
          {rows.map(r => {
            const outcome = Object.keys(r.decisions)[0] as Decision
            return (
              <li key={r.code} className="relative" onMouseEnter={() => setHover(r.code)} onMouseLeave={() => setHover(null)}>
                <div className="flex items-center justify-between gap-3 text-[13.5px]">
                  <span className="flex items-center gap-2"><DecisionChip decision={outcome} quiet /><span><span className="font-semibold">{r.title}</span> <span className="text-ink-3">{r.code}</span></span></span>
                  <span className="tabular-nums text-ink-2">{r.count} <span className="text-ink-3">of {total}</span></span>
                </div>
                <div className="mt-1.5 h-[10px] rounded-full bg-rule-soft" aria-hidden>
                  <div className={`h-full rounded-full ${DECISION_TONE[outcome].fill}`} style={{ width: `${Math.max(3, (r.count / total) * 100)}%` }} />
                </div>
                {hover === r.code && (
                  <div role="tooltip" className="absolute top-full right-0 z-10 mt-1 rounded-[4px] border border-rule bg-paper px-3 py-2 text-[12.5px] shadow-lg">
                    {r.count} invoice{r.count === 1 ? '' : 's'}, {inr(r.value)}<br />
                    <span className="text-ink-2">Outcome: {DECISION_LABEL[outcome]}</span>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

const MIX_ORDER: Decision[] = ['APPROVED', 'NEEDS_REVIEW', 'ON_HOLD', 'REJECTED']

function Mix({ mix, total }: { mix: Record<Decision, number>; total: number }) {
  const [hover, setHover] = useState<Decision | null>(null)
  return (
    <section aria-label="Decisions so far" className="panel px-5 py-4">
      <h2 className="text-[16px] font-semibold">Decisions so far</h2>
      <div className="relative mt-4 flex h-[18px] gap-[2px]" role="img"
        aria-label={MIX_ORDER.map(k => `${DECISION_LABEL[k]} ${mix[k]}`).join(', ')}>
        {MIX_ORDER.filter(k => mix[k] > 0).map((k, i, arr) => (
          <div key={k} onMouseEnter={() => setHover(k)} onMouseLeave={() => setHover(null)}
            className={`${DECISION_TONE[k].fill} h-full ${i === 0 ? 'rounded-l-[4px]' : ''} ${i === arr.length - 1 ? 'rounded-r-[4px]' : ''} ${hover && hover !== k ? 'opacity-40' : ''}`}
            style={{ width: `${(mix[k] / total) * 100}%` }} />
        ))}
      </div>
      <ul className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[13.5px]">
        {MIX_ORDER.map(k => (
          <li key={k} className="flex items-center justify-between gap-2" onMouseEnter={() => setHover(k)} onMouseLeave={() => setHover(null)}>
            <DecisionChip decision={k} />
            <span className="tabular-nums">{mix[k]} <span className="text-ink-3">({Math.round((mix[k] / total) * 100)}%)</span></span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Ledger({ rows }: { rows: any[] }) {
  const [hover, setHover] = useState<string | null>(null)
  return (
    <section aria-label="Purchase order balances" className="panel px-5 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[16px] font-semibold">Purchase order balances</h2>
        <ul className="flex flex-wrap gap-4 text-[12.5px] text-ink-2" aria-label="Legend">
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px] bg-series-1" />Billed and approved</li>
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px] bg-series-3" />Reserved by pending invoices</li>
          <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-[2px] border border-rule bg-rule-soft" />Left on the PO</li>
        </ul>
      </div>
      {rows.length === 0 ? <p className="py-6 text-center text-ink-2">No PO has been billed against yet.</p> : (
        <ul className="mt-3 space-y-3">
          {rows.slice(0, 8).map(p => {
            const ordered = Number(p.ordered), used = Number(p.consumed), res = Number(p.reserved)
            const pct = (x: number) => `${(x / ordered) * 100}%`
            return (
              <li key={p.po} className="relative" onMouseEnter={() => setHover(p.po)} onMouseLeave={() => setHover(null)}>
                <div className="flex items-baseline justify-between gap-3 text-[13.5px]">
                  <span><span className="font-semibold">{p.po}</span> <span className="text-ink-2">{p.vendor}</span></span>
                  <span className="text-ink-2 tabular-nums">{Math.round(((used + res) / ordered) * 100)}% of {inrShort(ordered)}</span>
                </div>
                <div className="mt-1 flex h-[10px] gap-[2px] overflow-hidden rounded-[4px] bg-rule-soft" aria-hidden>
                  {used > 0 && <div className="h-full bg-series-1" style={{ width: pct(used) }} />}
                  {res > 0 && <div className="h-full bg-series-3" style={{ width: pct(res) }} />}
                </div>
                {hover === p.po && (
                  <div role="tooltip" className="absolute top-full right-0 z-10 mt-1 rounded-[4px] border border-rule bg-paper px-3 py-2 text-[12.5px] shadow-lg">
                    Billed {inr(used)}<br />Reserved {inr(res)}<br />Left {inr(ordered - used - res)}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function Payments({ rows }: { rows: any[] }) {
  return (
    <section aria-label="Payment queue" className="panel">
      <header className="border-b border-rule px-5 py-3">
        <h2 className="text-[16px] font-semibold">Payment queue</h2>
        <p className="text-[13px] text-ink-2">Approved invoices, ready for the payment run. Always paid to the bank account in the vendor master.</p>
      </header>
      {rows.length === 0 ? <p className="px-5 py-6 text-center text-ink-2">Nothing approved yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-[13.5px]">
            <thead><tr className="border-b border-rule text-left text-[12.5px] text-ink-3">
              <th className="py-2 pl-5 font-normal">Vendor</th><th className="px-3 py-2 font-normal">Invoice</th>
              <th className="px-3 py-2 text-right font-normal">Amount</th><th className="px-3 py-2 font-normal">Due</th>
              <th className="py-2 pr-5 pl-3 font-normal">Pays to</th>
            </tr></thead>
            <tbody>
              {rows.map(q => (
                <tr key={q.id} className="cursor-pointer border-b border-rule-soft hover:bg-desk/50" onClick={() => go(`/runs/${q.run_id}`)}>
                  <td className="py-2 pl-5">{q.vendor_name}</td><td className="px-3 py-2">{q.invoice_number ?? '—'}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{inr(q.amount)}</td><td className="px-3 py-2 tabular-nums">{q.due_date ?? '—'}</td>
                  <td className="py-2 pr-5 pl-3 text-ink-2">Account ending {q.bank_account_last4}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
