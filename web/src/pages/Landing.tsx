import {
  ArrowRight,
  BadgeCheck,
  Check,
  FileSearch,
  FileText,
  Filter,
  Gavel,
  Loader2,
  Quote as QuoteIcon,
  Radar,
  ScanSearch,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Logo } from '@/components/Logo'
import { StatusBadge } from '@/components/tender'
import { Badge, Button, Card, cn } from '@/components/ui'
import { api, replay } from '@/lib/api'
import { DOC_LABEL, NODES, docOf, money, rowReason } from '@/lib/format'
import type { TenderDetail } from '@/lib/types'

const DEMOS = [
  { n: '20967809', label: 'Traducción automática para la web de Calp', hint: 'una que encaja' },
  { n: '20836815', label: 'Data Driven para la Zona Franca', hint: 'una que no' },
  { n: '20967453', label: 'Licencias IBM para IBERMUTUA', hint: 'parece vuestra, pero no' },
]

function nodeDetail(node: string, d: Record<string, unknown>): string {
  if (node === 'screen') {
    const r = (d.rules ?? {}) as Record<string, string>
    return `${Object.values(r).filter((v) => v === 'pass').length}/${Object.keys(r).length} reglas superadas`
  }
  if (node === 'load_documents') return ((d.documents as string[]) ?? []).map((x) => DOC_LABEL[x.replace('.pdf', '')] ?? x).join(' + ')
  if (node === 'retrieve') return `${String(d.pages)} páginas · ${String(d.chunks)} fragmentos`
  if (node === 'extract') {
    const f = (d.fields ?? {}) as Record<string, string>
    const cited = Object.values(f).filter((v) => v === 'verified' || v === 'explicit_none').length
    return `${cited} datos citados; el resto no aparece en el pliego`
  }
  if (node === 'requirements') {
    const r = (d.requirements ?? {}) as Record<string, string>
    return `${Object.keys(r).length} requisitos comprobados`
  }
  return ''
}

function Demo() {
  const [pick, setPick] = useState(DEMOS[0].n)
  const [done, setDone] = useState<Record<string, string>>({})
  const [running, setRunning] = useState(false)
  const [detail, setDetail] = useState<TenderDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const stop = useRef<(() => void) | null>(null)

  useEffect(() => () => stop.current?.(), [])

  function run(n: string) {
    stop.current?.()
    setPick(n)
    setDone({})
    setDetail(null)
    setError(null)
    setRunning(true)
    stop.current = replay(
      n,
      (e) => {
        if (e.kind === 'node') setDone((d) => ({ ...d, [e.node]: nodeDetail(e.node, e.detail) }))
        if (e.kind === 'done') {
          setRunning(false)
          api.tender(n).then(setDetail, () => undefined)
        }
        if (e.kind === 'error') {
          setRunning(false)
          setError('No se ha podido conectar con la demo.')
        }
      },
      0.7,
    )
  }

  const current = NODES.findIndex((x) => !(x.id in done))
  return (
    <Card className="overflow-hidden shadow-pop">
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/40 px-4 py-3">
        <span className="mr-1 text-xs font-medium text-muted-foreground">Elegid una licitación real:</span>
        {DEMOS.map((d) => (
          <button
            key={d.n}
            type="button"
            onClick={() => run(d.n)}
            className={cn('rounded-full border px-3 py-1 text-xs transition-colors', pick === d.n ? 'border-primary bg-primary-soft text-primary' : 'border-border bg-card hover:bg-muted')}
          >
            {d.label} <span className="text-muted-foreground">· {d.hint}</span>
          </button>
        ))}
      </div>
      <div className="grid md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div className="border-b border-border p-5 md:border-r md:border-b-0">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-sm font-semibold">El agente, paso a paso</span>
            {!running && !Object.keys(done).length && (
              <Button variant="primary" size="sm" onClick={() => run(pick)}>
                <Radar /> Analizar
              </Button>
            )}
          </div>
          <ol className="space-y-1">
            {NODES.map((s, i) => {
              const ok = s.id in done || (s.id === 'decide' && detail)
              const active = running && i === current
              return (
                <li key={s.id} className={cn('flex gap-3 rounded-lg px-2 py-2 transition-colors', active && 'bg-primary-soft')}>
                  <span className={cn('mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full', ok ? 'bg-candidate text-white' : 'border border-border')}>
                    {ok ? <Check className="size-3" /> : active ? <Loader2 className="size-3 animate-spin text-primary" /> : null}
                  </span>
                  <div className="min-w-0">
                    <div className={cn('text-sm', ok || active ? 'font-medium' : 'text-muted-foreground')}>{s.label}</div>
                    <div className="truncate font-mono text-[11px] text-muted-foreground">{done[s.id] || s.what}</div>
                  </div>
                </li>
              )
            })}
          </ol>
          {error && <p className="mt-2 text-xs text-danger">{error}</p>}
        </div>
        <div className="min-h-[340px] p-5">
          <AnimatePresence mode="wait">
            {detail ? (
              <motion.div key={detail.number} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-4">
                <div>
                  <StatusBadge status={detail.status} />
                  <h4 className="mt-2 leading-snug font-semibold">{detail.title}</h4>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {detail.buyer} · {money(detail.budget_eur)}
                  </p>
                </div>
                <p className="text-sm leading-relaxed">{rowReason(detail.outcome.reason, detail.outcome.by)}</p>
                {detail.outcome.citation && (
                  <figure className="rounded-lg border-l-2 border-primary/60 bg-muted/60 px-3 py-2">
                    <blockquote className="text-[13px] italic">«{detail.outcome.citation.quote}»</blockquote>
                    <figcaption className="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground">
                      <FileSearch className="size-3" />
                      {DOC_LABEL[docOf(detail.outcome.citation.chunk)]}, página {detail.outcome.citation.page}
                    </figcaption>
                  </figure>
                )}
                <div className="flex flex-wrap gap-2 text-xs">
                  <Badge className="bg-candidate-soft text-candidate">{detail.outcome.pros?.length ?? 0} razones a favor</Badge>
                  <Badge className="bg-danger-soft text-danger">{detail.outcome.cons?.length ?? 0} en contra</Badge>
                  {detail.proven && (
                    <Badge className="bg-muted text-foreground">
                      <BadgeCheck className="size-3" /> descarte con prueba
                    </Badge>
                  )}
                </div>
                {detail.status === 'discarded' && (
                  <p className="text-xs text-muted-foreground">
                    Aunque haya razones a favor, basta un requisito excluyente probado para descartarla: la cláusula del pliego y el dato de la empresa que la contradice.
                  </p>
                )}
                <Link to={`/app/t/${detail.number}`} className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
                  Abrir el análisis completo, con el pliego <ArrowRight className="size-4" />
                </Link>
              </motion.div>
            ) : (
              <motion.div key="empty" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex h-full flex-col items-center justify-center gap-3 text-center text-sm text-muted-foreground">
                <div className="rounded-2xl bg-muted p-4">
                  <Gavel className="size-6" />
                </div>
                {running ? 'Leyendo los pliegos…' : 'Pulsad «Analizar» para ver cómo Licita decide, con la cláusula que lo justifica.'}
                <span className="text-[11px]">Reproducción de un análisis real ya guardado: sin coste.</span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </Card>
  )
}

/** The hero's second half: the page of the pliego the decision cites, the quote lit up. A sketch
 * of the real page (Zona Franca, PCAP p. 8), not an image: light in both themes and on phones. */
function PliegoPage() {
  return (
    <div className="absolute top-0 right-0 w-[78%] rotate-2 rounded-lg border border-border bg-white p-4 text-[#1f2937] shadow-pop sm:w-[72%]" aria-hidden="true">
      <div className="flex items-center justify-between text-[9px] font-semibold tracking-wide text-[#6b7280] uppercase">
        <span>Pliego de cláusulas administrativas</span>
        <span>p. 8</span>
      </div>
      <div className="mt-3 space-y-1.5">
        {[92, 60].map((w, i) => (
          <div key={i} className="h-1.5 rounded bg-[#e5e7eb]" style={{ width: `${w}%` }} />
        ))}
        <p className="pt-1 text-[10px] font-semibold">F.2. Solvencia técnica o profesional</p>
        <p className="relative w-fit text-[10px] leading-snug">
          <motion.span
            className="absolute -inset-x-0.5 -inset-y-px rounded-sm bg-[#fde047]"
            initial={{ scaleX: 0 }}
            animate={{ scaleX: 1 }}
            style={{ originX: 0 }}
            transition={{ duration: 0.7, delay: 1.1, ease: 'easeOut' }}
          />
          <span className="relative">2 o más proyectos Data Driven ejecutados de inicio a fin</span>
        </p>
        {[90, 76, 93, 54].map((w, i) => (
          <div key={i} className="h-1.5 rounded bg-[#e5e7eb]" style={{ width: `${w}%` }} />
        ))}
      </div>
    </div>
  )
}

const STEPS = [
  { icon: Radar, title: 'Lee cada mañana la Plataforma', text: 'Miles de licitaciones nuevas o actualizadas del sector público, sin que nadie las busque a mano.' },
  { icon: Filter, title: 'Filtra con vuestras reglas', text: 'CPV, importe, plazo y zona se deciden por código, al instante y sin coste.' },
  { icon: FileText, title: 'Lee los pliegos', text: 'PDFs de cien páginas, con tablas, sellos y casillas marcadas. Busca lo que importa en cada uno.' },
  { icon: ScanSearch, title: 'Extrae con citas', text: 'Presupuesto, solvencia, certificaciones, personal, criterios: cada dato con su página y su frase.' },
  { icon: ShieldCheck, title: 'Comprueba vuestro perfil', text: 'Requisito a requisito, frente a lo que sabe de vuestra empresa. Si falta un dato, os lo pregunta.' },
  { icon: Sparkles, title: 'Decide y os lo explica', text: 'Razones a favor y en contra. Solo descarta con prueba: ante la duda, os la deja como candidata.' },
]

export default function Landing() {
  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-30 border-b border-border/60 bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4">
          <Link to="/">
            <Logo />
          </Link>
          <nav className="hidden gap-5 text-sm text-muted-foreground md:flex">
            <a href="#demo" className="hover:text-foreground">
              Demo
            </a>
            <a href="#como" className="hover:text-foreground">
              Cómo funciona
            </a>
            <a href="#datos" className="hover:text-foreground">
              Resultados
            </a>
          </nav>
          <div className="ml-auto flex gap-2">
            <Button asChild variant="ghost" size="sm" className="hidden sm:inline-flex">
              <Link to="/entrar">Iniciar sesión</Link>
            </Button>
            <Button asChild variant="primary" size="sm">
              <Link to="/entrar">
                Entrar a la demo <ArrowRight />
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0 [background:radial-gradient(60%_50%_at_70%_0%,color-mix(in_srgb,var(--primary)_14%,transparent),transparent),radial-gradient(40%_40%_at_10%_20%,color-mix(in_srgb,var(--seal)_12%,transparent),transparent)]" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-4 pt-16 pb-20 md:grid-cols-[1.1fr_1fr] md:pt-24">
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
            <Badge className="mb-5 border border-border bg-card text-muted-foreground">
              <span className="size-1.5 rounded-full bg-seal" /> Licitaciones públicas para pymes
            </Badge>
            <h1 className="text-4xl leading-[1.08] font-semibold tracking-tight text-balance md:text-[56px]">
              Las licitaciones que podéis ganar, <span className="text-primary">con la cláusula que lo demuestra.</span>
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-muted-foreground">
              Licita lee cada día la Plataforma de Contratación del Sector Público, analiza los pliegos y os dice qué presentar y por qué. Sin horas perdidas en PDFs de cien páginas.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button asChild variant="primary" size="lg">
                <a href="#demo">
                  Probar la demo <ArrowRight />
                </a>
              </Button>
              <Button asChild variant="secondary" size="lg">
                <Link to="/entrar">Ver el portal de una empresa</Link>
              </Button>
            </div>
            <p className="mt-4 text-xs text-muted-foreground">Datos reales de PLACSP · empresa ficticia · ningún modelo se llama desde la demo</p>
          </motion.div>

          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.15 }} className="relative pb-24 sm:pb-0 sm:pr-16">
            <PliegoPage />
            <Card className="relative z-10 mt-36 p-5 shadow-pop sm:mt-32 sm:mr-14">
              <div className="flex items-center gap-2">
                <StatusBadge status="discarded" />
                <span className="text-xs text-muted-foreground">descarte con prueba</span>
              </div>
              <p className="mt-3 text-sm font-semibold">Proyecto Data Driven · Consorci de la Zona Franca</p>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">El pliego exige haber ejecutado al menos dos proyectos Data Driven de inicio a fin en los tres últimos años, y la empresa declara uno.</p>
              <figure className="mt-3 rounded-lg border-l-2 border-primary/60 bg-muted/60 px-3 py-2">
                <QuoteIcon className="mb-1 size-3.5 text-primary" />
                <blockquote className="text-[13px] italic">«2 o más proyectos Data Driven ejecutados de inicio a fin»</blockquote>
                <figcaption className="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  Pliego administrativo, página 8
                  <span className="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-primary-soft px-1.5 py-0.5 font-mono text-primary">
                    <FileSearch className="size-3" /> ver en el pliego
                  </span>
                </figcaption>
              </figure>
            </Card>
          </motion.div>
        </div>
      </section>

      <section id="demo" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-16">
        <div className="mb-8 max-w-2xl">
          <h2 className="text-3xl font-semibold tracking-tight">Miradlo trabajar</h2>
          <p className="mt-2 text-muted-foreground">Tres licitaciones reales de noviembre de 2026, analizadas para una consultora de software y datos de Barcelona.</p>
        </div>
        <Demo />
      </section>

      <section id="como" className="scroll-mt-20 border-y border-border bg-card">
        <div className="mx-auto max-w-6xl px-4 py-16">
          <h2 className="text-3xl font-semibold tracking-tight">Cómo funciona</h2>
          <p className="mt-2 max-w-2xl text-muted-foreground">Un agente de varios pasos: el código decide lo evidente y el modelo solo lo que necesita leer y razonar.</p>
          <div className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {STEPS.map((s, i) => (
              <motion.div key={s.title} initial={{ opacity: 0, y: 10 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.05 }} className="relative">
                <div className="mb-3 flex items-center gap-3">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-primary-soft text-primary">
                    <s.icon className="size-5" />
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">0{i + 1}</span>
                </div>
                <h3 className="font-semibold">{s.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{s.text}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <section id="datos" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-16">
        <h2 className="text-3xl font-semibold tracking-tight">Medido, no prometido</h2>
        <p className="mt-2 max-w-2xl text-muted-foreground">Sobre 20 licitaciones reales etiquetadas a mano, leyendo cada pliego.</p>
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { big: '85 %', text: 'de resultados correctos (17 de 20)' },
            { big: '0', text: 'licitaciones buenas descartadas: la regla que nunca se rompe' },
            { big: '13', text: 'datos por pliego, cada uno con su página y su frase' },
            { big: '< 1 cént.', text: 'de coste por licitación analizada' },
          ].map((x) => (
            <Card key={x.big} className="p-5">
              <div className="text-3xl font-semibold tracking-tight text-primary tabular">{x.big}</div>
              <p className="mt-1 text-sm text-muted-foreground">{x.text}</p>
            </Card>
          ))}
        </div>
        <Card className="mt-10 flex flex-col items-start gap-4 bg-brand p-8 text-background md:flex-row md:items-center">
          <div className="flex-1">
            <h3 className="text-xl font-semibold">Entrad como una empresa de verdad</h3>
            <p className="mt-1 text-sm opacity-75">Portal, búsqueda en segundo plano, pliegos con la cita resaltada, papelera y perfil que aprende de vuestros descartes.</p>
          </div>
          <Button asChild variant="secondary" size="lg">
            <Link to="/entrar">
              Entrar a la demo <ArrowRight />
            </Link>
          </Button>
        </Card>
      </section>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-8 text-xs text-muted-foreground">
          <Logo compact />
          <span>Datos públicos de la Plataforma de Contratación del Sector Público. La empresa de la demo es ficticia.</span>
        </div>
      </footer>
    </div>
  )
}
