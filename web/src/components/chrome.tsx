import { LogOut, Moon, Sun, UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { storageGet, storageSet } from '@/lib/hooks'
import { AUTH_KEY } from '@/pages/Login'
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from './ui'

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
        <MenuItem onSelect={() => nav('/app/empresa')}>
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
