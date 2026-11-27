import { StrictMode, Suspense, lazy, useEffect, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from 'react-router'
import { Toaster, toast } from 'sonner'
import { ErrorScreen } from '@/components/ErrorScreen'
import { api } from '@/lib/api'
import { invalidate, setToday } from '@/lib/hooks'
import { jobStore } from '@/lib/job'
import Landing from '@/pages/Landing'
import Login, { loggedIn } from '@/pages/Login'
import './index.css'

// the company's app loads after login, so the landing does not carry it (nor pdf.js, nor charts)
const app = () => import('@/app/App')
const Shell = lazy(() => app().then((m) => ({ default: m.Shell })))
const Today = lazy(() => app().then((m) => ({ default: m.Today })))
const TenderPage = lazy(() => app().then((m) => ({ default: m.TenderPage })))
const Tracking = lazy(() => app().then((m) => ({ default: m.Tracking })))
const Questions = lazy(() => app().then((m) => ({ default: m.Questions })))
const Page = lazy(() => app().then((m) => ({ default: m.Page })))
const SearchPage = lazy(() => import('@/components/pages').then((m) => ({ default: m.SearchPage })))
const TrashPage = lazy(() => import('@/components/pages').then((m) => ({ default: m.TrashPage })))
const ProfilePage = lazy(() => import('@/components/profile').then((m) => ({ default: m.ProfilePage })))
const BASE = '/app'

function Root() {
  useEffect(() => {
    api.health().then(
      (h) => {
        setToday(h.today)
        invalidate() // re-render with the demo's clock
      },
      () => undefined,
    )
    void jobStore.init()
    return jobStore.onDone((e) => {
      invalidate()
      if (e.type === 'done') toast.success('Búsqueda terminada', { description: e.message })
      else toast.error(e.message)
    })
  }, [])
  return (
    <>
      <Suspense fallback={<div className="flex h-dvh items-center justify-center text-sm text-muted-foreground">Cargando…</div>}>
        <Outlet />
      </Suspense>
      <Toaster position="bottom-right" richColors closeButton toastOptions={{ className: 'font-sans' }} />
    </>
  )
}

/** The app is for a company that has logged in (a demo flag: there is no real account). */
function Private({ children }: { children: ReactNode }) {
  const loc = useLocation()
  if (!loggedIn()) return <Navigate to="/entrar" replace state={{ from: loc.pathname }} />
  return <>{children}</>
}

/** The three variants compared on 25-26 Nov became /app: old links still land somewhere sensible. */
function Legacy() {
  const loc = useLocation()
  const rest = loc.pathname.split('/').slice(2).join('/')
  const map: Record<string, string> = { perfil: 'empresa' }
  return <Navigate to={`${BASE}/${map[rest] ?? rest}`} replace />
}

const router = createBrowserRouter([
  {
    element: <Root />,
    errorElement: <ErrorScreen />,
    children: [
      { path: '/', element: <Landing /> },
      { path: '/entrar', element: <Login /> },
      {
        path: BASE,
        element: (
          <Private>
            <Shell />
          </Private>
        ),
        children: [
          { index: true, element: <Today /> },
          { path: 't/:n', element: <TenderPage /> },
          { path: 'seguimiento', element: <Tracking /> },
          { path: 'preguntas', element: <Questions /> },
          { path: 'buscar', element: <Page><SearchPage base={BASE} /></Page> },
          { path: 'papelera', element: <Page><TrashPage base={BASE} /></Page> },
          { path: 'empresa', element: <Page wide><ProfilePage /></Page> },
        ],
      },
      { path: '/a/*', element: <Legacy /> },
      { path: '/b/*', element: <Legacy /> },
      { path: '/c/*', element: <Legacy /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
