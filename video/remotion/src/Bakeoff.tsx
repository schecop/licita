// Bake-off scene: the same ~20 s «Descartada con prueba» as video/hyperframes, in Remotion.
// Same captures, same timings, same eases (GSAP power2 = cubic, power3 = quart, power4 = quint).
import { loadFont as loadInter } from '@remotion/google-fonts/Inter'
import { loadFont as loadMono } from '@remotion/google-fonts/JetBrainsMono'
import type { CSSProperties, ReactNode } from 'react'
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from 'remotion'

const { fontFamily: INTER } = loadInter('normal', { weights: ['500', '600', '700'], subsets: ['latin'] })
const { fontFamily: MONO } = loadMono('normal', { weights: ['500'], subsets: ['latin'] })

const C = { ink: '#0d1526', accent: '#2e4fd6', muted: '#5a6577', danger: '#c2410c', seal: '#0b6e55' }
const E = {
  out4: Easing.out(Easing.poly(5)), // power4.out
  expo: Easing.out(Easing.exp), // expo.out
  in3: Easing.in(Easing.poly(4)), // power3.in
  inOut2: Easing.inOut(Easing.cubic), // power2.inOut
}

/** value of a tween from v0 to v1 over [t0, t1] seconds, clamped on both sides */
function tw(t: number, t0: number, t1: number, v0: number, v1: number, ease: (x: number) => number) {
  return interpolate(t, [t0, t1], [v0, v1], { easing: ease, extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
}

/** arrive through blur at `a`, leave through blur at `b` (seconds) */
function blurInOut(t: number, a: number, b: number, inDur = 0.25, outDur = 0.15, blur0 = 10): CSSProperties {
  const inP = tw(t, a, a + inDur, 0, 1, E.expo)
  const outP = tw(t, b - 0.2, b - 0.2 + outDur, 0, 1, E.in3)
  return { opacity: inP * (1 - outP), filter: `blur(${blur0 * (1 - inP) + 8 * outP}px)` }
}

// canvas coordinates of the targets (capture px * 0.875 + window offset 120, 89)
const QUOTE = { x: 697, y: 509, s: 1.75 }
const MARK = { x: 1464, y: 446, s: 1.95 }
const cam = (p: { x: number; y: number; s: number }) => ({ x: 960 - p.s * p.x, y: 540 - p.s * p.y, s: p.s })
const ORIGIN = { x: 0, y: 0, s: 1 }

function camera(t: number) {
  const q = cam(QUOTE)
  const m = cam(MARK)
  const lerp = (a: typeof ORIGIN, b: typeof ORIGIN, p: number) => ({
    x: a.x + (b.x - a.x) * p,
    y: a.y + (b.y - a.y) * p,
    s: a.s + (b.s - a.s) * p,
  })
  if (t < 8.35) return lerp(ORIGIN, q, tw(t, 3.3, 4.7, 0, 1, E.inOut2))
  if (t < 15) return lerp(q, m, tw(t, 8.35, 9.45, 0, 1, E.inOut2))
  return lerp(m, ORIGIN, tw(t, 15, 16.2, 0, 1, E.inOut2))
}

const Word = ({ t, i, children, accent }: { t: number; i: number; children: ReactNode; accent?: boolean }) => {
  const start = i * 0.09
  const p = tw(t, start, start + 0.13, 0, 1, E.out4)
  const o0 = i === 0 ? 0.5 : 0 // frame 0 is the thumbnail: the first word is already half there
  const b0 = i === 0 ? 3 : 6
  const out = tw(t, 2.45 + i * 0.03, 2.65 + i * 0.03, 0, 1, E.in3)
  return (
    <span
      style={{
        display: 'inline-block',
        color: accent ? C.accent : C.ink,
        opacity: (o0 + (1 - o0) * p) * (1 - out),
        filter: `blur(${b0 * (1 - p) + 8 * out}px)`,
      }}
    >
      {children}
    </span>
  )
}

const Caption = ({ style, children }: { style: CSSProperties; children: ReactNode }) => (
  <div style={{ position: 'absolute', left: 0, right: 0, bottom: 64, display: 'flex', justifyContent: 'center' }}>
    <div
      style={{
        ...style,
        display: 'inline-flex',
        alignItems: 'center',
        gap: 18,
        padding: '22px 36px',
        borderRadius: 999,
        background: 'rgba(255,255,255,0.94)',
        boxShadow: '0 16px 50px rgba(13,21,38,0.16), 0 0 0 1px rgba(13,21,38,0.06)',
        fontSize: 46,
        fontWeight: 600,
        letterSpacing: '-0.02em',
        whiteSpace: 'nowrap',
      }}
    >
      {children}
    </div>
  </div>
)

const tag = (color: string, bg: string, mono = false): CSSProperties => ({
  fontSize: 34,
  fontWeight: mono ? 500 : 600,
  fontFamily: mono ? MONO : INTER,
  color,
  background: bg,
  padding: mono ? '6px 14px' : '8px 18px',
  borderRadius: mono ? 12 : 999,
})

export const Discard = () => {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  const t = frame / fps
  const c = camera(t)

  // window: arrives through blur slightly large (2.4 s), leaves through blur (19.6 s)
  const winIn = tw(t, 2.4, 3.1, 0, 1, E.expo)
  const winOut = tw(t, 19.6, 19.85, 0, 1, E.in3)
  // the citation is followed: blur swap between the two captures on the same stage
  const aOut = tw(t, 8.2, 8.38, 0, 1, E.in3)
  const bIn = tw(t, 8.3, 8.5, 0, 1, E.out4)

  return (
    <AbsoluteFill style={{ background: '#fff', fontFamily: INTER, color: C.ink, overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(60% 34% at 50% 108%, rgba(16,163,127,0.28), transparent 70%), radial-gradient(42% 30% at 30% 104%, rgba(46,79,214,0.22), transparent 70%)',
        }}
      />

      {t < 3 && (
        <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', fontSize: 96, fontWeight: 700, letterSpacing: '-0.035em', lineHeight: 1.05 }}>
          <div>
            <Word t={t} i={0}>Cada</Word> <Word t={t} i={1}>descarte,</Word>
          </div>
          <div>
            <Word t={t} i={2}>con</Word> <Word t={t} i={3}>su</Word> <Word t={t} i={4} accent>prueba.</Word>
          </div>
        </AbsoluteFill>
      )}

      {t >= 2.4 && (
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            width: 1920,
            height: 1080,
            transformOrigin: '0 0',
            transform: `translate(${c.x}px, ${c.y}px) scale(${c.s})`,
          }}
        >
          <div
            style={{
              position: 'absolute',
              left: 120,
              top: 45,
              width: 1680,
              height: 989,
              borderRadius: 18,
              overflow: 'hidden',
              background: '#f6f7f9',
              boxShadow: '0 30px 80px rgba(13,21,38,0.18), 0 0 0 1px rgba(13,21,38,0.08)',
              opacity: winIn * (1 - winOut),
              filter: `blur(${14 * (1 - winIn) + 14 * winOut}px)`,
              transform: `scale(${1.04 - 0.04 * winIn})`,
            }}
          >
            <div style={{ height: 44, background: '#eef1f5', display: 'flex', alignItems: 'center', gap: 8, padding: '0 18px', borderBottom: '1px solid rgba(13,21,38,0.06)' }}>
              {[0, 1, 2].map((k) => (
                <span key={k} style={{ width: 12, height: 12, borderRadius: '50%', background: '#d5dae2' }} />
              ))}
              <span style={{ marginLeft: 18, fontFamily: MONO, fontSize: 15, color: C.muted }}>licita · /app/t/20913966</span>
            </div>
            <Img src={staticFile('discard.png')} style={{ position: 'absolute', left: 0, top: 44, width: 1680, height: 945, opacity: 1 - aOut, filter: `blur(${8 * aOut}px)` }} />
            <Img src={staticFile('discard-cited.png')} style={{ position: 'absolute', left: 0, top: 44, width: 1680, height: 945, opacity: bIn, filter: `blur(${8 * (1 - bIn)}px)` }} />
          </div>
        </div>
      )}

      {t >= 3.6 && t < 8.2 && <Caption style={blurInOut(t, 3.6, 8.2)}>Licita lee el pliego y cita la cláusula exacta</Caption>}
      {t >= 9.6 && t < 15 && (
        <Caption style={blurInOut(t, 9.6, 15)}>
          <span style={tag(C.accent, '#e9eefe', true)}>Pliego técnico · p. 20</span> resaltada en el original
        </Caption>
      )}
      {t >= 16 && t < 20 && (
        <Caption style={blurInOut(t, 16, 19.6)}>
          <span>Cláusula + dato de la empresa</span>
          <span style={tag(C.seal, '#e3f6f0')}>comprobados por código</span>
          <span style={tag(C.danger, '#fdebe2')}>Descartada</span>
        </Caption>
      )}
    </AbsoluteFill>
  )
}
