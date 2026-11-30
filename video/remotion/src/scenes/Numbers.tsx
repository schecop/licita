import { AbsoluteFill } from 'remotion'
import { C, E, SceneFade, Words, tw, useT } from '../lib'
import { NUMBERS, NUMBERS_FOOT, SCENES } from '../script'

/** «85 %» counts up from 0 as the card lands; values that are not a plain number just appear */
function countUp(value: string, p: number) {
  const m = /^(\d+)( %)$/.exec(value)
  return m ? `${Math.round(Number(m[1]) * p)}${m[2]}` : value
}

// One card every 1.1 s, each number counting up, for impact (Pablo, 27 Nov: "mucho más lentos");
// the footnote comes after the four and types faster: the viewer has already read the numbers.
export const Numbers = () => {
  const t = useT()
  return (
    <SceneFade dur={SCENES.numbers}>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: C.ink }}>
        <Words t={t} text="¿Cómo saber que funciona?" start={0.1} end={SCENES.numbers + 1} style={{ fontSize: 64, fontWeight: 700, letterSpacing: '-0.03em', marginBottom: 56 }} />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 380px)', gap: 28 }}>
          {NUMBERS.map((n, i) => {
            const a = 0.9 + i * 1.1
            const p = tw(t, a, a + 0.6, 0, 1, E.out4)
            const count = tw(t, a + 0.1, a + 1.0, 0, 1, E.out4)
            return (
              <div
                key={n.label}
                style={{
                  opacity: p,
                  filter: `blur(${6 * (1 - p)}px)`,
                  transform: `translateY(${14 * (1 - p)}px)`,
                  background: '#fff',
                  borderRadius: 24,
                  padding: '34px 30px',
                  boxShadow: '0 16px 50px rgba(13,21,38,0.10), 0 0 0 1px rgba(13,21,38,0.06)',
                  minHeight: 330,
                }}
              >
                <div style={{ fontSize: 84, fontWeight: 700, letterSpacing: '-0.04em', whiteSpace: 'nowrap', color: i === 1 ? C.seal : C.accent, fontVariantNumeric: 'tabular-nums' }}>
                  {countUp(n.value, count)}
                </div>
                <div style={{ marginTop: 10, fontSize: 34, fontWeight: 600, lineHeight: 1.2 }}>{n.label}</div>
                <div style={{ marginTop: 12, fontSize: 28, fontWeight: 500, color: C.muted, lineHeight: 1.25 }}>{n.note}</div>
              </div>
            )
          })}
        </div>
        <Words t={t} text={NUMBERS_FOOT} start={5.6} end={SCENES.numbers + 1} cps={48} style={{ marginTop: 48, fontSize: 30, fontWeight: 500, color: C.muted }} />
      </AbsoluteFill>
    </SceneFade>
  )
}
