// Shapes of the Licita API (src/licita/api.py). Kept by hand: the API is small.

export type Decision = 'go' | 'no_go' | null

export interface Citation {
  chunk: string
  page: number
  quote: string
}

export interface Outcome {
  decision: Decision
  route: 'auto' | 'review'
  by: 'rules' | 'requirements' | 'model' | 'none'
  reason: string
  confidence: number | null
  citation: Citation | null
  needs_info: { key: string; why: string }[] | string[]
  facts_used?: number[]
}

export interface TenderRow {
  number: string
  title: string
  decision: Decision
  route: 'auto' | 'review'
  decided_by: string
  confidence: number | null
  needs_info: string[]
  reviewed: boolean
  buyer?: string | null
  url?: string | null
  budget_eur?: number | string | null
  estimated_value_eur?: number | string | null
  deadline?: string | null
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

export interface Review {
  decision: 'go' | 'no_go'
  reason: string
  reviewed_by: string
  reviewed_at: string
}

export interface TenderDetail extends Omit<TenderRow, 'decision' | 'route' | 'decided_by' | 'confidence' | 'needs_info' | 'reviewed'> {
  outcome: Outcome
  fields: Record<string, FieldResult>
  requirements: Requirement[]
  events: ({ node: string } & Record<string, unknown>)[]
  review: Review | null
}

export interface Question {
  id: number
  key: string
  status: string
  tenders: string[]
  turns: { role: 'licita' | 'company'; text: string }[]
}

export interface Fact {
  key: string
  status: string
  value: Record<string, unknown>
  source: string
  at: string
}

export interface Knowledge {
  questions: Question[]
  facts: Fact[]
  live: boolean
}
