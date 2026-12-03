import { useState } from 'react'
import type { ActionOption, DecisionInfo } from '../api'
import { api } from '../api'
import { DECISION_TONE } from '../format'
import { DecisionChip } from './Stamp'

interface Props {
  runId: number
  decision: DecisionInfo | null
  actions: ActionOption[]
  working: boolean
  animate: boolean
  actor: string
  whoCanAct: { role: string; people: string[] } | null
  onDone: () => void
}

export function DecisionPanel({ runId, decision, actions, working, animate, actor, whoCanAct, onDone }: Props) {
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (!decision) {
    return (
      <section aria-label="Decision" className="panel flex items-center gap-3 px-5 py-6 text-[14px] text-ink-2">
        {working ? <><span className="spinner" aria-hidden /> Deciding once every stage has reported…</> : 'No decision yet.'}
      </section>
    )
  }

  const needsComment = actions.some(a => a.needs_comment)
  const run = async (a: ActionOption) => {
    if (a.needs_comment && !comment.trim()) {
      setError('Write what you checked first. It goes into the audit trail.')
      return
    }
    setBusy(a.label)
    setError(null)
    try {
      await api.act(runId, { action: a.action, po: a.po, comment: comment.trim() || undefined, actor })
      setComment('')
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const others = decision.reasons.slice(1)
  const human = decision.decided_by && decision.decided_by !== 'system'
  const tone = DECISION_TONE[decision.decision]
  return (
    <section aria-label="Decision" className="panel overflow-hidden" style={{ borderTop: `4px solid ${tone.edge}` }}>
      <div className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-2.5 ${tone.soft} ${animate ? 'band-in' : ''}`}>
        <DecisionChip decision={decision.decision} size="lg" />
        <span className="text-[12.5px] text-ink-2">
          {human ? `Decided by ${decision.decided_by}` : 'Decided by the policy'} under {decision.policy_version}
        </span>
      </div>
      <div className="px-5 pt-4 pb-4">
        <p className="text-[17px] leading-snug font-medium">{decision.headline}</p>
        <dl className="mt-3 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-[13.5px]">
          {decision.decision !== 'APPROVED' && <><dt className="text-ink-3">With</dt><dd className="font-medium">{decision.owner}</dd></>}
          <dt className="text-ink-3">Next step</dt><dd>{decision.next_action}</dd>
          {decision.release_condition && <><dt className="text-ink-3">Released when</dt><dd>{decision.release_condition}</dd></>}
        </dl>
      </div>

      {(others.length > 0 || decision.notes.length > 0) && (
        <div className="border-t border-rule-soft px-5 py-3">
          {others.length > 0 && (
            <>
              <h3 className="text-[13px] font-semibold text-ink-2">Also flagged</h3>
              <ul className="mt-1.5 space-y-1.5">
                {others.map(r => (
                  <li key={r.code} className="grid grid-cols-[auto_1fr] items-start gap-2 text-[13.5px] leading-snug">
                    <DecisionChip decision={r.outcome} quiet />
                    <span><span className="font-semibold">{r.code}</span> {r.text}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {decision.notes.length > 0 && (
            <>
              <h3 className={`text-[13px] font-semibold text-ink-2 ${others.length ? 'mt-3' : ''}`}>Worth knowing</h3>
              <ul className="mt-1.5 space-y-1">
                {decision.notes.map(n => (
                  <li key={n.code} className="text-[13.5px] leading-snug"><span className="font-semibold">{n.code}</span> {n.text}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {actions.length > 0 && whoCanAct && whoCanAct.people.length > 0 && !whoCanAct.people.includes(actor) && (
        <div className="border-t border-rule bg-desk/60 px-5 py-4 text-[13.5px] text-ink-2">
          <p><span className="font-semibold text-ink">This one is for the {whoCanAct.role}.</span>{' '}
            {actor} can see it but can't act on it. Switch to {whoCanAct.people.join(' or ')} at the top right to {decision.decision === 'ON_HOLD' ? 'release or reject it' : 'decide'}.</p>
        </div>
      )}

      {actions.length > 0 && (!whoCanAct || whoCanAct.people.length === 0 || whoCanAct.people.includes(actor)) && (
        <div className="border-t border-rule bg-violet-soft/60 px-5 py-4">
          <h3 className="text-[14px] font-semibold">Your call, {actor}</h3>
          {needsComment && (
            <label className="mt-2 block text-[13px] text-ink-2">
              What did you check?
              <textarea value={comment} onChange={e => setComment(e.target.value)} rows={2}
                placeholder="e.g. Called the vendor on the number on file; they confirmed the new account"
                className="mt-1 block w-full rounded-[4px] border border-rule bg-paper px-3 py-2 text-[14px] text-ink placeholder:text-ink-3" />
            </label>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {actions.map(a => (
              <button key={a.label} type="button" disabled={!!busy} onClick={() => run(a)}
                className={a.primary
                  ? 'rounded-[4px] bg-violet px-4 py-2 text-[14px] font-semibold text-white hover:bg-violet-dark disabled:opacity-60'
                  : 'rounded-[4px] border border-rule bg-paper px-4 py-2 text-[14px] font-medium hover:border-ink-3 disabled:opacity-60'}>
                {busy === a.label ? 'Working…' : a.label}
                {a.score !== undefined && <span className="ml-1.5 font-normal opacity-80">{a.score.toFixed(2)}</span>}
              </button>
            ))}
          </div>
          {error && <p role="alert" className="mt-2 text-[13px] text-reject-ink">{error}</p>}
        </div>
      )}
    </section>
  )
}
