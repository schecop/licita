import { ArrowRight, Lock } from 'lucide-react'
import { motion } from 'motion/react'
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { Logo } from '@/components/Logo'
import { Button, Card, Input } from '@/components/ui'
import { storageGet, storageSet } from '@/lib/hooks'

export const AUTH_KEY = 'licita.session'

export function loggedIn(): boolean {
  return storageGet(AUTH_KEY) === 'dades-i-codi'
}

export default function Login() {
  const nav = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from
  const [busy, setBusy] = useState(false)
  return (
    <div className="relative flex min-h-screen items-center justify-center bg-background px-4">
      <div className="pointer-events-none absolute inset-0 [background:radial-gradient(50%_40%_at_50%_0%,color-mix(in_srgb,var(--primary)_14%,transparent),transparent)]" />
      <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="relative w-full max-w-sm">
        <Link to="/" className="mb-8 flex justify-center">
          <Logo />
        </Link>
        <Card className="p-6 shadow-pop">
          <h1 className="text-lg font-semibold">Entrar en Licita</h1>
          <p className="mt-1 text-sm text-muted-foreground">Cuenta de demostración de una empresa ficticia.</p>
          <form
            className="mt-5 space-y-3"
            onSubmit={(e) => {
              e.preventDefault()
              setBusy(true)
              storageSet(AUTH_KEY, 'dades-i-codi')
              setTimeout(() => nav(from?.startsWith('/app') ? from : '/app'), 350) // back to where the link pointed
            }}
          >
            <label className="grid gap-1 text-sm">
              Correo
              <Input type="email" defaultValue="equipo@dadesicodi.example" readOnly />
            </label>
            <label className="grid gap-1 text-sm">
              Contraseña
              <Input type="password" defaultValue="demo-demo-demo" readOnly />
            </label>
            <Button variant="primary" className="w-full" disabled={busy}>
              {busy ? 'Entrando…' : 'Entrar como Dades i Codi'} <ArrowRight />
            </Button>
          </form>
          <p className="mt-4 flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="size-3" /> Sin contraseña real: la demo no guarda datos personales.
          </p>
        </Card>
      </motion.div>
    </div>
  )
}
