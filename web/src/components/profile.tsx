import { Building2, Check, CircleHelp, Lightbulb, MessageSquare, Pencil, Plus, Send, Sparkles, X } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { CPV_LABEL, KEY_LABEL, REASONS, SOURCE_LABEL, date, money } from '@/lib/format'
import { invalidate, useLoad } from '@/lib/hooks'
import type { Company, FactKey, JsonSchema, Question, Suggestion } from '@/lib/types'
import { Badge, Button, Card, Dialog, DialogContent, Empty, Input, SectionTitle, Skeleton, Textarea, cn } from './ui'

// --- values ---------------------------------------------------------------------------------------

const PROP_LABEL: Record<string, string> = {
  onsite_provinces: 'Provincias con servicio presencial',
  full_time_onsite: 'Acepta presencia diaria',
  response_hours: 'Tiempo para estar en el sitio (horas)',
  offered: 'Servicios que presta',
  not_offered: 'Servicios que no presta',
  languages_frameworks: 'Lenguajes y frameworks',
  platforms: 'Plataformas',
  authorised_partner_of: 'Partner autorizado de',
  resells_licences: 'Revende licencias',
  certifications: 'Certificaciones',
  profiles: 'Perfiles',
  max_people_per_contract: 'Máx. personas por contrato',
  projects: 'Proyectos',
  min_hourly_rate_eur: 'Tarifa mínima por hora',
  min_contract_eur: 'Importe mínimo de contrato',
  joint_bids: 'Iría en UTE',
  annual_turnover_eur: 'Volumen anual de negocios',
  net_worth_eur: 'Patrimonio neto',
  professional_liability_insurance_eur: 'Seguro de RC profesional',
  staff: 'Plantilla',
  ens_level: 'Nivel ENS',
  classification: 'Clasificación',
  role: 'Rol',
  people: 'Personas',
  min_years: 'Años mín.',
  type: 'Tipo',
  client: 'Cliente',
  annual_eur: 'Importe anual',
  year: 'Año',
  name: 'Nombre',
  holders: 'Titulares',
}

const VALUE_ES: Record<string, string> = { public: 'pública', private: 'privada' }

function Value({ k, v }: { k: string; v: unknown }) {
  if (v === null || v === undefined || v === '') return <span className="text-muted-foreground">—</span>
  if (typeof v === 'boolean') return <span>{v ? 'Sí' : 'No'}</span>
  if (typeof v === 'number') return <span className="tabular">{k.endsWith('_eur') ? money(v) : v.toLocaleString('es-ES')}</span>
  if (Array.isArray(v)) {
    if (!v.length) return <span className="text-muted-foreground">ninguno</span>
    if (typeof v[0] === 'object') {
      const cols = Object.keys(v[0] as object)
      return (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-muted-foreground">
                {cols.map((c) => (
                  <th key={c} className="py-1 pr-3 font-medium">
                    {PROP_LABEL[c] ?? c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(v as Record<string, unknown>[]).map((row, i) => (
                <tr key={i} className="border-t border-border">
                  {cols.map((c) => (
                    <td key={c} className="py-1 pr-3">
                      <Value k={c} v={row[c]} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    }
    return (
      <div className="flex flex-wrap gap-1">
        {v.map((x, i) => (
          <Badge key={i} className="bg-muted font-normal text-foreground">
            {String(x)}
          </Badge>
        ))}
      </div>
    )
  }
  if (typeof v === 'object') return <span className="text-xs text-muted-foreground">{JSON.stringify(v)}</span>
  return <span>{VALUE_ES[String(v)] ?? String(v)}</span>
}

function FactValue({ value }: { value: Record<string, unknown> }) {
  const entries = Object.entries(value).filter(([k]) => k !== 'extra')
  return (
    <dl className="space-y-2">
      {entries.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs text-muted-foreground">{PROP_LABEL[k] ?? k}</dt>
          <dd className="mt-0.5 text-sm">
            <Value k={k} v={v} />
          </dd>
        </div>
      ))}
    </dl>
  )
}

// --- an editor generated from the key's schema ----------------------------------------------------

function types(s: JsonSchema): string[] {
  return Array.isArray(s.type) ? s.type : s.type ? [s.type] : []
}

function Tags({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  const [draft, setDraft] = useState('')
  const add = () => {
    const t = draft.trim()
    if (t && !value.includes(t)) onChange([...value, t])
    setDraft('')
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-input bg-card p-1.5">
      {value.map((t) => (
        <Badge key={t} className="bg-primary-soft text-primary">
          {t}
          <button type="button" onClick={() => onChange(value.filter((x) => x !== t))} aria-label={`Quitar ${t}`}>
            <X className="size-3" />
          </button>
        </Badge>
      ))}
      <input
        className="min-w-32 flex-1 bg-transparent px-1 py-0.5 text-sm outline-none"
        value={draft}
        placeholder={placeholder ?? 'Escribir y pulsar Intro'}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault()
            add()
          }
        }}
        onBlur={add}
      />
    </div>
  )
}

function Field({ name, schema, value, onChange }: { name: string; schema: JsonSchema; value: unknown; onChange: (v: unknown) => void }) {
  const t = types(schema)
  if (t.includes('boolean'))
    return (
      <button type="button" role="switch" aria-checked={Boolean(value)} onClick={() => onChange(!value)} className={cn('relative h-6 w-11 rounded-full transition-colors', value ? 'bg-primary' : 'bg-input')}>
        <span className={cn('absolute top-0.5 left-0.5 size-5 rounded-full bg-white shadow transition-transform', value ? 'translate-x-5' : '')} />
      </button>
    )
  if (t.includes('number') || t.includes('integer'))
    return (
      <Input
        type="number"
        value={value === null || value === undefined ? '' : String(value)}
        onChange={(e) => onChange(e.target.value === '' ? (t.includes('null') ? null : undefined) : Number(e.target.value))}
        className="max-w-56"
      />
    )
  if (t.includes('array') && schema.items && types(schema.items).includes('object')) {
    const rows = (Array.isArray(value) ? value : []) as Record<string, unknown>[]
    const cols = Object.entries(schema.items.properties ?? {})
    return (
      <div className="space-y-2">
        {rows.map((row, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2 rounded-lg border border-border p-2">
            {cols.map(([c, cs]) => (
              <label key={c} className="grid gap-1 text-xs text-muted-foreground">
                {PROP_LABEL[c] ?? c}
                <Input
                  className="h-8 w-36"
                  type={types(cs).some((x) => x === 'number' || x === 'integer') ? 'number' : 'text'}
                  value={row[c] === null || row[c] === undefined ? '' : String(row[c])}
                  onChange={(e) => {
                    const isNum = types(cs).some((x) => x === 'number' || x === 'integer')
                    const next = [...rows]
                    next[i] = { ...row, [c]: isNum ? (e.target.value === '' ? null : Number(e.target.value)) : e.target.value }
                    onChange(next)
                  }}
                />
              </label>
            ))}
            <Button variant="ghost" size="iconSm" onClick={() => onChange(rows.filter((_, j) => j !== i))} aria-label="Quitar fila">
              <X />
            </Button>
          </div>
        ))}
        <Button variant="soft" size="sm" onClick={() => onChange([...rows, {}])}>
          <Plus /> Añadir
        </Button>
      </div>
    )
  }
  if (t.includes('array')) return <Tags value={(Array.isArray(value) ? value : []).map(String)} onChange={onChange} />
  return <Input value={value === null || value === undefined ? '' : String(value)} onChange={(e) => onChange(e.target.value || (t.includes('null') ? null : ''))} placeholder={name} />
}

export function FactEditor({ k, initial, onSave, saveLabel = 'Guardar' }: { k: FactKey; initial: Record<string, unknown>; onSave: (v: Record<string, unknown>) => Promise<void>; saveLabel?: string }) {
  const [value, setValue] = useState<Record<string, unknown>>(initial)
  const [busy, setBusy] = useState(false)
  const props = Object.entries(k.schema.properties ?? {}).filter(([n]) => n !== 'extra')
  return (
    <div className="space-y-4">
      {props.map(([name, s]) => (
        <div key={name} className="grid gap-1.5">
          <label className="text-sm font-medium">
            {PROP_LABEL[name] ?? name}
            {k.schema.required?.includes(name) && <span className="ml-1 text-danger">*</span>}
          </label>
          {s.description && <p className="-mt-1 text-xs text-muted-foreground">{s.description}</p>}
          <Field name={name} schema={s} value={value[name]} onChange={(v) => setValue((old) => ({ ...old, [name]: v }))} />
        </div>
      ))}
      <div className="flex justify-end">
        <Button
          variant="primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await onSave(Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined)))
            } finally {
              setBusy(false)
            }
          }}
        >
          <Check /> {saveLabel}
        </Button>
      </div>
    </div>
  )
}

// --- suggestions from discards --------------------------------------------------------------------

function SuggestionCard({ s, k }: { s: Suggestion; k: FactKey | undefined }) {
  const [editing, setEditing] = useState(false)
  const reason = REASONS.find((r) => r.id === s.reason)?.label ?? s.reason
  async function resolve(accept: boolean, value?: Record<string, unknown>) {
    await api.resolveSuggestion(s.id, accept, value)
    toast.success(accept ? 'Perfil actualizado: lo tendremos en cuenta en la próxima búsqueda' : 'Sugerencia descartada')
    invalidate()
  }
  return (
    <motion.div layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
      <Card className="border-question/30 p-4">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-question-soft p-2 text-question">
            <Lightbulb className="size-4" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
              {KEY_LABEL[s.key] ?? s.key}
              <Badge className="bg-muted text-muted-foreground">descarte: {reason}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">{s.note}</p>
            {!editing && (
              <div className="mt-3 rounded-lg bg-muted/60 p-3">
                <FactValue value={s.value} />
              </div>
            )}
            {editing && k && (
              <div className="mt-3 rounded-lg border border-border p-3">
                <FactEditor k={k} initial={s.value} saveLabel="Aceptar con cambios" onSave={(v) => resolve(true, v)} />
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {!editing && (
                <Button variant="primary" size="sm" onClick={() => void resolve(true)}>
                  <Check /> Aceptar
                </Button>
              )}
              <Button variant="secondary" size="sm" onClick={() => setEditing((e) => !e)}>
                <Pencil /> {editing ? 'Cancelar edición' : 'Editar antes'}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => void resolve(false)}>
                Descartar
              </Button>
              <Link to={`../t/${s.number}`} relative="path" className="ml-auto self-center text-xs text-primary hover:underline">
                ver la licitación
              </Link>
            </div>
          </div>
        </div>
      </Card>
    </motion.div>
  )
}

// --- questions and the chat ----------------------------------------------------------------------

function QuestionCard({ q, live }: { q: Question; live: boolean }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Card className="p-4">
      <div className="mb-2 flex items-center gap-2 text-sm font-medium">
        <CircleHelp className="size-4 text-question" />
        {KEY_LABEL[q.key] ?? q.key}
        <span className="text-xs font-normal text-muted-foreground">
          · {q.tenders.length === 1 ? 'una licitación espera' : `${q.tenders.length} licitaciones esperan`}
        </span>
      </div>
      {q.known && <p className="mb-2 text-xs text-muted-foreground">Licita ya tiene información sobre este tema; para decidir necesita un detalle más.</p>}
      <ul className="mb-3 space-y-1">
        {q.tenders.map((n) => (
          <li key={n}>
            <Link to={`../t/${n}`} relative="path" className="line-clamp-1 text-xs text-primary hover:underline">
              {q.titles?.[n] ?? n}
            </Link>
          </li>
        ))}
      </ul>
      <div className="space-y-2">
        {q.turns.map((t, i) => (
          <div key={i} className={cn('max-w-[90%] rounded-2xl px-3 py-2 text-sm', t.role === 'licita' ? 'bg-muted' : 'ml-auto bg-primary text-primary-foreground')}>
            {t.text}
          </div>
        ))}
      </div>
      <div className="mt-3 flex gap-2">
        <Textarea
          className="min-h-10"
          placeholder={live ? 'Escribir la respuesta…' : 'En la demo pública las respuestas están desactivadas (cada una llama a un modelo).'}
          value={text}
          disabled={!live}
          onChange={(e) => setText(e.target.value)}
        />
        <Button
          variant="primary"
          size="icon"
          disabled={!live || busy || text.trim().length < 2}
          aria-label="Enviar"
          onClick={async () => {
            setBusy(true)
            try {
              const r = await api.answer(q.id, text)
              toast.success(r.status === 'saved' ? 'Guardado: Licita volverá a decidir las licitaciones que esperaban' : 'Licita necesita un poco más de detalle')
              setText('')
              invalidate()
            } catch (e) {
              toast.error(e instanceof Error ? e.message : String(e))
            } finally {
              setBusy(false)
            }
          }}
        >
          <Send />
        </Button>
      </div>
    </Card>
  )
}

export { QuestionCard }

export function ProfileChat({ c }: { c: Company }) {
  const open = c.questions.filter((q) => q.status === 'open' || q.status === 'followup')
  return (
    <Card className="flex flex-col overflow-hidden">
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <MessageSquare className="size-4 text-primary" />
        <span className="text-sm font-semibold">Información para Licita</span>
        {!c.live && <Badge className="ml-auto bg-muted text-muted-foreground">demo</Badge>}
      </div>
      <div className="space-y-3 p-4 text-sm">
        <div className="max-w-[92%] rounded-2xl bg-muted px-3 py-2">
          Cuanta más información tenga Licita sobre {c.name.split(',')[0]}, más precisa será la búsqueda.{' '}
          {open.length ? `Hay ${open.length} pregunta${open.length === 1 ? '' : 's'} pendiente${open.length === 1 ? '' : 's'}, a continuación.` : 'No hay preguntas pendientes.'}
        </div>
        {!c.live && (
          <p className="rounded-lg bg-question-soft px-3 py-2 text-xs text-question">
            En la demo pública el chat no llama a ningún modelo. Los datos pueden editarse directamente en cada tarjeta.
          </p>
        )}
      </div>
    </Card>
  )
}

// --- the page ---------------------------------------------------------------------------------------

export function ProfilePage() {
  const { data: c, error } = useLoad(api.company)
  const [edit, setEdit] = useState<FactKey | null>(null)
  const [params, setParams] = useSearchParams()
  const wanted = params.get('editar')
  useEffect(() => {
    if (!c || !wanted) return
    const k = c.keys.find((x) => x.key === wanted)
    if (k) setEdit(k)
    setParams({}, { replace: true })
  }, [c, wanted, setParams])
  if (error) return <p className="text-danger">{error}</p>
  if (!c)
    return (
      <div className="space-y-4">
        <Skeleton className="h-32" />
        <Skeleton className="h-64" />
      </div>
    )
  const byKey = Object.fromEntries(c.keys.map((k) => [k.key, k]))
  const open = c.questions.filter((q) => q.status === 'open' || q.status === 'followup')
  const known = c.keys.filter((k) => k.fact)
  const complete = c.keys.filter((k) => k.fact?.status === 'complete').length
  return (
    <div className="space-y-8">
      <Card className="overflow-hidden">
        <div className="flex flex-col gap-4 p-6 md:flex-row md:items-start">
          <div className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-brand text-background">
            <Building2 className="size-6" />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-semibold tracking-tight">{c.name}</h1>
            <p className="text-sm text-muted-foreground">{c.city}</p>
            <p className="mt-2 max-w-2xl text-sm leading-relaxed">{c.summary}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {c.cpv_prefixes.map((x) => (
                <Badge key={x} className="bg-muted font-normal text-foreground">
                  {CPV_LABEL[x] ? (
                    <>
                      {CPV_LABEL[x]} <span className="font-mono text-muted-foreground">{x}</span>
                    </>
                  ) : (
                    `CPV ${x}`
                  )}
                </Badge>
              ))}
              <Badge className="bg-muted font-normal text-foreground">
                {money(c.budget_eur.min)} – {money(c.budget_eur.max)}
              </Badge>
              {c.regions.map((r) => (
                <Badge key={r} className="bg-muted font-normal text-foreground">
                  {r}
                </Badge>
              ))}
            </div>
          </div>
          <div className="w-full shrink-0 md:w-56">
            <div className="text-xs text-muted-foreground">Conocimiento de la empresa</div>
            <div className="mt-1 text-2xl font-semibold tabular">
              {complete}/{c.keys.length}
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted">
              <motion.div className="h-full bg-seal" initial={{ width: 0 }} animate={{ width: `${(complete / c.keys.length) * 100}%` }} transition={{ duration: 0.8 }} />
            </div>
            <p className="mt-1 text-xs text-muted-foreground">temas completos · {open.length} preguntas abiertas</p>
          </div>
        </div>
      </Card>

      {c.suggestions.length > 0 && (
        <section>
          <SectionTitle>
            <span className="inline-flex items-center gap-1.5">
              <Sparkles className="size-3.5 text-question" /> Sugerencias de Licita · {c.suggestions.length}
            </span>
          </SectionTitle>
          <p className="-mt-1 mb-3 text-sm text-muted-foreground">Surgen de los motivos de descarte. El perfil no cambia hasta aceptarlas.</p>
          <div className="space-y-3">
            {c.suggestions.map((s) => (
              <SuggestionCard key={s.id} s={s} k={byKey[s.key]} />
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section>
          <SectionTitle>Lo que Licita sabe · {known.length} de {c.keys.length} temas</SectionTitle>
          <div className="grid gap-3 md:grid-cols-2">
            {c.keys.map((k) => (
              <Card key={k.key} className="flex flex-col p-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold">{KEY_LABEL[k.key] ?? k.key}</div>
                    <div className="text-xs text-muted-foreground">{k.description}</div>
                  </div>
                  <Button variant="ghost" size="iconSm" onClick={() => setEdit(k)} aria-label={`Editar ${KEY_LABEL[k.key] ?? k.key}`}>
                    <Pencil />
                  </Button>
                </div>
                <div className="mt-3 flex-1">
                  {k.fact ? <FactValue value={k.fact.value} /> : <Empty icon={<CircleHelp />} title="Sin información todavía">Licita lo preguntará cuando una licitación lo necesite. También puede completarse ahora.</Empty>}
                </div>
                {k.fact && (
                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border pt-2 text-[11px] text-muted-foreground">
                    <Badge className={k.fact.status === 'complete' ? 'bg-candidate-soft text-candidate' : 'bg-question-soft text-question'}>{k.fact.status === 'complete' ? 'completo' : 'incompleto'}</Badge>
                    <span>
                      {SOURCE_LABEL[k.fact.source] ?? k.fact.source} · {date(k.fact.at)}
                    </span>
                  </div>
                )}
              </Card>
            ))}
          </div>
        </section>
        <aside className="space-y-4">
          <ProfileChat c={c} />
          {open.map((q) => (
            <QuestionCard key={q.id} q={q} live={c.live} />
          ))}
        </aside>
      </div>

      <Dialog open={edit !== null} onOpenChange={(o) => !o && setEdit(null)}>
        {edit && (
          <DialogContent title={KEY_LABEL[edit.key] ?? edit.key} description={edit.question} className="max-h-[85vh] overflow-y-auto">
            <FactEditor
              k={edit}
              initial={edit.fact?.value ?? {}}
              onSave={async (v) => {
                try {
                  const r = await api.putFact(edit.key, v)
                  toast.success(r.status === 'complete' ? 'Guardado' : `Guardado, aún falta: ${r.missing.join(', ')}`)
                  setEdit(null)
                  invalidate()
                } catch (e) {
                  toast.error(e instanceof Error ? e.message : String(e))
                }
              }}
            />
          </DialogContent>
        )}
      </Dialog>
    </div>
  )
}
