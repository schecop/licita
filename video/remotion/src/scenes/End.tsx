import { AbsoluteFill } from 'remotion'
import { C, E, MONO, Mark, tw, useT } from '../lib'
import { END, REPO } from '../script'

// the only saturated frame: a colour flood, then logo, repo and the URL pill
export const End = () => {
  const t = useT()
  const flood = tw(t, 0, 0.4, 0, 1, E.inOut2)
  const a = tw(t, 0.3, 0.8, 0, 1, E.expo)
  const b = tw(t, 0.6, 1.0, 0, 1, E.expo)
  const c = tw(t, 0.9, 1.3, 0, 1, E.expo)
  const fade = (p: number) => ({ opacity: p, filter: `blur(${10 * (1 - p)}px)` })
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: `radial-gradient(80% 70% at 50% 110%, ${C.accent}, ${C.ink} 70%)`, opacity: flood }} />
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', color: '#fff' }}>
        <div style={{ ...fade(a), display: 'flex', alignItems: 'center', gap: 28 }}>
          <Mark size={120} brand="#ffffff" ground={C.ink} />
          <span style={{ fontSize: 136, fontWeight: 700, letterSpacing: '-0.045em' }}>Licita</span>
        </div>
        <div style={{ ...fade(b), marginTop: 30, fontFamily: MONO, fontSize: 40, color: 'rgba(255,255,255,0.85)' }}>{REPO}</div>
        <div style={{ ...fade(c), marginTop: 34, padding: '12px 28px', borderRadius: 999, background: '#fff', color: C.ink, fontSize: 32, fontWeight: 600 }}>{END.pill}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  )
}
