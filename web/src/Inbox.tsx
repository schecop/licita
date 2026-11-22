import { useEffect, useMemo, useState } from 'react'
import { api } from './api'
import { date, decisionClass, decisionLabel, money } from './format'
import type { TenderRow } from './types'

type Filter = 'all' | 'review' | 'auto'

export default function Inbox() {
  const [rows, setRows] = useState<TenderRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>('all')

  useEffect(() => {
    api.tenders().then(setRows, (e: unknown) => setError(String(e)))
  }, [])

  const shown = useMemo(
    () => (rows ?? []).filter((r) => filter === 'all' || (filter === 'review' ? r.route === 'review' && !r.reviewed : r.route === 'auto')),
    [rows, filter],
  )
  const pending = (rows ?? []).filter((r) => r.route === 'review' && !r.reviewed).length

  if (error) return <p className="error">No se pudo cargar la bandeja: {error}</p>
  if (!rows) return <p className="muted">Cargando…</p>

  return (
    <section>
      <div className="toolbar">
        <h2>Licitaciones analizadas</h2>
        <div className="tabs" role="tablist">
          <button className={filter === 'all' ? 'on' : ''} onClick={() => setFilter('all')}>Todas ({rows.length})</button>
          <button className={filter === 'review' ? 'on' : ''} onClick={() => setFilter('review')}>A revisar ({pending})</button>
          <button className={filter === 'auto' ? 'on' : ''} onClick={() => setFilter('auto')}>Automáticas</button>
        </div>
      </div>
      <ul className="cards">
        {shown.map((r) => {
          const asks = r.needs_info.length > 0
          return (
            <li key={r.number}>
              <a className="card" href={`#/t/${r.number}`}>
                <div className="card-head">
                  <span className={decisionClass(r.decision, asks)}>{decisionLabel(r.decision, asks)}</span>
                  <span className={`route ${r.route}`}>{r.reviewed ? 'revisada' : r.route === 'auto' ? 'automática' : 'a revisión'}</span>
                  {r.confidence != null && <span className="muted small">confianza {Math.round(r.confidence * 100)}%</span>}
                </div>
                <h3>{r.title}</h3>
                <p className="muted small">{r.buyer ?? '—'}</p>
                <div className="facts">
                  <span>{money(r.budget_eur)}</span>
                  <span>VE {money(r.estimated_value_eur)}</span>
                  <span>plazo {date(r.deadline)}</span>
                  <span className="muted">por {r.decided_by}</span>
                </div>
              </a>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
