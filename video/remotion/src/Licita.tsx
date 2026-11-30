import { AbsoluteFill, Audio, getInputProps, Sequence, Series, staticFile } from 'remotion'
import { C, Glow, INTER } from './lib'
import { Cta } from './scenes/Cta'
import { Discard } from './scenes/Discard'
import { End } from './scenes/End'
import { Fit } from './scenes/Fit'
import { Hook } from './scenes/Hook'
import { Mcp } from './scenes/Mcp'
import { Numbers } from './scenes/Numbers'
import { Search } from './scenes/Search'
import { TitleCard } from './scenes/TitleCard'
import { FPS, MUSIC_DEFAULT, MUSIC_VARIANTS, OVERLAP, SCENES, type Music } from './script'

const ORDER = [
  ['hook', Hook],
  ['title', TitleCard],
  ['search', Search],
  ['discard', Discard],
  ['fit', Fit],
  ['mcp', Mcp],
  ['numbers', Numbers],
  ['cta', Cta],
  ['end', End],
] as const

/** total frames: the scenes minus the overlaps between them */
export const TOTAL_FRAMES = ORDER.reduce((sum, [k], i) => sum + Math.round(SCENES[k] * FPS) - (i ? Math.round(OVERLAP * FPS) : 0), 0)

const db = (g: number) => Math.pow(10, g / 20)
const clamp01 = (x: number) => Math.max(0, Math.min(1, x))

/** a 0-1 ramp over len frames (1 at once when len is 0) */
const ramp = (f: number, len: number) => (len > 0 ? clamp01(f / len) : f >= 0 ? 1 : 0)

/** two tracks: A until the MCP chapter, B from there on; equal-power (sin/cos) fades */
function Music({ m }: { m: Music }) {
  const { a, b, aOut, aFade, bIn, bFade, bRampDb, bRamp, fadeIn, fadeOut } = m
  const fr = (s: number) => Math.round(s * FPS)
  const total = TOTAL_FRAMES
  const edge = (f: number) => Math.min(clamp01(f / fr(fadeIn)), clamp01((total - f) / fr(fadeOut)))
  // B's gain rises from bRampDb to 0 dB with an ease-out, so it settles instead of stepping up
  const bLift = (f: number) => db(bRampDb * (1 - Math.sin((ramp(f, fr(bRamp)) * Math.PI) / 2)))
  const aEnd = fr(aOut)
  const aStart = aEnd - fr(aFade)
  const bStart = fr(bIn)
  return (
    <>
      <Sequence durationInFrames={aEnd} name="music A">
        <Audio
          src={staticFile(a.file)}
          startFrom={fr(a.startFrom)}
          volume={(f) => db(a.gainDb) * edge(f) * Math.cos((ramp(f - aStart, aEnd - aStart) * Math.PI) / 2)}
        />
      </Sequence>
      <Sequence from={bStart} name="music B">
        <Audio
          src={staticFile(b.file)}
          startFrom={fr(b.startFrom)}
          volume={(f) => db(b.gainDb) * bLift(f) * edge(f + bStart) * Math.sin((ramp(f, fr(bFade)) * Math.PI) / 2)}
        />
      </Sequence>
    </>
  )
}

/** the music variant: --props='{"music":"<name>"}' overrides script.ts MUSIC_DEFAULT */
function pickMusic(): Music | null {
  const name = (getInputProps() as { music?: string }).music ?? MUSIC_DEFAULT
  if (!name) return null
  const m = MUSIC_VARIANTS[name]
  if (!m) throw new Error(`unknown music variant "${name}": ${Object.keys(MUSIC_VARIANTS).join(', ')}`)
  return m
}

export const Licita = () => {
  const music = pickMusic()
  return (
  <AbsoluteFill style={{ fontFamily: INTER, color: C.ink }}>
    <Glow />
    <Series>
      {ORDER.map(([k, Scene], i) => (
        <Series.Sequence key={k} name={k} durationInFrames={Math.round(SCENES[k] * FPS)} offset={i ? -Math.round(OVERLAP * FPS) : 0}>
          <Scene />
        </Series.Sequence>
      ))}
    </Series>
    {music && <Music m={music} />}
  </AbsoluteFill>
  )
}
