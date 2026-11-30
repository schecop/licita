// A PDF viewer that fails to render must not take the tender page down (FAILURES.md, 27 Nov:
// on an older Chromium, pdf.js threw inside react-pdf's <Document> and the route showed its error screen).
import { render, screen } from '@testing-library/react'
import { beforeAll, describe, expect, it, vi } from 'vitest'

vi.mock('react-pdf', () => ({
  pdfjs: { GlobalWorkerOptions: {} },
  Document: () => {
    throw new Error('UnknownErrorException')
  },
  Page: () => null,
}))
vi.mock('react-pdf/dist/Page/TextLayer.css', () => ({}))
vi.mock('react-pdf/dist/Page/AnnotationLayer.css', () => ({}))

const { PdfViewer } = await import('@/components/PdfViewer')

beforeAll(() => {
  // jsdom has no ResizeObserver; the viewer only uses it to size the page
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  Element.prototype.scrollTo = () => {} // jsdom has no element scrolling; a citation scrolls the pane
  vi.spyOn(console, 'error').mockImplementation(() => {}) // React logs the caught error
})

describe('PdfViewer', () => {
  it('keeps the analysis and offers the download when the PDF cannot render', () => {
    render(
      <div>
        <p>Análisis de la licitación</p>
        <PdfViewer number="20913966" documents={[{ doc: 'PPT', name: 'PPT.pdf', bytes: 1024 }]} target={{ doc: 'PPT', page: 20 }} />
      </div>,
    )
    expect(screen.getByText('Análisis de la licitación')).toBeInTheDocument()
    expect(screen.getByText('No se ha podido mostrar el pliego')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Descargar el pliego/ })).toHaveAttribute('href', expect.stringContaining('PPT.pdf'))
  })
})
