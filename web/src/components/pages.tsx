import { ArchiveRestore, Radar, Trash2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { REASONS, dateTime, daysUntil } from '@/lib/format'
import { getToday, invalidate, useLoad } from '@/lib/hooks'
import { useJob } from '@/lib/job'
import type { Citation } from '@/lib/types'
import { AgentLog, SearchButton } from './agent'
import type { PdfTarget } from './PdfViewer'
import { Appear, StatusBadge, TenderMeta } from './tender'
import { Button, Card, Empty, Skeleton } from './ui'

export function SearchPage({ base }: { base: string }) {
  const { events, running, job } = useJob()
  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Búsqueda de licitaciones</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Licita lee la Plataforma de Contratación, filtra con vuestras reglas y analiza cada pliego. Podéis salir de esta pantalla: la búsqueda sigue en segundo plano.
          </p>
        </div>
        <SearchButton />
      </div>
      <Card className="p-5">
        {events.length ? (
          <>
            <div className="mb-4 flex items-center justify-between text-xs text-muted-foreground">
              <span>{running ? 'En curso' : 'Última búsqueda'}</span>
              {job && <span className="font-mono">{dateTime(job.started_at)}</span>}
            </div>
            <AgentLog events={events} base={base} />
          </>
        ) : (
          <Empty icon={<Radar />} title="Aún no habéis lanzado ninguna búsqueda">
            Pulsad «Búscame licitaciones» y veréis cada paso del agente.
          </Empty>
        )}
      </Card>
    </div>
  )
}

export function TrashPage({ base }: { base: string }) {
  const { data, loading } = useLoad(api.trash)
  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-2xl font-semibold tracking-tight">Papelera</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">Las licitaciones descartadas se guardan 30 días. Podéis recuperarlas hasta entonces.</p>
      {loading && !data ? (
        <Skeleton className="h-40" />
      ) : !data?.length ? (
        <Empty icon={<Trash2 />} title="La papelera está vacía">
          Cuando descartéis una licitación, vendrá aquí con el motivo.
        </Empty>
      ) : (
        <div className="space-y-2">
          {data.map((t, i) => {
            const left = daysUntil(t.expires_at, getToday())
            return (
              <Appear key={t.number} i={i}>
                <Card className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <StatusBadge status={t.status} />
                      <span className="text-xs text-muted-foreground">se elimina en {left ?? '—'} días</span>
                    </div>
                    <Link to={`${base}/t/${t.number}`} className="mt-1 block truncate font-medium hover:text-primary">
                      {t.title}
                    </Link>
                    <TenderMeta t={t} className="mt-1" />
                  </div>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={async () => {
                      await api.setState(t.number, { trashed: false })
                      toast.success('Recuperada')
                      invalidate()
                    }}
                  >
                    <ArchiveRestore /> Recuperar
                  </Button>
                </Card>
              </Appear>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** A tender's working state: the detail, and where the PDF viewer should look. */
export function useTenderWorkspace(n: string) {
  const load = useCallback(() => api.tender(n), [n])
  const { data, error, loading } = useLoad(load, [n])
  const [target, setTarget] = useState<PdfTarget | null>(null)
  const open = useCallback((c: Citation) => setTarget({ doc: c.chunk.split(':')[0], page: c.page, quote: c.quote, nonce: Date.now() }), [])
  return { d: data, error, loading, target, setTarget, open }
}

export function lastReason(history: { kind: string; reason?: unknown }[]): string | null {
  const f = [...history].reverse().find((h) => h.kind === 'feedback')
  return f ? (REASONS.find((r) => r.id === f.reason)?.label ?? null) : null
}
