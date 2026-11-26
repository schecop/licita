import { ChevronDown, CircleHelp, ExternalLink, FileText, Inbox as InboxIcon, ListChecks, Menu as MenuIcon, NotebookPen, Radar, Search, Sparkles, Trash2, UserRound, X } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useMemo, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useParams } from 'react-router'
import { JobIndicator, SearchButton } from '@/components/agent'
import { ThemeToggle, UserMenu } from '@/components/chrome'
import { Logo } from '@/components/Logo'
import { useTenderWorkspace } from '@/components/pages'
import { PdfViewer } from '@/components/PdfViewer'
import {
  Appear,
  AwardChart,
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
import { QuestionCard } from '@/components/profile'
import { Button, Card, Empty, Input, Kbd, SectionTitle, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, cn } from '@/components/ui'
import { api } from '@/lib/api'
import { VERDICT, daysUntil, moneyShort, rowReason, verdictOf, type Verdict } from '@/lib/format'
import { getToday, useHotkeys, useLoad } from '@/lib/hooks'
import type { Status, TenderRow } from '@/lib/types'

const BASE = '/a'

// --- shell -------------------------------------------------------------------------------------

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

export function ShellA() {
  const { data } = useLoad(api.tenders)
  const { data: qs } = useLoad(api.questions)
  const [open, setOpen] = useState(false)
  const review = data?.filter((t) => t.status !== 'discarded').length
  const questions = qs?.questions.length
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
        <NavItem to={BASE} end icon={InboxIcon} label="Bandeja" count={review} />
        <NavItem to={`${BASE}/preguntas`} icon={CircleHelp} label="Preguntas" count={questions} />
        <NavItem to={`${BASE}/buscar`} icon={Radar} label="Búsqueda" />
        <NavItem to={`${BASE}/papelera`} icon={Trash2} label="Papelera" />
      </nav>
      <div className="px-2.5 pt-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Empresa</div>
      <nav className="-mt-3 space-y-0.5">
        <NavItem to={`${BASE}/perfil`} icon={UserRound} label="Perfil y conocimiento" />
      </nav>
      <div className="mt-auto border-t border-border pt-3">
        <UserMenu />
      </div>
    </div>
  )
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <aside className="hidden w-60 shrink-0 border-r border-border bg-muted/40 md:block">{side}</aside>
      <AnimatePresence>
        {open && (
          <motion.aside initial={{ x: -260 }} animate={{ x: 0 }} exit={{ x: -260 }} className="fixed inset-y-0 left-0 z-40 w-64 border-r border-border bg-background md:hidden" onClick={() => setOpen(false)}>
            {side}
          </motion.aside>
        )}
      </AnimatePresence>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-3 border-b border-border px-4">
          <Button variant="ghost" size="iconSm" className="md:hidden" onClick={() => setOpen(true)} aria-label="Menú">
            <MenuIcon />
          </Button>
          <span className="text-sm text-muted-foreground">Dades i Codi</span>
          <div className="ml-auto">
            <JobIndicator base={BASE} />
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export function PageA({ children }: { children: React.ReactNode }) {
  return <div className="h-full overflow-y-auto px-4 py-8 md:px-8">{children}</div>
}

// --- the inbox -----------------------------------------------------------------------------------

type Filter = 'review' | 'all' | 'discarded'
type Sort = 'deadline' | 'budget' | 'recent'

const GROUPS: { id: Verdict[]; status: Status; title: string }[] = [
  { id: ['question'], status: 'needs_info', title: 'Esperan una respuesta vuestra' },
  { id: ['fits'], status: 'candidate', title: 'Encajan' },
  { id: ['doubtful'], status: 'candidate', title: 'Dudosas: revisadlas' },
  { id: ['proven', 'discarded'], status: 'discarded', title: 'Descartadas por Licita, con su cláusula' },
]

function Row({ t, active, onOpen, onDiscard }: { t: TenderRow; active: boolean; onOpen: () => void; onDiscard: () => void }) {
  const days = daysUntil(t.deadline, getToday())
  const doubtful = verdictOf(t) === 'doubtful'
  return (
    <div
      role="button"
      tabIndex={-1}
      onClick={onOpen}
      className={cn(
        'group relative flex cursor-pointer items-start gap-3 border-b border-border/70 px-4 py-3 transition-colors',
        active ? 'bg-primary-soft/70' : 'hover:bg-muted/60',
      )}
    >
      {active && <span className="absolute inset-y-0 left-0 w-0.5 bg-primary" />}
      <VerdictDot t={t} className="mt-1.5" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className={cn('truncate text-sm', t.stage === 'nueva' && t.status !== 'discarded' ? 'font-semibold' : 'font-medium')}>{t.title}</span>
          <StageBadge stage={t.stage} />
        </div>
        <p className="mt-0.5 truncate text-[13px] text-muted-foreground">
          {doubtful && <span className="font-medium text-foreground">Licita duda: </span>}
          {rowReason(t.reason, t.decided_by)}
        </p>
        <div className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
          <span className="max-w-64 truncate">{t.buyer}</span>
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <span className="text-sm font-medium tabular">{moneyShort(t.budget_eur)}</span>
        <DeadlinePill deadline={t.deadline} className={cn(days !== null && days < 0 && 'line-through opacity-60')} />
      </div>
      <div className="absolute top-2 right-2 hidden gap-1 rounded-lg border border-border bg-card p-0.5 shadow-card group-hover:flex" onClick={(e) => e.stopPropagation()}>
        <StageMenu t={t}>
          <Button variant="ghost" size="sm" className="h-7">
            Etapa <ChevronDown />
          </Button>
        </StageMenu>
        <Button variant="ghost" size="sm" className="h-7" onClick={onDiscard} aria-label="Descartar">
          <Trash2 />
        </Button>
      </div>
    </div>
  )
}

export function QuestionsA() {
  const { data, loading } = useLoad(api.questions)
  return (
    <PageA>
      <div className="mx-auto max-w-3xl">
        <h1 className="text-2xl font-semibold tracking-tight">Preguntas para vosotros</h1>
        <p className="mt-1 mb-6 text-sm text-muted-foreground">
          Cuando a Licita le falta un dato de la empresa para decidir, no se lo inventa: os lo pregunta. Cada respuesta sirve para todas las licitaciones que esperan.
        </p>
        {loading && !data ? (
          <Skeleton className="h-40" />
        ) : !data?.questions.length ? (
          <Empty icon={<CircleHelp />} title="No hay preguntas pendientes">
            Ninguna licitación espera un dato vuestro ahora mismo.
          </Empty>
        ) : (
          <div className="space-y-3">
            {data.questions.map((q) => (
              <QuestionCard key={q.id} q={q} live={data.live} />
            ))}
          </div>
        )}
      </div>
    </PageA>
  )
}

export function InboxA({ only }: { only?: Status }) {
  const { n } = useParams()
  const nav = useNavigate()
  const { data, loading } = useLoad(api.tenders)
  const [filter, setFilter] = useState<Filter>('review')
  const [sort, setSort] = useState<Sort>('deadline')
  const [q, setQ] = useState('')
  const [discard, setDiscard] = useState<TenderRow | null>(null)
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({ [GROUPS[3].title]: true })

  const rows = useMemo(() => {
    let r = data ?? []
    if (only) r = r.filter((t) => t.status === only)
    else if (filter === 'review') r = r.filter((t) => t.status !== 'discarded')
    else if (filter === 'discarded') r = r.filter((t) => t.status === 'discarded')
    if (q.trim()) {
      const s = q.toLowerCase()
      r = r.filter((t) => `${t.title} ${t.buyer ?? ''} ${t.number}`.toLowerCase().includes(s))
    }
    const key = (t: TenderRow) => (sort === 'deadline' ? new Date(t.deadline ?? '2999-01-01').getTime() : sort === 'budget' ? -Number(t.budget_eur ?? 0) : -new Date(t.updated_at ?? 0).getTime())
    return [...r].sort((a, b) => key(a) - key(b))
  }, [data, filter, sort, q, only])

  const inGroup = (g: (typeof GROUPS)[number]) => rows.filter((t) => g.id.includes(verdictOf(t)))
  const flat = GROUPS.flatMap((g) => (collapsed[g.title] && filter === 'all' ? [] : inGroup(g)))
  const idx = flat.findIndex((t) => t.number === n)
  const go = (i: number) => flat[i] && nav(`${BASE}/${only ? 'preguntas/' : ''}t/${flat[i].number}`)
  useHotkeys(
    useMemo(
      () => ({
        j: () => go(Math.min(flat.length - 1, idx + 1)),
        k: () => go(Math.max(0, idx - 1)),
        ArrowDown: () => go(Math.min(flat.length - 1, idx + 1)),
        ArrowUp: () => go(Math.max(0, idx - 1)),
        Escape: () => nav(only ? `${BASE}/preguntas` : BASE),
        x: () => idx >= 0 && setDiscard(flat[idx]),
        '/': () => document.getElementById('inbox-search')?.focus(),
      }),
      // eslint-disable-next-line react-hooks/exhaustive-deps
      [flat, idx, only],
    ),
  )

  return (
    <div className="flex h-full">
      <section className={cn('flex min-w-0 flex-col border-r border-border', n ? 'hidden w-[44%] lg:flex' : 'flex-1')}>
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
          <h1 className="mr-2 text-base font-semibold">{only ? 'Preguntas para vosotros' : 'Bandeja'}</h1>
          {!only && (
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
          )}
          <div className="relative ml-auto w-full sm:w-56">
            <Search className="absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
            <Input id="inbox-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar" className="h-9 pl-8" />
          </div>
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="h-9 rounded-lg border border-input bg-card px-2 text-xs" aria-label="Ordenar">
            <option value="deadline">Plazo</option>
            <option value="budget">Importe</option>
            <option value="recent">Recientes</option>
          </select>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {loading && !data ? (
            <div className="space-y-2 p-4">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-16" />
              ))}
            </div>
          ) : !rows.length ? (
            <div className="p-6">
              <Empty icon={<InboxIcon />} title={only ? 'No hay preguntas pendientes' : 'Nada por aquí'}>
                {only ? 'Cuando Licita necesite un dato vuestro para decidir, aparecerá aquí.' : 'Lanzad una búsqueda para traer licitaciones nuevas.'}
              </Empty>
            </div>
          ) : (
            GROUPS.map((g) => {
              const items = inGroup(g)
              if (!items.length) return null
              const closed = collapsed[g.title] && filter === 'all'
              return (
                <div key={g.title}>
                  <button
                    type="button"
                    onClick={() => setCollapsed((c) => ({ ...c, [g.title]: !c[g.title] }))}
                    className="sticky top-0 z-10 flex w-full items-center gap-2 border-b border-border bg-background/95 px-4 py-2 text-xs font-medium text-muted-foreground backdrop-blur"
                  >
                    <ChevronDown className={cn('size-3.5 transition-transform', closed && '-rotate-90')} />
                    <span className={cn('size-1.5 rounded-full', VERDICT[g.id[0]].dot)} />
                    {g.title}
                    <span className="font-mono tabular">{items.length}</span>
                  </button>
                  {!closed &&
                    items.map((t, i) => (
                      <Appear key={t.number} i={i}>
                        <Row t={t} active={t.number === n} onOpen={() => nav(`${BASE}/${only ? 'preguntas/' : ''}t/${t.number}`)} onDiscard={() => setDiscard(t)} />
                      </Appear>
                    ))}
                </div>
              )
            })
          )}
        </div>
        <div className="hidden items-center gap-3 border-t border-border px-4 py-2 text-[11px] text-muted-foreground lg:flex">
          <span>
            <Kbd>j</Kbd> <Kbd>k</Kbd> moverse
          </span>
          <span>
            <Kbd>x</Kbd> descartar
          </span>
          <span>
            <Kbd>/</Kbd> buscar
          </span>
          <span>
            <Kbd>esc</Kbd> cerrar
          </span>
        </div>
      </section>
      {n ? (
        <section className="min-w-0 flex-1">
          <DetailA key={n} n={n} onClose={() => nav(only ? `${BASE}/preguntas` : BASE)} />
        </section>
      ) : (
        <section className="hidden flex-1 items-center justify-center lg:flex">
          <div className="text-center text-sm text-muted-foreground">
            <ListChecks className="mx-auto mb-2 size-6" />
            Elegid una licitación para ver su análisis
          </div>
        </section>
      )}
      {discard && <DiscardDialog t={discard} open onOpenChange={(o) => !o && setDiscard(null)} />}
    </div>
  )
}

// --- the detail panel ----------------------------------------------------------------------------

function DetailA({ n, onClose }: { n: string; onClose: () => void }) {
  const { d, error, target, open } = useTenderWorkspace(n)
  const [tab, setTab] = useState('resumen')
  if (error) return <p className="p-6 text-danger">{error}</p>
  if (!d)
    return (
      <div className="space-y-3 p-6">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-20" />
        <Skeleton className="h-60" />
      </div>
    )
  return (
    <CitationContext.Provider
      value={(c) => {
        open(c)
        setTab('pliego')
      }}
    >
      <Tabs value={tab} onValueChange={setTab} className="flex h-full flex-col">
        <div className="border-b border-border px-6 pt-4">
          <div className="flex items-center gap-2">
            <VerdictBadge t={d} />
            <span className="font-mono text-xs text-muted-foreground">{d.number}</span>
            <div className="ml-auto flex items-center gap-1">
              <TenderActions t={d} compact onDiscarded={onClose} />
              <Button variant="ghost" size="iconSm" onClick={onClose} aria-label="Cerrar">
                <X />
              </Button>
            </div>
          </div>
          <h2 className="mt-2 text-lg leading-snug font-semibold">{d.title}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
            <span>{d.buyer}</span>
            {d.url && (
              <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                PLACSP <ExternalLink className="size-3" />
              </a>
            )}
          </div>
          <TabsList className="mt-3 -mb-px border-0">
            <TabsTrigger value="resumen">
              <Sparkles /> Resumen
            </TabsTrigger>
            <TabsTrigger value="pliego">
              <FileText /> Pliego
            </TabsTrigger>
            <TabsTrigger value="requisitos">
              <ListChecks /> Requisitos
            </TabsTrigger>
            <TabsTrigger value="seguimiento">
              <NotebookPen /> Seguimiento
            </TabsTrigger>
          </TabsList>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <TabsContent value="resumen" className="space-y-5 p-6">
            <TrashedBanner t={d} />
            <KeyFacts d={d} />
            <DecisionCard d={d} />
            <ProsCons d={d} />
            <Card className="p-5">
              <SectionTitle>Criterios de adjudicación</SectionTitle>
              <AwardChart d={d} />
            </Card>
          </TabsContent>
          <TabsContent value="pliego" className="h-full">
            <PdfViewer number={d.number} documents={d.documents} target={target} className="h-full" />
          </TabsContent>
          <TabsContent value="requisitos" className="space-y-6 p-6">
            <section>
              <SectionTitle>Requisitos frente a vuestro perfil</SectionTitle>
              <Requirements items={d.requirements} by={d.decided_by} />
            </section>
            <section>
              <SectionTitle>Lo que dicen los pliegos</SectionTitle>
              <FieldList d={d} />
            </section>
          </TabsContent>
          <TabsContent value="seguimiento" className="space-y-6 p-6">
            <section>
              <SectionTitle>Notas del equipo</SectionTitle>
              <Notes key={d.number} d={d} />
            </section>
            <section>
              <SectionTitle>Historial</SectionTitle>
              <History d={d} />
            </section>
          </TabsContent>
        </div>
      </Tabs>
    </CitationContext.Provider>
  )
}
