import { shifted } from './clock'
import type { Citation, Con, Outcome, Reason, Requirement, Stage, Status, TenderRow } from './types'

const eur = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })

function num(v: unknown): number {
  return typeof v === 'string' ? Number(v) : typeof v === 'number' ? v : NaN
}

export function money(v: unknown): string {
  const n = num(v)
  return Number.isFinite(n) ? eur.format(n) : '—'
}

/** 25.785 € → «25,8 k€», 1.226.050 € → «1,23 M€». */
export function moneyShort(v: unknown): string {
  const n = num(v)
  if (!Number.isFinite(n)) return '—'
  if (n >= 1e6) return `${(n / 1e6).toLocaleString('es-ES', { maximumFractionDigits: 2 })} M€`
  if (n >= 1e3) return `${(n / 1e3).toLocaleString('es-ES', { maximumFractionDigits: 1 })} k€`
  return eur.format(n)
}

export function date(v: string | null | undefined, opts: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }): string {
  if (!v) return '—'
  const d = new Date(v)
  return Number.isNaN(d.getTime()) ? v : d.toLocaleDateString('es-ES', opts)
}

export function dateTime(v: string | null | undefined): string {
  if (!v) return '—'
  const d = new Date(v)
  return Number.isNaN(d.getTime()) ? v : d.toLocaleString('es-ES', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

/** An event time (search, history, trash), in the demo's calendar: see lib/clock. */
export function eventTime(v: string | null | undefined): string {
  return dateTime(shifted(v))
}

/** Whole days from `today` to `v` (negative when past). */
export function daysUntil(v: string | null | undefined, today: Date = new Date()): number | null {
  if (!v) return null
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return null
  const a = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
  const b = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())
  return Math.round((b - a) / 86_400_000)
}

export function daysLabel(days: number | null): string {
  if (days === null) return 'sin plazo'
  if (days < 0) return `cerró hace ${-days} d`
  if (days === 0) return 'cierra hoy'
  if (days === 1) return 'cierra mañana'
  return `${days} días`
}

export const STATUS: Record<Status, { label: string; short: string; tone: string; dot: string; soft: string; text: string }> = {
  candidate: { label: 'Candidata', short: 'Candidata', tone: 'candidate', dot: 'bg-candidate', soft: 'bg-candidate-soft', text: 'text-candidate' },
  needs_info: { label: 'Falta un dato', short: 'Falta un dato', tone: 'question', dot: 'bg-question', soft: 'bg-question-soft', text: 'text-question' },
  discarded: { label: 'Descartada', short: 'Descartada', tone: 'discarded', dot: 'bg-discarded', soft: 'bg-discarded-soft', text: 'text-discarded' },
}

/** What the company sees, one step finer than the status: a candidate either fits (a go) or is
 * kept only because a no-go was not proven (doubtful); a discard either rests on a proof checked
 * by code (a rule, a requirement, a proven excluding requirement) or on the model's confidence. */
export type Verdict = 'fits' | 'doubtful' | 'question' | 'proven' | 'discarded'

export function verdictOf(t: Pick<TenderRow, 'status' | 'decision' | 'decided_by' | 'proven'>): Verdict {
  if (t.status === 'needs_info') return 'question'
  if (t.status === 'discarded') return t.proven || t.decided_by === 'rules' || t.decided_by === 'requirements' ? 'proven' : 'discarded'
  return t.decision === 'go' ? 'fits' : 'doubtful'
}

export const VERDICT: Record<Verdict, { label: string; hint: string; dot: string; soft: string; text: string; ring?: string }> = {
  fits: { label: 'Encaja', hint: 'El perfil de la empresa encaja con lo que pide el pliego', dot: 'bg-candidate', soft: 'bg-candidate-soft', text: 'text-candidate' },
  doubtful: {
    label: 'Dudosa',
    hint: 'Hay un motivo en contra, pero sin prueba: Licita no la descarta y la deja para revisión',
    dot: 'bg-transparent ring-2 ring-inset ring-candidate',
    soft: 'bg-muted',
    text: 'text-foreground',
  },
  question: { label: 'Falta un dato', hint: 'Falta un dato de la empresa para decidir', dot: 'bg-question', soft: 'bg-question-soft', text: 'text-question' },
  proven: { label: 'Descartada con prueba', hint: 'La cláusula y el dato que la contradice, comprobados por código', dot: 'bg-discarded', soft: 'bg-discarded-soft', text: 'text-discarded' },
  discarded: { label: 'Descartada', hint: 'Descartada con la cláusula citada y confianza alta', dot: 'bg-discarded', soft: 'bg-discarded-soft', text: 'text-discarded' },
}

/** The citation a decision rests on: its own, or else the clause of its first proven con. */
export function decisionCitation(o: Outcome): Citation | null {
  return o.citation ?? (o.cons ?? []).find((c: Con) => c.proven && c.citation)?.citation ?? null
}

/** A candidate's fit in words, not a bare self-reported number. */
export function fitLabel(o: Outcome): string | null {
  if (o.by !== 'model' || o.status !== 'candidate' || o.confidence == null) return null
  if (o.decision === 'go') return o.confidence >= 0.7 ? 'Encaje probable' : 'Encaje con dudas'
  return 'Descarte sin prueba'
}

const eurNum = (s: string) => Number(s.replace(/,/g, '')).toLocaleString('es-ES')
const KIND_ES: Record<string, string> = {
  turnover: 'volumen de negocios',
  insurance: 'seguro de responsabilidad civil',
  net_worth: 'patrimonio neto',
  'similar services': 'servicios similares',
}

/** A requirement check in Spanish, for the company: one sentence, plus the figures behind it.
 * The code writes its reasons for the log (English, every alternative): this reads them. */
export function explainRequirement(r: Requirement): { text: string; figures: string[] } {
  const figures: string[] = []
  const seen = new Set<string>()
  for (const m of r.reason.matchAll(/(turnover|insurance|net_worth|similar services) €([\d,]+)[^:;]*?:\s*(?:company €([\d,]+)|amount met \(best year (\d{4}) €([\d,]+))/g)) {
    const kind = KIND_ES[m[1]] ?? m[1]
    const line = m[3]
      ? `${kind}: exigido ${eurNum(m[2])} €, la empresa acredita ${eurNum(m[3])} €`
      : `${kind}: exigido ${eurNum(m[2])} €, mejor año de la empresa (${m[4]}): ${eurNum(m[5])} €`
    if (!seen.has(line)) {
      seen.add(line)
      figures.push(line)
    }
  }
  if (/net_worth positive: company €([\d,]+)/.test(r.reason) && !figures.some((f) => f.startsWith('patrimonio'))) {
    figures.push(`patrimonio neto positivo: la empresa acredita ${eurNum(/net_worth positive: company €([\d,]+)/.exec(r.reason)![1])} €`)
  }
  const none = r.reason.includes('requires none')
  if (r.name === 'economic_solvency' || r.name === 'technical_solvency') {
    const what = r.name === 'economic_solvency' ? 'la solvencia económica' : 'la solvencia técnica'
    if (none) return { text: `El pliego no exige ${what}.`, figures }
    if (r.verdict === 'pass') return { text: `La empresa cumple ${what} que pide el pliego.`, figures }
    if (r.verdict === 'fail') return { text: `La empresa no alcanza ${what} que exige el pliego.`, figures }
    if (r.name === 'technical_solvency' && r.reason.includes('amount met'))
      return { text: 'El importe de servicios similares está cubierto; queda por valorar si los proyectos de la empresa son «similares» tal como los define el pliego.', figures }
    return { text: `No se ha podido comprobar del todo ${what}: el pliego la pide de una forma que el código no mide (abierto).`, figures }
  }
  if (r.name.startsWith('certification ')) {
    const cert = r.name.slice('certification '.length)
    if (r.verdict === 'pass') return { text: `El pliego exige ${cert}: la empresa la tiene.`, figures }
    if (r.verdict === 'fail') return { text: `El pliego exige ${cert}: no consta en el perfil de la empresa.`, figures }
    return { text: `El pliego pide ${cert}: no consta en el perfil, queda abierto.`, figures }
  }
  return { text: humanize(r.reason), figures }
}

export const STAGES: { id: Stage; label: string; hint: string }[] = [
  { id: 'nueva', label: 'Nueva', hint: 'Pendiente de revisar' },
  { id: 'interesa', label: 'Interesa', hint: 'Vale la pena estudiarla' },
  { id: 'preparando', label: 'Preparando oferta', hint: 'Documentación de la oferta en preparación' },
  { id: 'presentada', label: 'Presentada', hint: 'Oferta enviada, a la espera' },
  { id: 'ganada', label: 'Ganada', hint: 'Adjudicada a la empresa' },
  { id: 'perdida', label: 'Perdida', hint: 'Adjudicada a otro licitador' },
  { id: 'no_interesa', label: 'No interesa', hint: 'Decidisteis no presentaros' },
]
export const STAGE_LABEL: Record<Stage, string> = Object.fromEntries(STAGES.map((s) => [s.id, s.label])) as Record<Stage, string>

export const REASONS: { id: Reason; label: string; hint: string }[] = [
  { id: 'actividad', label: 'Fuera de la actividad de la empresa', hint: 'Licita aprenderá qué servicios no presta la empresa' },
  { id: 'presupuesto', label: 'Presupuesto', hint: 'Demasiado pequeño o demasiado grande' },
  { id: 'zona', label: 'Zona / presencialidad', hint: 'Sin capacidad de servicio en esa zona' },
  { id: 'solvencia', label: 'Solvencia o certificaciones', hint: 'Sirve para revisar el análisis' },
  { id: 'plazo', label: 'Plazo', hint: 'No da tiempo a preparar la oferta' },
  { id: 'capacidad', label: 'Sin capacidad ahora', hint: 'Temporal: no modifica el perfil' },
  { id: 'otro', label: 'Otro motivo', hint: 'Indicar el motivo abajo' },
]

export const FIELD_NAMES: Record<string, string> = {
  contract_object: 'Objeto del contrato',
  budget_eur: 'Presupuesto base (sin IVA)',
  estimated_value_eur: 'Valor estimado',
  duration_months: 'Duración inicial',
  max_duration_months: 'Duración máxima',
  submission_deadline: 'Fin de plazo de ofertas',
  economic_solvency: 'Solvencia económica',
  technical_solvency: 'Solvencia técnica',
  certifications: 'Certificaciones',
  classification: 'Clasificación',
  required_staff: 'Personal exigido',
  execution_place: 'Lugar de ejecución',
  award_criteria: 'Criterios de adjudicación',
}

export const CHECK_LABEL: Record<string, string> = {
  verified: 'cita verificada',
  explicit_none: 'el pliego dice que no hay',
  not_found: 'no encontrado en los pliegos',
  bad_quote: 'cita no verificada',
  unverified: 'sin verificar',
}

export const NODES: { id: string; label: string; what: string }[] = [
  { id: 'screen', label: 'Reglas de la empresa', what: 'CPV, importe, plazo y zona, por código' },
  { id: 'load_documents', label: 'Pliegos', what: 'Pliego administrativo y técnico' },
  { id: 'retrieve', label: 'Búsqueda en los pliegos', what: 'Búsqueda híbrida y reordenado' },
  { id: 'extract', label: 'Extracción con citas', what: '13 campos, cada uno con su cita' },
  { id: 'requirements', label: 'Requisitos frente al perfil', what: 'Solvencia y certificaciones, por código' },
  { id: 'decide', label: 'Decisión', what: 'Razones a favor y en contra, con pruebas' },
]

export const DOC_LABEL: Record<string, string> = {
  PCAP: 'Pliego administrativo',
  PPT: 'Pliego técnico',
}
export function docOf(chunk: string): string {
  return chunk.split(':')[0]
}

export const KEY_LABEL: Record<string, string> = {
  'delivery.onsite': 'Trabajo presencial',
  'services.lines': 'Servicios que presta la empresa',
  'tech.stack': 'Tecnologías',
  'vendors.partnerships': 'Acuerdos con fabricantes',
  'staff.certifications': 'Certificaciones del equipo',
  'staff.profiles': 'Perfiles del equipo',
  'track_record.projects': 'Proyectos realizados',
  'commercial.terms': 'Condiciones comerciales',
  'finance.solvency': 'Solvencia de la empresa',
}

/** The CPV divisions the profile uses, by name (the profile's own comments, Reglamento CPV). */
export const CPV_LABEL: Record<string, string> = {
  '72200000': 'Programación y consultoría de software',
  '72300000': 'Servicios relacionados con datos',
  '72260000': 'Servicios relacionados con el software',
  '72600000': 'Apoyo informático y consultoría',
}

export const SOURCE_LABEL: Record<string, string> = {
  onboarding: 'alta',
  question: 'respuesta a Licita',
  correction: 'corrección',
  manual: 'editado en el perfil',
}

const TERMS: [RegExp, string][] = [
  [/solvency not established from the pliegos/g, 'solvencia no establecida en los pliegos'],
  [/the pliego requires none/g, 'el pliego no exige ninguna'],
  [/every project counted/g, 'contando todos los proyectos'],
  [/amount met/g, 'importe cubierto'],
  [/best year/g, 'mejor año'],
  [/by year/g, 'por año'],
  [/similar services/g, 'servicios similares'],
  [/works_list/g, 'relación de trabajos'],
  [/economic_solvency/g, 'solvencia económica'],
  [/technical_solvency/g, 'solvencia técnica'],
  [/estimated_value/g, 'valor estimado'],
  [/annual_value/g, 'valor anual'],
  [/net_worth/g, 'patrimonio neto'],
  [/turnover/g, 'volumen de negocios'],
  [/insurance/g, 'seguro RC'],
  [/\bbudget\b/g, 'presupuesto'],
  [/\bstaff\b/g, 'medios personales'],
  [/\bother\b/g, 'otro'],
  [/no amount/g, 'sin importe'],
  [/\bunknown\b/g, 'desconocido'],
  [/\bpositive\b/g, 'positivo'],
  [/bad_quote/g, 'cita no verificada'],
  [/not_found/g, 'no encontrada'],
  [/certification /g, 'certificación '],
  [/requires (.+?): not held/g, 'exige $1: no consta'],
  [/requires (.+?): held/g, 'exige $1: la empresa la tiene'],
  [/requires (.+?): company is (.+?)(?=;|$)/g, 'exige $1: la empresa tiene $2'],
  [/\brequires\b/g, 'exige'],
  [/company/g, 'empresa'],
  [/ OR /g, ' o '],
  [/\[pass\]/g, '✓'],
  [/\[fail\]/g, '✗'],
  [/\[open\]/g, '(abierto)'],
]

/** The code's reasons (rules, requirements) are written for the log, in English: in Spanish. */
export function humanize(text: string): string {
  let out = text.replace(/€([\d,]+)/g, (_, d: string) => `${Number(d.replace(/,/g, '')).toLocaleString('es-ES')} €`)
  for (const [re, to] of TERMS) out = out.replace(re, to)
  return out
}

export function requirementName(name: string): string {
  if (name === 'economic_solvency') return 'Solvencia económica'
  if (name === 'technical_solvency') return 'Solvencia técnica'
  if (name.startsWith('certification ')) return `Certificación ${name.slice('certification '.length)}`
  return name
}

/** A one-line reason for a list row: the model's sentence, or the code's reason in Spanish. */
export function rowReason(reason: string, by: string): string {
  if (by !== 'rules' && by !== 'requirements') return reason.replace(/\s*\[[a-z :]+\]\s*$/i, '')
  const parts = reason.split(/;\s*/).map((p) => p.split(':')[0]).filter(Boolean)
  if (reason.startsWith('solvency not established')) return 'No se ha podido establecer la solvencia exigida en los pliegos: queda como candidata para su revisión.'
  const names = [...new Set(parts.map((p) => requirementName(p.trim())))]
  return `El pliego exige ${names.slice(0, 3).join(', ')}${names.length > 3 ? ` y ${names.length - 3} más` : ''}, y el perfil de la empresa no lo cumple.`
}

const KINDS: Record<string, string> = {
  turnover: 'volumen de negocios',
  insurance: 'seguro de responsabilidad civil',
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
    if (typeof o.multiple === 'number') return `${k} ≥ ${o.multiple}× ${humanize(String(o.base ?? ''))}`
    if (typeof o.text === 'string') return `${k}: ${o.text}`
    return k
  }
  if ('criterion' in o) return `${String(o.criterion)}${o.weight != null ? ` (${String(o.weight)})` : ''}`
  if ('role' in o || 'profile' in o) {
    const name = String(o.role ?? o.profile)
    const count = typeof o.count === 'number' ? `${o.count} × ` : ''
    return `${count}${name}`
  }
  return Object.entries(o)
    .filter(([, x]) => x !== null && x !== undefined && x !== '' && typeof x !== 'object')
    .map(([, x]) => String(x))
    .join(', ')
}

/** A field value, short and readable. */
export function show(v: unknown, field?: string): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') {
    if (field?.endsWith('_eur')) return money(v)
    if (field?.endsWith('_months')) return `${v.toLocaleString('es-ES')} meses`
    return Number.isInteger(v) ? v.toLocaleString('es-ES') : v.toLocaleString('es-ES', { maximumFractionDigits: 2 })
  }
  if (typeof v === 'string') {
    if (field === 'submission_deadline') return dateTime(v)
    if (field?.endsWith('_eur') && v.trim() !== '' && Number.isFinite(Number(v))) return money(v) // Decimals arrive as text
    return v
  }
  if (typeof v === 'boolean') return v ? 'sí' : 'no'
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

/** Award criteria as {name, weight} for a chart, when the field has weights. */
export function awardCriteria(v: unknown): { name: string; weight: number }[] {
  if (!Array.isArray(v)) return []
  return v
    .map((x) => x as Record<string, unknown>)
    .filter((x) => typeof x.weight === 'number')
    .map((x) => ({ name: String(x.criterion ?? x.name ?? ''), weight: x.weight as number }))
}

export function greeting(d: Date = new Date()): string {
  const h = d.getHours()
  return h < 13 ? 'Buenos días' : h < 20 ? 'Buenas tardes' : 'Buenas noches'
}
