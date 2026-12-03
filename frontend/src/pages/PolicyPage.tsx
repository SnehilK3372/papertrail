import { useState } from 'react'
import type { Decision } from '../api'
import { api } from '../api'
import { DecisionChip } from '../components/Stamp'
import { DECISION_LABEL, inr } from '../format'
import { useJson } from '../hooks'

/* eslint-disable @typescript-eslint/no-explicit-any */

const ORDER: Decision[] = ['APPROVED', 'NEEDS_REVIEW', 'ON_HOLD', 'REJECTED']

// What each setting controls, in a reviewer's words, and the group it sits in.
const HELP: Record<string, [string, string]> = {
  'tolerances.price_variance.auto_pct': ['Prices', 'A unit price over the PO by up to this much is approved without asking.'],
  'tolerances.price_variance.auto_abs_inr': ['Prices', 'As long as the extra stays under this amount per line.'],
  'tolerances.price_variance.review_pct': ['Prices', 'Between the two limits a person reviews it; above this, it is held.'],
  'matching.inferred_po': ['Matching', 'When an invoice quotes no PO, the matcher scores the vendor’s open POs.'],
  'approvals.auto_approve_limit_inr': ['Approvals', 'Above this total a manager signs off, even when every check passes.'],
  'duplicates.lookalike_amount_pct': ['Duplicates', 'Same vendor, an amount this close, a different number: flagged as a possible duplicate.'],
  'duplicates.goods_window_days': ['Duplicates', 'How far back to look for those look-alikes on goods invoices.'],
}

// One-click edits for the demo. Each one only fills the form; the replay shows what it does.
const PRESETS: { title: string; about: string; changes: Record<string, string> }[] = [
  { title: 'Trust high-scoring inferred POs', about: 'Let the matcher accept a PO it inferred when the score is high.', changes: { 'matching.inferred_po': 'auto' } },
  { title: 'Tighten price tolerance to 0.5%', about: 'Halve how far a price may drift above the PO before someone looks.', changes: { 'tolerances.price_variance.auto_pct': '0.5' } },
  { title: 'Manager sign-off above ₹1 lakh', about: 'Lower the approval limit from ₹5 lakh to ₹1 lakh.', changes: { 'approvals.auto_approve_limit_inr': '100000' } },
]

export function PolicyPage() {
  const policy = useJson<any>(() => api.policy(), [])
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [result, setResult] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [applied, setApplied] = useState<string | null>(null)
  const [confirmApply, setConfirmApply] = useState(false)

  if (policy.error) return <p role="alert" className="panel px-5 py-4 text-reject-ink">Couldn't load the policy: {policy.error}</p>
  if (!policy.data) return <p className="flex items-center gap-2 text-ink-2"><span className="spinner" /> Loading…</p>

  const settings: any[] = policy.data.settings
  const changes = Object.fromEntries(Object.entries(draft).filter(([k, v]) => {
    const s = settings.find(x => x.key === k)
    return s && String(s.value) !== v && v !== ''
  }))
  const changed = Object.keys(changes).length

  const simulate = async (edits: Record<string, string> = changes) => {
    setBusy('sim'); setError(null); setApplied(null); setConfirmApply(false)
    try { setResult(await api.simulate(edits)) } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(null) }
  }
  const tryPreset = (edits: Record<string, string>) => { setDraft(edits); simulate(edits) }
  const apply = async () => {
    if (!confirmApply) { setConfirmApply(true); return }
    setBusy('apply'); setError(null)
    try {
      const r = await api.applyPolicy(changes)
      setApplied(r.version); setDraft({}); setResult(null); setConfirmApply(false); policy.reload()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(null) }
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[400px_minmax(0,1fr)]">
      <section aria-label="Policy settings" className="panel">
        <header className="border-b border-rule px-5 py-3">
          <h1 className="text-[18px] font-semibold">AP policy</h1>
          <p className="text-[13px] text-ink-2">Version {policy.data.version}{policy.data.edited ? ', edited here (Reset demo restores the shipped policy)' : ''}. These settings decide every invoice; the code never hard-codes them.</p>
        </header>
        <form className="space-y-3 px-5 py-4" onSubmit={e => { e.preventDefault(); simulate() }}>
          {settings.map((s, i) => {
            const value = draft[s.key] ?? String(s.value)
            const dirty = draft[s.key] !== undefined && draft[s.key] !== String(s.value)
            const [group, help] = HELP[s.key] ?? ['', '']
            const newGroup = group && group !== (HELP[settings[i - 1]?.key]?.[0] ?? '')
            return (
              <div key={s.key}>
              {newGroup && <h2 className={`text-[12.5px] font-semibold text-ledger ${i ? 'mt-5 border-t border-rule-soft pt-4' : ''}`}>{group}</h2>}
              <label className={`mt-2 block border-l-2 pl-3 ${dirty ? 'border-violet' : 'border-transparent'}`}>
                <span className="text-[13.5px] font-medium">{s.label}</span>
                {help && <span className="block text-[12.5px] leading-snug text-ink-3">{help}</span>}
                {s.type === 'choice' ? (
                  <select value={value} onChange={e => setDraft(d => ({ ...d, [s.key]: e.target.value }))}
                    className="mt-1 block w-full rounded-[4px] border border-rule bg-paper px-2.5 py-1.5 text-[14px]">
                    {s.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </select>
                ) : (
                  <input type="number" step="any" min="0" value={value} onChange={e => setDraft(d => ({ ...d, [s.key]: e.target.value }))}
                    className="mt-1 block w-full rounded-[4px] border border-rule bg-paper px-2.5 py-1.5 text-[14px] tabular-nums" />
                )}
                {dirty && <span className="mt-0.5 block text-[12px] font-medium text-violet">Was {s.type === 'choice' ? (s.options.find((o: any) => o.value === s.value)?.label ?? String(s.value)) : String(s.value)}</span>}
              </label>
              </div>
            )
          })}
          <div className="flex flex-wrap gap-2 pt-2">
            <button type="submit" disabled={!!busy}
              className="rounded-[4px] bg-violet px-4 py-2 text-[14px] font-semibold text-white hover:bg-violet-dark disabled:opacity-60">
              {busy === 'sim' ? 'Replaying history…' : changed ? 'See what would change' : 'Replay history as is'}
            </button>
            {changed > 0 && (
              <button type="button" onClick={() => { setDraft({}); setResult(null); setConfirmApply(false) }}
                className="rounded-[4px] border border-rule px-3 py-2 text-[14px] hover:border-ink-3">Undo edits</button>
            )}
          </div>
          {error && <p role="alert" className="text-[13px] text-reject-ink">{error}</p>}
          {applied && <p role="status" className="text-[13.5px] text-ok-ink">Saved as policy {applied}. New invoices are decided under it.</p>}
        </form>
      </section>

      <div className="space-y-6">
        <section aria-label="What would change" className="panel">
          <header className="border-b border-rule px-5 py-3">
            <h2 className="text-[16px] font-semibold">What would change</h2>
            <p className="text-[13px] text-ink-2">Replays every invoice so far under the edited policy, using what was already read. Nothing real is touched.</p>
          </header>
          {!result ? (
            <div className="px-5 py-5">
              <p className="text-[14px] text-ink-2">Change a setting on the left and replay history, or start from one of these:</p>
              <ul className="mt-3 grid gap-3 md:grid-cols-3">
                {PRESETS.map(p => (
                  <li key={p.title}>
                    <button type="button" disabled={!!busy} onClick={() => tryPreset(p.changes)}
                      className="h-full w-full rounded-[6px] border border-rule bg-paper px-4 py-3 text-left transition-colors hover:border-violet hover:bg-violet-soft/60 disabled:opacity-60">
                      <span className="block text-[14px] font-semibold">{p.title}</span>
                      <span className="mt-0.5 block text-[13px] leading-snug text-ink-2">{p.about}</span>
                      <span className="mt-2 block text-[12.5px] font-medium text-violet">Replay history with this</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : <SimResult r={result} canApply={changed > 0} busy={busy === 'apply'} confirm={confirmApply} onApply={apply} />}
        </section>
        <details className="panel px-5 py-3">
          <summary className="cursor-pointer text-[14px] font-medium">The policy file itself</summary>
          <pre className="mt-3 max-h-[480px] overflow-auto rounded-[4px] bg-desk/50 p-3 text-[12.5px] leading-relaxed">{policy.data.text}</pre>
        </details>
      </div>
    </div>
  )
}

function SimResult({ r, canApply, busy, confirm, onApply }: { r: any; canApply: boolean; busy: boolean; confirm: boolean; onApply: () => void }) {
  const rows: any[] = r.rows.filter((x: any) => x.changed || x.human.some((h: string) => h.includes('no longer')))
  const freed = rows.filter((x: any) => !x.changed).length
  const pct = (x: number) => `${Math.round(x * 100)}%`
  const lead = r.changed > 0 ? `${r.changed} of ${r.runs} decisions would change.`
    : freed > 0 ? `Same decisions, but ${freed} invoice${freed === 1 ? '' : 's'} would no longer need a person.`
    : 'No decision would change.'
  return (
    <div className="px-5 py-4">
      <p className="text-[16px] leading-snug">
        <span className="font-semibold">{lead}</span>{' '}
        Approved with no one touching them: {pct(r.touchless_before)} now, {pct(r.touchless_after)} under the edit.
        <span className="text-ink-3"> Replayed in {r.ms} ms.</span>
      </p>
      <table className="mt-4 w-full max-w-md text-[13.5px]">
        <thead><tr className="border-b border-rule text-left text-[12.5px] text-ink-3">
          <th className="py-1 font-normal">Decision</th><th className="py-1 text-right font-normal">Now</th><th className="py-1 text-right font-normal">Under the edit</th>
        </tr></thead>
        <tbody>
          {ORDER.map(k => (
            <tr key={k} className="border-b border-rule-soft">
              <td className="py-1.5"><DecisionChip decision={k} /></td>
              <td className="py-1.5 text-right tabular-nums">{r.before[k] ?? 0}</td>
              <td className={`py-1.5 text-right tabular-nums ${(r.before[k] ?? 0) !== (r.after[k] ?? 0) ? 'font-semibold text-violet' : ''}`}>{r.after[k] ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 0 && (
        <>
          <h3 className="mt-5 text-[13px] font-semibold text-ink-2">Invoices affected</h3>
          <ul className="mt-1 divide-y divide-rule-soft">
            {rows.map(x => (
              <li key={x.run_id} className="py-2.5 text-[13.5px]">
                <a href={`#/runs/${x.run_id}`} className="font-medium hover:underline">{x.file}</a>
                <span className="text-ink-2"> {x.vendor}, {inr(x.total)}</span>
                <span className="mt-1 flex flex-wrap items-center gap-2">
                  {x.changed
                    ? <><DecisionChip decision={x.before} pill /><span className="text-ink-3">becomes</span><DecisionChip decision={x.after} pill /></>
                    : <><DecisionChip decision={x.after} pill /><span className="text-ink-3">either way</span></>}
                </span>
                {x.changed && x.after !== 'APPROVED' && <span className="mt-1 block leading-snug text-ink-2">{x.after_headline}</span>}
                {x.human.filter((h: string) => h.includes('no longer')).map((h: string) => (
                  <span key={h} className="mt-1 block text-ink-2">{h}: the edited policy decides it automatically.</span>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
      {canApply && (
        <div className="mt-5 border-t border-rule pt-4">
          <button type="button" onClick={onApply} disabled={busy}
            className={`rounded-[4px] px-4 py-2 text-[14px] font-semibold disabled:opacity-60 ${confirm ? 'bg-ink text-white' : 'border border-violet text-violet hover:bg-violet-soft'}`}>
            {busy ? 'Saving…' : confirm ? 'Click again to save to policy.yaml' : 'Save these settings to the policy file'}
          </button>
          <p className="mt-1.5 text-[12.5px] text-ink-3">Saving bumps the policy version and keeps it in the data folder, so it survives restarts. Past decisions keep the version they were made under; new invoices use the new one.</p>
        </div>
      )}
      <p className="mt-4 text-[12.5px] text-ink-3">Under the edit, {DECISION_LABEL.APPROVED.toLowerCase()} means queued for payment; nothing here moves money.</p>
    </div>
  )
}
