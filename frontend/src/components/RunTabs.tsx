import { useState } from 'react'
import type { RunDetail } from '../api'
import { inr, period, readerName, timeOf } from '../format'
import { CheckMark } from './Stamp'

const TABS = ['What was read', 'Checks', 'PO match', 'Email draft', 'Audit trail'] as const
type Tab = (typeof TABS)[number]

interface Props { detail: RunDetail; hover: string | null; onHover: (k: string | null) => void }

export function RunTabs({ detail, hover, onHover }: Props) {
  const [tab, setTab] = useState<Tab>('What was read')
  return (
    <section className="panel" aria-label="Run details">
      <div role="tablist" aria-label="Run details" className="flex overflow-x-auto border-b border-rule px-2">
        {TABS.map(t => (
          <button key={t} role="tab" type="button" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-2.5 text-[13.5px] whitespace-nowrap ${tab === t ? 'border-violet font-semibold text-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
            {t}
          </button>
        ))}
      </div>
      <div role="tabpanel" className="px-5 py-4">
        {tab === 'What was read' && <ReadTab detail={detail} hover={hover} onHover={onHover} />}
        {tab === 'Checks' && <ChecksTab detail={detail} />}
        {tab === 'PO match' && <MatchTab detail={detail} />}
        {tab === 'Email draft' && <EmailTab detail={detail} />}
        {tab === 'Audit trail' && <AuditTab detail={detail} />}
      </div>
    </section>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-2 text-[14px] text-ink-2">{children}</p>
}

function ReadTab({ detail, hover, onHover }: Props) {
  const x = detail.extraction
  if (!x) return <Empty>Nothing has been read yet.</Empty>
  const verified = x.fields.filter(f => f.status === 'verified').length
  const present = x.fields.filter(f => f.status !== 'absent').length
  return (
    <div className="space-y-5">
      <p className="text-[13.5px] text-ink-2">
        Read by the <strong className="font-semibold text-ink">{readerName(x.reader)}</strong>. {verified} of {present} values were found on the page itself.
        Hover a row to see where.
      </p>
      <table className="w-full text-[13.5px]">
        <tbody>
          {x.fields.map(f => (
            <tr key={f.key} onMouseEnter={() => onHover(f.box ? f.key : null)} onMouseLeave={() => onHover(null)}
              className={`border-b border-rule-soft ${hover === f.key ? 'bg-violet-soft' : ''}`}>
              <th scope="row" className="w-[38%] py-1.5 pr-3 text-left font-normal text-ink-2">{f.label}</th>
              <td className="py-1.5 font-medium break-all">{f.value ?? <span className="font-normal text-ink-3">not on the document</span>}</td>
              <td className="w-6 py-1.5 text-right">
                {f.status !== 'absent' && <CheckMark status={f.status === 'verified' ? 'pass' : 'warn'} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div>
        <h3 className="text-[13px] font-semibold text-ink-2">Lines {x.tax_inclusive && <span className="font-normal">(printed prices include GST; pre-tax values are used for matching)</span>}</h3>
        <table className="mt-1.5 w-full text-[13.5px]">
          <thead>
            <tr className="border-b border-rule text-left text-[12.5px] text-ink-3">
              <th className="py-1 pr-2 font-normal">Item</th>
              <th className="py-1 pr-2 text-right font-normal">Qty</th>
              <th className="py-1 pr-2 text-right font-normal">Rate</th>
              <th className="py-1 text-right font-normal">{x.tax_inclusive ? 'Pre-tax' : 'Amount'}</th>
            </tr>
          </thead>
          <tbody>
            {x.lines.map((l, i) => (
              <tr key={i} onMouseEnter={() => onHover(l.box ? `line:${i}` : null)} onMouseLeave={() => onHover(null)}
                className={`border-b border-rule-soft align-top ${hover === `line:${i}` ? 'bg-violet-soft' : ''}`}>
                <td className="py-1.5 pr-2">{l.description}{l.period && <span className="ml-1 text-ink-3">({period(l.period)})</span>}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{l.qty ? Number(l.qty).toLocaleString('en-IN') : '—'}</td>
                <td className="py-1.5 pr-2 text-right tabular-nums">{inr(l.unit_price)}</td>
                <td className="py-1.5 text-right tabular-nums">{inr(x.tax_inclusive ? l.pre_tax_amount : l.amount)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="text-[13.5px]">
            <tr><td colSpan={3} className="pt-2 text-right text-ink-2">Taxable value</td><td className="pt-2 text-right tabular-nums">{inr(x.totals.subtotal)}</td></tr>
            {Number(x.totals.cgst) > 0 && <tr><td colSpan={3} className="text-right text-ink-2">CGST + SGST</td><td className="text-right tabular-nums">{inr(Number(x.totals.cgst) + Number(x.totals.sgst))}</td></tr>}
            {Number(x.totals.igst) > 0 && <tr><td colSpan={3} className="text-right text-ink-2">IGST</td><td className="text-right tabular-nums">{inr(x.totals.igst)}</td></tr>}
            <tr className="font-semibold"><td colSpan={3} className="pt-1 text-right">Total</td><td className="pt-1 text-right tabular-nums">{inr(x.totals.total)}</td></tr>
          </tfoot>
        </table>
      </div>
    </div>
  )
}

const STAGE_NAMES: Record<string, string> = {
  intake: 'Intake', read: 'Read', understand: 'Understand', validate: 'Validate', match: 'Match',
  risk: 'Risk & duplicates', decide: 'Decide', act: 'Act', replay: 'Replay',
}

function ChecksTab({ detail }: { detail: RunDetail }) {
  if (!detail.checks.length) return <Empty>No checks have run yet.</Empty>
  const count = (s: string) => detail.checks.filter(c => c.status === s).length
  const stages = [...new Set(detail.checks.map(c => c.stage))]
  return (
    <div className="space-y-4">
      <p className="text-[13.5px] text-ink-2">
        {count('pass')} passed, {count('warn')} need a look, {count('fail')} failed, {count('skip')} not applicable.
      </p>
      {stages.map(stage => (
        <div key={stage}>
          <h3 className="text-[13px] font-semibold text-ink-2">{STAGE_NAMES[stage] ?? stage}</h3>
          <ul className="mt-1">
            {detail.checks.filter(c => c.stage === stage).map(c => (
              <li key={c.code} className={`grid grid-cols-[18px_58px_1fr] items-start gap-2 border-b border-rule-soft py-1.5 text-[13.5px] ${c.status === 'skip' ? 'text-ink-3' : ''}`}>
                <CheckMark status={c.status} />
                <span className="font-semibold tabular-nums">{c.code}</span>
                <span className="leading-snug"><span className="font-medium">{c.title}.</span> {c.message}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

const HOW: Record<string, string> = {
  explicit: 'quoted on the invoice', inferred: 'inferred from the invoice contents', confirmed: 'confirmed by a person', none: 'not found',
}

function Bar({ value }: { value: number }) {
  return (
    <span className="inline-block h-[6px] w-16 rounded-full bg-rule-soft align-middle" aria-hidden>
      <span className="block h-full rounded-full bg-series-1" style={{ width: `${Math.max(4, Math.min(100, value * 100))}%` }} />
    </span>
  )
}

function MatchTab({ detail }: { detail: RunDetail }) {
  const m = detail.match
  const x = detail.extraction
  if (!m) return <Empty>Matching hasn't run yet.</Empty>
  return (
    <div className="space-y-5 text-[13.5px]">
      {m.po
        ? <p><strong className="font-semibold">{m.po}</strong>, {HOW[m.how ?? 'none']}{m.po_date && <span className="text-ink-2">, raised {m.po_date}</span>}</p>
        : <p>No purchase order matched{m.how ? ` (${HOW[m.how] ?? m.how})` : ''}.</p>}

      {m.candidates.length > 0 && (
        <div>
          <h3 className="text-[13px] font-semibold text-ink-2">How the PO was found</h3>
          <p className="mt-0.5 text-[13px] text-ink-3">Each open PO of this vendor is scored on how well its lines, remaining balance and date fit this invoice.</p>
          <table className="mt-2 w-full">
            <thead><tr className="border-b border-rule text-left text-[12.5px] text-ink-3">
              <th className="py-1 font-normal">PO</th><th className="py-1 font-normal">Lines</th><th className="py-1 font-normal">Balance fits</th><th className="py-1 font-normal">Date</th><th className="py-1 text-right font-normal">Score</th>
            </tr></thead>
            <tbody>
              {m.candidates.map((c, i) => (
                <tr key={c.po_no} className={`border-b border-rule-soft ${i === 0 ? 'font-semibold' : ''}`}>
                  <td className="py-1.5">{c.po_no}</td>
                  <td className="py-1.5"><Bar value={c.parts.lines} /></td>
                  <td className="py-1.5"><Bar value={c.parts.amount} /></td>
                  <td className="py-1.5"><Bar value={c.parts.date} /></td>
                  <td className="py-1.5 text-right tabular-nums">{c.score.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {m.po && x && (
        <div>
          <h3 className="text-[13px] font-semibold text-ink-2">Invoice lines against the PO</h3>
          <ul className="mt-1.5 space-y-1.5">
            {x.lines.map((l, i) => {
              const pair = m.pairs?.find(p => p.inv_idx === i)
              const bundle = m.bundles?.find(b => b.inv_idx === i)
              return (
                <li key={i} className="border-b border-rule-soft pb-1.5">
                  <span className="font-medium">{l.description}</span>
                  <span className="block text-ink-2">
                    {pair && <>matches PO line {pair.po_line} (similarity {pair.score.toFixed(2)}{pair.variance_pct ? `, price ${pair.variance_pct > 0 ? '+' : ''}${pair.variance_pct}%` : ', same price'})</>}
                    {bundle && <>one bundled line covering what was left on PO lines {bundle.po_lines.join(' and ')}: {bundle.parts.join(' + ')}</>}
                    {!pair && !bundle && <span className="text-reject-ink">not on the PO</span>}
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      )}

      {m.lines && m.lines.length > 0 && (
        <div>
          <h3 className="text-[13px] font-semibold text-ink-2">PO balance now</h3>
          <table className="mt-1.5 w-full">
            <thead><tr className="border-b border-rule text-right text-[12.5px] text-ink-3">
              <th className="py-1 text-left font-normal">PO line</th><th className="py-1 font-normal">Ordered</th><th className="py-1 font-normal">Billed</th>
              <th className="py-1 font-normal">Reserved</th><th className="py-1 font-normal">Left</th><th className="py-1 font-normal">Received</th>
            </tr></thead>
            <tbody>
              {m.lines.map(l => {
                const mine = m.allocations?.some(a => a.line_no === l.line_no)
                return (
                  <tr key={l.line_no} className={`border-b border-rule-soft text-right tabular-nums ${mine ? 'bg-violet-soft/60' : ''}`}>
                    <td className="py-1.5 pr-2 text-left">{l.line_no}. {l.description}</td>
                    <td>{Number(l.ordered).toLocaleString('en-IN')}</td><td>{Number(l.consumed).toLocaleString('en-IN')}</td>
                    <td>{Number(l.reserved).toLocaleString('en-IN')}</td>
                    <td className={Number(l.remaining) < 0 ? 'text-reject-ink' : ''}>{Number(l.remaining).toLocaleString('en-IN')}</td>
                    <td>{l.receipt === 'grn' ? Number(l.received).toLocaleString('en-IN') : <span className="text-ink-3">{l.receipt === 'period' ? 'by period' : 'n/a'}</span>}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <p className="mt-1.5 text-[12.5px] text-ink-3">Shaded rows are the lines this invoice bills. Pending invoices reserve balance; approval turns it into billed.</p>
        </div>
      )}
    </div>
  )
}

function EmailTab({ detail }: { detail: RunDetail }) {
  const [copied, setCopied] = useState(false)
  const e = detail.decision?.email
  if (!e) return <Empty>No message is needed for this decision.</Empty>
  const text = `To: ${e.to}\nSubject: ${e.subject}\n\n${e.body}`
  return (
    <div className="space-y-3 text-[13.5px]">
      <p className="text-ink-2">{e.kind === 'vendor' ? 'Drafted for the vendor. Nothing is sent until a person sends it.' : 'An internal task, not a reply to the vendor.'}</p>
      <div className="rounded-[4px] border border-rule">
        <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 border-b border-rule-soft px-4 py-2.5">
          <dt className="text-ink-3">To</dt><dd>{e.to}</dd>
          <dt className="text-ink-3">Subject</dt><dd className="font-medium">{e.subject}</dd>
        </dl>
        <pre className="px-4 py-3 font-sans text-[13.5px] leading-relaxed whitespace-pre-wrap">{e.body}</pre>
      </div>
      <button type="button" onClick={() => navigator.clipboard?.writeText(text).then(() => setCopied(true))}
        className="rounded-[4px] border border-rule px-3 py-1.5 font-medium hover:border-ink-3">
        {copied ? 'Copied' : 'Copy draft'}
      </button>
    </div>
  )
}

function AuditTab({ detail }: { detail: RunDetail }) {
  const rows = detail.events.filter(e => e.type !== 'started')
  if (!rows.length) return <Empty>No events yet.</Empty>
  return (
    <div>
      <p className="text-[13.5px] text-ink-2">Every step this invoice went through, from the append-only event log.</p>
      <ol className="mt-2 text-[13px]">
        {rows.map(e => (
          <li key={e.seq} className={`grid grid-cols-[70px_110px_1fr] gap-2 border-b border-rule-soft py-1.5 ${e.stage === 'human' ? 'bg-violet-soft/70 font-medium' : ''}`}>
            <span className="text-ink-3 tabular-nums">{timeOf(e.ts)}</span>
            <span className="text-ink-2">{e.stage === 'human' ? 'Person' : STAGE_NAMES[e.stage] ?? (e.stage === 'run' ? 'Run' : e.stage)}</span>
            <span className="leading-snug">{e.summary || e.type}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
