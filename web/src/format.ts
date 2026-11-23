import type { Decision } from './types'

const eur = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })

export function money(v: unknown): string {
  const n = typeof v === 'string' ? Number(v) : typeof v === 'number' ? v : NaN
  return Number.isFinite(n) ? eur.format(n) : '—'
}

export function date(v: string | null | undefined): string {
  if (!v) return '—'
  const d = new Date(v)
  return Number.isNaN(d.getTime()) ? v : d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function decisionLabel(d: Decision, needsInfo: boolean): string {
  if (needsInfo) return 'falta info'
  if (d === 'go') return 'GO'
  if (d === 'no_go') return 'NO-GO'
  return 'sin decisión'
}

export function decisionClass(d: Decision, needsInfo: boolean): string {
  if (needsInfo) return 'badge info'
  if (d === 'go') return 'badge go'
  if (d === 'no_go') return 'badge nogo'
  return 'badge none'
}

export const FIELD_NAMES: Record<string, string> = {
  contract_object: 'Objeto',
  budget_eur: 'Presupuesto base (sin IVA)',
  estimated_value_eur: 'Valor estimado',
  duration_months: 'Duración inicial (meses)',
  max_duration_months: 'Duración máxima (meses)',
  submission_deadline: 'Plazo de ofertas',
  economic_solvency: 'Solvencia económica',
  technical_solvency: 'Solvencia técnica',
  certifications: 'Certificaciones',
  classification: 'Clasificación',
  required_staff: 'Personal exigido',
  execution_place: 'Lugar de ejecución',
  award_criteria: 'Criterios de adjudicación',
}

export const NODE_NAMES: Record<string, string> = {
  screen: 'Reglas del perfil (CPV, importe, plazo, región)',
  load_documents: 'Pliegos',
  retrieve: 'Búsqueda híbrida en los pliegos',
  extract: 'Extracción con citas',
  requirements: 'Requisitos comprobados por código',
  decide: 'Decisión go / no-go',
}

/** A field value, short and readable. */
export function show(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return Number.isInteger(v) ? v.toLocaleString('es-ES') : v.toLocaleString('es-ES', { maximumFractionDigits: 2 })
  if (typeof v === 'string') return v
  if (Array.isArray(v)) {
    if (v.length === 0) return 'ninguno'
    return v.map((x) => (typeof x === 'object' && x !== null ? describe(x as Record<string, unknown>) : String(x))).join(' · ')
  }
  if (typeof v === 'object') {
    const o = v as Record<string, unknown>
    if (Array.isArray(o.requirements)) {
      const reqs = (o.requirements as { alternatives?: Record<string, unknown>[] }[])
        .map((r) => (r.alternatives ?? []).map(describe))
        .filter((alts) => alts.length > 0)
        .map((alts) => (alts.length > 1 ? `(${alts.join(' — o bien — ')})` : alts[0]))
      return reqs.length ? reqs.join(' + ') : 'no exigida'
    }
    if (typeof o.status === 'string' && 'value' in o) {
      const status: Record<string, string> = { required: 'exigida', alternative: 'alternativa a la solvencia', not_required: 'no exigida' }
      const label = status[o.status] ?? o.status
      return o.value ? `${String(o.value)} (${label})` : label
    }
    if (Array.isArray(o.criteria)) {
      const crit = (o.criteria as Record<string, unknown>[]).map(describe)
      return crit.length ? crit.join(o.any_of ? ' — o bien — ' : ' + ') : 'no exigida'
    }
    return describe(o)
  }
  return String(v)
}

const KINDS: Record<string, string> = {
  turnover: 'volumen de negocios',
  insurance: 'seguro RC',
  net_worth: 'patrimonio neto',
  similar_services: 'servicios similares',
  works_list: 'relación de trabajos',
  staff: 'medios personales',
  other: 'otro requisito',
}

function describe(o: Record<string, unknown>): string {
  if ('kind' in o) {
    const k = KINDS[String(o.kind)] ?? String(o.kind)
    if (typeof o.amount_eur === 'number') return `${k} ≥ ${money(o.amount_eur)}`
    if (typeof o.multiple === 'number') return `${k} ≥ ${o.multiple}× ${o.base ?? ''}`
    return k
  }
  if ('criterion' in o) return `${String(o.criterion)}${o.weight != null ? ` (${String(o.weight)})` : ''}`
  return Object.entries(o)
    .filter(([, x]) => x !== null && x !== undefined && x !== '')
    .map(([key, x]) => `${key}: ${typeof x === 'object' ? JSON.stringify(x) : String(x)}`)
    .join(', ')
}
