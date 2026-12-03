import type { CheckStatus } from '../api'
import { facts } from '../format'
import { CheckMark } from './Stamp'

export interface StageView {
  key: string
  title: string
  status: 'pending' | 'running' | CheckStatus
  summary: string
  ms: number | null
  checks: { code: string; status: CheckStatus; title: string; message: string }[]
  progress: string[]
}

const SEGMENT: Record<string, string> = {
  pass: 'bg-ok', warn: 'bg-review', fail: 'bg-reject', skip: 'bg-rule', running: 'bg-violet motion-safe:animate-pulse', pending: 'bg-rule-soft',
}

/** The 8 stages, initialled one by one as the invoice moves through them. */
export function RoutingSlip({ stages, humanNotes, totalMs }: { stages: StageView[]; humanNotes: string[]; totalMs: number | null }) {
  const done = stages.filter(s => s.status !== 'pending' && s.status !== 'running').length
  const running = stages.some(s => s.status === 'running')
  return (
    <section aria-label="Routing slip" className="paper slip rounded-[2px] px-5 pt-5 pb-3">
      <header className="border-b border-rule pb-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[15px] font-semibold">Routing slip</h2>
          <p className="text-[13px] text-ink-2" aria-live="polite">
            {running ? `Stage ${Math.min(done + 1, 8)} of 8…` : done === 8 && totalMs !== null ? `All 8 stages in ${totalMs < 1000 ? `${totalMs} ms` : `${(totalMs / 1000).toFixed(1)} s`}` : `${done} of 8 stages`}
          </p>
        </div>
        <div className="mt-2.5 grid grid-cols-8 gap-[3px]" aria-hidden>
          {stages.map(s => (
            <span key={s.key} title={s.title}
              className={`h-[6px] rounded-full transition-colors duration-300 ${SEGMENT[s.status] ?? 'bg-rule-soft'}`} />
          ))}
        </div>
      </header>
      {humanNotes.length > 0 && (
        <ul className="mt-2 space-y-1">
          {humanNotes.map((n, i) => (
            <li key={i} className="rounded-[3px] bg-violet-soft px-2.5 py-1.5 text-[13px] text-violet-dark">{n}</li>
          ))}
        </ul>
      )}
      <ol className="divide-y divide-rule-soft">
        {stages.map((s, i) => {
          const issues = s.checks.filter(c => c.status === 'warn' || c.status === 'fail')
          const idle = s.status === 'pending'
          return (
            <li key={s.key} className={`grid grid-cols-[26px_1fr_auto] gap-x-3 py-2 ${idle ? 'opacity-45' : ''}`}>
              <span className="mt-px grid size-[22px] place-items-center">
                {s.status === 'running' ? <span className="spinner" aria-label="Working" />
                  : idle ? <span className="grid size-[20px] place-items-center rounded-full border border-rule text-[11px] text-ink-3">{i + 1}</span>
                  : <span className="slip-tick"><CheckMark status={s.status} /></span>}
              </span>
              <div className="min-w-0">
                <p className="text-[14px] font-semibold leading-snug">
                  <span className="mr-1.5 text-ink-3 tabular-nums">{i + 1}</span>{s.title}
                </p>
                {s.progress.map((p, k) => (
                  <p key={k} className="flex flex-wrap gap-x-3 text-[12.5px] leading-snug text-ink-3">{facts(p).map((f, j) => <span key={j}>{f}</span>)}</p>
                ))}
                {s.summary && (
                  <p className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[13px] leading-snug text-ink-2">
                    {facts(s.summary).map((f, k) => <span key={k}>{f}</span>)}
                  </p>
                )}
                {issues.length > 0 && s.key !== 'decide' && (
                  <ul className="mt-1.5 space-y-1">
                    {issues.map(c => (
                      <li key={c.code} className={`border-l-2 pl-2 text-[13px] leading-snug ${c.status === 'fail' ? 'border-reject text-reject-ink' : 'border-review text-review-ink'}`}>
                        <span className="mr-1 font-semibold">{c.code}</span>{c.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <span className="text-right text-[12px] text-ink-3 tabular-nums">{s.ms !== null && !idle && s.status !== 'running' ? `${s.ms} ms` : ''}</span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
