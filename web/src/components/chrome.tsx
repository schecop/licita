import { LogOut, Moon, Sun, UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { storageGet, storageSet } from '@/lib/hooks'
import { AUTH_KEY, VARIANT_KEY } from '@/pages/Login'
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, cn } from './ui'

export function ThemeToggle() {
  const [dark, setDark] = useState(() => {
    const saved = storageGet('licita.theme')
    if (saved) return saved === 'dark'
    return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches
  })
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  }, [dark])
  return (
    <Button
      variant="ghost"
      size="iconSm"
      aria-label={dark ? 'Tema claro' : 'Tema oscuro'}
      onClick={() => {
        setDark(!dark)
        storageSet('licita.theme', dark ? 'light' : 'dark')
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </Button>
  )
}

export function UserMenu({ compact }: { compact?: boolean }) {
  const nav = useNavigate()
  return (
    <Menu>
      <MenuTrigger asChild>
        <button type="button" className="flex items-center gap-2 rounded-lg p-1 text-left hover:bg-muted" aria-label="Cuenta">
          <span className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-primary to-seal text-xs font-semibold text-white">DC</span>
          {!compact && (
            <span className="min-w-0 leading-tight">
              <span className="block truncate text-sm font-medium">Dades i Codi</span>
              <span className="block truncate text-xs text-muted-foreground">equipo@dadesicodi.example</span>
            </span>
          )}
        </button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Dades i Codi Consulting, S.L.</MenuLabel>
        <MenuItem onSelect={() => nav('perfil')}>
          <UserRound /> Perfil de empresa
        </MenuItem>
        <MenuSeparator />
        <MenuItem
          onSelect={() => {
            storageSet(AUTH_KEY, null)
            nav('/')
          }}
        >
          <LogOut /> Cerrar sesión
        </MenuItem>
      </MenuContent>
    </Menu>
  )
}

const VARIANTS = [
  { id: 'a', name: 'Bandeja' },
  { id: 'b', name: 'Pipeline' },
  { id: 'c', name: 'Copiloto' },
]

/** Only while we compare the three: the same screen in another variant. */
export function VariantSwitcher() {
  const loc = useLocation()
  const [, current, ...rest] = loc.pathname.split('/')
  return (
    <div className="fixed top-2 left-1/2 z-50 flex -translate-x-1/2 items-center gap-1 rounded-full border border-border bg-card/95 p-1 text-xs shadow-pop backdrop-blur">
      <span className="px-2 text-muted-foreground">Variante</span>
      {VARIANTS.map((v) => (
        <Link
          key={v.id}
          to={`/${v.id}/${rest.join('/')}`}
          onClick={() => storageSet(VARIANT_KEY, v.id)}
          className={cn('rounded-full px-3 py-1 font-medium transition-colors', current === v.id ? 'bg-foreground text-background' : 'hover:bg-muted')}
        >
          {v.id.toUpperCase()} · {v.name}
        </Link>
      ))}
    </div>
  )
}
