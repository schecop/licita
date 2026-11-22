import { useEffect, useState } from 'react'
import { api, progress, type ProgressEvent } from './api'
import { FIELD_NAMES, NODE_NAMES, date, decisionClass, decisionLabel, money, show } from './format'
import type { Citation, TenderDetail } from './types'

function Quote({ c }: { c: Citation | null }) {
  if (!c) return <span className="muted small">sin cita</span>
  const doc = c.chunk.split(':')[0]
  return (
    <blockquote>
      «{c.quote}»<cite>{doc}, p. {c.page}</cite>
    </blockquote>
  )
}

function Progress({ n }: { n: string }) {
  const [steps, setSteps] = useState<ProgressEvent[]>([])
  const [running, setRunning] = useState(false)

  function start() {
    setSteps([])
    setRunning(true)
    progress(n, (e) => {
      setSteps((s) => [...s, e])
      if (e.kind === 'done' || e.kind === 'error') setRunning(false)
    })
  }

  const mode = steps.find((s) => s.kind === 'start')
  return (
    <section className="panel">
      <div className="toolbar">
        <h3>Recorrido del agente</h3>
        <button onClick={start} disabled={running}>{running ? 'Analizando…' : 'Ver el análisis paso a paso'}</button>
      </div>
      {mode && mode.kind === 'start' && (
        <p className="muted small">{mode.mode === 'replay' ? 'Reproducción del análisis guardado (sin coste).' : 'Análisis en vivo.'}</p>
      )}
      <ol className="steps">
        {steps.map((s, i) =>
          s.kind === 'node' ? (
            <li key={i}>
              <strong>✓ {NODE_NAMES[s.node] ?? s.node}</strong>
              <span className="muted small"> {summary(s.detail)}</span>
            </li>
          ) : s.kind === 'done' ? (
            <li key={i} className="done">→ {decisionLabel(s.outcome.decision, s.outcome.needs_info.length > 0)} · {s.outcome.route === 'auto' ? 'aceptada automáticamente' : 'a revisión'}</li>
          ) : s.kind === 'error' ? (
            <li key={i} className="error">{s.message}</li>
          ) : null,
        )}
      </ol>
    </section>
  )
}

function summary(d: Record<string, unknown>): string {
  const parts: string[] = []
  for (const [k, v] of Object.entries(d)) {
    if (k === 'outcome') continue // shown below as the decision
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      const vals = Object.values(v as Record<string, unknown>)
      const ok = vals.filter((x) => x === 'pass' || x === 'verified' || x === 'explicit_none').length
      parts.push(`${k}: ${ok}/${vals.length}`)
    } else if (typeof v === 'number') parts.push(`${k}: ${v}`)
  }
  return parts.join(' · ')
}

function ReviewForm({ d, onSaved }: { d: TenderDetail; onSaved: () => void }) {
  const [decision, setDecision] = useState<'go' | 'no_go'>(d.outcome.decision === 'go' ? 'go' : 'no_go')
  const [reason, setReason] = useState('')
  const [who, setWho] = useState('')
  const [error, setError] = useState<string | null>(null)
  if (d.review)
    return (
      <section className="panel">
        <h3>Revisión humana</h3>
        <p>
          <span className={decisionClass(d.review.decision, false)}>{decisionLabel(d.review.decision, false)}</span> por {d.review.reviewed_by} · {date(d.review.reviewed_at)}
        </p>
        <p>{d.review.reason}</p>
        <p className="muted small">Guardada como etiqueta para el conjunto de evaluación.</p>
      </section>
    )
  return (
    <section className="panel">
      <h3>Revisar esta decisión</h3>
      <p className="muted small">Tu decisión se guarda como etiqueta y entra en el conjunto de evaluación.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          api.review(d.number, decision, reason, who || 'web').then(onSaved, (err: unknown) => setError(String(err)))
        }}
      >
        <div className="tabs">
          <button type="button" className={decision === 'go' ? 'on' : ''} onClick={() => setDecision('go')}>GO</button>
          <button type="button" className={decision === 'no_go' ? 'on' : ''} onClick={() => setDecision('no_go')}>NO-GO</button>
        </div>
        <textarea required minLength={3} placeholder="Por qué (la cláusula o el dato que decide)" value={reason} onChange={(e) => setReason(e.target.value)} />
        <input placeholder="Quién revisa" value={who} onChange={(e) => setWho(e.target.value)} />
        <button type="submit">Guardar revisión</button>
        {error && <p className="error">{error}</p>}
      </form>
    </section>
  )
}

export default function Detail({ n }: { n: string }) {
  const [d, setD] = useState<TenderDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => api.tender(n).then(setD, (e: unknown) => setError(String(e)))
  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [n])

  if (error) return <p className="error">{error}</p>
  if (!d) return <p className="muted">Cargando…</p>
  const o = d.outcome
  const asks = o.needs_info.length > 0
  return (
    <article>
      <a href="#/" className="muted small">← bandeja</a>
      <h2>{d.title}</h2>
      <p className="muted">
        {d.buyer ?? '—'} · {money(d.budget_eur)} · VE {money(d.estimated_value_eur)} · plazo {date(d.deadline)}
        {d.url && (
          <>
            {' · '}
            <a href={d.url} target="_blank" rel="noreferrer">ficha en PLACSP</a>
          </>
        )}
      </p>

      <section className="panel decision">
        <div className="card-head">
          <span className={decisionClass(o.decision, asks)}>{decisionLabel(o.decision, asks)}</span>
          <span className={`route ${o.route}`}>{o.route === 'auto' ? 'aceptada automáticamente' : 'a revisión'}</span>
          <span className="muted small">por {o.by}{o.confidence != null ? ` · confianza ${Math.round(o.confidence * 100)}%` : ''}</span>
        </div>
        <p>{o.reason}</p>
        <Quote c={o.citation} />
        {asks && (
          <p className="info-note">
            Falta saber de la empresa: {o.needs_info.map((x) => (typeof x === 'string' ? x : x.key)).join(', ')} — <a href="#/empresa">responder</a>
          </p>
        )}
      </section>

      <Progress n={n} />

      <section className="panel">
        <h3>Lo que dicen los pliegos</h3>
        <dl className="fields">
          {Object.entries(d.fields).map(([name, f]) => (
            <div key={name} className={`field ${f.check}`}>
              <dt>{FIELD_NAMES[name] ?? name}</dt>
              <dd>
                <span>{name.endsWith('_eur') ? money(f.value) : show(f.value)}</span>
                {f.check !== 'verified' && <span className="check">{f.check}</span>}
                <Quote c={f.citation} />
              </dd>
            </div>
          ))}
        </dl>
      </section>

      {d.requirements.length > 0 && (
        <section className="panel">
          <h3>Requisitos frente al perfil (por código)</h3>
          <ul className="reqs">
            {d.requirements.map((r) => (
              <li key={r.name} className={r.verdict}>
                <strong>{r.verdict === 'pass' ? '✓' : r.verdict === 'fail' ? '✗' : '?'} {r.name}</strong> <span className="muted small">{r.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <ReviewForm d={d} onSaved={() => void load()} />
    </article>
  )
}
