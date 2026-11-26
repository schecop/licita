import { ArrowLeft, ArrowUp, CalendarClock, CircleHelp, ExternalLink, Home, Radar, Sparkles, Trash2, UserRound } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useNavigate, useParams } from 'react-router'
import { AgentLog, JobIndicator } from '@/components/agent'
import { ThemeToggle, UserMenu } from '@/components/chrome'
import { Mark } from '@/components/Logo'
import { useTenderWorkspace } from '@/components/pages'
import { PdfViewer } from '@/components/PdfViewer'
import { CitationContext, DecisionCard, DeadlinePill, FieldList, History, KeyFacts, Notes, ProsCons, Requirements, StatusBadge, TenderActions } from '@/components/tender'
import { Button, Card, SectionTitle, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, cn } from '@/components/ui'
import { api } from '@/lib/api'
import { KEY_LABEL, daysUntil, greeting, moneyShort, rowReason } from '@/lib/format'
import { getToday, useLoad } from '@/lib/hooks'
import { jobStore, useJob } from '@/lib/job'
import type { TenderRow } from '@/lib/types'

const BASE = '/c'

export function ShellC() {
  const item = ({ isActive }: { isActive: boolean }) => cn('flex size-10 items-center justify-center rounded-xl transition-colors [&_svg]:size-5', isActive ? 'bg-card text-foreground shadow-card' : 'text-muted-foreground hover:bg-card/70 hover:text-foreground')
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <aside className="hidden w-16 shrink-0 flex-col items-center gap-2 border-r border-border bg-muted/40 py-3 md:flex">
        <Link to={BASE} className="mb-3">
          <Mark className="size-8" />
        </Link>
        <Tooltip content="Inicio">
          <NavLink to={BASE} end className={item} aria-label="Inicio">
            <Home />
          </NavLink>
        </Tooltip>
        <Tooltip content="Búsqueda">
          <NavLink to={`${BASE}/buscar`} className={item} aria-label="Búsqueda">
            <Radar />
          </NavLink>
        </Tooltip>
        <Tooltip content="Papelera">
          <NavLink to={`${BASE}/papelera`} className={item} aria-label="Papelera">
            <Trash2 />
          </NavLink>
        </Tooltip>
        <Tooltip content="Perfil">
          <NavLink to={`${BASE}/perfil`} className={item} aria-label="Perfil">
            <UserRound />
          </NavLink>
        </Tooltip>
        <div className="mt-auto flex flex-col items-center gap-2">
          <ThemeToggle />
          <UserMenu compact />
        </div>
      </aside>
      <div className="relative flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-border px-4 py-2 md:hidden">
          <Mark />
          <nav className="flex gap-1 text-sm">
            <NavLink to={BASE} end className={({ isActive }) => cn('rounded-md px-2 py-1', isActive && 'bg-muted')}>
              Inicio
            </NavLink>
            <NavLink to={`${BASE}/papelera`} className={({ isActive }) => cn('rounded-md px-2 py-1', isActive && 'bg-muted')}>
              Papelera
            </NavLink>
            <NavLink to={`${BASE}/perfil`} className={({ isActive }) => cn('rounded-md px-2 py-1', isActive && 'bg-muted')}>
              Perfil
            </NavLink>
          </nav>
        </div>
        <div className="pointer-events-none absolute top-3 right-4 z-20 hidden md:block [&>*]:pointer-events-auto">
          <JobIndicator base={BASE} />
        </div>
        <main className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export function PageC({ children }: { children: ReactNode }) {
  return <div className="px-4 py-8 md:px-10">{children}</div>
}

// --- the feed ------------------------------------------------------------------------------------

type Msg = { id: number; role: 'user' | 'licita'; body: ReactNode }

function Bubble({ m }: { m: Msg }) {
  if (m.role === 'user')
    return (
      <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex justify-end">
        <div className="max-w-[80%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm text-primary-foreground">{m.body}</div>
      </motion.div>
    )
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex gap-3">
      <Mark className="mt-0.5 size-7 shrink-0" />
      <div className="min-w-0 flex-1 space-y-3 text-[15px] leading-relaxed">{m.body}</div>
    </motion.div>
  )
}

function TenderCardC({ t }: { t: TenderRow }) {
  return (
    <Card className="p-4 transition-shadow hover:shadow-pop">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={t.status} />
            <DeadlinePill deadline={t.deadline} />
          </div>
          <Link to={`${BASE}/t/${t.number}`} className="mt-2 block leading-snug font-semibold hover:text-primary">
            {t.title}
          </Link>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t.buyer} · <span className="font-medium text-foreground tabular">{moneyShort(t.budget_eur)}</span>
          </p>
          <p className="mt-2 line-clamp-2 text-sm text-muted-foreground">{rowReason(t.reason, t.decided_by)}</p>
        </div>
      </div>
      <div className="mt-3 flex items-center justify-between border-t border-border pt-3">
        <TenderActions t={t} compact />
        <Button asChild variant="soft" size="sm">
          <Link to={`${BASE}/t/${t.number}`}>Abrir análisis</Link>
        </Button>
      </div>
    </Card>
  )
}

function JobMessage() {
  const { events, running } = useJob()
  return (
    <Card className="p-4">
      <div className="mb-3 flex items-center gap-2 text-xs text-muted-foreground">
        <Radar className={cn('size-3.5', running && 'animate-pulse text-primary')} />
        {running ? 'Trabajando… podéis seguir navegando, os aviso al terminar.' : 'Búsqueda'}
      </div>
      <AgentLog events={events} base={BASE} follow={false} />
    </Card>
  )
}

const CHIPS = [
  { id: 'search', icon: Radar, label: 'Búscame licitaciones' },
  { id: 'week', icon: CalendarClock, label: '¿Qué cierra esta semana?' },
  { id: 'candidates', icon: Sparkles, label: 'Muéstrame las candidatas' },
  { id: 'questions', icon: CircleHelp, label: '¿Qué necesitas saber?' },
]

function intent(text: string): string {
  const t = text.toLowerCase()
  if (/busca|encuentra|actualiza|nuevas|filtra/.test(t)) return 'search'
  if (/semana|cierra|plazo|venc/.test(t)) return 'week'
  if (/pregunt|necesitas|falta/.test(t)) return 'questions'
  if (/descart|papelera/.test(t)) return 'discarded'
  return 'candidates'
}

export function HomeC() {
  const { data } = useLoad(api.tenders)
  const { data: company } = useLoad(api.company)
  const nav = useNavigate()
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const id = useRef(0)
  const rows = useMemo(() => data ?? [], [data])
  const candidates = rows.filter((t) => t.status !== 'discarded')
  const week = candidates.filter((t) => {
    const d = daysUntil(t.deadline, getToday())
    return d !== null && d >= 0 && d <= 7
  })

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [msgs.length])

  function push(role: Msg['role'], body: ReactNode) {
    id.current += 1
    setMsgs((m) => [...m, { id: id.current, role, body }])
  }

  function ask(kind: string, label: string) {
    push('user', label)
    if (kind === 'search') {
      void jobStore.start()
      push('licita', (
        <>
          <p>Voy a ello: leo la Plataforma de Contratación, filtro con vuestras reglas y analizo cada pliego. Os cuento cada paso.</p>
          <JobMessage />
        </>
      ))
    } else if (kind === 'week') {
      push('licita', (
        <>
          <p>{week.length ? `Cierran ${week.length} en los próximos 7 días:` : 'Ninguna de vuestras candidatas cierra en los próximos 7 días.'}</p>
          <div className="grid gap-3">{week.map((t) => <TenderCardC key={t.number} t={t} />)}</div>
        </>
      ))
    } else if (kind === 'questions') {
      const qs = company?.questions.filter((q) => q.status === 'open' || q.status === 'followup') ?? []
      push('licita', (
        <>
          <p>{qs.length ? `Tengo ${qs.length} pregunta${qs.length === 1 ? '' : 's'} sobre vuestra empresa. Responderlas mejora las próximas decisiones:` : 'No tengo preguntas pendientes ahora mismo.'}</p>
          <ul className="space-y-2">
            {qs.map((q) => (
              <li key={q.id} className="rounded-xl border border-border bg-card p-3 text-sm">
                <div className="font-medium">{KEY_LABEL[q.key] ?? q.key}</div>
                <p className="mt-1 text-muted-foreground">{q.turns[0]?.text}</p>
              </li>
            ))}
          </ul>
          {qs.length > 0 && (
            <Button variant="soft" size="sm" onClick={() => nav(`${BASE}/perfil`)}>
              Responder en el perfil
            </Button>
          )}
        </>
      ))
    } else if (kind === 'discarded') {
      nav(`${BASE}/papelera`)
    } else {
      push('licita', (
        <>
          <p>{candidates.length ? `Estas son vuestras ${candidates.length} candidatas, de la que cierra antes a la que cierra después:` : 'No hay candidatas ahora mismo. ¿Lanzo una búsqueda?'}</p>
          <div className="grid gap-3">
            {[...candidates]
              .sort((a, b) => new Date(a.deadline ?? '2999').getTime() - new Date(b.deadline ?? '2999').getTime())
              .map((t) => (
                <TenderCardC key={t.number} t={t} />
              ))}
          </div>
        </>
      ))
    }
  }

  return (
    <div className="flex min-h-full flex-col">
      <div className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-4 pt-10 pb-6">
        <div className="mb-2">
          <h1 className="text-3xl font-semibold tracking-tight">{greeting(getToday())}, Dades i Codi</h1>
          <p className="mt-2 text-muted-foreground">
            {data ? (
              <>
                Tenéis <strong className="text-candidate">{candidates.filter((t) => t.status === 'candidate').length} candidatas</strong>
                {rows.some((t) => t.status === 'needs_info') && (
                  <>
                    , <strong className="text-question">{rows.filter((t) => t.status === 'needs_info').length} preguntas</strong>
                  </>
                )}{' '}
                y <strong>{week.length}</strong> cierran esta semana. He descartado {rows.filter((t) => t.status === 'discarded').length} con su cláusula.
              </>
            ) : (
              'Cargando vuestro resumen…'
            )}
          </p>
        </div>
        {msgs.length === 0 && (
          <div className="space-y-3">
            <SectionTitle>Para vosotros hoy</SectionTitle>
            {candidates.slice(0, 3).map((t) => (
              <TenderCardC key={t.number} t={t} />
            ))}
          </div>
        )}
        <AnimatePresence initial={false}>
          {msgs.map((m) => (
            <Bubble key={m.id} m={m} />
          ))}
        </AnimatePresence>
        <div ref={end} />
      </div>
      <div className="sticky bottom-0 border-t border-border bg-background/90 backdrop-blur">
        <div className="mx-auto max-w-3xl px-4 py-3">
          <div className="mb-2 flex flex-wrap gap-1.5">
            {CHIPS.map((c) => (
              <button key={c.id} type="button" onClick={() => ask(c.id, c.label)} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1 text-xs hover:bg-muted">
                <c.icon className="size-3.5 text-primary" /> {c.label}
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (!text.trim()) return
              ask(intent(text), text.trim())
              setText('')
            }}
            className="flex items-center gap-2 rounded-2xl border border-input bg-card p-1.5 pl-4 shadow-card focus-within:border-ring"
          >
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Pedidle algo a Licita: «búscame licitaciones», «qué cierra esta semana»…" className="flex-1 bg-transparent text-sm outline-none" />
            <Button variant="primary" size="icon" className="rounded-xl" aria-label="Enviar" disabled={!text.trim()}>
              <ArrowUp />
            </Button>
          </form>
          <p className="mt-1.5 text-center text-[11px] text-muted-foreground">En la demo, Licita entiende estas órdenes sin llamar a ningún modelo.</p>
        </div>
      </div>
    </div>
  )
}

// --- the detail: the pliego on one side, the reasoning on the other -------------------------------

export function DetailC() {
  const { n = '' } = useParams()
  const nav = useNavigate()
  const { d, error, target, open } = useTenderWorkspace(n)
  if (error) return <p className="p-6 text-danger">{error}</p>
  if (!d)
    return (
      <div className="grid h-full gap-4 p-6 lg:grid-cols-2">
        <Skeleton className="h-full min-h-96" />
        <Skeleton className="h-full min-h-96" />
      </div>
    )
  return (
    <CitationContext.Provider value={open}>
      <div className="grid h-full lg:grid-cols-[minmax(0,1fr)_minmax(420px,0.9fr)]">
        <div className="hidden min-h-0 border-r border-border lg:block">
          <PdfViewer number={d.number} documents={d.documents} target={target} className="h-full" />
        </div>
        <div className="min-h-0 overflow-y-auto">
          <div className="sticky top-0 z-10 border-b border-border bg-background/95 px-6 py-3 backdrop-blur">
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="iconSm" onClick={() => nav(-1)} aria-label="Volver">
                <ArrowLeft />
              </Button>
              <StatusBadge status={d.status} />
              <div className="ml-auto">
                <TenderActions t={d} compact />
              </div>
            </div>
          </div>
          <div className="space-y-6 px-6 py-5">
            <div>
              <h1 className="text-xl leading-snug font-semibold">{d.title}</h1>
              <p className="mt-1 text-sm text-muted-foreground">
                {d.buyer}
                {d.url && (
                  <>
                    {' · '}
                    <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                      PLACSP <ExternalLink className="size-3" />
                    </a>
                  </>
                )}
              </p>
            </div>
            <KeyFacts d={d} />
            <p className="flex items-center gap-2 rounded-lg bg-primary-soft px-3 py-2 text-xs text-primary">
              <Sparkles className="size-3.5" /> Pulsad cualquier cita y el pliego de la izquierda se abre en esa página, con la frase resaltada.
            </p>
            <DecisionCard d={d} />
            <ProsCons d={d} />
            <Tabs defaultValue="requisitos">
              <TabsList>
                <TabsTrigger value="requisitos">Requisitos</TabsTrigger>
                <TabsTrigger value="campos">Datos del pliego</TabsTrigger>
                <TabsTrigger value="equipo">Equipo</TabsTrigger>
              </TabsList>
              <TabsContent value="requisitos" className="pt-4">
                <Requirements items={d.requirements} />
              </TabsContent>
              <TabsContent value="campos" className="pt-2">
                <FieldList d={d} />
              </TabsContent>
              <TabsContent value="equipo" className="space-y-6 pt-4">
                <Notes key={d.number} d={d} />
                <History d={d} />
              </TabsContent>
            </Tabs>
            <div className="lg:hidden">
              <Card className="h-[70vh] overflow-hidden">
                <PdfViewer number={d.number} documents={d.documents} target={target} className="h-full" />
              </Card>
            </div>
          </div>
        </div>
      </div>
    </CitationContext.Provider>
  )
}
