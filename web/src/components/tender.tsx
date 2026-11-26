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
  awardCriteria,
  dateTime,
  daysLabel,
  daysUntil,
  docOf,
  humanize,
  requirementName,
  rowReason,
  show,
} from '@/lib/format'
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

export function DiscardDialog({ t, open, onOpenChange, onDone }: { t: Pick<TenderRow, 'number' | 'title'>; open: boolean; onOpenChange: (o: boolean) => void; onDone?: () => void }) {
  const [reason, setReason] = useState<Reason | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function send(action: 'trash' | 'no_interesa', skip = false) {
    setBusy(true)
    try {
      if (skip || !reason) {
        await api.setState(t.number, action === 'trash' ? { trashed: true } : { stage: 'no_interesa' })
        toast(action === 'trash' ? 'Movida a la papelera' : 'Marcada como «no interesa»', { icon: <Trash2 className="size-4" /> })
      } else {
        const r = await api.feedback(t.number, reason, text, action)
        if (r.suggestion) {
          toast.success('Gracias: Licita propone actualizar vuestro perfil', {
            description: 'Revisad la propuesta en Perfil → Sugerencias.',
            icon: <Lightbulb className="size-4" />,
          })
        } else {
          toast('Motivo guardado: nos ayuda a afinar las próximas búsquedas', { icon: <Check className="size-4" /> })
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
      <DialogContent title="¿Por qué la descartáis?" description="Vuestro motivo enseña a Licita qué no os interesa. Nada cambia en vuestro perfil sin que lo aceptéis.">
        <p className="mb-3 line-clamp-2 rounded-lg bg-muted px-3 py-2 text-sm">{t.title}</p>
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
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => void send('trash', true)}>
            Descartar sin motivo
          </Button>
          <div className="flex gap-2">
            <Button variant="secondary" disabled={busy || !reason} onClick={() => void send('no_interesa')}>
              No nos interesa
            </Button>
            <Button variant="primary" disabled={busy || !reason} onClick={() => void send('trash')}>
              <Trash2 /> A la papelera
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function TenderActions({ t, compact }: { t: TenderRow; compact?: boolean }) {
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
      <DiscardDialog t={t} open={open} onOpenChange={setOpen} />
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
  const s = STATUS[o.status]
  const Icon = o.status === 'candidate' ? ShieldCheck : o.status === 'needs_info' ? CircleHelp : ShieldAlert
  const reason = rowReason(o.reason, o.by)
  return (
    <Card className={cn('overflow-hidden', className)}>
      <div className={cn('flex items-center gap-3 px-5 py-3', s.soft)}>
        <Icon className={cn('size-5', s.text)} />
        <div className={cn('font-semibold', s.text)}>{s.label}</div>
        <div className="text-xs text-muted-foreground">{BY[o.by]}</div>
        {o.confidence != null && o.by === 'model' && (
          <Tooltip content="La confianza que declara el modelo. Un descarte solo es automático con una prueba comprobada por código o con confianza ≥ 90 %.">
            <span className="ml-auto font-mono text-xs text-muted-foreground tabular">confianza {Math.round(o.confidence * 100)} %</span>
          </Tooltip>
        )}
      </div>
      <div className="space-y-3 px-5 py-4">
        <p className="text-[15px] leading-relaxed">{reason}</p>
        <Quote c={o.citation} />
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
  const names = ORDER.filter((n) => n in d.fields)
  return (
    <dl className="divide-y divide-border">
      {names.map((name) => {
        const f = d.fields[name]
        const missing = f.check === 'not_found'
        return (
          <div key={name} className="grid gap-1 py-3 sm:grid-cols-[180px_1fr] sm:gap-4">
            <dt className="text-sm text-muted-foreground">{FIELD_NAMES[name] ?? name}</dt>
            <dd className="min-w-0 text-sm">
              <div className={cn(missing && 'text-muted-foreground italic')}>
                {missing ? 'No aparece en los pliegos' : name.endsWith('_solvency') ? <Solvency v={f.value} /> : show(f.value, name)}
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                {f.check !== 'verified' && !missing && <Badge className="bg-muted text-muted-foreground">{CHECK_LABEL[f.check] ?? f.check}</Badge>}
                <CiteButton c={f.citation} />
              </div>
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

export function Requirements({ items }: { items: Requirement[] }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">Las reglas decidieron antes de leer los requisitos.</p>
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
            <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{humanize(r.reason)}</p>
          </div>
        </li>
      ))}
    </ul>
  )
}

const CHART = ['var(--primary)', 'var(--seal)', '#8b5cf6', '#f59e0b', '#ec4899', '#64748b']

export function AwardChart({ d, height = 180 }: { d: TenderDetail; height?: number }) {
  const data = awardCriteria(d.fields.award_criteria?.value)
  if (!data.length) return <p className="text-sm text-muted-foreground">Los pliegos no ponderan los criterios.</p>
  return (
    <div>
      <div style={{ height: Math.max(height, data.length * 34) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ left: 0, right: 24, top: 4, bottom: 4 }}>
            <XAxis type="number" hide domain={[0, 'dataMax']} />
            <YAxis type="category" dataKey="name" width={170} tick={{ fontSize: 12, fill: 'var(--muted-foreground)' }} tickFormatter={(v: string) => (v.length > 28 ? `${v.slice(0, 27)}…` : v)} axisLine={false} tickLine={false} />
            <RTooltip cursor={{ fill: 'var(--muted)' }} contentStyle={{ background: 'var(--card)', border: '1px solid var(--border)', borderRadius: 10, fontSize: 12 }} formatter={(v) => [`${String(v)} puntos`, 'Peso']} />
            <Bar dataKey="weight" radius={[0, 6, 6, 0]} barSize={16} label={{ position: 'right', fontSize: 12, fill: 'var(--foreground)' }}>
              {data.map((_, i) => (
                <Cell key={i} fill={CHART[i % CHART.length]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <CiteButton c={d.fields.award_criteria?.citation ?? null} />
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
          <div className="text-xs text-muted-foreground">{dateTime(h.at)}</div>
        </li>
      ))}
      <li className="relative">
        <span className="absolute top-1.5 -left-[25px] size-2.5 rounded-full border-2 border-card bg-seal" />
        <div className="text-sm">Analizada por Licita · {STATUS[d.status].label.toLowerCase()}</div>
        <div className="text-xs text-muted-foreground">
          {d.calls.length} llamadas a modelos · {d.cost_usd.toLocaleString('es-ES', { maximumFractionDigits: 4 })} $
        </div>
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
