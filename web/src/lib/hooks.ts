import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'

// A tiny invalidation bus: after a change (stage, trash, a finished search) every list reloads.
let version = 0
const subs = new Set<() => void>()
export function invalidate() {
  version += 1
  for (const s of subs) s()
}
function useVersion() {
  return useSyncExternalStore(
    (l) => {
      subs.add(l)
      return () => subs.delete(l)
    },
    () => version,
  )
}

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []): {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => void
} {
  const v = useVersion()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setLoading(true)
    fn().then(
      (d) => {
        if (!alive) return
        setData(d)
        setError(null)
        setLoading(false)
      },
      (e: unknown) => {
        if (!alive) return
        setError(e instanceof Error ? e.message : String(e))
        setLoading(false)
      },
    )
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [v, tick, ...deps])
  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload }
}

export function useHotkeys(map: Record<string, (e: KeyboardEvent) => void>, enabled = true) {
  useEffect(() => {
    if (!enabled) return
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const h = map[e.key]
      if (h) {
        e.preventDefault()
        h(e)
      }
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [map, enabled])
}

/** The demo's "today": pinned by the server (LICITA_TODAY) so deadlines read as on that day. */
let today: Date | null = null
export function setToday(d: string | null) {
  today = d ? new Date(`${d}T09:00:00`) : null
}
export function getToday(): Date {
  return today ?? new Date()
}

export function storageGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}
export function storageSet(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    /* private mode: the session works without it */
  }
}
