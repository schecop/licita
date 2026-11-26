import {
  ArchiveRestore,
  BadgeCheck,
  CalendarClock,
  Check,
  ChevronDown,
  CircleHelp,
  FileSearch,
  FileText,
  Lightbulb,
  Scale,
  ShieldAlert,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from 'lucide-react'
import { motion } from 'motion/react'
import { createContext, useContext, useState, type ReactNode } from 'react'
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from 'recharts'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import {
  CHECK_LABEL,
  DOC_LABEL,
  FIELD_NAMES,
  KEY_LABEL,
  REASONS,
  STAGES,
  STAGE_LABEL,
  STATUS,
  VERDICT,
  awardCriteria,
  dateTime,
  daysLabel,
  daysUntil,
  decisionCitation,
  docOf,
  eventTime,
  explainRequirement,
  fitLabel,
  requirementName,
  rowReason,
  show,
  verdictOf,
} from '@/lib/format'
import { shifted } from '@/lib/clock'
import { getToday, invalidate } from '@/lib/hooks'
import type { Citation, HistoryItem, Reason, Requirement, Stage, Status, TenderDetail, TenderRow } from '@/lib/types'
import { Badge, Button, Card, Dialog, DialogContent, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, SectionTitle, Textarea, Tooltip, cn } from './ui'

// --- citations: any quote opens the pliego at its page ------------------------------------------

export const CitationContext = createContext<((c: Citation) => void) | null>(null)

export function CiteButton({ c, className, label }: { c: Citation | null; className?: string; label?: string }) {
  const open = useContext(CitationContext)
  if (!c) return null
  const doc = docOf(c.chunk)
  return (
    <button
      type="button"
      onClick={() => open?.(c)}
      disabled={!open}
      className={cn(
        'inline-flex items-center gap-1 rounded-md border border-border bg-muted/60 px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground transition-colors hover:border-primary/40 hover:text-primary disabled:hover:text-muted-foreground',
        className,
      )}
      title={open ? 'Ver en el pliego' : undefined}
    >
      <FileSearch className="size-3" />
      {label ?? `${doc} · p. ${c.page}`}
    </button>
  )
}

export function Quote({ c, className }: { c: Citation | null; className?: string }) {
  if (!c) return null
  return (
    <figure className={cn('group rounded-lg border-l-2 border-primary/50 bg-muted/50 py-2 pr-3 pl-3', className)}>
      <blockquote className="text-[13px] leading-relaxed text-foreground/85 italic">«{c.quote}»</blockquote>
      <figcaption className="mt-1.5 flex items-center gap-2 text-[11px] text-muted-foreground">
        <span>{DOC_LABEL[docOf(c.chunk)] ?? docOf(c.chunk)}, página {c.page}</span>
        <CiteButton c={c} label="ver en el pliego" />
      </figcaption>
    </figure>
  )
}

// --- status, stage, deadline --------------------------------------------------------------------

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  const s = STATUS[status]
  return (
    <Badge className={cn(s.soft, s.text, className)}>
      <span className={cn('size-1.5 rounded-full', s.dot)} />
      {s.label}
    </Badge>
  )
}

/** The status one step finer: «Encaja» / «Dudosa» for a candidate, «con prueba» for a discard. */
export function VerdictBadge({ t, className }: { t: Pick<TenderRow, 'status' | 'decision' | 'decided_by' | 'proven'>; className?: string }) {
  const v = VERDICT[verdictOf(t)]
  return (
    <Tooltip content={v.hint}>
      <Badge className={cn(v.soft, v.text, 'cursor-default', className)}>
        <span className={cn('size-2 rounded-full', v.dot)} />
        {v.label}
      </Badge>
    </Tooltip>
  )
}

export function VerdictDot({ t, className }: { t: Pick<TenderRow, 'status' | 'decision' | 'decided_by' | 'proven'>; className?: string }) {
  return <span className={cn('size-2 shrink-0 rounded-full', VERDICT[verdictOf(t)].dot, className)} />
}

export function StageBadge({ stage }: { stage: Stage }) {
  if (stage === 'nueva') return null
  const tone =
    stage === 'ganada' ? 'bg-candidate-soft text-candidate' : stage === 'perdida' || stage === 'no_interesa' ? 'bg-muted text-muted-foreground' : 'bg-primary-soft text-primary'
  return <Badge className={tone}>{STAGE_LABEL[stage]}</Badge>
}

export function DeadlinePill({ deadline, className }: { deadline?: string | null; className?: string }) {
  const d = daysUntil(deadline, getToday())
  const urgent = d !== null && d >= 0 && d <= 7
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs tabular', urgent ? 'font-medium text-danger' : 'text-muted-foreground', className)}>
      <CalendarClock className="size-3.5" />
      {daysLabel(d)}
    </span>
  )
}

export function StageMenu({ t, onChange, children }: { t: Pick<TenderRow, 'number' | 'stage'>; onChange?: (s: Stage) => void; children?: ReactNode }) {
  async function set(stage: Stage) {
    await api.setState(t.number, { stage })
    toast.success(`Movida a «${STAGE_LABEL[stage]}»`)
    onChange?.(stage)
    invalidate()
  }
  return (
    <Menu>
      <MenuTrigger asChild>
        {children ?? (
          <Button variant="secondary" size="sm">
            {STAGE_LABEL[t.stage]}
            <ChevronDown />
          </Button>
        )}
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Seguimiento de la empresa</MenuLabel>
        {STAGES.filter((s) => s.id !== 'no_interesa').map((s) => (
          <MenuItem key={s.id} onSelect={() => void set(s.id)}>
            {t.stage === s.id ? <Check /> : <span className="size-4" />}
            <div>
              <div>{s.label}</div>
              <div className="text-xs text-muted-foreground">{s.hint}</div>
            </div>
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  )
}

// --- discard with feedback ----------------------------------------------------------------------

export function DiscardDialog({ t, open, onOpenChange, onDone }: { t: Pick<TenderRow, 'number' | 'title' | 'stage'>; open: boolean; onOpenChange: (o: boolean) => void; onDone?: () => void }) {
  const [reason, setReason] = useState<Reason | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(skip = false) {
    setBusy(true)
    const before = t.stage
    const undo = {
      label: 'Deshacer',
      onClick: async () => {
        await api.setState(t.number, { trashed: false, stage: before })
        toast.success('Recuperada')
        invalidate()
      },
    }
    try {
      if (skip || !reason) {
        await api.setState(t.number, { trashed: true })
        toast('Movida a la papelera', { icon: <Trash2 className="size-4" />, action: undo, duration: 10_000 })
      } else {
        const r = await api.feedback(t.number, reason, text, 'trash')
        if (r.suggestion) {
          toast.success('Movida a la papelera. Licita propone actualizar vuestro perfil', {
            description: 'Revisad la propuesta en Empresa → Sugerencias.',
            icon: <Lightbulb className="size-4" />,
            action: undo,
            duration: 10_000,
          })
        } else {
          toast('Movida a la papelera, con vuestro motivo', { icon: <Check className="size-4" />, action: undo, duration: 10_000 })
        }
      }
      invalidate()
      onOpenChange(false)
      onDone?.()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="¿Por qué la descartáis?" description="Va a la papelera 30 días. Vuestro motivo enseña a Licita qué no os interesa; nada cambia en vuestro perfil sin que lo aceptéis.">
        <p className="mb-3 truncate rounded-lg bg-muted px-3 py-2 text-sm" title={t.title}>
          {t.title}
        </p>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Motivo">
          {REASONS.map((r) => (
            <button
              key={r.id}
              type="button"
              role="radio"
              aria-checked={reason === r.id}
              onClick={() => setReason(r.id)}
              className={cn(
                'rounded-xl border px-3 py-2.5 text-left transition-colors',
                reason === r.id ? 'border-primary bg-primary-soft' : 'border-border hover:bg-muted',
              )}
            >
              <div className="text-sm font-medium">{r.label}</div>
              <div className="text-xs text-muted-foreground">{r.hint}</div>
            </button>
          ))}
        </div>
        <Textarea className="mt-3" placeholder="Algo más que debamos saber (opcional)" value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} />
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => void send(true)}>
            Descartar sin motivo
          </Button>
          <Button variant="primary" disabled={busy || !reason} onClick={() => void send()}>
            <Trash2 /> Descartar con este motivo
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function TenderActions({ t, compact, onDiscarded }: { t: TenderRow; compact?: boolean; onDiscarded?: () => void }) {
  const [open, setOpen] = useState(false)
  if (t.trashed_at) {
    return (
      <Button
        variant="secondary"
        size="sm"
        onClick={async () => {
          await api.setState(t.number, { trashed: false })
          toast.success('Recuperada de la papelera')
          invalidate()
        }}
      >
        <ArchiveRestore /> Recuperar
      </Button>
    )
  }
  return (
    <div className="flex items-center gap-2">
      <StageMenu t={t} />
      <Tooltip content="Descartar (con motivo)">
        <Button variant="ghost" size={compact ? 'iconSm' : 'sm'} onClick={() => setOpen(true)} aria-label="Descartar">
          <Trash2 />
          {!compact && 'Descartar'}
        </Button>
      </Tooltip>
      <DiscardDialog t={t} open={open} onOpenChange={setOpen} onDone={onDiscarded} />
    </div>
  )
}

/** On a tender the company threw away: say so, and how long it can still come back. */
export function TrashedBanner({ t }: { t: TenderRow }) {
  if (!t.trashed_at) return null
  const left = daysUntil(shifted(t.expires_at), getToday())
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-muted px-4 py-3 text-sm">
      <Trash2 className="size-4 text-muted-foreground" />
      <span className="flex-1">En la papelera · se elimina en {left ?? '—'} días.</span>
      <TenderActions t={t} />
    </div>
  )
}

// --- the decision -------------------------------------------------------------------------------

const BY: Record<string, string> = {
  rules: 'por las reglas del perfil',
  requirements: 'por los requisitos comprobados por código',
  model: 'por el agente, con su cláusula',
  none: '',
}

export function DecisionCard({ d, className }: { d: TenderDetail; className?: string }) {
  const o = d.outcome
  const verdict = verdictOf(d)
  const v = VERDICT[verdict]
  const Icon = o.status === 'candidate' ? ShieldCheck : o.status === 'needs_info' ? CircleHelp : ShieldAlert
  const reason = rowReason(o.reason, o.by)
  const fit = fitLabel(o)
  const cite = decisionCitation(o)
  return (
    <Card className={cn('overflow-hidden', className)}>
      <div className={cn('flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3', v.soft)}>
        <Icon className={cn('size-5', v.text)} />
        <div className={cn('font-semibold', v.text)}>{verdict === 'fits' || verdict === 'doubtful' ? `Candidata · ${v.label.toLowerCase()}` : v.label}</div>
        <div className="text-xs text-muted-foreground">{BY[o.by]}</div>
        {fit && (
          <Tooltip content={`El modelo declara una confianza del ${Math.round((o.confidence ?? 0) * 100)} %. Es su estimación, no una medida: Licita solo descarta con una prueba comprobada por código o con confianza ≥ 90 %, y ante la duda deja la licitación como candidata.`}>
            <span className="ml-auto cursor-help rounded-full border border-border bg-card px-2 py-0.5 text-xs text-muted-foreground">{fit}</span>
          </Tooltip>
        )}
      </div>
      <div className="space-y-3 px-5 py-4">
        {cite && <Quote c={cite} />}
        <p className="text-[15px] leading-relaxed">{reason}</p>
        {verdict === 'doubtful' && <p className="rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">{v.hint}.</p>}
        {o.status === 'needs_info' && (
          <p className="rounded-lg bg-question-soft px-3 py-2 text-sm text-question">
            Para decidir, Licita necesita saber: {o.needs_info.map((x) => KEY_LABEL[typeof x === 'string' ? x : x.key] ?? (typeof x === 'string' ? x : x.key)).join(', ')}. Respondedlo en Perfil.
          </p>
        )}
      </div>
    </Card>
  )
}

export function ProsCons({ d }: { d: TenderDetail }) {
  const pros = d.outcome.pros ?? []
  const cons = d.outcome.cons ?? []
  if (!pros.length && !cons.length) return null
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card className="p-5">
        <SectionTitle>
          <span className="inline-flex items-center gap-1.5 text-candidate">
            <ThumbsUp className="size-3.5" /> A favor · {pros.length}
          </span>
        </SectionTitle>
        <ul className="space-y-2.5">
          {pros.map((p, i) => (
            <li key={i} className="flex gap-2 text-sm leading-relaxed">
              <Check className="mt-0.5 size-4 shrink-0 text-candidate" />
              <span>{p}</span>
            </li>
          ))}
        </ul>
      </Card>
      <Card className="p-5">
        <SectionTitle>
          <span className="inline-flex items-center gap-1.5 text-danger">
            <ThumbsDown className="size-3.5" /> En contra · {cons.length}
          </span>
        </SectionTitle>
        <ul className="space-y-3">
          {cons.map((c, i) => (
            <li key={i} className="text-sm leading-relaxed">
              <div className="flex gap-2">
                <X className="mt-0.5 size-4 shrink-0 text-danger" />
                <span>{c.reason}</span>
              </div>
              <div className="mt-1.5 ml-6 flex flex-wrap items-center gap-1.5">
                {c.proven ? (
                  <Tooltip content="Requisito excluyente con prueba: la cita del pliego se ha verificado y el dato de la empresa que lo contradice existe. Comprobado por código.">
                    <Badge className="bg-danger-soft text-danger">
                      <BadgeCheck className="size-3" /> probado
                    </Badge>
                  </Tooltip>
                ) : (
                  <Badge className="bg-muted text-muted-foreground">
                    <Scale className="size-3" /> {c.kind === 'requisito_excluyente' ? 'excluyente sin prueba' : 'juicio'}
                  </Badge>
                )}
                {c.fact_key && <Badge className="bg-muted text-muted-foreground">{KEY_LABEL[c.fact_key] ?? c.fact_key}</Badge>}
                <CiteButton c={c.citation} />
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

// --- the facts of the pliego --------------------------------------------------------------------

function duration(base: unknown, max: unknown): string {
  if (typeof base !== 'number') return '—'
  const extra = typeof max === 'number' ? max - base : 0
  return `${base} meses${extra > 0 ? ` + ${extra} de prórroga` : ''}`
}

export function KeyFacts({ d, className }: { d: TenderDetail; className?: string }) {
  const f = d.fields
  const items: { label: string; value: string; c?: Citation | null }[] = [
    { label: 'Presupuesto base', value: show(f.budget_eur?.value ?? d.budget_eur, 'budget_eur'), c: f.budget_eur?.citation },
    { label: 'Valor estimado', value: show(f.estimated_value_eur?.value ?? d.estimated_value_eur, 'estimated_value_eur'), c: f.estimated_value_eur?.citation },
    { label: 'Duración', value: duration(f.duration_months?.value, f.max_duration_months?.value), c: f.duration_months?.citation },
    { label: 'Fin de plazo', value: dateTime(d.deadline), c: f.submission_deadline?.citation },
  ]
  return (
    <div className={cn('grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border md:grid-cols-4', className)}>
      {items.map((i) => (
        <div key={i.label} className="bg-card px-4 py-3">
          <div className="text-xs text-muted-foreground">{i.label}</div>
          <div className="mt-0.5 font-semibold tabular">{i.value}</div>
          {i.c && <CiteButton c={i.c} className="mt-1" />}
        </div>
      ))}
    </div>
  )
}

const ORDER = ['contract_object', 'economic_solvency', 'technical_solvency', 'certifications', 'classification', 'required_staff', 'execution_place', 'award_criteria', 'budget_eur', 'estimated_value_eur', 'duration_months', 'max_duration_months', 'submission_deadline']

function Solvency({ v }: { v: unknown }) {
  const reqs = (v as { requirements?: { alternatives?: { text?: string; kind?: string }[] }[] } | null)?.requirements
  if (!Array.isArray(reqs)) return <span>{show(v)}</span>
  if (reqs.length === 0) return <span className="text-muted-foreground">No se exige</span>
  return (
    <ol className="space-y-1.5">
      {reqs.map((r, i) => (
        <li key={i} className="text-sm">
          {(r.alternatives ?? []).map((a, j) => (
            <div key={j}>
              {j > 0 && <div className="my-1 text-xs font-medium text-muted-foreground uppercase">o bien</div>}
              <span>{a.text ?? show(a)}</span>
            </div>
          ))}
        </li>
      ))}
    </ol>
  )
}

export function FieldList({ d }: { d: TenderDetail }) {
  const all = ORDER.filter((n) => n in d.fields)
  const absent = all.filter((n) => d.fields[n].check === 'not_found' && !(n === 'submission_deadline' && d.deadline))
  const names = all.filter((n) => !absent.includes(n))
  return (
    <dl className="divide-y divide-border">
      {names.map((name) => {
        const f = d.fields[name]
        const fromFeed = name === 'submission_deadline' && f.check === 'not_found' && d.deadline
        const missing = f.check === 'not_found' && !fromFeed
        return (
          <div key={name} className="grid gap-1 py-3 sm:grid-cols-[180px_1fr] sm:gap-4">
            <dt className="text-sm text-muted-foreground">{FIELD_NAMES[name] ?? name}</dt>
            <dd className="min-w-0 text-sm">
              <div className={cn(missing && 'text-muted-foreground italic')}>
                {fromFeed ? `${dateTime(d.deadline)} · según la ficha de PLACSP` : missing ? 'No aparece en los pliegos' : name.endsWith('_solvency') ? <Solvency v={f.value} /> : show(f.value, name)}
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                {f.check !== 'verified' && !missing && !fromFeed && <Badge className="bg-muted text-muted-foreground">{CHECK_LABEL[f.check] ?? f.check}</Badge>}
                <CiteButton c={f.citation} />
              </div>
            </dd>
          </div>
        )
      })}
      {absent.length > 0 && (
        <div className="grid gap-1 py-3 sm:grid-cols-[180px_1fr] sm:gap-4">
          <dt className="text-sm text-muted-foreground">No aparecen en los pliegos</dt>
          <dd className="text-sm text-muted-foreground">{absent.map((n) => (FIELD_NAMES[n] ?? n).toLowerCase()).join(', ')}</dd>
        </div>
      )}
    </dl>
  )
}

function RequirementText({ r }: { r: Requirement }) {
  const { text, figures } = explainRequirement(r)
  return (
    <div className="mt-0.5 text-[13px] leading-relaxed text-muted-foreground">
      <p>{text}</p>
      {figures.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-xs tabular">
          {figures.map((f) => (
            <li key={f}>· {f}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function Requirements({ items, by }: { items: Requirement[]; by?: string }) {
  if (!items.length)
    return (
      <p className="text-sm text-muted-foreground">
        {by === 'rules' ? 'Las reglas del perfil la descartaron antes de leer los pliegos.' : 'Los pliegos no exigen solvencia ni certificaciones que comprobar frente a vuestro perfil.'}
      </p>
    )
  return (
    <ul className="space-y-2">
      {items.map((r) => (
        <li key={r.name} className="flex gap-3 rounded-lg border border-border px-3 py-2.5">
          <span
            className={cn(
              'mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full text-white [&_svg]:size-3',
              r.verdict === 'pass' ? 'bg-candidate' : r.verdict === 'fail' ? 'bg-danger' : 'bg-question',
            )}
          >
            {r.verdict === 'pass' ? <Check /> : r.verdict === 'fail' ? <X /> : <CircleHelp />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
              {requirementName(r.name)}
              <span className="text-xs font-normal text-muted-foreground">{r.verdict === 'pass' ? 'cumple' : r.verdict === 'fail' ? 'no cumple' : 'abierto'}</span>
              <CiteButton c={r.citation} />
            </div>
            <RequirementText r={r} />
          </div>
        </li>
      ))}
    </ul>
  )
}


export function AwardChart({ d, height = 180 }: { d: TenderDetail; height?: number }) {
  const data = awardCriteria(d.fields.award_criteria?.value)
  if (!data.length) return <p className="text-sm text-muted-foreground">Los pliegos no ponderan los criterios.</p>
  return (
    <div>
      <div style={{ height: Math.max(height, data.length * 34) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ left: 0, right: 24, top: 4, bottom: 4 }}>
            <XAxis type="number" hide domain={[0, 'dataMax']} />
            <YAxis type="category" dataKey="name" hide />
            <RTooltip cursor={{ fill: 'var(--muted)' }} contentStyle={{ background: 'var(--card)', border: '1px solid var(--border)', borderRadius: 10, fontSize: 12 }} formatter={(v) => [`${String(v)} puntos`, 'Peso']} />
            <Bar dataKey="weight" radius={[0, 6, 6, 0]} barSize={16} label={{ position: 'right', fontSize: 12, fill: 'var(--foreground)' }}>
              {data.map((x, i) => (
                <Cell key={i} fill={/precio|econ[oó]mic|oferta econ/i.test(x.name) ? 'var(--primary)' : 'var(--seal)'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 space-y-1 text-[13px]">
        {data.map((x) => (
          <li key={x.name} className="flex gap-2">
            <span className={cn('mt-1.5 size-2 shrink-0 rounded-sm', /precio|econ[oó]mic|oferta econ/i.test(x.name) ? 'bg-primary' : 'bg-seal')} />
            <span className="flex-1">{x.name}</span>
            <span className="font-medium tabular">{x.weight}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-primary" /> precio</span>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-seal" /> otros criterios</span>
        <CiteButton c={d.fields.award_criteria?.citation ?? null} />
      </p>
    </div>
  )
}

// --- history and notes ---------------------------------------------------------------------------

function historyText(h: HistoryItem): string {
  switch (h.kind) {
    case 'stage':
      return `Etapa: ${STAGE_LABEL[h.from as Stage] ?? String(h.from)} → ${STAGE_LABEL[h.to as Stage] ?? String(h.to)}`
    case 'notes':
      return 'Notas actualizadas'
    case 'trash':
      return 'Movida a la papelera'
    case 'restore':
      return 'Recuperada de la papelera'
    case 'purge':
      return 'Eliminada de la papelera'
    case 'feedback':
      return `Motivo de descarte: ${REASONS.find((r) => r.id === h.reason)?.label ?? String(h.reason)}${h.text ? ` («${String(h.text)}»)` : ''}`
    default:
      return h.kind
  }
}

export function History({ d }: { d: TenderDetail }) {
  const items = [...d.history].reverse()
  return (
    <ol className="relative space-y-4 border-l border-border pl-5">
      {items.map((h, i) => (
        <li key={i} className="relative">
          <span className="absolute top-1.5 -left-[25px] size-2.5 rounded-full border-2 border-card bg-primary" />
          <div className="text-sm">{historyText(h)}</div>
          <div className="text-xs text-muted-foreground">{eventTime(h.at)}</div>
        </li>
      ))}
      <li className="relative">
        <span className="absolute top-1.5 -left-[25px] size-2.5 rounded-full border-2 border-card bg-seal" />
        <div className="text-sm">Analizada por Licita · {STATUS[d.status].label.toLowerCase()}</div>
        <div className="text-xs text-muted-foreground">Pliegos leídos y cada dato citado</div>
      </li>
    </ol>
  )
}

export function Notes({ d }: { d: TenderDetail }) {
  const [text, setText] = useState(d.notes)
  const [saved, setSaved] = useState(true)
  return (
    <div>
      <Textarea
        value={text}
        placeholder="Notas del equipo: quién lleva la oferta, documentos que faltan, dudas para la mesa…"
        onChange={(e) => {
          setText(e.target.value)
          setSaved(false)
        }}
        onBlur={async () => {
          if (saved) return
          await api.setState(d.number, { notes: text })
          setSaved(true)
          toast.success('Notas guardadas')
        }}
        className="min-h-28"
      />
      <p className="mt-1 text-xs text-muted-foreground">{saved ? 'Guardadas' : 'Se guardan al salir del campo'}</p>
    </div>
  )
}

// --- a row of the portal -------------------------------------------------------------------------

export function TenderMeta({ t, className }: { t: TenderRow; className?: string }) {
  return (
    <div className={cn('flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground', className)}>
      <span className="truncate">{t.buyer ?? 'Órgano sin nombre'}</span>
      <span className="font-medium text-foreground tabular">{show(t.budget_eur, 'budget_eur')}</span>
      <DeadlinePill deadline={t.deadline} />
    </div>
  )
}

export function Appear({ children, i = 0, className }: { children: ReactNode; i?: number; className?: string }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: Math.min(i * 0.03, 0.3) }}>
      {children}
    </motion.div>
  )
}

export function DocIcon() {
  return <FileText className="size-4" />
}
