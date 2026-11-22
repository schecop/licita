import { useEffect, useState } from 'react'
import { api } from './api'
import { date, show } from './format'
import type { Knowledge, Question } from './types'

const KEY_NAMES: Record<string, string> = {
  'delivery.onsite': 'Presencia en el cliente',
  'services.lines': 'Líneas de servicio',
  'tech.stack': 'Tecnologías',
  'vendors.partnerships': 'Fabricantes',
  'staff.certifications': 'Certificaciones del equipo',
  'staff.profiles': 'Perfiles de la plantilla',
  'track_record.projects': 'Proyectos de los últimos 3 años',
  'commercial.terms': 'Condiciones comerciales',
}

function Ask({ q, live, onDone }: { q: Question; live: boolean; onDone: () => void }) {
  const [text, setText] = useState('')
  const [reply, setReply] = useState<string | null>(null)
  return (
    <li className="panel">
      <p className="muted small">{KEY_NAMES[q.key] ?? q.key} · {q.tenders.length} licitación(es) esperando: {q.tenders.join(', ')}</p>
      {q.turns.map((t, i) => (
        <p key={i} className={t.role === 'licita' ? 'turn licita' : 'turn company'}>
          <strong>{t.role === 'licita' ? 'Licita' : 'Empresa'}:</strong> {t.text}
        </p>
      ))}
      {reply && <p className="turn licita"><strong>Licita:</strong> {reply}</p>}
      {live ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            api.answer(q.id, text).then(
              (r) => {
                setText('')
                if (r.status === 'followup' && r.question) setReply(r.question)
                else onDone()
              },
              (err: unknown) => setReply(String(err)),
            )
          }}
        >
          <textarea required placeholder="Respuesta de la empresa, en lenguaje natural" value={text} onChange={(e) => setText(e.target.value)} />
          <button type="submit">Responder</button>
        </form>
      ) : (
        <p className="muted small">La demo pública no responde preguntas (llamaría a un modelo). Se responden desde la CLI: <code>licita answer {q.id} "…"</code></p>
      )}
    </li>
  )
}

export default function Company() {
  const [k, setK] = useState<Knowledge | null>(null)
  const load = () => api.knowledge().then(setK)
  useEffect(() => {
    void load()
  }, [])
  if (!k) return <p className="muted">Cargando…</p>
  return (
    <section>
      <h2>Lo que Licita sabe de la empresa</h2>
      <p className="muted">
        Aprende a medida que resuelve licitaciones: cuando una decisión depende de algo que la empresa no ha dicho, pregunta una sola vez y guarda la respuesta para todas las siguientes.
      </p>
      <h3>Preguntas abiertas ({k.questions.length})</h3>
      {k.questions.length === 0 ? <p className="muted">Ninguna.</p> : (
        <ul className="plain">{k.questions.map((q) => <Ask key={q.id} q={q} live={k.live} onDone={() => void load()} />)}</ul>
      )}
      <h3>Datos aprendidos ({k.facts.length})</h3>
      <dl className="fields">
        {k.facts.map((f) => (
          <div key={f.key} className="field">
            <dt>{KEY_NAMES[f.key] ?? f.key}</dt>
            <dd>
              {Object.entries(f.value).filter(([key]) => key !== 'extra').map(([key, v]) => (
                <div key={key}><span className="muted small">{key}:</span> {show(v)}</div>
              ))}
              <span className="muted small">{f.source} · {date(f.at)}{f.status !== 'complete' ? ` · ${f.status}` : ''}</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
