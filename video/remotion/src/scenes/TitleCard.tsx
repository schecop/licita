import { AbsoluteFill } from 'remotion'
import { C, E, Mark, SceneFade, Words, tw, useT } from '../lib'
import { SCENES, TITLE } from '../script'

export const TitleCard = () => {
  const t = useT()
  const m = tw(t, 0.1, 0.7, 0, 1, E.out4)
  return (
    <SceneFade dur={SCENES.title}>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: C.ink }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 32, opacity: m, filter: `blur(${6 * (1 - m)}px)`, transform: `scale(${1.04 - 0.04 * m})` }}>
          <Mark size={132} />
          <span style={{ fontSize: 150, fontWeight: 700, letterSpacing: '-0.045em' }}>{TITLE.name}</span>
        </div>
        <Words
          t={t}
          text={TITLE.claim}
          start={0.6}
          end={SCENES.title + 1}
          accent={['cláusula']}
          style={{ marginTop: 40, fontSize: 46, fontWeight: 500, color: C.muted, letterSpacing: '-0.015em', maxWidth: 1400, textAlign: 'center' }}
        />
      </AbsoluteFill>
    </SceneFade>
  )
}
