// The company's app, one shape (26 Nov, from the UI/UX review): A's frame and inbox, C's split
// tender page (the reasoning beside the pliego, the product's "aha"), B's kanban as «Seguimiento»
// for the tenders the company chose to follow.
import {
  ArrowLeft,
  CalendarClock,
  ChevronDown,
  CircleHelp,
  ExternalLink,
  Euro,
  FileText,
  Inbox as InboxIcon,
  KanbanSquare,
  Menu as MenuIcon,
  Radar,
  Search,
  Sparkles,
  Trash2,
  Trophy,
  UserRound,
  XCircle,
} from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { Suspense, lazy, useEffect, useMemo, useState, type DragEvent, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { JobIndicator, SearchButton } from '@/components/agent'
import { ThemeToggle, UserMenu } from '@/components/chrome'
import { Logo } from '@/components/Logo'
import { useTenderWorkspace } from '@/components/pages'
import { QuestionCard } from '@/components/profile'
import {
  Appear,
  CitationContext,
  DecisionCard,
  DeadlinePill,
  DiscardDialog,
  FieldList,
  History,
  KeyFacts,
  Notes,
  ProsCons,
  Requirements,
  StageBadge,
  StageMenu,
  TenderActions,
  TrashedBanner,
  VerdictBadge,
  VerdictDot,
} from '@/components/tender'
import { Button, Card, Dialog, DialogContent, Empty, Input, Kbd, SectionTitle, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, cn } from '@/components/ui'
import { api } from '@/lib/api'
import { KEY_LABEL, STAGE_LABEL, VERDICT, date, dateTime, daysUntil, greeting, moneyShort, rowReason, verdictOf, type Verdict } from '@/lib/format'
import { getPinned } from '@/lib/clock'
import { getToday, invalidate, storageGet, storageSet, useHotkeys, useLoad } from '@/lib/hooks'
import type { Stage, TenderRow } from '@/lib/types'

export const BASE = '/app'

// pdf.js (~1 MB) and recharts load only when a pliego or the criteria are on screen
const PdfViewer = lazy(() => import('@/components/PdfViewer').then((m) => ({ default: m.PdfViewer })))
const AwardChart = lazy(() => import('@/components/AwardChart'))

function Loading({ what }: { what: string }) {
  return <div className="p-6 text-sm text-muted-foreground">Cargando {what}…</div>
}
const FOLLOWED: Stage[] = ['interesa', 'preparando', 'presentada', 'ganada', 'perdida']

// --- frame ---------------------------------------------------------------------------------------

function NavItem({ to, icon: Icon, label, count, end }: { to: string; icon: typeof InboxIcon; label: string; count?: number; end?: boolean }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cn('flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition-colors', isActive ? 'bg-card font-medium text-foreground shadow-card' : 'text-muted-foreground hover:bg-card/60 hover:text-foreground')
      }
    >
      <Icon className="size-4" />
      <span className="flex-1">{label}</span>
      {count !== undefined && count > 0 && <span className="font-mono text-xs text-muted-foreground tabular">{count}</span>}
    </NavLink>
  )
}

export function Shell() {
  const { data } = useLoad(api.tenders)
  const { data: qs } = useLoad(api.questions)
  const [open, setOpen] = useState(false)
  const review = data?.filter((t) => t.status !== 'discarded' && t.stage === 'nueva').length
  const followed = data?.filter((t) => FOLLOWED.includes(t.stage) && !['ganada', 'perdida'].includes(t.stage)).length
  const side = (
    <div className="flex h-full flex-col gap-4 p-3">
      <div className="flex items-center justify-between px-1.5 pt-1">
        <Link to={BASE}>
          <Logo />
        </Link>
        <ThemeToggle />
      </div>
      <SearchButton className="w-full" />
      <nav className="space-y-0.5">
        <NavItem to={BASE} end icon={InboxIcon} label="Hoy" count={review} />
        <NavItem to={`${BASE}/seguimiento`} icon={KanbanSquare} label="Seguimiento" count={followed} />
        <NavItem to={`${BASE}/preguntas`} icon={CircleHelp} label="Preguntas" count={qs?.questions.length} />
        <NavItem to={`${BASE}/buscar`} icon={Radar} label="Búsqueda" />
        <NavItem to={`${BASE}/papelera`} icon={Trash2} label="Papelera" />
      </nav>
      <div className="px-2.5 pt-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Empresa</div>
      <nav className="-mt-3 space-y-0.5">
        <NavItem to={`${BASE}/empresa`} icon={UserRound} label="Perfil y conocimiento" />
      </nav>
      <div className="mt-auto border-t border-border pt-3">
        <UserMenu />
      </div>
    </div>
  )
  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <aside className="hidden w-60 shrink-0 border-r border-border bg-muted/40 md:block">{side}</aside>
      <AnimatePresence>
        {open && (
          <>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="fixed inset-0 z-30 bg-black/30 md:hidden" onClick={() => setOpen(false)} />
            <motion.aside initial={{ x: -260 }} animate={{ x: 0 }} exit={{ x: -260 }} transition={{ type: 'tween', duration: 0.2 }} className="fixed inset-y-0 left-0 z-40 w-64 border-r border-border bg-background md:hidden" onClick={() => setOpen(false)}>
              {side}
            </motion.aside>
          </>
        )}
      </AnimatePresence>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-3 border-b border-border px-4">
          <Button variant="ghost" size="iconSm" className="md:hidden" onClick={() => setOpen(true)} aria-label="Menú">
            <MenuIcon />
          </Button>
          <span className="md:hidden">
            <Logo compact />
          </span>
          <span className="hidden text-sm text-muted-foreground md:inline">Dades i Codi Consulting</span>
          <DemoDay />
          <div className="ml-auto">
            <JobIndicator base={BASE} />
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

/** The demo runs on a pinned day (LICITA_TODAY): its analyses were made on that day, so deadlines
 * read as they did then. Said on screen, so the date is not mistaken for a bug. */
function DemoDay() {
  useLoad(api.health) // re-renders once the server has said which day is pinned
  const day = getPinned()
  if (!day) return null
  const label = date(`${day}T12:00:00`, { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <Tooltip content={`Demostración con datos reales de la Plataforma de Contratación tal como estaban el ${label}. Los plazos y los análisis se calculan respecto a ese día.`}>
      <span className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-question/30 whitespace-nowrap bg-question-soft px-2.5 py-0.5 text-xs font-medium text-question">
        <CalendarClock className="size-3.5 shrink-0" />
        <span>
          Demo ·{' '}
          <span className="hidden sm:inline">datos de PLACSP del </span>
          {label}
        </span>
      </span>
    </Tooltip>
  )
}

export function Page({ children, wide }: { children: ReactNode; wide?: boolean }) {
  return <div className={cn('mx-auto px-4 py-8 md:px-8', wide ? 'max-w-6xl' : 'max-w-4xl')}>{children}</div>
}

// --- today -----------------------------------------------------------------------------------------

type Filter = 'review' | 'all' | 'discarded'
type Sort = 'deadline' | 'budget' | 'recent'

const GROUPS: { id: Verdict[]; title: string }[] = [
  { id: ['question'], title: 'Pendientes de un dato de la empresa' },
  { id: ['fits'], title: 'Encajan' },
  { id: ['doubtful'], title: 'Dudosas: requieren revisión' },
  { id: ['proven', 'discarded'], title: 'Descartadas por Licita, con su cláusula' },
]

function Kpi({ icon: Icon, label, value, hint, tone }: { icon: typeof Euro; label: string; value: string; hint?: string; tone?: string }) {
  return (
    <Card className="p-3 sm:p-4">
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground sm:gap-2 sm:text-xs">
        <Icon className={cn('hidden size-4 shrink-0 sm:block', tone)} /> <span className="truncate">{label}</span>
      </div>
      <div className="mt-1 text-lg font-semibold tracking-tight tabular sm:mt-1.5 sm:text-2xl">{value}</div>
      {hint && <div className="mt-0.5 hidden text-xs text-muted-foreground sm:block">{hint}</div>}
    </Card>
  )
}

function Row({ t, active, onDiscard }: { t: TenderRow; active: boolean; onDiscard: () => void }) {
  const days = daysUntil(t.deadline, getToday())
  const doubtful = verdictOf(t) === 'doubtful'
  return (
    <div className={cn('group relative flex items-start gap-3 border-b border-border/70 px-4 py-3 transition-colors', active ? 'bg-primary-soft/70' : 'hover:bg-muted/60')}>
      {active && <span className="absolute inset-y-0 left-0 w-0.5 bg-primary" />}
      <VerdictDot t={t} className="mt-1.5" />
      <Link to={`${BASE}/t/${t.number}`} className="min-w-0 flex-1 outline-none after:absolute after:inset-0">
        <div className="flex items-center gap-2">
          <span className={cn('truncate text-sm', t.stage === 'nueva' && t.status !== 'discarded' ? 'font-semibold' : 'font-medium')}>{t.title}</span>
          <StageBadge stage={t.stage} />
        </div>
        <p className="mt-0.5 truncate text-[13px] text-muted-foreground">
          {doubtful && <span className="font-medium text-foreground">Licita duda: </span>}
          {rowReason(t.reason, t.decided_by)}
        </p>
        <p className="mt-1 max-w-80 truncate text-xs text-muted-foreground">{t.buyer}</p>
      </Link>
      <div className="flex shrink-0 flex-col items-end gap-1 transition-opacity group-hover:opacity-0">
        <span className="text-sm font-medium tabular">{moneyShort(t.budget_eur)}</span>
        <DeadlinePill deadline={t.deadline} className={cn(days !== null && days < 0 && 'line-through opacity-60')} />
      </div>
      <div className="absolute top-1/2 right-3 z-10 hidden -translate-y-1/2 gap-1 rounded-lg border border-border bg-card p-0.5 shadow-card group-hover:flex">
        <StageMenu t={t}>
          <Button variant="ghost" size="sm" className="h-7">
            {STAGE_LABEL[t.stage]} <ChevronDown />
          </Button>
        </StageMenu>
        <Button variant="ghost" size="sm" className="h-7" onClick={onDiscard} aria-label="Descartar">
          <Trash2 />
        </Button>
      </div>
    </div>
  )
}

/** Onboarding that never ends: the topics Licita does not know yet, one click from their editor.
 * Hidden once every topic is complete, or for the session when dismissed. */
function KnowYou() {
  const { data: c } = useLoad(api.company)
  const [hidden, setHidden] = useState(() => storageGet('licita.knowyou') === 'hidden')
  if (!c?.keys || hidden) return null // a card must never take «Hoy» down
  const missing = c.keys.filter((k) => k.fact?.status !== 'complete')
  if (!missing.length) return null
  const done = c.keys.length - missing.length
  return (
    <Card className="mb-6 flex flex-col gap-4 p-4 sm:flex-row sm:items-center">
      <div className="flex items-center gap-3">
        <div className="relative size-12 shrink-0">
          <svg viewBox="0 0 36 36" className="size-12 -rotate-90">
            <circle cx="18" cy="18" r="15.5" fill="none" className="stroke-muted" strokeWidth="4" />
            <circle cx="18" cy="18" r="15.5" fill="none" className="stroke-seal" strokeWidth="4" strokeDasharray={`${(done / c.keys.length) * 97.4} 97.4`} strokeLinecap="round" />
          </svg>
          <span className="absolute inset-0 flex items-center justify-center text-xs font-semibold tabular">
            {done}/{c.keys.length}
          </span>
        </div>
        <div>
          <div className="text-sm font-semibold">Perfil completado: {done} de {c.keys.length} temas</div>
          <div className="text-xs text-muted-foreground">Un perfil completo reduce las dudosas y las preguntas. Temas pendientes:</div>
        </div>
      </div>
      <div className="flex flex-1 flex-wrap gap-1.5 sm:justify-end">
        {missing.map((k) => (
          <Link key={k.key} to={`${BASE}/empresa?editar=${k.key}`} className="rounded-full border border-border bg-card px-2.5 py-1 text-xs hover:border-primary/40 hover:text-primary">
            + {KEY_LABEL[k.key] ?? k.key}
          </Link>
        ))}
        <button
          type="button"
          onClick={() => {
            storageSet('licita.knowyou', 'hidden')
            setHidden(true)
          }}
          className="px-2 text-xs text-muted-foreground hover:text-foreground"
        >
          Más tarde
        </button>
      </div>
    </Card>
  )
}

export function Today() {
  const nav = useNavigate()
  const { data, loading } = useLoad(api.tenders)
  const { data: qs } = useLoad(api.questions)
  const [filter, setFilter] = useState<Filter>('review')
  const [sort, setSort] = useState<Sort>('deadline')
  const [q, setQ] = useState('')
  const [cursor, setCursor] = useState(-1)
  const [discard, setDiscard] = useState<TenderRow | null>(null)

  const all = useMemo(() => data ?? [], [data])
  const live = all.filter((t) => t.status !== 'discarded' && !['perdida', 'no_interesa'].includes(t.stage))
  const week = live.filter((t) => {
    const d = daysUntil(t.deadline, getToday())
    return d !== null && d >= 0 && d <= 7
  })
  const amount = live.reduce((s, t) => s + Number(t.budget_eur ?? 0), 0)
  const fits = all.filter((t) => verdictOf(t) === 'fits').length
  const doubtful = all.filter((t) => verdictOf(t) === 'doubtful').length
  const questions = qs?.questions.length ?? 0

  const rows = useMemo(() => {
    let r = all
    if (filter === 'review') r = r.filter((t) => t.status !== 'discarded')
    else if (filter === 'discarded') r = r.filter((t) => t.status === 'discarded')
    if (q.trim()) {
      const s = q.toLowerCase()
      r = r.filter((t) => `${t.title} ${t.buyer ?? ''} ${t.number}`.toLowerCase().includes(s))
    }
    const key = (t: TenderRow) => (sort === 'deadline' ? new Date(t.deadline ?? '2999-01-01').getTime() : sort === 'budget' ? -Number(t.budget_eur ?? 0) : -new Date(t.updated_at ?? 0).getTime())
    return [...r].sort((a, b) => key(a) - key(b))
  }, [all, filter, sort, q])
  const inGroup = (g: (typeof GROUPS)[number]) => rows.filter((t) => g.id.includes(verdictOf(t)))
  const flat = GROUPS.flatMap(inGroup)

  useHotkeys(
    useMemo(
      () => ({
        j: () => setCursor((c) => Math.min(flat.length - 1, c + 1)),
        k: () => setCursor((c) => Math.max(0, c - 1)),
        Enter: () => flat[cursor] && nav(`${BASE}/t/${flat[cursor].number}`),
        x: () => flat[cursor] && setDiscard(flat[cursor]),
        '/': () => document.getElementById('inbox-search')?.focus(),
      }),
      [flat, cursor, nav],
    ),
  )

  return (
    <Page wide>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-2xl">
          <p className="text-sm text-muted-foreground">{date(getToday().toISOString(), { weekday: 'long', day: 'numeric', month: 'long' })}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{greeting(getToday())}, Dades i Codi</h1>
          <p className="mt-2 text-[15px] text-muted-foreground">
            {data ? (
              <>
                Hoy hay <strong className="text-candidate">{fits} que encajan</strong>
                {doubtful > 0 && <> y {doubtful} dudosas</>}
                {questions > 0 && (
                  <>
                    , <strong className="text-question">{questions} pregunta{questions === 1 ? '' : 's'}</strong> pendiente{questions === 1 ? '' : 's'}
                  </>
                )}
                . {week.length ? `${week.length} cierran esta semana. ` : ''}Licita ha descartado {all.filter((t) => t.status === 'discarded').length} con su cláusula.
              </>
            ) : (
              'Cargando el resumen…'
            )}
          </p>
        </div>
      </div>

      <KnowYou />

      <div className="mb-6 grid grid-cols-3 gap-2 sm:gap-3">
        <Kpi icon={Sparkles} label="Candidatas" value={String(live.length)} hint={`${fits} encajan · ${doubtful} dudosas`} tone="text-candidate" />
        <Kpi icon={Euro} label="En juego" value={moneyShort(amount)} hint="presupuesto base, sin IVA" tone="text-primary" />
        <Kpi icon={CalendarClock} label="Esta semana" value={String(week.length)} hint={week.length ? 'plazos próximos' : 'sin urgencias'} tone="text-danger" />
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
          <div className="flex rounded-lg bg-muted p-0.5 text-xs">
            {(
              [
                ['review', 'Por revisar'],
                ['all', 'Todas'],
                ['discarded', 'Descartadas por Licita'],
              ] as [Filter, string][]
            ).map(([id, label]) => (
              <button key={id} type="button" onClick={() => setFilter(id)} className={cn('rounded-md px-2.5 py-1 font-medium', filter === id ? 'bg-card shadow-card' : 'text-muted-foreground')}>
                {label}
              </button>
            ))}
          </div>
          <div className="relative ml-auto w-full sm:w-56">
            <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
            <Input id="inbox-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar" className="h-9 pl-8" />
          </div>
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="h-9 rounded-lg border border-input bg-card px-2 text-xs" aria-label="Ordenar">
            <option value="deadline">Por plazo</option>
            <option value="budget">Por importe</option>
            <option value="recent">Recientes</option>
          </select>
        </div>
        {loading && !data ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : !rows.length ? (
          <div className="p-6">
            <Empty icon={<InboxIcon />} title="Nada por aquí">
              Una búsqueda trae las licitaciones nuevas.
            </Empty>
          </div>
        ) : (
          GROUPS.map((g) => {
            const items = inGroup(g)
            if (!items.length) return null
            return (
              <section key={g.title}>
                <h2 className="flex items-center gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs font-medium text-muted-foreground">
                  <span className={cn('size-2 rounded-full', VERDICT[g.id[0]].dot)} />
                  {g.title}
                  <span className="font-mono tabular">{items.length}</span>
                </h2>
                {items.map((t, i) => (
                  <Appear key={t.number} i={i}>
                    <Row t={t} active={flat[cursor]?.number === t.number} onDiscard={() => setDiscard(t)} />
                  </Appear>
                ))}
              </section>
            )
          })
        )}
        <div className="hidden items-center gap-3 border-t border-border px-4 py-2 text-[11px] text-muted-foreground lg:flex">
          <span>
            <Kbd>j</Kbd> <Kbd>k</Kbd> moverse
          </span>
          <span>
            <Kbd>enter</Kbd> abrir
          </span>
          <span>
            <Kbd>x</Kbd> descartar
          </span>
          <span>
            <Kbd>/</Kbd> buscar
          </span>
        </div>
      </Card>
      {discard && <DiscardDialog t={discard} open onOpenChange={(o) => !o && setDiscard(null)} />}
    </Page>
  )
}

// --- the tender page: the reasoning beside the pliego -----------------------------------------------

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
    <ol className="flex flex-wrap items-center gap-1" aria-label="Seguimiento de la oferta">
      {FLOW.map((s, i) => {
        const done = end || (at >= 0 && i <= at)
        return (
          <li key={s} className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void set(s)}
              aria-current={t.stage === s ? 'step' : undefined}
              className={cn(
                'rounded-full border px-2.5 py-1 text-xs font-medium transition-colors',
                t.stage === s ? 'border-primary bg-primary text-primary-foreground' : done ? 'border-primary/30 bg-primary-soft text-primary' : 'border-border text-muted-foreground hover:bg-muted',
              )}
            >
              {STAGE_LABEL[s]}
            </button>
            {i < FLOW.length - 1 && <span className={cn('h-px w-3', done ? 'bg-primary/40' : 'bg-border')} />}
          </li>
        )
      })}
      <span className="h-px w-3 bg-border" />
      {(['ganada', 'perdida'] as Stage[]).map((s) => (
        <button
          key={s}
          type="button"
          onClick={() => void set(s)}
          aria-current={t.stage === s ? 'step' : undefined}
          className={cn('rounded-full border px-2.5 py-1 text-xs font-medium', t.stage === s ? (s === 'ganada' ? 'border-candidate bg-candidate text-white' : 'border-foreground bg-foreground text-background') : 'border-border text-muted-foreground hover:bg-muted')}
        >
          {STAGE_LABEL[s]}
        </button>
      ))}
    </ol>
  )
}

function useIsDesktop() {
  const q = '(min-width: 1024px)'
  const [ok, setOk] = useState(() => typeof window !== 'undefined' && window.matchMedia?.(q).matches)
  useEffect(() => {
    const m = window.matchMedia?.(q)
    if (!m) return
    const on = () => setOk(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return ok
}

export function TenderPage() {
  const { n = '' } = useParams()
  const nav = useNavigate()
  const { d, error, target, open } = useTenderWorkspace(n)
  const desktop = useIsDesktop()
  const [pane, setPane] = useState<'analisis' | 'pliego'>('analisis')
  const [expanded, setExpanded] = useState(false)

  if (error) return <p className="p-6 text-danger">{error}</p>
  if (!d)
    return (
      <div className="grid h-full gap-4 p-6 lg:grid-cols-2">
        <Skeleton className="h-full min-h-96" />
        <Skeleton className="hidden h-full min-h-96 lg:block" />
      </div>
    )
  const pdf = (
    <Suspense fallback={<Loading what="el pliego" />}>
      <PdfViewer number={d.number} documents={d.documents} target={target} className="h-full" />
    </Suspense>
  )
  const showPdf = desktop || pane === 'pliego'
  return (
    <CitationContext.Provider
      value={(c) => {
        open(c)
        if (!desktop) {
          setPane('pliego') // on a phone the pliego is a tab: a citation switches to it
          window.scrollTo({ top: 0 })
        }
      }}
    >
      <div className="flex h-full flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className={cn('min-h-0 overflow-y-auto', !desktop && pane === 'pliego' && 'hidden')}>
          <div className="sticky top-0 z-10 border-b border-border bg-background/95 px-5 py-2.5 backdrop-blur">
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="iconSm" onClick={() => nav(-1)} aria-label="Volver">
                <ArrowLeft />
              </Button>
              <VerdictBadge t={d} />
              <DeadlinePill deadline={d.deadline} className="hidden sm:inline-flex" />
              <div className="ml-auto">
                <TenderActions t={d} compact onDiscarded={() => nav(BASE)} />
              </div>
            </div>
          </div>
          <div className="space-y-6 px-5 py-5">
            <div>
              <button type="button" onClick={() => setExpanded((e) => !e)} className="text-left" title={expanded ? undefined : d.title}>
                <h1 className={cn('text-xl leading-snug font-semibold', !expanded && 'line-clamp-2')}>{d.title}</h1>
              </button>
              <p className="mt-1 text-sm text-muted-foreground">
                {d.buyer}
                {d.url && (
                  <>
                    {' · '}
                    <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                      Ficha en PLACSP <ExternalLink className="size-3" />
                    </a>
                  </>
                )}
              </p>
            </div>
            <TrashedBanner t={d} />
            {!d.trashed_at && d.status !== 'discarded' && <Stepper t={d} />}
            <KeyFacts d={d} />
            <DecisionCard d={d} />
            <ProsCons d={d} />
            <Tabs defaultValue="requisitos">
              <TabsList className="w-full overflow-x-auto">
                <TabsTrigger value="requisitos">Requisitos</TabsTrigger>
                <TabsTrigger value="criterios">Criterios</TabsTrigger>
                <TabsTrigger value="campos">Datos del pliego</TabsTrigger>
                <TabsTrigger value="equipo">Equipo</TabsTrigger>
              </TabsList>
              <TabsContent value="requisitos" className="pt-4">
                <Requirements items={d.requirements} by={d.decided_by} />
              </TabsContent>
              <TabsContent value="criterios" className="pt-4">
                <Suspense fallback={<Loading what="los criterios" />}>
                  <AwardChart d={d} />
                </Suspense>
              </TabsContent>
              <TabsContent value="campos" className="pt-2">
                <FieldList d={d} />
              </TabsContent>
              <TabsContent value="equipo" className="space-y-6 pt-4">
                <section>
                  <SectionTitle>Notas del equipo</SectionTitle>
                  <Notes key={d.number} d={d} />
                </section>
                <section>
                  <SectionTitle>Historial</SectionTitle>
                  <History d={d} />
                </section>
              </TabsContent>
            </Tabs>
          </div>
        </div>
        {showPdf && <div className={cn('min-h-0 border-border lg:border-l', desktop ? 'h-full' : 'flex-1')}>{pdf}</div>}
        {!desktop && (
          <div className="sticky bottom-0 z-20 grid grid-cols-2 gap-1 border-t border-border bg-card p-1.5">
            {(
              [
                ['analisis', 'Análisis', Sparkles],
                ['pliego', 'Pliego', FileText],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                type="button"
                onClick={() => setPane(id)}
                aria-pressed={pane === id}
                className={cn('flex items-center justify-center gap-1.5 rounded-lg py-2 text-sm font-medium', pane === id ? 'bg-primary text-primary-foreground' : 'text-muted-foreground')}
              >
                <Icon className="size-4" /> {label}
              </button>
            ))}
          </div>
        )}
      </div>
    </CitationContext.Provider>
  )
}

// --- tracking: the bids the company follows ---------------------------------------------------------

const COLUMNS: { id: string; title: string; hint: string; stages: Stage[]; drop: Stage | 'result' }[] = [
  { id: 'interesa', title: 'Interesa', hint: 'Vale la pena estudiarla', stages: ['interesa'], drop: 'interesa' },
  { id: 'preparando', title: 'Preparando oferta', hint: 'Documentación en marcha', stages: ['preparando'], drop: 'preparando' },
  { id: 'presentada', title: 'Presentada', hint: 'A la espera de la mesa', stages: ['presentada'], drop: 'presentada' },
  { id: 'resultado', title: 'Resultado', hint: 'Ganada o perdida', stages: ['ganada', 'perdida'], drop: 'result' },
]

function BoardCard({ t }: { t: TenderRow }) {
  return (
    <motion.div layout layoutId={`card-${t.number}`}>
      <div draggable onDragStart={(e: DragEvent) => e.dataTransfer.setData('text/plain', t.number)}>
        <Link to={`${BASE}/t/${t.number}`} draggable={false} className="block rounded-xl border border-border bg-card p-3 shadow-card transition-shadow hover:shadow-pop">
          <div className="flex items-center gap-1.5">
            <VerdictDot t={t} />
            <span className="text-[11px] font-medium text-muted-foreground">{VERDICT[verdictOf(t)].label}</span>
            {t.stage === 'ganada' && <Trophy className="ml-auto size-3.5 text-candidate" />}
            {t.stage === 'perdida' && <XCircle className="ml-auto size-3.5 text-muted-foreground" />}
          </div>
          <p className="mt-1.5 line-clamp-3 text-[13px] leading-snug font-medium">{t.title}</p>
          <p className="mt-1 truncate text-xs text-muted-foreground">{t.buyer}</p>
          <div className="mt-2.5 flex items-center justify-between">
            <span className="text-sm font-semibold tabular">{moneyShort(t.budget_eur)}</span>
            <DeadlinePill deadline={t.deadline} />
          </div>
        </Link>
      </div>
    </motion.div>
  )
}

export function Tracking() {
  const { data, loading } = useLoad(api.tenders)
  const [over, setOver] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const rows = useMemo(() => (data ?? []).filter((t) => FOLLOWED.includes(t.stage)), [data])
  const closing = [...rows]
    .filter((t) => !['ganada', 'perdida'].includes(t.stage) && (daysUntil(t.deadline, getToday()) ?? -1) >= 0)
    .sort((a, b) => new Date(a.deadline ?? '2999').getTime() - new Date(b.deadline ?? '2999').getTime())

  async function move(n: string, col: (typeof COLUMNS)[number]) {
    if (col.drop === 'result') return setResult(n)
    await api.setState(n, { stage: col.drop })
    toast.success(`Movida a «${STAGE_LABEL[col.drop]}»`)
    invalidate()
  }

  return (
    <Page wide>
      <h1 className="text-2xl font-semibold tracking-tight">Seguimiento</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">Licitaciones en estudio, de «interesa» a la adjudicación. Las tarjetas se mueven arrastrándolas entre columnas.</p>
      {loading && !data ? (
        <Skeleton className="h-72" />
      ) : !rows.length ? (
        <Empty icon={<KanbanSquare />} title="Ninguna licitación en seguimiento">
          Una candidata marcada como «Interesa» en <Link to={BASE} className="text-primary hover:underline">Hoy</Link> aparece aquí.
        </Empty>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_280px]">
          <div className="-mx-4 overflow-x-auto px-4 pb-2">
            <div className="grid min-w-[760px] grid-cols-4 gap-3">
              {COLUMNS.map((col) => {
                const items = rows.filter((t) => col.stages.includes(t.stage))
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
                    <div className="px-1.5 py-1.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[13px] font-semibold">{col.title}</span>
                        <span className="rounded-full bg-card px-2 font-mono text-xs text-muted-foreground tabular">{items.length}</span>
                      </div>
                      <div className="text-[11px] text-muted-foreground">{col.hint}</div>
                    </div>
                    <div className="flex flex-1 flex-col gap-2">
                      {items.map((t) => (
                        <BoardCard key={t.number} t={t} />
                      ))}
                      {!items.length && <div className="flex flex-1 items-center justify-center rounded-xl border border-dashed border-border p-4 text-center text-xs text-muted-foreground">Soltar aquí</div>}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
          <Card className="h-fit p-4">
            <SectionTitle>Próximos cierres</SectionTitle>
            {!closing.length ? (
              <p className="text-sm text-muted-foreground">Ningún plazo abierto.</p>
            ) : (
              <ol className="space-y-3">
                {closing.map((t) => (
                  <li key={t.number}>
                    <Link to={`${BASE}/t/${t.number}`} className="line-clamp-2 text-sm font-medium hover:text-primary">
                      {t.title}
                    </Link>
                    <div className="mt-0.5 flex items-center gap-2 text-xs text-muted-foreground">
                      <DeadlinePill deadline={t.deadline} />
                      <span>{dateTime(t.deadline)}</span>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      )}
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
    </Page>
  )
}

// --- questions ---------------------------------------------------------------------------------------

export function Questions() {
  const { data, loading } = useLoad(api.questions)
  return (
    <Page>
      <h1 className="text-2xl font-semibold tracking-tight">Preguntas pendientes</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">
        Cuando a Licita le falta un dato de la empresa para decidir, no lo supone: lo pregunta. Cada respuesta sirve para todas las licitaciones que la esperan.
      </p>
      {loading && !data ? (
        <Skeleton className="h-40" />
      ) : !data?.questions.length ? (
        <Empty icon={<CircleHelp />} title="No hay preguntas pendientes">
          Ninguna licitación espera un dato de la empresa.
        </Empty>
      ) : (
        <div className="space-y-3">
          {data.questions.map((q) => (
            <QuestionCard key={q.id} q={q} live={data.live} />
          ))}
        </div>
      )}
    </Page>
  )
}
