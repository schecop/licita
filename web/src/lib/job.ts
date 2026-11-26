// The search job, held once for the whole app: every screen reads the same state, so a person can
// start «Búscame licitaciones», leave, and see the progress in the header from anywhere. The
// browser's EventSource reconnects by itself and sends Last-Event-ID; the API replays from there.
import { useSyncExternalStore } from 'react'
import { api } from './api'
import type { JobEvent, JobInfo } from './types'

export interface JobState {
  job: JobInfo | null
  events: JobEvent[]
  running: boolean
  error: string | null
}

type Listener = () => void
type DoneHandler = (last: JobEvent) => void

let state: JobState = { job: null, events: [], running: false, error: null }
const listeners = new Set<Listener>()
const doneHandlers = new Set<DoneHandler>()
let source: EventSource | null = null
let started = false

function set(next: Partial<JobState>) {
  state = { ...state, ...next }
  for (const l of listeners) l()
}

const TYPES = ['start', 'step', 'step_done', 'log', 'warn', 'tender_start', 'node', 'tender_done', 'done', 'error'] as const

function connect(job: JobInfo, factory: (url: string) => EventSource = (u) => new EventSource(u)) {
  source?.close()
  const seen = new Set<number>()
  set({ job, events: [], running: job.status === 'running', error: null })
  const es = factory(`/api/jobs/${job.id}/events`)
  source = es
  for (const type of TYPES) {
    es.addEventListener(type, (m) => {
      const e = JSON.parse((m as MessageEvent<string>).data) as JobEvent
      if (seen.has(e.seq)) return // a reconnect replays nothing twice
      seen.add(e.seq)
      const finished = e.type === 'done' || e.type === 'error'
      set({
        events: [...state.events, e],
        running: !finished,
        job: finished && state.job ? { ...state.job, status: e.type === 'done' ? 'done' : 'error' } : state.job,
      })
      if (finished) {
        es.close()
        if (job.status === 'running') for (const h of doneHandlers) h(e) // news, not a replay
      }
    })
  }
}

export const jobStore = {
  get: () => state,
  subscribe(l: Listener) {
    listeners.add(l)
    return () => {
      listeners.delete(l)
    }
  },
  onDone(h: DoneHandler) {
    doneHandlers.add(h)
    return () => {
      doneHandlers.delete(h)
    }
  },
  /** On app start: follow a running search, or show the last one. */
  async init() {
    if (started) return
    started = true
    try {
      const { active, recent } = await api.jobs()
      const job = active ?? recent[0]
      if (job) connect(job)
    } catch {
      /* no API yet: the button still works */
    }
  },
  async start() {
    if (state.running) return
    try {
      const job = await api.search()
      connect(job)
    } catch (e) {
      set({ error: e instanceof Error ? e.message : String(e) })
    }
  },
  /** For tests: a fake EventSource. */
  _connect: connect,
  _reset() {
    source?.close()
    source = null
    started = false
    state = { job: null, events: [], running: false, error: null }
    listeners.clear()
    doneHandlers.clear()
  },
}

export function useJob(): JobState {
  return useSyncExternalStore(jobStore.subscribe, jobStore.get, jobStore.get)
}

/** Where a search is: the current step, and tenders analysed of the total. */
export function progressOf(events: JobEvent[]): { step: string | null; done: number; total: number; message: string } {
  let step: string | null = null
  let total = 0
  let done = 0
  let message = ''
  for (const e of events) {
    if (e.type === 'step') {
      step = e.step ?? null
      if (e.total !== undefined) total = e.total
    }
    if (e.type === 'tender_done') done += 1
    if (e.type !== 'node') message = e.message
  }
  return { step, done, total, message }
}
