import { Img, staticFile } from 'remotion'
import { BrowserWindow, C, Caption, E, SceneFade, Words, cameraAt, focus, shotStyle, tw, useT } from '../lib'
import { FIT, SCENES } from '../script'

// 20967809 (Calp): «Candidata · encaja», its reasons for and against; then the company moves it through
// its stages on the real stepper (v4, Pablo: "que se vea cómo transiciona la licitación por estados").
// The four stage captures come from capture.ts `stages` (clicks on the real app, backend untouched).
const STAGES = ['stage-0.png', 'stage-1.png', 'stage-2.png', 'stage-3.png']
const STEP_AT = [0, 6.0, 6.9, 7.8] // when each stage shows (s); 0 = from the camera move on

export const Fit = () => {
  const t = useT()
  const cam = cameraAt(t, [
    [0.3, 1.5, focus(660, 700, 1.45)], // the candidate card and the start of for / against
    [4.6, 5.7, focus(560, 225, 2.15)], // the stepper: Nueva · Interesa · Preparando oferta · Presentada
  ])
  const toStages = tw(t, 4.6, 4.8, 0, 1, E.out4) // fit.png and stage-0.png are the same page: a seamless swap
  return (
    <SceneFade dur={SCENES.fit}>
      <BrowserWindow cam={cam} url="licita · /app/t/20967809" appear={tw(t, 0, 0.6, 0, 1, E.out4)}>
        <Img src={staticFile('fit.png')} style={shotStyle} />
        {STAGES.map((src, i) => {
          const p = i === 0 ? toStages : tw(t, STEP_AT[i], STEP_AT[i] + 0.25, 0, 1, E.out4)
          return <Img key={src} src={staticFile(src)} style={{ ...shotStyle, opacity: p }} />
        })}
      </BrowserWindow>
      <Caption t={t} a={0.7} b={4.6}>
        {/* «a favor» in green, «en contra» in red, like the two columns on screen (Pablo, 27 Nov) */}
        <Words
          t={t}
          text={FIT.cap1}
          start={0.85}
          end={5.6}
          inline
          marks={[
            { text: 'a favor', color: C.sealText },
            { text: 'en contra', color: C.danger },
          ]}
        />
      </Caption>
      <Caption t={t} a={4.9} b={SCENES.fit + 1}>
        {FIT.cap2}
      </Caption>
    </SceneFade>
  )
}
