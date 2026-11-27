// The flows a company relies on, with the API mocked: restoring from the trash sends the right
// request, and a citation tells the pliego viewer which document and page to open.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TrashPage } from '@/components/pages'
import { CitationContext, CiteButton, Quote } from '@/components/tender'
import type { Citation, TenderRow } from '@/lib/types'

const trashed: TenderRow = {
  number: '7',
  title: 'Solución SaaS de gestión de servicios TI',
  status: 'candidate',
  decision: 'no_go',
  decided_by: 'model',
  confidence: 0.8,
  reason: 'Producto SaaS',
  needs_info: [],
  pros: 1,
  cons: 1,
  proven: false,
  stage: 'nueva',
  trashed_at: '2026-11-26T20:00:00Z',
  expires_at: '2026-12-26T20:00:00Z',
  updated_at: null,
  cost_usd: 0,
  budget_eur: '123600',
  discard: { reason: 'capacidad', text: '' },
}

const requests: { url: string; method: string; body: unknown }[] = []

beforeEach(() => {
  requests.length = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      requests.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null })
      if (method === 'PATCH') return new Response(JSON.stringify({ ...trashed, trashed_at: null }), { status: 200 })
      const stillThere = !requests.some((r) => r.method === 'PATCH')
      return new Response(JSON.stringify(url.includes('/api/trash') && stillThere ? [trashed] : []), { status: 200 })
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

describe('the trash', () => {
  it('shows the reason and the amount, and restoring sends trashed: false', async () => {
    render(
      <MemoryRouter>
        <TrashPage base="/app" />
      </MemoryRouter>,
    )
    expect(await screen.findByText('Sin capacidad ahora')).toBeInTheDocument()
    expect(screen.getByText(/123\.600/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Recuperar/ }))
    await waitFor(() => expect(requests.find((r) => r.method === 'PATCH')).toMatchObject({ url: '/api/tenders/7/state', body: { trashed: false } }))
    expect(await screen.findByText('La papelera está vacía')).toBeInTheDocument()
  })
})

describe('a citation', () => {
  const c: Citation = { chunk: 'PCAP:b2', page: 8, quote: '2 o más proyectos Data Driven' }
  it('hands the viewer the document and the page, from the chip and from the quote', () => {
    const open = vi.fn()
    render(
      <CitationContext.Provider value={open}>
        <CiteButton c={c} />
        <Quote c={c} />
      </CitationContext.Provider>,
    )
    fireEvent.click(screen.getByRole('button', { name: /PCAP · p\. 8/ }))
    fireEvent.click(screen.getByRole('button', { name: /ver en el pliego/ }))
    expect(open).toHaveBeenCalledTimes(2)
    expect(open).toHaveBeenLastCalledWith(c)
    expect(screen.getByText('Pliego administrativo, página 8')).toBeInTheDocument()
  })
  it('is inert where no viewer is open (a list, the landing)', () => {
    render(<CiteButton c={c} />)
    expect(screen.getByRole('button', { name: /PCAP · p\. 8/ })).toBeDisabled()
  })
})
