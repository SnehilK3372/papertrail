// Thin client for the PaperTrail API (same origin; Vite proxies /api in dev).

export type Decision = 'APPROVED' | 'NEEDS_REVIEW' | 'ON_HOLD' | 'REJECTED'
export type CheckStatus = 'pass' | 'warn' | 'fail' | 'skip'

export interface Box { page: number; x0: number; top: number; x1: number; bottom: number }

export interface RunSummary {
  id: number; file: string; status: string; is_seed: boolean; source: string
  decision: Decision | null; primary_code: string | null; headline: string | null
  vendor_id: string | null; vendor: string | null; invoice_number: string | null; invoice_date: string | null
  total: string | null; po: string | null; read_path: string | null; reader: string | null
  started_at: string; duration_ms: number | null; age: string
}

export interface StageState {
  key: string; title: string; status: CheckStatus | null; summary: string; ms: number | null
  checks: { code: string; status: CheckStatus; title: string; message: string }[]
}

export interface Field { key: string; label: string; value: string | null; status: string; how?: string; box: Box | null }
export interface Line {
  description: string; hsn: string | null; qty: string | null; unit_price: string | null; amount: string | null
  pre_tax_unit: string | null; pre_tax_amount: string | null; period: string | null; status: string; box: Box | null
}
export interface Page { n: number; w: number; h: number; kind: string; image?: string; skew?: number }

export interface Extraction {
  read_path: string; reader: string; pages: Page[]; doc_type: string; vendor_name: string | null
  tax_inclusive: boolean; fields: Field[]; lines: Line[]; totals: Record<string, string | null>; notes: string[]
}

export interface Reason { code: string; status: CheckStatus; outcome: Decision; title: string; text: string }
export interface DecisionInfo {
  decision: Decision; primary_code: string | null; headline: string; reasons: Reason[]
  notes: { code: string; title: string; text: string }[]; owner: string; next_action: string
  release_condition: string | null; policy_version: string
  email: { kind: 'vendor' | 'internal'; to: string; subject: string; body: string } | null
  decided_by: string; decided_at: string
}

export interface Candidate { po_no: string; score: number; parts: Record<string, number>; remaining_value: string }
export interface MatchView {
  po: string | null; how: string | null; score?: number; po_date?: string; po_type?: string
  candidates: Candidate[]
  pairs?: { inv_idx: number; po_line: number; desc: number; price: number; score: number; variance_pct?: number }[]
  bundles?: { inv_idx: number; po_lines: number[]; amount: string; parts: string[] }[]
  unmatched?: number[]
  allocations?: { po_no: string; line_no: number; qty: string; amount: string; period: string | null; inv_idx: number; kind: string }[]
  lines?: { line_no: number; description: string; uom: string; ordered: string; unit_price: string; consumed: string
    reserved: string; remaining: string; received: string; receipt: string }[]
}

export interface ActionOption { action: string; po?: string; label: string; primary: boolean; needs_comment?: boolean; score?: number }

export interface RunDetail {
  run: RunSummary; stages: StageState[]; decision: DecisionInfo | null
  checks: { stage: string; code: string; status: CheckStatus; title: string; message: string; evidence: Record<string, unknown> | null }[]
  extraction: Extraction | null; match: MatchView | null
  events: { seq: number; ts: string; stage: string; type: string; status: string | null; summary: string }[]
  human_actions: { actor: string; action: string; detail: string | null; comment: string | null; ts: string }[]
  available_actions: ActionOption[]
  demo: { scenario: string; decision: Decision } | null
  who_can_act: { role: string; people: string[] } | null
}

export interface RunEvent {
  run_id: number | null; seq?: number; ts?: string; stage: string; type: string; status?: CheckStatus | null
  summary: string; payload?: { ms?: number; checks?: StageState['checks'] } | null; replay?: boolean
}

export interface Person { name: string; title: string; roles: string[] }
export interface Health { ok: boolean; runs: number; reader: string; providers: string[]; ai_available: boolean; people: Person[]; policy_version: string; worker_busy: number }

/** 'llm' = AI reader, 'offline' = built-in reader (layout rules + Tesseract OCR). */
export type ReaderChoice = 'llm' | 'offline'
const withReader = (path: string, reader?: ReaderChoice) => reader ? `${path}?reader=${reader}` : path

export interface DemoItem {
  id: string; file: string; scenario: string; scan: boolean; expected: Decision
  human: { action: string; po: string; then: Decision } | null
  last_run: { id: number; decision: Decision | null; status: string } | null
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init)
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try { const j = await res.json(); if (j?.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail) } catch { /* keep status text */ }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

const post = <T,>(path: string, body?: unknown) =>
  http<T>(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body ?? {}) })

export const api = {
  health: () => http<Health>('/api/health'),
  runs: () => http<RunSummary[]>('/api/runs'),
  run: (id: number) => http<RunDetail>(`/api/runs/${id}`),
  demo: () => http<DemoItem[]>('/api/demo'),
  runDemo: (id: string, reader?: ReaderChoice) => post<{ id: number; file: string }>(withReader(`/api/demo/${id}/run`, reader)),
  runAllDemo: (reader?: ReaderChoice) => post<{ id: number; file: string }[]>(withReader('/api/demo/run-all', reader)),
  upload: (files: File[], reader?: ReaderChoice) => {
    const form = new FormData()
    files.forEach(f => form.append('files', f))
    return http<{ id: number; file: string }[]>(withReader('/api/runs', reader), { method: 'POST', body: form })
  },
  act: (id: number, body: { action: string; po?: string; comment?: string; actor: string }) => post<unknown>(`/api/runs/${id}/actions`, body),
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  dashboard: () => http<any>('/api/dashboard'),
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  policy: () => http<any>('/api/policy'),
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  simulate: (changes: Record<string, unknown>) => post<any>('/api/policy/simulate', { changes }),
  applyPolicy: (changes: Record<string, unknown>) => post<{ version: string }>('/api/policy/apply', { changes }),
  reset: () => post<{ seed_runs: number }>('/api/reset'),
}

// `copy` is part of the URL so the browser never shows a cached original where the de-skewed copy is meant.
export const pageUrl = (runId: number, n: number, w = 1400, copy: 'original' | 'deskewed' = 'original') =>
  `/api/runs/${runId}/pages/${n}?w=${w}&copy=${copy}${copy === 'original' ? '&original=true' : ''}`
