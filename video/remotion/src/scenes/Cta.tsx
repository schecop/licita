import { AbsoluteFill } from 'remotion'
import { C, SceneFade, Words, useT } from '../lib'
import { CTA, SCENES } from '../script'

// v3 (Pablo: "Próximo paso" felt forced): a question to the viewer, then where Licita goes next
export const Cta = () => {
  const t = useT()
  return (
    <SceneFade dur={SCENES.cta}>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: C.ink, textAlign: 'center' }}>
        <Words t={t} text={CTA.ask} start={0.2} end={SCENES.cta + 1} style={{ fontSize: 80, fontWeight: 700, letterSpacing: '-0.035em', lineHeight: 1.1, maxWidth: 1500 }} />
        <Words
          t={t}
          text={CTA.next}
          start={2.0}
          end={SCENES.cta + 1}
          accent={['Licita']}
          style={{ marginTop: 36, fontSize: 54, fontWeight: 600, color: C.muted, letterSpacing: '-0.02em', maxWidth: 1500 }}
        />
      </AbsoluteFill>
    </SceneFade>
  )
}
