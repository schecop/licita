// The app's screens render and settle (no render loop) on API data shaped like the real one.
import { render, screen, waitFor } from '@testing-library/react'
import { RouterProvider, createMemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Questions, TenderPage, Today, Tracking } from '@/app/App'
import { jobStore } from '@/lib/job'
import type { TenderDetail, TenderRow } from '@/lib/types'

const row: TenderRow = {
  number: '1',
  title: 'Módulos de traducción automática',
  status: 'candidate',
  decision: 'no_go',
  decided_by: 'model',
  confidence: 0.8,
  reason: 'El objeto es un producto SaaS',
  needs_info: [],
  pros: 2,
  cons: 1,
  proven: false,
  stage: 'nueva',
  trashed_at: null,
  expires_at: null,
  updated_at: null,
  cost_usd: 0.01,
  buyer: 'Ayuntamiento',
  budget_eur: '25785.12',
  deadline: '2026-12-07T23:59:00+01:00',
}
const followed: TenderRow = { ...row, number: '2', title: 'Plataforma de datos', decision: 'go', stage: 'preparando' }
const detail: TenderDetail = {
  ...row,
  outcome: { decision: 'no_go', status: 'candidate', route: 'review', by: 'model', reason: 'Producto SaaS', confidence: 0.8, citation: null, needs_info: [], pros: ['a'], cons: [] },
  fields: { budget_eur: { value: 25785.12, check: 'verified', citation: { chunk: 'PCAP:p2:0', page: 2, quote: '25.785,12' } } },
  requirements: [{ name: 'economic_solvency', verdict: 'pass', reason: 'turnover €35,000: company €1,400,000 [pass]', citation: null }],
  events: [],
  notes: '',
  history: [],
  documents: [],
  calls: [],
}

const calls = vi.fn()

beforeEach(() => {
  calls.mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      calls()
      const body = url.includes('/api/questions')
        ? { questions: [], live: false }
        : url.includes('/api/company')
          ? { keys: [{ key: 'commercial.terms', fact: null }, { key: 'tech.stack', fact: { status: 'complete' } }], questions: [], suggestions: [] }
        : url.match(/\/api\/tenders\/\d+$/)
          ? detail
          : url.includes('/api/tenders') || url.includes('/api/trash')
            ? [row, followed]
            : {}
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('min-width'), addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = () => {}
})
afterEach(() => {
  vi.unstubAllGlobals()
  jobStore._reset()
})

function at(path: string, routes: { path: string; element: React.ReactNode }[]) {
  return render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />)
}

describe('the app settles', () => {
  it('Hoy groups a doubtful candidate apart and sums what is in play', async () => {
    at('/app', [{ path: '/app', element: <Today /> }])
    expect(await screen.findByText('Dudosas: requieren revisión')).toBeInTheDocument()
    expect(screen.getByText('Licita duda:')).toBeInTheDocument()
    expect(screen.getByText('En juego')).toBeInTheDocument()
    expect(await screen.findByText('Perfil completado: 1 de 2 temas')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 200))
    expect(calls.mock.calls.length).toBeLessThan(10) // a loop would refetch forever
  })

  it('Seguimiento shows only what the company follows; Preguntas reads the questions', async () => {
    at('/app/seguimiento', [{ path: '/app/seguimiento', element: <Tracking /> }])
    expect((await screen.findAllByText('Plataforma de datos')).length).toBe(2) // the card and «Próximos cierres»
    expect(screen.queryByText('Módulos de traducción automática')).not.toBeInTheDocument()
    at('/app/preguntas', [{ path: '/app/preguntas', element: <Questions /> }])
    expect(await screen.findByText('No hay preguntas pendientes')).toBeInTheDocument()
  })

  it('the tender page carries the reasoning and the requirements in Spanish', async () => {
    at('/app/t/1', [{ path: '/app/t/:n', element: <TenderPage /> }])
    await waitFor(() => expect(screen.getAllByText(/Candidata · dudosa/).length).toBeGreaterThan(0))
    expect(screen.getByText('La empresa cumple la solvencia económica que pide el pliego.')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 300))
    expect(calls.mock.calls.length).toBeLessThan(10)
  })
})
