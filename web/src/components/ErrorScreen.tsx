import { RefreshCw, TriangleAlert } from 'lucide-react'
import { Link, isRouteErrorResponse, useRouteError } from 'react-router'
import { storageGet, storageSet } from '@/lib/hooks'
import { Logo } from './Logo'
import { Button, Card } from './ui'

const RELOADED = 'licita.chunk-reload'

/** A piece of the app that failed to download: after a deploy (or a dev-server reload) the page
 * asks for a file that no longer exists. One automatic reload fixes it; a second would loop. */
function isChunkError(e: unknown): boolean {
  const msg = e instanceof Error ? e.message : String(e)
  return /dynamically imported module|Importing a module script failed|Failed to fetch/i.test(msg)
}

export function ErrorScreen() {
  const error = useRouteError()
  if (isChunkError(error) && storageGet(RELOADED) !== window.location.pathname) {
    storageSet(RELOADED, window.location.pathname)
    window.location.reload()
    return null
  }
  storageSet(RELOADED, null)
  const notFound = isRouteErrorResponse(error) && error.status === 404
  return (
    <div className="flex min-h-dvh items-center justify-center bg-background px-4">
      <Card className="w-full max-w-md p-6 text-center">
        <Logo className="justify-center" />
        <div className="mx-auto mt-6 flex size-12 items-center justify-center rounded-full bg-danger-soft text-danger">
          <TriangleAlert className="size-5" />
        </div>
        <h1 className="mt-4 text-lg font-semibold">{notFound ? 'Esta página no existe' : 'Algo ha fallado al cargar la página'}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {notFound ? 'Puede que el enlace sea antiguo.' : 'Recargue la página. Si el problema continúa, inténtelo de nuevo en unos minutos.'}
        </p>
        <div className="mt-5 flex justify-center gap-2">
          <Button variant="primary" onClick={() => window.location.reload()}>
            <RefreshCw /> Recargar
          </Button>
          <Button asChild variant="secondary">
            <Link to="/app">Ir al inicio</Link>
          </Button>
        </div>
      </Card>
    </div>
  )
}
