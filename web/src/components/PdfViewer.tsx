import { ChevronLeft, ChevronRight, Download, FileWarning, FileX, Loader2, RotateCw, ZoomIn, ZoomOut } from 'lucide-react'
import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import { api } from '@/lib/api'
import { DOC_LABEL } from '@/lib/format'
import type { DocumentInfo } from '@/lib/types'
import { Button, Empty, cn } from './ui'

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

export interface PdfTarget {
  doc: string
  page: number
  quote?: string
  nonce?: number // a new click on the same citation scrolls again
}

const norm = (s: string) =>
  s
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()

const escape = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

/** Does this text item belong to the quote? Item text and quote are compared normalised. */
export function inQuote(item: string, quote: string): boolean {
  const a = norm(item)
  if (a.length < 4) return false
  const q = norm(quote)
  return q.includes(a) || (a.length > 30 && a.includes(q.slice(0, 30)))
}

export function PdfViewer({ number, documents, target, className }: { number: string; documents: DocumentInfo[]; target: PdfTarget | null; className?: string }) {
  const [doc, setDoc] = useState(documents[0]?.doc ?? '')
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [width, setWidth] = useState(600)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!target) return
    if (documents.some((d) => d.doc === target.doc)) setDoc(target.doc)
    setPage(target.page)
    box.current?.scrollTo({ top: 0, behavior: 'smooth' })
  }, [target, documents])

  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(280, e.contentRect.width - 32)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const file = useMemo(() => {
    const d = documents.find((x) => x.doc === doc)
    return d ? api.documentUrl(number, d.name) : null
  }, [documents, doc, number])

  const quote = target && target.doc === doc && target.page === page ? target.quote : undefined
  const renderer = useMemo(
    () => (quote ? ({ str }: { str: string }) => (inQuote(str, quote) ? `<mark>${escape(str)}</mark>` : escape(str)) : undefined),
    [quote],
  )

  if (!documents.length)
    return (
      <div className={cn('p-6', className)}>
        <Empty icon={<FileX />} title="Sin pliegos descargados">
          PLACSP no permite descargar los pliegos de forma automática; esta licitación no los tiene en local.
        </Empty>
      </div>
    )

  return (
    <div className={cn('flex min-h-0 flex-col', className)}>
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-card px-3 py-2">
        <div className="flex gap-1 rounded-lg bg-muted p-0.5">
          {documents.map((d) => (
            <button
              key={d.doc}
              type="button"
              onClick={() => {
                setDoc(d.doc)
                setPage(1)
              }}
              className={cn('rounded-md px-2.5 py-1 text-xs font-medium transition-colors', d.doc === doc ? 'bg-card shadow-card' : 'text-muted-foreground hover:text-foreground')}
            >
              {DOC_LABEL[d.doc] ?? d.doc}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-1">
          <Button variant="ghost" size="iconSm" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1} aria-label="Página anterior">
            <ChevronLeft />
          </Button>
          <span className="min-w-16 text-center font-mono text-xs tabular">
            {page} / {pages || '…'}
          </span>
          <Button variant="ghost" size="iconSm" onClick={() => setPage((p) => Math.min(pages || p, p + 1))} disabled={pages > 0 && page >= pages} aria-label="Página siguiente">
            <ChevronRight />
          </Button>
          <Button variant="ghost" size="iconSm" onClick={() => setZoom((z) => Math.max(0.6, z - 0.2))} aria-label="Alejar">
            <ZoomOut />
          </Button>
          <Button variant="ghost" size="iconSm" onClick={() => setZoom((z) => Math.min(2.4, z + 0.2))} aria-label="Acercar">
            <ZoomIn />
          </Button>
          {file && (
            <Button variant="ghost" size="iconSm" asChild aria-label="Descargar">
              <a href={file} download>
                <Download />
              </a>
            </Button>
          )}
        </div>
      </div>
      {quote && (
        <div className="border-b border-border bg-[#fef9c3] px-4 py-1.5 text-xs text-[#713f12] dark:bg-[#3a3410] dark:text-[#fde68a]">
          Resaltado: «{quote.length > 140 ? `${quote.slice(0, 140)}…` : quote}»
        </div>
      )}
      <div ref={box} className="min-h-0 flex-1 overflow-auto bg-muted/60 p-4">
        {file && (
          // a render error in pdf.js (e.g. a browser too old for it) stays in this pane: the analysis
          // beside it and the download link above keep working (FAILURES.md, 27 Nov)
          <PdfBoundary key={file} file={file}>
            <Document
              file={file}
              onLoadSuccess={({ numPages }) => setPages(numPages)}
              loading={<Loading />}
              error={<p className="p-6 text-sm text-danger">No se ha podido abrir el PDF.</p>}
            >
              <Page
                key={`${doc}-${page}`}
                pageNumber={Math.min(page, pages || page)}
                width={width * zoom}
                customTextRenderer={renderer}
                loading={<Loading />}
                className="mx-auto w-fit overflow-hidden rounded-md shadow-pop"
              />
            </Document>
          </PdfBoundary>
        )}
      </div>
    </div>
  )
}

/** Catches a render error of the PDF viewer so it never climbs to the route's error screen. */
export class PdfBoundary extends Component<{ file: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: unknown) {
    console.error('PDF viewer failed', error)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <Empty icon={<FileWarning />} title="No se ha podido mostrar el pliego">
        <span className="block">Este navegador no puede mostrarlo aquí. El análisis sigue disponible, y el documento se puede descargar.</span>
        <span className="mt-3 flex justify-center gap-2">
          <Button variant="secondary" size="sm" asChild>
            <a href={this.props.file} download>
              <Download /> Descargar el pliego
            </a>
          </Button>
          <Button variant="ghost" size="sm" onClick={() => this.setState({ failed: false })}>
            <RotateCw /> Reintentar
          </Button>
        </span>
      </Empty>
    )
  }
}

function Loading() {
  return (
    <div className="flex items-center justify-center gap-2 p-10 text-sm text-muted-foreground">
      <Loader2 className="size-4 animate-spin" /> Abriendo el pliego…
    </div>
  )
}
