import { AbsoluteFill, Img, staticFile } from 'remotion'
import { BrowserWindow, Caption, E, SceneFade, Tag, Words, cameraAt, focus, shotStyle, tw, useT } from '../lib'
import { DISCARD, SCENES } from '../script'

// Captions arrive while the camera is still moving and type themselves in; the title is gone before
// the window arrives; the verdict stays zoomed on the proven reason (the clause and the company fact).
const QUOTE = focus(660, 480, 1.75) // the decision card's quote
const MARK = focus(1536, 408, 1.95) // the highlighted line, technical pliego p. 20
const PROOF = focus(865, 775, 1.7) // «en contra»: on site in Madrid vs a company on site only in Catalonia, «probado»

export const Discard = () => {
  const t = useT()
  const cam = cameraAt(t, [
    [2.3, 3.5, QUOTE],
    [5.45, 6.45, MARK],
    [8.2, 9.3, PROOF],
  ])
  const aOut = tw(t, 5.3, 5.48, 0, 1, E.in3)
  const bIn = tw(t, 5.4, 5.6, 0, 1, E.out4)
  return (
    <SceneFade dur={SCENES.discard}>
      {t < 2.0 && (
        <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center' }}>
          <Words t={t} text={DISCARD.chapter} start={0.25} end={2.0} accent={['prueba.']} style={{ fontSize: 96, fontWeight: 700, letterSpacing: '-0.035em' }} />
        </AbsoluteFill>
      )}
      {t >= 2.05 && (
        <BrowserWindow cam={cam} url="licita · /app/t/20913966" appear={tw(t, 2.05, 2.7, 0, 1, E.out4)}>
          <Img src={staticFile('discard.png')} style={{ ...shotStyle, opacity: 1 - aOut, filter: `blur(${8 * aOut}px)` }} />
          <Img src={staticFile('discard-cited.png')} style={{ ...shotStyle, opacity: bIn, filter: `blur(${8 * (1 - bIn)}px)` }} />
        </BrowserWindow>
      )}
      <Caption t={t} a={2.6} b={5.6}>
        {DISCARD.cap1}
      </Caption>
      <Caption t={t} a={5.8} b={8.4}>
        <Tag kind="mono">{DISCARD.cap2Tag}</Tag>
        <Words t={t} text={DISCARD.cap2} start={6.05} end={9.4} inline />
      </Caption>
      <Caption t={t} a={8.7} b={SCENES.discard + 1}>
        <Words t={t} text={DISCARD.cap3} start={8.85} end={SCENES.discard + 1} inline />
        <span style={{ opacity: tw(t, 10.2, 10.5, 0, 1, E.out4) }}>
          <Tag kind="danger">{DISCARD.cap3Verdict}</Tag>
        </span>
      </Caption>
    </SceneFade>
  )
}
