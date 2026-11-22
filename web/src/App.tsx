import { useEffect, useState } from 'react'
import Company from './Company'
import Detail from './Detail'
import Inbox from './Inbox'

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const on = () => setHash(window.location.hash)
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return hash
}

export default function App() {
  const hash = useHash()
  const tender = /^#\/t\/(\d+)/.exec(hash)?.[1]
  const view = tender ? 'detail' : hash.startsWith('#/empresa') ? 'company' : 'inbox'
  return (
    <>
      <header className="top">
        <a href="#/" className="brand">Licita</a>
        <nav>
          <a href="#/" className={view === 'inbox' ? 'on' : ''}>Bandeja</a>
          <a href="#/empresa" className={view === 'company' ? 'on' : ''}>Empresa</a>
        </nav>
      </header>
      <main>
        <p className="lede muted">
          Licitaciones de la Plataforma de Contratación del Sector Público cruzadas con el perfil de una empresa ficticia (Dades i Codi), con un go / no-go que cita la cláusula exacta.
        </p>
        {view === 'detail' && tender ? <Detail n={tender} /> : view === 'company' ? <Company /> : <Inbox />}
      </main>
      <footer className="muted small">Datos públicos de PLACSP · empresa ficticia · decisiones a revisión cuando no alcanzan el umbral medido con evals</footer>
    </>
  )
}
