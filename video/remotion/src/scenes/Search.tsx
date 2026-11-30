import { AbsoluteFill, OffthreadVideo, staticFile } from 'remotion'
import { BrowserWindow, C, Caption, E, SceneFade, cameraAt, focus, shotStyle, tw, useT } from '../lib'
import { SCENES, SEARCH } from '../script'

// The real search (recorded by capture.ts, starts ~2.8 s into the clip, played at 1.6x) runs behind;
// the funnel it prints is the point, so it comes forward as a big graphic (cold review: "buried").
export const Search = () => {
  const t = useT()
  const cam = cameraAt(t, [[0.2, 1.4, focus(1000, 470, 1.3)]])
  const back = tw(t, 1.6, 2.1, 0, 1, E.inOut2) // the log steps back: blurred and dimmed
  return (
    <SceneFade dur={SCENES.search}>
      <AbsoluteFill style={{ filter: `blur(${10 * back}px)`, opacity: 1 - 0.55 * back }}>
        <BrowserWindow cam={cam} url="licita · /app/buscar" appear={tw(t, 0, 0.6, 0, 1, E.expo)}>
          <OffthreadVideo src={staticFile('search.webm')} startFrom={Math.round(2.8 * 30)} playbackRate={1.6} muted style={shotStyle} />
        </BrowserWindow>
      </AbsoluteFill>
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', paddingBottom: 90 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 22 }}>
          {SEARCH.funnel.map((s, i) => {
            // one step every 0.9 s, so the viewer follows the story (Pablo, 27 Nov: "demasiado rápido")
            const a = 1.9 + i * 0.9
            const p = tw(t, a, a + 0.55, 0, 1, E.out4)
            const last = i === SEARCH.funnel.length - 1
            return (
              <div key={s.label} style={{ display: 'flex', alignItems: 'center', gap: 22, opacity: p, filter: `blur(${10 * (1 - p)}px)` }}>
                {i > 0 && <span style={{ fontSize: 56, color: C.muted, fontWeight: 500 }}>→</span>}
                <div
                  style={{
                    background: last ? C.accent : '#fff',
                    color: last ? '#fff' : C.ink,
                    borderRadius: 26,
                    padding: '26px 34px',
                    minWidth: 270,
                    textAlign: 'center',
                    boxShadow: '0 16px 50px rgba(13,21,38,0.14), 0 0 0 1px rgba(13,21,38,0.06)',
                    transform: `scale(${0.94 + 0.06 * p})`,
                  }}
                >
                  <div style={{ fontSize: 88, fontWeight: 700, letterSpacing: '-0.04em', lineHeight: 1 }}>{s.n}</div>
                  <div style={{ marginTop: 10, fontSize: 32, fontWeight: 600, color: last ? 'rgba(255,255,255,0.9)' : C.muted }}>{s.label}</div>
                </div>
              </div>
            )
          })}
        </div>
      </AbsoluteFill>
      {/* after the funnel, and briefly: the viewer has already read the numbers */}
      <Caption t={t} a={5.4} b={SCENES.search + 1} band={false}>
        {SEARCH.cap}
      </Caption>
    </SceneFade>
  )
}
