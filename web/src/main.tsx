import { StrictMode, useEffect, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from 'react-router'
import { Toaster, toast } from 'sonner'
import { VariantSwitcher } from '@/components/chrome'
import { ProfilePage } from '@/components/profile'
import { SearchPage, TrashPage } from '@/components/pages'
import { api } from '@/lib/api'
import { invalidate, setToday } from '@/lib/hooks'
import { jobStore } from '@/lib/job'
import Landing from '@/pages/Landing'
import Login, { loggedIn } from '@/pages/Login'
import { InboxA, PageA, QuestionsA, ShellA } from '@/variants/a/A'
import { BoardB, DetailB, ShellB } from '@/variants/b/B'
import { DetailC, HomeC, PageC, ShellC } from '@/variants/c/C'
import './index.css'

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
      <Outlet />
      <Toaster position="bottom-right" richColors closeButton toastOptions={{ className: 'font-sans' }} />
    </>
  )
}

/** The portal is for a company that has logged in (a demo flag: there is no real account). */
function Private({ children }: { children: ReactNode }) {
  const loc = useLocation()
  if (!loggedIn()) return <Navigate to="/entrar" replace state={{ from: loc.pathname }} />
  return (
    <>
      {children}
      <VariantSwitcher />
    </>
  )
}

const router = createBrowserRouter([
  {
    element: <Root />,
    children: [
      { path: '/', element: <Landing /> },
      { path: '/entrar', element: <Login /> },
      {
        path: '/a',
        element: (
          <Private>
            <ShellA />
          </Private>
        ),
        children: [
          { index: true, element: <InboxA /> },
          { path: 't/:n', element: <InboxA /> },
          { path: 'preguntas', element: <QuestionsA /> },
          { path: 'buscar', element: <PageA><SearchPage base="/a" /></PageA> },
          { path: 'papelera', element: <PageA><TrashPage base="/a" /></PageA> },
          { path: 'perfil', element: <PageA><ProfilePage /></PageA> },
        ],
      },
      {
        path: '/b',
        element: (
          <Private>
            <ShellB />
          </Private>
        ),
        children: [
          { index: true, element: <BoardB /> },
          { path: 't/:n', element: <DetailB /> },
          { path: 'buscar', element: <SearchPage base="/b" /> },
          { path: 'papelera', element: <TrashPage base="/b" /> },
          { path: 'perfil', element: <ProfilePage /> },
        ],
      },
      {
        path: '/c',
        element: (
          <Private>
            <ShellC />
          </Private>
        ),
        children: [
          { index: true, element: <HomeC /> },
          { path: 't/:n', element: <DetailC /> },
          { path: 'buscar', element: <PageC><SearchPage base="/c" /></PageC> },
          { path: 'papelera', element: <PageC><TrashPage base="/c" /></PageC> },
          { path: 'perfil', element: <PageC><ProfilePage /></PageC> },
        ],
      },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
