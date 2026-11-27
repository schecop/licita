import { AlertTriangle, ArrowUpRight, Check, CircleDot, Loader2, Radar, Sparkles } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { STATUS, VERDICT, verdictOf, type Verdict } from '@/lib/format'
import { jobStore, progressOf, useJob } from '@/lib/job'
import type { JobEvent, Status } from '@/lib/types'
import { Button, cn } from './ui'

interface TenderBlock {
  number: string
  title: string
  index: number
  total: number
  nodes: { node: string; label: string; detail: string }[]
  done: { status: Status; message: string; verdict: Verdict } | null
}
interface StepBlock {
  id: string
  title: string
  done: boolean
  lines: { kind: 'log' | 'warn'; text: string; number?: string }[]
  tenders: TenderBlock[]
}

/** Events → steps, each with its lines and its tenders (the shape the log draws). */
export function buildLog(events: JobEvent[]): { steps: StepBlock[]; done: JobEvent | null; error: JobEvent | null } {
  const steps: StepBlock[] = []
  let done: JobEvent | null = null
  let error: JobEvent | null = null
  const cur = () => steps[steps.length - 1]
  for (const e of events) {
    if (e.type === 'step') steps.push({ id: e.step ?? String(e.seq), title: e.message, done: false, lines: [], tenders: [] })
    else if (e.type === 'step_done' && cur()) cur().done = true
    else if ((e.type === 'log' || e.type === 'warn') && cur()) cur().lines.push({ kind: e.type, text: e.message, number: e.number })
    else if (e.type === 'tender_start' && cur())
      cur().tenders.push({ number: e.number ?? '', title: e.message, index: e.index ?? 0, total: e.total ?? 0, nodes: [], done: null })
    else if (e.type === 'node' && cur()?.tenders.length) cur().tenders[cur().tenders.length - 1].nodes.push({ node: e.node ?? '', label: e.message, detail: e.detail ?? '' })
    else if (e.type === 'tender_done' && cur()?.tenders.length) cur().tenders[cur().tenders.length - 1].done = {
        status: e.status ?? 'candidate',
        message: e.message,
        verdict: verdictOf({ status: e.status ?? 'candidate', decision: e.decision ?? null, decided_by: e.decided_by ?? 'model', proven: e.proven ?? false }),
      }
    else if (e.type === 'done') done = e
    else if (e.type === 'error') error = e
  }
  return { steps, done, error }
}

function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('size-4 animate-spin text-primary', className)} />
}

function TenderLine({ t, base, live }: { t: TenderBlock; base: string; live: boolean }) {
  const [open, setOpen] = useState(false)
  const expanded = open || (live && !t.done)
  const s = t.done ? VERDICT[t.done.verdict] : null
  return (
    <motion.li initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} className="py-1">
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-start gap-2 text-left">
        {t.done ? <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', s?.dot)} /> : <Spinner className="mt-0.5 size-3.5 shrink-0" />}
        <span className="min-w-0 flex-1">
          <span className="font-mono text-[11px] text-muted-foreground tabular">
            [{t.index}/{t.total}]
          </span>{' '}
          <span className={cn('text-[13px]', t.done ? 'text-foreground' : 'font-medium')}>{t.title}</span>
          {t.done && s && <span className={cn('ml-2 text-xs font-medium', s.text)}>{s.label}</span>}
        </span>
      </button>
      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <ul className="mt-1 ml-1.5 border-l border-border pl-4">
              {t.nodes.map((n, i) => (
                <li key={i} className="flex items-baseline gap-2 py-0.5 font-mono text-[12px]">
                  <Check className="size-3 shrink-0 translate-y-0.5 text-candidate" />
                  <span>{n.label}</span>
                  <span className="truncate text-muted-foreground">{n.detail}</span>
                </li>
              ))}
              {t.done && (
                <li className="py-1 text-[13px] text-muted-foreground">
                  ⎿ {t.done.message.replace(/^[^:]+:\s*/, '')}{' '}
                  <Link to={`${base}/t/${t.number}`} className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline">
                    abrir <ArrowUpRight className="size-3" />
                  </Link>
                </li>
              )}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.li>
  )
}

/** The search as Claude Code would show it: steps with a spinner or a check, what each found,
 * and every tender with the nodes of the graph as they finish. */
export function AgentLog({ events, base, className, follow = true }: { events: JobEvent[]; base: string; className?: string; follow?: boolean }) {
  const { steps, done, error } = useMemo(() => buildLog(events), [events])
  const end = useRef<HTMLDivElement>(null)
  const live = !done && !error
  useEffect(() => {
    if (follow && live) end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [events.length, follow, live])
  if (!events.length) return null
  return (
    <div className={cn('space-y-4', className)}>
      {steps.map((s, i) => {
        const active = !s.done && live && i === steps.length - 1
        return (
          <motion.section key={s.id + i} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }}>
            <div className="flex items-center gap-2.5">
              {s.done ? (
                <span className="flex size-5 items-center justify-center rounded-full bg-candidate text-white">
                  <Check className="size-3" />
                </span>
              ) : active ? (
                <span className="flex size-5 items-center justify-center">
                  <Spinner />
                </span>
              ) : (
                <CircleDot className="size-5 text-muted-foreground" />
              )}
              <span className={cn('text-sm font-medium', active && 'shimmer rounded bg-clip-text')}>{s.title}</span>
            </div>
            {(s.lines.length > 0 || s.tenders.length > 0) && (
              <div className="mt-1.5 ml-2.5 border-l border-border pl-5">
                {s.lines.map((l, j) => (
                  <p key={j} className={cn('py-0.5 text-[13px]', l.kind === 'warn' ? 'text-question' : 'text-muted-foreground')}>
                    {l.kind === 'warn' ? <AlertTriangle className="mr-1 inline size-3.5" /> : '⎿ '}
                    {l.text}
                  </p>
                ))}
                {s.tenders.length > 0 && (
                  <ul className="divide-y divide-border/60">
                    {s.tenders.map((t) => (
                      <TenderLine key={t.number} t={t} base={base} live={live} />
                    ))}
                  </ul>
                )}
              </div>
            )}
          </motion.section>
        )
      })}
      {done && <Summary e={done} base={base} events={events} />}
      {error && (
        <p className="flex items-center gap-2 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
          <AlertTriangle className="size-4" /> {error.message}
        </p>
      )}
      <div ref={end} />
    </div>
  )
}

/** From everything published to the few worth reading: the search's value in one picture. Widths
 * on a log scale, or 2.848 would flatten the 5 at the end into nothing. */
export function Funnel({ steps }: { steps: { label: string; n: number; tone?: string }[] }) {
  const max = Math.max(...steps.map((s) => s.n), 1)
  const w = (n: number) => Math.max(8, (Math.log10(n + 1) / Math.log10(max + 1)) * 100)
  return (
    <ol className="space-y-1.5">
      {steps.map((s, i) => (
        <li key={s.label} className="grid grid-cols-[1fr_auto] items-center gap-3 text-[13px]">
          <div className="relative h-7 overflow-hidden rounded-md bg-muted">
            <motion.div
              className={cn('absolute inset-y-0 left-0 rounded-md', s.tone ?? 'bg-primary/25')}
              initial={{ width: 0 }}
              animate={{ width: `${w(s.n)}%` }}
              transition={{ duration: 0.6, delay: i * 0.08 }}
            />
            <span className="relative flex h-full items-center px-2.5">{s.label}</span>
          </div>
          <span className="w-14 text-right font-semibold tabular">{s.n.toLocaleString('es-ES', { useGrouping: 'always' })}</span>
        </li>
      ))}
    </ol>
  )
}

function Summary({ e, base, events }: { e: JobEvent; base: string; events: JobEvent[] }) {
  const c = e.counts ?? { candidate: 0, needs_info: 0, discarded: 0 }
  const rules = events.find((x) => x.open !== undefined)
  const analysed = e.analysed?.length ?? 0
  return (
    <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} className="rounded-xl border border-border bg-card p-4 shadow-card">
      <div className="flex items-center gap-2 text-sm font-semibold">
        <Sparkles className="size-4 text-seal" /> Búsqueda terminada
      </div>
      {rules?.open !== undefined && (
        <div className="mt-3">
          <Funnel
            steps={[
              { label: 'Licitaciones abiertas en la Plataforma', n: rules.open },
              { label: 'De vuestro sector (CPV)', n: rules.sector ?? 0 },
              { label: 'Pasan vuestras reglas', n: rules.candidates ?? 0 },
              { label: 'Pliegos leídos por Licita', n: analysed },
              { label: 'Candidatas para vosotros', n: c.candidate ?? 0, tone: 'bg-candidate/30' },
            ]}
          />
          <p className="mt-2 text-xs text-muted-foreground">
            De {rules.open.toLocaleString('es-ES', { useGrouping: 'always' })} licitaciones abiertas, solo tenéis que leer {c.candidate ?? 0}. Cada descarte lleva su cláusula.
          </p>
        </div>
      )}
      <div className="mt-3 grid grid-cols-3 gap-2">
        {(['candidate', 'needs_info', 'discarded'] as Status[]).map((k) => (
          <div key={k} className={cn('rounded-lg px-3 py-2', STATUS[k].soft)}>
            <div className={cn('text-2xl font-semibold tabular', STATUS[k].text)}>{c[k] ?? 0}</div>
            <div className="text-xs text-muted-foreground">{k === 'candidate' ? 'candidatas' : k === 'needs_info' ? 'preguntas para vosotros' : 'descartadas con cita'}</div>
          </div>
        ))}
      </div>
      {!!e.pending && <p className="mt-3 text-xs text-muted-foreground">{e.pending} licitaciones más pasan vuestras reglas y esperan a que se descarguen sus pliegos.</p>}
      <Button asChild variant="primary" size="sm" className="mt-3">
        <Link to={base}>Ver mis licitaciones</Link>
      </Button>
    </motion.div>
  )
}

export function SearchButton({ size = 'md', className, onStart }: { size?: 'sm' | 'md' | 'lg'; className?: string; onStart?: () => void }) {
  const { running, events } = useJob()
  const p = progressOf(events)
  return (
    <Button
      variant="primary"
      size={size}
      className={cn('relative overflow-hidden', className)}
      onClick={() => {
        void jobStore.start()
        onStart?.()
      }}
      disabled={running}
    >
      {running ? <Loader2 className="animate-spin" /> : <Radar />}
      {running ? (p.total ? `Analizando ${p.done}/${p.total}` : 'Buscando…') : 'Búscame licitaciones'}
      {running && p.total > 0 && <span className="absolute bottom-0 left-0 h-0.5 bg-primary-foreground/60 transition-all" style={{ width: `${(p.done / p.total) * 100}%` }} />}
    </Button>
  )
}

/** In the header: a search running in the background, from any screen. */
export function JobIndicator({ base }: { base: string }) {
  const { running, events } = useJob()
  const p = progressOf(events)
  if (!running) return null
  return (
    <Link to={`${base}/buscar`} className="flex items-center gap-2 rounded-full border border-border bg-card py-1 pr-3 pl-2 text-xs shadow-card hover:bg-muted">
      <Spinner className="size-3.5" />
      <span className="max-w-56 truncate">{p.total ? `Analizando ${p.done} de ${p.total}` : p.message || 'Buscando…'}</span>
      {p.total > 0 && (
        <span className="h-1 w-12 overflow-hidden rounded-full bg-muted">
          <span className="block h-full bg-primary transition-all" style={{ width: `${(p.done / p.total) * 100}%` }} />
        </span>
      )}
    </Link>
  )
}
