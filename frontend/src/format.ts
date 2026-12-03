import type { Decision } from './api'

/** ₹1,18,000.00 — Indian digit grouping (lakh / crore). */
export function inr(value: string | number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(n)) return String(value)
  return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
}

/** ₹4.1 L / ₹2.3 Cr for tiles. */
export function inrShort(value: string | number | null | undefined): string {
  const n = Number(value ?? 0)
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`
  return inr(n, 0)
}

export const DECISION_LABEL: Record<Decision, string> = {
  APPROVED: 'Approved', NEEDS_REVIEW: 'Needs review', ON_HOLD: 'On hold', REJECTED: 'Rejected',
}

export const DECISION_TONE: Record<Decision, { ink: string; soft: string; fill: string; icon: string; edge: string }> = {
  APPROVED: { ink: 'text-ok-ink', soft: 'bg-ok-soft', fill: 'bg-ok', icon: '✓', edge: 'var(--color-ok)' },
  NEEDS_REVIEW: { ink: 'text-review-ink', soft: 'bg-review-soft', fill: 'bg-review', icon: '?', edge: 'var(--color-review)' },
  ON_HOLD: { ink: 'text-hold-ink', soft: 'bg-hold-soft', fill: 'bg-hold', icon: '‖', edge: 'var(--color-hold)' },
  REJECTED: { ink: 'text-reject-ink', soft: 'bg-reject-soft', fill: 'bg-reject', icon: '✕', edge: 'var(--color-reject)' },
}

/** How an invoice was read, in words a reviewer understands. */
export function readerName(reader: string | null | undefined): string {
  const r = reader ?? ''
  if (r.startsWith('llm:')) {
    const p = r.slice(4).split('/')[0]
    return `AI reader (${p === 'anthropic' ? 'Claude' : p === 'gemini' ? 'Gemini' : p}${r.includes('(cached)') ? ', cached read' : ''})`
  }
  if (r.startsWith('oracle')) return 'ground-truth reader (test mode)'
  return 'built-in reader (layout rules + OCR, no AI)'
}

/** 'Apex Office Supplies Pvt. Ltd.' -> 'AO' */
export function initials(name: string | null | undefined): string {
  const words = (name ?? '').replace(/\b(Pvt|Ltd|LLP|Private|Limited|Services|Solutions)\b\.?/gi, '').split(/\s+/).filter(w => /^[A-Za-z]/.test(w))
  return (words.slice(0, 2).map(w => w[0]).join('') || '?').toUpperCase()
}

export function fileStem(f: string) { return f.replace(/\.pdf$/i, '') }

export function timeOf(ts: string | null | undefined) {
  if (!ts) return ''
  const d = new Date(ts)
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** Backend summaries join facts with ' · '. Split them so the UI can lay them out as separate facts. */
export function facts(summary: string | null | undefined): string[] {
  return (summary ?? '').split(' · ').map(s => s.trim()).filter(Boolean)
}

export function period(p: string | null | undefined) {
  if (!p) return null
  const [y, m] = p.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })
}
