// Shapes of the Licita API (src/licita/api.py). Kept by hand: the API is small.

export type Status = 'candidate' | 'discarded' | 'needs_info'
export type Stage = 'nueva' | 'interesa' | 'preparando' | 'presentada' | 'ganada' | 'perdida' | 'no_interesa'
export type Reason = 'actividad' | 'presupuesto' | 'plazo' | 'solvencia' | 'zona' | 'capacidad' | 'otro'

export interface Citation {
  chunk: string
  page: number
  quote: string
}

export interface Con {
  reason: string
  kind: 'requisito_excluyente' | 'juicio' | string
  citation: Citation | null
  fact_key: string | null
  proven: boolean
}

export interface Outcome {
  decision: 'go' | 'no_go' | null
  status: Status
  route: 'auto' | 'review'
  by: 'rules' | 'requirements' | 'model' | 'none'
  reason: string
  confidence: number | null
  citation: Citation | null
  needs_info: ({ key: string; why: string } | string)[]
  facts_used?: number[]
  pros?: string[]
  cons?: Con[]
}

export interface TenderRow {
  number: string
  title: string
  status: Status
  decision: 'go' | 'no_go' | null
  decided_by: string
  confidence: number | null
  reason: string
  needs_info: string[]
  pros: number
  cons: number
  proven: boolean
  stage: Stage
  trashed_at: string | null
  discard?: { reason: Reason; text: string } | null // the company's reason, in the trash
  expires_at: string | null
  updated_at: string | null
  cost_usd: number
  buyer?: string | null
  url?: string | null
  budget_eur?: number | string | null
  estimated_value_eur?: number | string | null
  deadline?: string | null
  cpvs?: string[]
  nuts?: string | null
}

export interface FieldResult {
  value: unknown
  check: string
  citation: Citation | null
}

export interface Requirement {
  name: string
  verdict: 'pass' | 'fail' | 'open'
  reason: string
  citation: Citation | null
}

export interface HistoryItem {
  kind: string
  at: string
  [k: string]: unknown
}

export interface DocumentInfo {
  name: string
  doc: string
  bytes: number
}

export interface TenderDetail extends TenderRow {
  outcome: Outcome
  fields: Record<string, FieldResult>
  requirements: Requirement[]
  events: ({ node: string } & Record<string, unknown>)[]
  notes: string
  history: HistoryItem[]
  documents: DocumentInfo[]
  calls: { role: string; model: string; input_tokens: number; output_tokens: number; usd: string }[]
}

export interface Suggestion {
  id: number
  number: string
  reason: Reason
  key: string
  value: Record<string, unknown>
  note: string
  status: 'pending' | 'accepted' | 'dismissed'
  fact_id: number | null
}

export interface JsonSchema {
  type?: string | string[]
  description?: string
  properties?: Record<string, JsonSchema>
  items?: JsonSchema
  required?: string[]
}

export interface FactKey {
  key: string
  kind: 'capability' | 'preference'
  description: string
  question: string
  schema: JsonSchema
  fact: {
    value: Record<string, unknown>
    status: 'complete' | 'incomplete' | 'stale'
    source: string
    at: string
    origin_tender: string | null
  } | null
}

export interface Question {
  id: number
  key: string
  status: string
  tenders: string[] // the tenders whose current analysis waits on it
  titles: Record<string, string>
  known: boolean // the topic already has a complete fact: it asks for a detail more
  turns: { role: 'licita' | 'company'; text: string }[]
}

export interface Company {
  name: string
  city: string
  summary: string
  cpv_prefixes: string[]
  budget_eur: { min: number; max: number }
  regions: string[]
  languages: string[]
  solvency: Record<string, unknown>
  keys: FactKey[]
  questions: Question[]
  suggestions: Suggestion[]
  live: boolean
}

export type JobEventType =
  | 'start'
  | 'step'
  | 'step_done'
  | 'log'
  | 'warn'
  | 'tender_start'
  | 'node'
  | 'tender_done'
  | 'done'
  | 'error'

export interface JobEvent {
  seq: number
  type: JobEventType
  message: string
  at: string
  step?: string
  number?: string
  node?: string
  detail?: string
  status?: Status
  decision?: 'go' | 'no_go' | null
  decided_by?: string
  proven?: boolean
  title?: string
  index?: number
  total?: number
  counts?: Record<Status, number>
  analysed?: string[]
  pending?: number
  open?: number
  sector?: number
  candidates?: number
}

export interface JobInfo {
  id: string
  status: 'running' | 'done' | 'error' | 'lost'
  started_at: string
}
