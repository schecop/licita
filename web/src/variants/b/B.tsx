import { ArrowLeft, CalendarClock, Check, ChevronDown, CircleHelp, ExternalLink, Euro, Sparkles, ThumbsDown, ThumbsUp, Trophy, XCircle } from 'lucide-react'
import { motion } from 'motion/react'
import { useMemo, useState, type DragEvent } from 'react'
import { Link, NavLink, Outlet, useNavigate, useParams } from 'react-router'
import { Bar, BarChart, ResponsiveContainer, Tooltip as RTooltip, XAxis } from 'recharts'
import { toast } from 'sonner'
import { JobIndicator, SearchButton } from '@/components/agent'
import { ThemeToggle, UserMenu } from '@/components/chrome'
import { Logo } from '@/components/Logo'
import { useTenderWorkspace } from '@/components/pages'
import { PdfViewer } from '@/components/PdfViewer'
import { AwardChart, CitationContext, DecisionCard, DeadlinePill, FieldList, History, KeyFacts, Notes, ProsCons, Requirements, TenderActions, TrashedBanner, VerdictBadge } from '@/components/tender'
import { Button, Card, Dialog, DialogContent, Empty, SectionTitle, Skeleton, cn } from '@/components/ui'
import { api } from '@/lib/api'
import { STAGE_LABEL, VERDICT, date, daysUntil, greeting, moneyShort, rowReason, verdictOf } from '@/lib/format'
import { getToday, invalidate, useLoad } from '@/lib/hooks'
import type { Stage, TenderRow } from '@/lib/types'

const BASE = '/b'

export function ShellB() {
  const link = ({ isActive }: { isActive: boolean }) => cn('rounded-lg px-3 py-1.5 text-sm transition-colors', isActive ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground hover:text-foreground')
  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-30 border-b border-border bg-card/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-4 px-4">
          <Link to={BASE}>
            <Logo />
          </Link>
          <nav className="hidden items-center gap-1 md:flex">
            <NavLink to={BASE} end className={link}>
              Panel
            </NavLink>
            <NavLink to={`${BASE}/buscar`} className={link}>
              Búsqueda
            </NavLink>
            <NavLink to={`${BASE}/papelera`} className={link}>
              Papelera
            </NavLink>
            <NavLink to={`${BASE}/perfil`} className={link}>
              Perfil
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <JobIndicator base={BASE} />
            <ThemeToggle />
            <UserMenu compact />
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto border-t border-border px-4 py-1 md:hidden">
          <NavLink to={BASE} end className={link}>
            Panel
          </NavLink>
          <NavLink to={`${BASE}/buscar`} className={link}>
            Búsqueda
          </NavLink>
          <NavLink to={`${BASE}/papelera`} className={link}>
            Papelera
          </NavLink>
          <NavLink to={`${BASE}/perfil`} className={link}>
            Perfil
          </NavLink>
        </nav>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-8">
        <Outlet />
      </main>
    </div>
  )
}

// --- the board -----------------------------------------------------------------------------------

const COLUMNS: { id: string; title: string; stages: Stage[]; drop: Stage | 'result' }[] = [
  { id: 'nueva', title: 'Por mirar', stages: ['nueva'], drop: 'nueva' },
  { id: 'interesa', title: 'Interesa', stages: ['interesa'], drop: 'interesa' },
  { id: 'preparando', title: 'Preparando oferta', stages: ['preparando'], drop: 'preparando' },
  { id: 'presentada', title: 'Presentada', stages: ['presentada'], drop: 'presentada' },
  { id: 'resultado', title: 'Resultado', stages: ['ganada', 'perdida'], drop: 'result' },
]

function Kpi({ icon: Icon, label, value, hint, tone }: { icon: typeof Euro; label: string; value: string; hint?: string; tone?: string }) {
  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Icon className={cn('size-4', tone)} /> {label}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight tabular">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
    </Card>
  )
}

function BoardCard({ t }: { t: TenderRow }) {
  const v = VERDICT[verdictOf(t)]
  return (
    <motion.div layout layoutId={`card-${t.number}`}>
      <div draggable onDragStart={(e: DragEvent) => e.dataTransfer.setData('text/plain', t.number)}>
      <Link to={`${BASE}/t/${t.number}`} draggable={false} className="block rounded-xl border border-border bg-card p-3 shadow-card transition-shadow hover:shadow-pop">
        <div className="flex items-center gap-1.5">
          <span className={cn('size-2 rounded-full', v.dot)} />
          <span className={cn('text-[11px] font-medium', v.text)}>{v.label}</span>
          {t.stage === 'ganada' && <Trophy className="ml-auto size-3.5 text-candidate" />}
          {t.stage === 'perdida' && <XCircle className="ml-auto size-3.5 text-muted-foreground" />}
        </div>
        <p className="mt-1.5 line-clamp-3 text-[13px] leading-snug font-medium">{t.title}</p>
        <p className="mt-1 truncate text-xs text-muted-foreground">{t.buyer}</p>
        <div className="mt-2.5 flex items-center justify-between">
          <span className="text-sm font-semibold tabular">{moneyShort(t.budget_eur)}</span>
          <DeadlinePill deadline={t.deadline} />
        </div>
        {t.pros + t.cons > 0 && (
          <div className="mt-2 flex gap-3 border-t border-border pt-2 text-[11px] text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <ThumbsUp className="size-3 text-candidate" /> {t.pros}
            </span>
            <span className="inline-flex items-center gap-1">
              <ThumbsDown className="size-3 text-danger" /> {t.cons}
            </span>
          </div>
        )}
      </Link>
      </div>
    </motion.div>
  )
}

function DeadlineChart({ rows }: { rows: TenderRow[] }) {
  const today = getToday()
  const weeks = Array.from({ length: 6 }, (_, i) => {
    const from = new Date(today.getTime() + i * 7 * 86_400_000)
    return { name: i === 0 ? 'Esta sem.' : date(from.toISOString(), { day: 'numeric', month: 'short' }), n: 0 }
  })
  for (const t of rows) {
    const d = daysUntil(t.deadline, today)
    if (d !== null && d >= 0 && d < 42) weeks[Math.floor(d / 7)].n += 1
  }
  return (
    <div className="h-40">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={weeks} margin={{ top: 8, right: 0, left: 0, bottom: 0 }}>
          <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} axisLine={false} tickLine={false} />
          <RTooltip cursor={{ fill: 'var(--muted)' }} contentStyle={{ background: 'var(--card)', border: '1px solid var(--border)', borderRadius: 10, fontSize: 12 }} formatter={(v) => [String(v), 'cierran']} />
          <Bar dataKey="n" fill="var(--primary)" radius={[6, 6, 0, 0]} barSize={22} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export function BoardB() {
  const { data, loading } = useLoad(api.tenders)
  const { data: qs } = useLoad(api.questions)
  const [over, setOver] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [showDiscarded, setShowDiscarded] = useState(false)
  const rows = useMemo(() => data ?? [], [data])
  const active = rows.filter((t) => t.status !== 'discarded' || t.stage !== 'nueva')
  const discarded = rows.filter((t) => t.status === 'discarded' && t.stage === 'nueva')
  const live = active.filter((t) => !['perdida', 'no_interesa'].includes(t.stage))
  const amount = live.reduce((s, t) => s + Number(t.budget_eur ?? 0), 0)
  const closing = live.filter((t) => {
    const d = daysUntil(t.deadline, getToday())
    return d !== null && d >= 0 && d <= 7
  }).length

  async function move(n: string, col: (typeof COLUMNS)[number]) {
    if (col.drop === 'result') return setResult(n)
    await api.setState(n, { stage: col.drop })
    toast.success(`Movida a «${STAGE_LABEL[col.drop]}»`)
    invalidate()
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-muted-foreground">
            {greeting(getToday())}, Dades i Codi · {date(getToday().toISOString(), { weekday: 'long', day: 'numeric', month: 'long' })}
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">Vuestras licitaciones</h1>
        </div>
        <SearchButton size="lg" />
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi icon={Sparkles} label="Candidatas activas" value={String(live.filter((t) => t.status !== 'discarded').length)} hint="sin contar resueltas" tone="text-candidate" />
        <Kpi icon={Euro} label="Importe en juego" value={moneyShort(amount)} hint="presupuesto base, sin IVA" tone="text-primary" />
        <Kpi icon={CalendarClock} label="Cierran en 7 días" value={String(closing)} hint="no lleguéis tarde" tone="text-danger" />
        <Kpi icon={CircleHelp} label="Preguntas para vosotros" value={String(qs?.questions.length ?? 0)} hint="Licita necesita un dato" tone="text-question" />
      </div>

      {loading && !data ? (
        <Skeleton className="h-80" />
      ) : (
        <div className="-mx-4 overflow-x-auto px-4 pb-2">
          <div className="grid min-w-[1000px] grid-cols-5 gap-3">
            {COLUMNS.map((col) => {
              const items = active.filter((t) => col.stages.includes(t.stage))
              return (
                <div
                  key={col.id}
                  onDragOver={(e) => {
                    e.preventDefault()
                    setOver(col.id)
                  }}
                  onDragLeave={() => setOver(null)}
                  onDrop={(e) => {
                    e.preventDefault()
                    setOver(null)
                    const n = e.dataTransfer.getData('text/plain')
                    if (n) void move(n, col)
                  }}
                  className={cn('flex min-h-64 flex-col rounded-2xl border border-transparent bg-muted/50 p-2 transition-colors', over === col.id && 'border-primary/50 bg-primary-soft/60')}
                >
                  <div className="flex items-center justify-between px-1.5 py-1.5">
                    <span className="text-[13px] font-semibold">{col.title}</span>
                    <span className="rounded-full bg-card px-2 font-mono text-xs text-muted-foreground tabular">{items.length}</span>
                  </div>
                  <div className="flex flex-1 flex-col gap-2">
                    {items.map((t) => (
                      <BoardCard key={t.number} t={t} />
                    ))}
                    {!items.length && <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-border p-4 text-center text-xs text-muted-foreground">Arrastrad aquí</div>}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
        <Card className="p-5">
          <SectionTitle>Próximos cierres</SectionTitle>
          <DeadlineChart rows={live} />
        </Card>
        <Card className="p-5">
          <SectionTitle
            action={
              <Button variant="ghost" size="sm" onClick={() => setShowDiscarded((s) => !s)}>
                {showDiscarded ? 'Ocultar' : 'Ver todas'} <ChevronDown className={cn(showDiscarded && 'rotate-180')} />
              </Button>
            }
          >
            Descartadas por Licita · {discarded.length}
          </SectionTitle>
          <p className="-mt-1 mb-3 text-xs text-muted-foreground">Cada una con su cláusula. Si alguna os interesa, arrastradla al tablero o abridla.</p>
          {!discarded.length ? (
            <Empty icon={<Check />} title="Ninguna descartada" />
          ) : (
            <ul className="divide-y divide-border">
              {(showDiscarded ? discarded : discarded.slice(0, 4)).map((t) => (
                <li key={t.number} draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', t.number)} className="py-2.5">
                  <Link to={`${BASE}/t/${t.number}`} className="block text-sm font-medium hover:text-primary">
                    {t.title}
                  </Link>
                  <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{rowReason(t.reason, t.decided_by)}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Dialog open={result !== null} onOpenChange={(o) => !o && setResult(null)}>
        <DialogContent title="¿Cómo terminó?" description="La adjudicación es la mejor señal para que Licita aprenda.">
          <div className="grid grid-cols-2 gap-3">
            {(['ganada', 'perdida'] as Stage[]).map((s) => (
              <Button
                key={s}
                variant={s === 'ganada' ? 'primary' : 'secondary'}
                size="lg"
                onClick={async () => {
                  if (!result) return
                  await api.setState(result, { stage: s })
                  toast.success(s === 'ganada' ? '¡Enhorabuena!' : 'Registrada como perdida')
                  setResult(null)
                  invalidate()
                }}
              >
                {s === 'ganada' ? <Trophy /> : <XCircle />} {STAGE_LABEL[s]}
              </Button>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

// --- the detail, full page ------------------------------------------------------------------------

const FLOW: Stage[] = ['nueva', 'interesa', 'preparando', 'presentada']

function Stepper({ t }: { t: TenderRow }) {
  const at = FLOW.indexOf(t.stage)
  const end = t.stage === 'ganada' || t.stage === 'perdida'
  async function set(stage: Stage) {
    await api.setState(t.number, { stage })
    toast.success(`Movida a «${STAGE_LABEL[stage]}»`)
    invalidate()
  }
  return (
    <ol className="flex flex-wrap items-center gap-1">
      {FLOW.map((s, i) => {
        const done = end || (at >= 0 && i <= at)
        return (
          <li key={s} className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void set(s)}
              className={cn(
                'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                t.stage === s ? 'border-primary bg-primary text-primary-foreground' : done ? 'border-primary/30 bg-primary-soft text-primary' : 'border-border text-muted-foreground hover:bg-muted',
              )}
            >
              {STAGE_LABEL[s]}
            </button>
            {i < FLOW.length - 1 && <span className={cn('h-px w-4', done ? 'bg-primary/40' : 'bg-border')} />}
          </li>
        )
      })}
      <span className="h-px w-4 bg-border" />
      {(['ganada', 'perdida'] as Stage[]).map((s) => (
        <button
          key={s}
          type="button"
          onClick={() => void set(s)}
          className={cn('rounded-full border px-3 py-1 text-xs font-medium', t.stage === s ? (s === 'ganada' ? 'border-candidate bg-candidate text-white' : 'border-foreground bg-foreground text-background') : 'border-border text-muted-foreground hover:bg-muted')}
        >
          {STAGE_LABEL[s]}
        </button>
      ))}
    </ol>
  )
}

export function DetailB() {
  const { n = '' } = useParams()
  const nav = useNavigate()
  const { d, error, target, open } = useTenderWorkspace(n)
  if (error) return <p className="text-danger">{error}</p>
  if (!d)
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    )
  return (
    <CitationContext.Provider value={open}>
      <div className="space-y-6">
        <button type="button" onClick={() => nav(-1)} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-4" /> Volver
        </button>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <VerdictBadge t={d} />
              <span className="font-mono text-xs text-muted-foreground">Exp. {d.number}</span>
              {d.url && (
                <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
                  Ficha en PLACSP <ExternalLink className="size-3" />
                </a>
              )}
            </div>
            <h1 className="mt-2 text-2xl leading-tight font-semibold tracking-tight">{d.title}</h1>
            <p className="mt-1 text-muted-foreground">{d.buyer}</p>
          </div>
          <TenderActions t={d} />
        </div>
        <TrashedBanner t={d} />
        {!d.trashed_at && d.status !== 'discarded' && <Stepper t={d} />}
        <KeyFacts d={d} />
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="space-y-6">
            <DecisionCard d={d} />
            <ProsCons d={d} />
            <Card className="p-5">
              <SectionTitle>Criterios de adjudicación</SectionTitle>
              <AwardChart d={d} />
            </Card>
            <Card className="p-5">
              <SectionTitle>Requisitos frente a vuestro perfil</SectionTitle>
              <Requirements items={d.requirements} by={d.decided_by} />
            </Card>
            <Card className="p-5">
              <SectionTitle>Lo que dicen los pliegos</SectionTitle>
              <FieldList d={d} />
            </Card>
          </div>
          <div className="space-y-6">
            <Card className="sticky top-20 h-[78vh] overflow-hidden">
              <PdfViewer number={d.number} documents={d.documents} target={target} className="h-full" />
            </Card>
          </div>
        </div>
        <div className="grid gap-6 md:grid-cols-2">
          <Card className="p-5">
            <SectionTitle>Notas del equipo</SectionTitle>
            <Notes key={d.number} d={d} />
          </Card>
          <Card className="p-5">
            <SectionTitle>Historial</SectionTitle>
            <History d={d} />
          </Card>
        </div>
      </div>
    </CitationContext.Provider>
  )
}
