import type { Company, JobInfo, Outcome, Question, Reason, Stage, Suggestion, TenderDetail, TenderRow } from './types'

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!r.ok) {
    let detail = await r.text()
    try {
      detail = (JSON.parse(detail) as { detail?: string }).detail ?? detail
    } catch {
      /* plain text */
    }
    throw new Error(detail || `${r.status}`)
  }
  return (await r.json()) as T
}

export const api = {
  tenders: () => call<TenderRow[]>('GET', '/api/tenders'),
  trash: () => call<TenderRow[]>('GET', '/api/trash'),
  tender: (n: string) => call<TenderDetail>('GET', `/api/tenders/${n}`),
  setState: (n: string, patch: { stage?: Stage; notes?: string; trashed?: boolean }) =>
    call<TenderRow>('PATCH', `/api/tenders/${n}/state`, patch),
  feedback: (n: string, reason: Reason, text: string, action: 'trash' | 'no_interesa') =>
    call<{ tender: TenderRow; suggestion: Suggestion | null }>('POST', `/api/tenders/${n}/feedback`, {
      reason,
      text,
      action,
    }),
  documentUrl: (n: string, name: string) => `/api/tenders/${n}/documents/${encodeURIComponent(name)}`,
  company: () => call<Company>('GET', '/api/company'),
  putFact: (key: string, value: Record<string, unknown>) =>
    call<{ status: string; missing: string[] }>('PUT', `/api/company/facts/${key}`, { value }),
  resolveSuggestion: (id: number, accept: boolean, value?: Record<string, unknown>) =>
    call<Suggestion>('POST', `/api/company/suggestions/${id}`, { accept, value }),
  answer: (id: number, text: string) =>
    call<{ status: string; question?: string; missing?: string[] }>('POST', `/api/questions/${id}/answer`, { text }),
  search: () => call<JobInfo>('POST', '/api/search', {}),
  jobs: () => call<{ active: JobInfo | null; recent: JobInfo[] }>('GET', '/api/jobs'),
  questions: () => call<{ questions: Question[]; live: boolean }>('GET', '/api/questions'),
  health: () => call<{ ok: boolean; live: boolean; today: string | null }>('GET', '/api/health'),
}

export type ReplayEvent =
  | { kind: 'start'; mode: string }
  | { kind: 'node'; node: string; detail: Record<string, unknown> }
  | { kind: 'done'; outcome: Outcome }
  | { kind: 'error'; message: string }

/** One tender's saved analysis replayed over SSE (the landing demo); returns a stop function. */
export function replay(n: string, onEvent: (e: ReplayEvent) => void, pace = 0.9): () => void {
  const source = new EventSource(`/api/tenders/${n}/progress?pace=${pace}`)
  const data = (m: Event) => JSON.parse((m as MessageEvent<string>).data) as Record<string, unknown>
  source.addEventListener('start', (m) => onEvent({ kind: 'start', mode: String(data(m).mode) }))
  source.addEventListener('node', (m) => {
    const { node, ...detail } = data(m)
    onEvent({ kind: 'node', node: String(node), detail })
  })
  source.addEventListener('done', (m) => {
    onEvent({ kind: 'done', outcome: data(m) as unknown as Outcome })
    source.close()
  })
  source.addEventListener('error', () => {
    if (source.readyState === EventSource.CLOSED) return
    onEvent({ kind: 'error', message: 'Se ha perdido la conexión' })
    source.close()
  })
  return () => source.close()
}
