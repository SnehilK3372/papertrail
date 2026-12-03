import { useState } from 'react'
import type { Box, Decision, Extraction } from '../api'
import { pageUrl } from '../api'
import { Stamp } from './Stamp'

interface Props {
  runId: number
  extraction: Extraction | null
  active: Set<string>          // keys to emphasise: field keys or `line:<i>`
  hover: string | null
  onHover: (key: string | null) => void
  reading: boolean
  stamp?: { decision: Decision; animate: boolean } | null   // pressed onto the page once decided
  skipped?: boolean           // the Read stage was skipped (exact duplicate file)
}

const PAD = 2 // points of breathing room around each highlight

function style(box: Box, w: number, h: number) {
  return {
    left: `${((box.x0 - PAD) / w) * 100}%`,
    top: `${((box.top - PAD) / h) * 100}%`,
    width: `${((box.x1 - box.x0 + PAD * 2) / w) * 100}%`,
    height: `${((box.bottom - box.top + PAD * 2) / h) * 100}%`,
  }
}

/** The invoice itself, with a highlighter over every value that was read and verified on the page. */
export function DocumentView({ runId, extraction, active, hover, onHover, reading, stamp, skipped }: Props) {
  const [original, setOriginal] = useState(false)
  const [marks, setMarks] = useState(true)
  const [loaded, setLoaded] = useState<string | null>(null)
  const page = extraction?.pages?.[0]
  const isScan = page?.kind === 'scan'
  const showMarks = marks && !!page && !original
  const src = pageUrl(runId, 1, 1400, isScan && !original ? 'deskewed' : 'original')
  const fields = extraction?.fields.filter(f => f.box && f.status === 'verified') ?? []
  const lines = extraction?.lines.map((l, i) => ({ ...l, key: `line:${i}`, i })).filter(l => l.box) ?? []

  const caption = !extraction
    ? (reading ? 'Reading the document…' : skipped ? 'Not read again: this exact file was processed before' : 'Waiting to be read')
    : isScan
      ? `Phone scan without a text layer, de-skewed ${Math.abs(page?.skew ?? 0).toFixed(1)}° and read with OCR`
      : 'Digital PDF, read from its text layer'

  return (
    <section aria-label="Invoice document" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[13px] text-ink-2">
        <p className="flex items-center gap-2">
          {reading && !extraction && <span className="spinner" aria-hidden />}
          {caption}
        </p>
        <div className="flex items-center gap-3">
          {isScan && (
            <button type="button" className="underline decoration-rule underline-offset-4 hover:text-ink"
              onClick={() => setOriginal(o => !o)} aria-pressed={original}>
              {original ? 'Show the de-skewed copy' : 'Show the original scan'}
            </button>
          )}
          {extraction && !original && (
            <label className="inline-flex items-center gap-1.5">
              <input type="checkbox" checked={marks} onChange={e => setMarks(e.target.checked)} className="accent-violet" />
              Highlights
            </label>
          )}
          <a className="underline decoration-rule underline-offset-4 hover:text-ink" href={`/api/runs/${runId}/file`} target="_blank" rel="noreferrer">
            Open PDF
          </a>
        </div>
      </div>

      <div className="paper relative overflow-hidden rounded-[2px]"
        style={{ aspectRatio: page && !original ? `${page.w} / ${page.h}` : '210 / 297' }}>
        {loaded !== src && <div className="absolute inset-0 grid place-items-center text-[13px] text-ink-3"><span className="spinner" aria-hidden /></div>}
        <img src={src} alt="Invoice page 1" draggable={false} onLoad={() => setLoaded(src)}
          className={`relative block h-full w-full select-none object-contain transition-opacity duration-300 ${loaded === src ? 'opacity-100' : 'opacity-0'}`} />
        {stamp && loaded === src && (
          <span className="page-stamp"><Stamp decision={stamp.decision} animate={stamp.animate} /></span>
        )}
        {showMarks && page && (
          <div className="absolute inset-0">
            {lines.map(l => (
              <div key={l.key} className={`hl hl-line hl-enter ${active.has(l.key) || hover === l.key || active.has('line:*') ? 'hl-active' : ''}`}
                style={style(l.box!, page.w, page.h)} title={`Line ${l.i + 1}: ${l.description}`}
                onMouseEnter={() => onHover(l.key)} onMouseLeave={() => onHover(null)} />
            ))}
            {fields.map(f => (
              <div key={f.key} className={`hl hl-enter ${active.has(f.key) || hover === f.key ? 'hl-active' : ''}`}
                style={style(f.box!, page.w, page.h)} title={`${f.label}: ${f.value ?? ''}`}
                onMouseEnter={() => onHover(f.key)} onMouseLeave={() => onHover(null)} />
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
