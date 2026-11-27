import { afterEach, describe, expect, it } from 'vitest'
import { getToday, setToday, shifted } from '@/lib/clock'
import { decisionCitation, explainRequirement, fitLabel, show, verdictOf } from '@/lib/format'
import type { Outcome } from '@/lib/types'

afterEach(() => setToday(null))

describe('what the company sees, one step finer than the status', () => {
  const row = { status: 'candidate' as const, decision: 'go' as const, decided_by: 'model', proven: false }
  it('tells a candidate that fits from one kept only because its no-go was not proven', () => {
    expect(verdictOf(row)).toBe('fits')
    expect(verdictOf({ ...row, decision: 'no_go' })).toBe('doubtful')
    expect(verdictOf({ ...row, decision: null, decided_by: 'requirements' })).toBe('doubtful')
  })
  it('tells a discard on proof from one on confidence', () => {
    expect(verdictOf({ ...row, status: 'discarded', decision: 'no_go', proven: true })).toBe('proven')
    expect(verdictOf({ ...row, status: 'discarded', decision: 'no_go', decided_by: 'rules' })).toBe('proven')
    expect(verdictOf({ ...row, status: 'discarded', decision: 'no_go' })).toBe('discarded')
  })
})

describe('the decision card', () => {
  const base: Outcome = { decision: 'no_go', status: 'discarded', route: 'review', by: 'model', reason: 'x', confidence: 0.8, citation: null, needs_info: [] }
  it('cites the proven con when the decision has no citation of its own', () => {
    const c = { chunk: 'PCAP:b2', page: 8, quote: '2 o más proyectos' }
    expect(decisionCitation({ ...base, cons: [{ reason: 'r', kind: 'juicio', citation: null, fact_key: null, proven: false }, { reason: 'r', kind: 'requisito_excluyente', citation: c, fact_key: 'k', proven: true }] })).toEqual(c)
  })
  it('says a fit in words, and nothing for a discard', () => {
    expect(fitLabel({ ...base, status: 'candidate', decision: 'go', confidence: 0.5 })).toBe('Encaje con dudas')
    expect(fitLabel({ ...base, status: 'candidate', decision: 'go', confidence: 0.85 })).toBe('Encaje probable')
    expect(fitLabel(base)).toBeNull()
  })
})

describe('requirements in Spanish', () => {
  it('reads the figures out of the log and never shows it', () => {
    const r = explainRequirement({
      name: 'economic_solvency',
      verdict: 'pass',
      reason: '(net_worth positive: company €420,000 [pass] OR other no amount [open]); net_worth positive: company €420,000 [pass]',
      citation: null,
    })
    expect(r.text).toBe('La empresa cumple la solvencia económica que pide el pliego.')
    expect(r.figures).toEqual(['patrimonio neto positivo: la empresa acredita 420.000 €'])
    const t = explainRequirement({
      name: 'technical_solvency',
      verdict: 'open',
      reason: 'similar services €106,904: amount met (best year 2025 €520,000, every project counted; by year: 2025 €520,000)',
      citation: null,
    })
    expect(t.text).toContain('queda por valorar')
    expect(t.figures).toEqual(['servicios similares: exigido 106.904 €, mejor año de la empresa (2025): 520.000 €'])
    expect(JSON.stringify([r, t])).not.toMatch(/company|amount met|whether/)
  })
  it('formats amounts that arrive as text', () => {
    expect(show('123600', 'budget_eur').replace(/\s/g, ' ')).toBe('123.600 €') // Intl puts a no-break space
  })
})

describe('the demo clock', () => {
  it('moves event times into the pinned calendar and keeps the time of day', () => {
    setToday('2026-11-21', new Date(2026, 10, 26, 17, 0))
    const ev = shifted(new Date(2026, 10, 26, 17, 38).toISOString())
    expect(new Date(ev!).getDate()).toBe(21)
    expect(new Date(ev!).getHours()).toBe(17)
    expect(Math.abs(getToday().getTime() - Date.now())).toBeGreaterThan(0)
  })
})
