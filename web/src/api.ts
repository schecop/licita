import type { Knowledge, Outcome, TenderDetail, TenderRow } from './types'

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return (await r.json()) as T
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return (await r.json()) as T
}

export const api = {
  tenders: () => get<TenderRow[]>('/api/tenders'),
  tender: (n: string) => get<TenderDetail>(`/api/tenders/${n}`),
  knowledge: () => get<Knowledge>('/api/questions'),
  review: (n: string, decision: 'go' | 'no_go', reason: string, reviewedBy: string) =>
    post(`/api/tenders/${n}/review`, { decision, reason, reviewed_by: reviewedBy }),
  answer: (id: number, text: string) =>
    post<{ status: string; question?: string; missing?: string[] }>(`/api/questions/${id}/answer`, { text }),
}

export type ProgressEvent =
  | { kind: 'start'; mode: string }
  | { kind: 'node'; node: string; detail: Record<string, unknown> }
  | { kind: 'done'; outcome: Outcome }
  | { kind: 'error'; message: string }

/** Server-sent progress of the analysis graph; returns a function that stops it. */
export function progress(n: string, onEvent: (e: ProgressEvent) => void): () => void {
  const source = new EventSource(`/api/tenders/${n}/progress`)
  source.addEventListener('start', (m) => {
    const d = JSON.parse((m as MessageEvent<string>).data) as { mode: string }
    onEvent({ kind: 'start', mode: d.mode })
  })
  source.addEventListener('node', (m) => {
    const d = JSON.parse((m as MessageEvent<string>).data) as { node: string } & Record<string, unknown>
    const { node, ...detail } = d
    onEvent({ kind: 'node', node, detail })
  })
  source.addEventListener('done', (m) => {
    onEvent({ kind: 'done', outcome: JSON.parse((m as MessageEvent<string>).data) as Outcome })
    source.close()
  })
  source.addEventListener('error', () => {
    if (source.readyState === EventSource.CLOSED) return
    onEvent({ kind: 'error', message: 'conexión perdida' })
    source.close()
  })
  return () => source.close()
}
