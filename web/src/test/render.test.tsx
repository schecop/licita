// The screens render and settle (no render loop) on API data shaped like the real one.
import { render, screen, waitFor } from '@testing-library/react'
import { RouterProvider, createMemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { jobStore } from '@/lib/job'
import type { TenderDetail, TenderRow } from '@/lib/types'
import { BoardB, DetailB } from '@/variants/b/B'
import { DetailC, HomeC } from '@/variants/c/C'
import { InboxA, QuestionsA } from '@/variants/a/A'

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
const company = { name: 'Dades i Codi', city: 'Barcelona', summary: '', cpv_prefixes: [], budget_eur: { min: 1, max: 2 }, regions: [], languages: [], solvency: {}, keys: [], questions: [], suggestions: [], live: false }

const renders = vi.fn()

beforeEach(() => {
  renders.mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      renders()
      const body = url.includes('/api/questions')
        ? { questions: [], live: false }
        : url.includes('/api/company')
          ? company
          : url.match(/\/api\/tenders\/\d+$/)
            ? detail
            : url.includes('/api/tenders') || url.includes('/api/trash')
              ? [row]
              : {}
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = () => {}
})
afterEach(() => {
  vi.unstubAllGlobals()
  jobStore._reset()
})

function at(path: string, routes: { path: string; element: React.ReactNode }[]) {
  return render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />)
}

describe('the screens settle', () => {
  it('A: the inbox groups a doubtful candidate apart, and the question page reads the questions', async () => {
    at('/a', [{ path: '/a', element: <InboxA /> }])
    expect(await screen.findByText('Dudosas: revisadlas')).toBeInTheDocument()
    expect(screen.getByText('Licita duda:')).toBeInTheDocument()
    at('/a/preguntas', [{ path: '/a/preguntas', element: <QuestionsA /> }])
    expect(await screen.findByText('No hay preguntas pendientes')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 200))
    expect(renders.mock.calls.length).toBeLessThan(10) // a loop would refetch forever
  })

  it('B and C: board, home and both details render without looping', async () => {
    at('/b', [{ path: '/b', element: <BoardB /> }])
    expect(await screen.findByText('Vuestras licitaciones')).toBeInTheDocument()
    at('/b/t/1', [{ path: '/b/t/:n', element: <DetailB /> }])
    expect(await screen.findByText('Cumplís la solvencia económica que pide el pliego.')).toBeInTheDocument()
    at('/c', [{ path: '/c', element: <HomeC /> }])
    at('/c/t/1', [{ path: '/c/t/:n', element: <DetailC /> }])
    await waitFor(() => expect(screen.getAllByText(/Candidata · dudosa/).length).toBeGreaterThan(0))
    await new Promise((r) => setTimeout(r, 300))
    expect(renders.mock.calls.length).toBeLessThan(20)
  })
})
