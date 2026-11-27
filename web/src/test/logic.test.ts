import { afterEach, describe, expect, it } from 'vitest'
import { buildLog } from '@/components/agent'
import { inQuote } from '@/components/PdfViewer'
import { humanize, rowReason } from '@/lib/format'
import { jobStore } from '@/lib/job'
import type { JobEvent, JobInfo } from '@/lib/types'

const ev = (seq: number, type: JobEvent['type'], extra: Partial<JobEvent> = {}): JobEvent => ({ seq, type, message: type, at: '', ...extra })

/** An EventSource we drive by hand: what the browser does, including replaying after a reconnect. */
class FakeSource {
  handlers: Record<string, ((m: MessageEvent<string>) => void)[]> = {}
  closed = false
  addEventListener(t: string, h: (m: MessageEvent<string>) => void) {
    ;(this.handlers[t] ??= []).push(h)
  }
  close() {
    this.closed = true
  }
  emit(e: JobEvent) {
    for (const h of this.handlers[e.type] ?? []) h({ data: JSON.stringify(e) } as MessageEvent<string>)
  }
}

afterEach(() => jobStore._reset())

describe('the agent log', () => {
  it('groups lines and tenders under their step', () => {
    const { steps, done } = buildLog([
      ev(0, 'start'),
      ev(1, 'step', { step: 'rules', message: 'Filtrando' }),
      ev(2, 'log', { message: '77 pasan' }),
      ev(3, 'step_done'),
      ev(4, 'step', { step: 'analyse' }),
      ev(5, 'tender_start', { number: '1', message: 'Calp', index: 1, total: 1 }),
      ev(6, 'node', { node: 'screen', detail: '6/6' }),
      ev(7, 'tender_done', { status: 'candidate', message: 'Candidata: encaja' }),
      ev(8, 'done', { counts: { candidate: 1, needs_info: 0, discarded: 0 } }),
    ])
    expect(steps.map((s) => [s.id, s.done])).toEqual([
      ['rules', true],
      ['analyse', false],
    ])
    expect(steps[0].lines[0].text).toBe('77 pasan')
    expect(steps[1].tenders[0]).toMatchObject({ number: '1', nodes: [{ node: 'screen' }], done: { status: 'candidate' } })
    expect(done?.counts?.candidate).toBe(1)
  })
})

describe('the job store', () => {
  const running: JobInfo = { id: 'j1', status: 'running', started_at: '' }

  it('never shows an event twice when the stream replays after a reconnect', () => {
    const src = new FakeSource()
    jobStore._connect(running, () => src as unknown as EventSource)
    src.emit(ev(0, 'start'))
    src.emit(ev(1, 'step', { step: 'feed' }))
    src.emit(ev(1, 'step', { step: 'feed' })) // replayed
    expect(jobStore.get().events.map((e) => e.seq)).toEqual([0, 1])
    expect(jobStore.get().running).toBe(true)
  })

  it('tells the app a search finished, but not when it only replays an old one', () => {
    const seen: string[] = []
    jobStore.onDone((e) => seen.push(e.type))
    const live = new FakeSource()
    jobStore._connect(running, () => live as unknown as EventSource)
    live.emit(ev(0, 'done'))
    expect(seen).toEqual(['done'])
    expect(live.closed).toBe(true)
    expect(jobStore.get().running).toBe(false)

    const old = new FakeSource()
    jobStore._connect({ ...running, status: 'done' }, () => old as unknown as EventSource)
    old.emit(ev(0, 'done'))
    expect(seen).toEqual(['done'])
  })
})

describe('the quote in the pliego', () => {
  const quote = 'Cálculo: 950 horas × 35,00 €/hora = 33.250,00 € (IVA excluido).'
  it('marks the text items that belong to the quote, accents and spacing aside', () => {
    expect(inQuote('33.250,00 €', quote)).toBe(true)
    expect(inQuote('CALCULO: 950 HORAS', quote)).toBe(true)
    expect(inQuote('Presupuesto base de licitación', quote)).toBe(false)
    expect(inQuote('€', quote)).toBe(false) // too short to mean anything
  })
})

describe('reasons in Spanish', () => {
  it('turns the code reasons into a sentence', () => {
    expect(rowReason('certification ISO 45001: requires ISO 45001: not held; certification ISO 14001: requires ISO 14001: not held', 'requirements')).toBe(
      'El pliego exige Certificación ISO 45001, Certificación ISO 14001, y el perfil de la empresa no lo cumple.',
    )
    expect(humanize('turnover €837,000: company €1,400,000 [pass]')).toBe('volumen de negocios 837.000 €: empresa 1.400.000 € ✓')
    expect(rowReason('Excluida. [uncited: to review]', 'model')).toBe('Excluida.')
  })
})
