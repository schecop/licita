import { AbsoluteFill } from 'remotion'
import { C, SceneFade, Words, useT } from '../lib'
import { HOOK, SCENES } from '../script'

// two lines that write themselves, after a moment of air; line 2 starts only after line 1 has gone.
export const Hook = () => {
  const t = useT()
  const line = { fontSize: 92, fontWeight: 700, letterSpacing: '-0.035em', lineHeight: 1.08, maxWidth: 1500, textAlign: 'center' as const }
  return (
    <SceneFade dur={SCENES.hook} enter={false}>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: C.ink }}>
        {/* v4 (Pablo): 1.2 s of air before the first word, for whoever just pressed play */}
        {t < 4.3 && <Words t={t} text={HOOK.line1} start={1.2} end={4.3} accent={['2.848']} style={line} />}
        {t >= 4.5 && <Words t={t} text={HOOK.line2} start={4.5} end={SCENES.hook + 1} accent={['horas']} style={line} />}
      </AbsoluteFill>
    </SceneFade>
  )
}
