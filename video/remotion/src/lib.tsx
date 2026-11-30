// Shared pieces of the Licita video: eases, tweens, captions, the brand, the browser window.
import { loadFont as loadInter } from '@remotion/google-fonts/Inter'
import { loadFont as loadMono } from '@remotion/google-fonts/JetBrainsMono'
import type { CSSProperties, ReactNode } from 'react'
import { AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion'

export const INTER = loadInter('normal', { weights: ['500', '600', '700'], subsets: ['latin', 'latin-ext'] }).fontFamily
export const MONO = loadMono('normal', { weights: ['500'], subsets: ['latin'] }).fontFamily

export const C = {
  ink: '#0d1526',
  accent: '#2e4fd6',
  accentSoft: '#e9eefe',
  muted: '#5a6577',
  danger: '#c2410c',
  dangerSoft: '#fdebe2',
  seal: '#10a37f',
  sealText: '#0b6e55',
  sealSoft: '#e3f6f0',
  surface: '#f6f7f9',
}

// GSAP names, for reading the timings against STYLE.md: power2 = cubic, power3 = quart, power4 = quint
export const E = {
  out4: Easing.out(Easing.poly(5)),
  expo: Easing.out(Easing.exp),
  in3: Easing.in(Easing.poly(4)),
  inOut2: Easing.inOut(Easing.cubic),
}

/** tween from v0 to v1 over [t0, t1] seconds, clamped */
export function tw(t: number, t0: number, t1: number, v0: number, v1: number, ease: (x: number) => number = E.inOut2) {
  return interpolate(t, [t0, t1], [v0, v1], { easing: ease, extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
}

/** scene-local time in seconds */
export function useT() {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  return frame / fps
}

/** arrive through blur at `a`, leave through blur ending at `b` (seconds) */
export function blurInOut(t: number, a: number, b: number, blur0 = 10): CSSProperties {
  const p = tw(t, a, a + 0.25, 0, 1, E.expo)
  const q = tw(t, b - 0.18, b, 0, 1, E.in3)
  return { opacity: p * (1 - q), filter: `blur(${blur0 * (1 - p) + 8 * q}px)` }
}

/** a whole scene enters and leaves through blur, so the ground never cuts */
export function SceneFade({ dur, children, enter = true }: { dur: number; children: ReactNode; enter?: boolean }) {
  const t = useT()
  // enter=false: the first scene is on screen at frame 0 (the thumbnail on social players)
  return (
    <AbsoluteFill style={blurInOut(t, enter ? 0 : -1, dur, 14)}>
      {children}
    </AbsoluteFill>
  )
}

/** Licita's ground: white with a blue -> green glow at the bottom (the reference's warm glow, in our colours) */
export const Glow = () => (
  <AbsoluteFill
    style={{
      background:
        'radial-gradient(60% 34% at 50% 108%, rgba(16,163,127,0.28), transparent 70%), radial-gradient(42% 30% at 30% 104%, rgba(46,79,214,0.22), transparent 70%), #ffffff',
    }}
  />
)

/** typing speed, characters per second (Pablo, 27 Nov: "como si se estuviera escribiendo") */
export const CPS = 32
/** seconds a text takes to type at CPS */
export const typeTime = (text: string, cps = CPS) => text.length / cps

/**
 * Text that writes itself: each character fades in over 0.12 s, CPS characters a second, so the line
 * flows instead of popping word by word. Every character is laid out from the start (transparent until
 * typed), so the line never reflows. The whole line leaves with one soft fade ending at `end`.
 * `accent` colours whole words in the accent; `marks` colours phrases ({text, color}).
 */
export function Words({
  t,
  text,
  start = 0,
  end,
  accent = [],
  marks = [],
  style,
  inline = false,
  cps = CPS,
}: {
  t: number
  text: string
  start?: number
  end: number
  accent?: string[]
  marks?: { text: string; color: string }[]
  style?: CSSProperties
  inline?: boolean
  cps?: number
}) {
  // colour per character: accent words, then phrase marks
  const colors: (string | undefined)[] = Array.from(text, () => undefined)
  let pos = 0
  for (const w of text.split(' ')) {
    if (accent.includes(w)) for (let k = 0; k < w.length; k++) colors[pos + k] = C.accent
    pos += w.length + 1
  }
  for (const m of marks) {
    const at = text.indexOf(m.text)
    if (at >= 0) for (let k = 0; k < m.text.length; k++) colors[at + k] = m.color
  }
  const out = tw(t, end - 0.3, end, 0, 1, E.in3)
  const Tag = inline ? 'span' : 'div'
  return (
    <Tag style={{ ...style, opacity: 1 - out, filter: out ? `blur(${4 * out}px)` : undefined }}>
      {Array.from(text).map((ch, i) => {
        const a = start + i / cps
        return (
          <span key={i} style={{ color: colors[i], opacity: tw(t, a, a + 0.12, 0, 1, E.out4) }}>
            {ch}
          </span>
        )
      })}
    </Tag>
  )
}

/** a centred title line, 4-9 % of the frame height */
export const Title = ({ t, text, start = 0, end, accent, size = 96, sub }: { t: number; text: string; start?: number; end: number; accent?: string[]; size?: number; sub?: string }) => (
  <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', textAlign: 'center', padding: '0 160px' }}>
    <Words t={t} text={text} start={start} end={end} accent={accent} style={{ fontSize: size, fontWeight: 700, letterSpacing: '-0.035em', lineHeight: 1.08 }} />
    {sub && <Words t={t} text={sub} start={start + 0.35} end={end} style={{ marginTop: 28, fontSize: 40, fontWeight: 500, color: C.muted, letterSpacing: '-0.01em' }} />}
  </AbsoluteFill>
)

/** the pill arrives softly (0.4 s, light blur) and leaves in 0.25 s; its text, when a string, types in */
function pillIn(t: number, a: number, b: number): CSSProperties {
  const p = tw(t, a, a + 0.4, 0, 1, E.out4)
  const q = tw(t, b - 0.25, b, 0, 1, E.in3)
  return { opacity: p * (1 - q), filter: `blur(${4 * (1 - p) + 4 * q}px)` }
}

/** the caption pill at the bottom: one idea, readable muted. Over UI, a white band behind it keeps
 *  half-covered words of the capture from showing around the pill (cold review, 24 s and 34 s). */
export const Caption = ({ t, a, b, children, band = true }: { t: number; a: number; b: number; children: ReactNode; band?: boolean }) =>
  t >= a && t < b ? (
    <>
    {band && (
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          height: 250,
          background: 'linear-gradient(to top, rgba(255,255,255,0.97) 55%, rgba(255,255,255,0))',
          opacity: pillIn(t, a, b).opacity,
        }}
      />
    )}
    <div style={{ position: 'absolute', left: 0, right: 0, bottom: 64, display: 'flex', justifyContent: 'center' }}>
      <div
        style={{
          ...pillIn(t, a, b),
          display: 'inline-flex',
          alignItems: 'center',
          gap: 18,
          padding: '22px 36px',
          borderRadius: 999,
          background: 'rgba(255,255,255,0.95)',
          boxShadow: '0 16px 50px rgba(13,21,38,0.16), 0 0 0 1px rgba(13,21,38,0.06)',
          fontSize: 46,
          fontWeight: 600,
          letterSpacing: '-0.02em',
          whiteSpace: 'nowrap',
          color: C.ink,
        }}
      >
        {typeof children === 'string' ? <Words t={t} text={children} start={a + 0.15} end={b + 1} inline /> : children}
      </div>
    </div>
    </>
  ) : null

export type TagKind = 'mono' | 'code' | 'danger' | 'seal'
export const Tag = ({ kind, children, size = 34 }: { kind: TagKind; children: ReactNode; size?: number }) => {
  const s: Record<TagKind, CSSProperties> = {
    mono: { fontFamily: MONO, fontWeight: 500, color: C.accent, background: C.accentSoft, padding: '6px 14px', borderRadius: 12 },
    code: { fontWeight: 600, color: C.sealText, background: C.sealSoft, padding: '8px 18px', borderRadius: 999 },
    seal: { fontWeight: 600, color: C.sealText, background: C.sealSoft, padding: '8px 18px', borderRadius: 999 },
    danger: { fontWeight: 600, color: C.danger, background: C.dangerSoft, padding: '8px 18px', borderRadius: 999 },
  }
  return <span style={{ fontSize: size, whiteSpace: 'nowrap', ...s[kind] }}>{children}</span>
}

/** Licita's mark, the same drawing as web/src/components/Logo.tsx */
export const Mark = ({ size = 56, ground = '#ffffff', brand = C.ink }: { size?: number; ground?: string; brand?: string }) => (
  <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden="true">
    <rect x="1" y="1" width="30" height="30" rx="8" fill={brand} />
    <path d="M10 7.5h8.5L23 12v12.5H10z" fill={ground} opacity="0.96" />
    <path d="M18.5 7.5V12H23" fill="none" stroke={brand} strokeWidth="1.2" strokeLinejoin="round" opacity="0.35" />
    <path d="M12.5 15.5h6M12.5 18.5h4" stroke={brand} strokeWidth="1.4" strokeLinecap="round" opacity="0.3" />
    <circle cx="21.5" cy="21.5" r="5.5" fill={C.seal} />
    <path d="m19.2 21.6 1.6 1.6 3-3.2" fill="none" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

// The browser window that holds the real captures. Captures are 1920x1080 at 2x; the window shows
// them at 1680x945, so a capture pixel (px, py) lands on the canvas at (120 + 0.875 px, 89 + 0.875 py).
export const WIN = { left: 120, top: 45, width: 1680, bar: 44, k: 0.875 }
export const onCanvas = (px: number, py: number) => ({ x: WIN.left + WIN.k * px, y: WIN.top + WIN.bar + WIN.k * py })

export type Cam = { x: number; y: number; s: number }
export const ORIGIN: Cam = { x: 0, y: 0, s: 1 }
/** camera that centres capture pixel (px, py) at scale s */
export const focus = (px: number, py: number, s: number): Cam => {
  const p = onCanvas(px, py)
  return { x: 960 - s * p.x, y: 540 - s * p.y, s }
}
export const lerpCam = (a: Cam, b: Cam, p: number): Cam => ({ x: a.x + (b.x - a.x) * p, y: a.y + (b.y - a.y) * p, s: a.s + (b.s - a.s) * p })

/** a camera path: [start, end, target] moves, eased both ways */
export function cameraAt(t: number, moves: [number, number, Cam][]): Cam {
  let cur = ORIGIN
  for (const [a, b, target] of moves) {
    if (t < a) return cur
    if (t < b) return lerpCam(cur, target, tw(t, a, b, 0, 1, E.inOut2))
    cur = target
  }
  return cur
}

export function BrowserWindow({ cam, url, appear, children }: { cam: Cam; url: string; appear: number; children: ReactNode }) {
  return (
    <div style={{ position: 'absolute', left: 0, top: 0, width: 1920, height: 1080, transformOrigin: '0 0', transform: `translate(${cam.x}px, ${cam.y}px) scale(${cam.s})` }}>
      <div
        style={{
          position: 'absolute',
          left: WIN.left,
          top: WIN.top,
          width: WIN.width,
          height: WIN.bar + 945,
          borderRadius: 18,
          overflow: 'hidden',
          background: C.surface,
          boxShadow: '0 30px 80px rgba(13,21,38,0.18), 0 0 0 1px rgba(13,21,38,0.08)',
          opacity: appear,
          filter: `blur(${14 * (1 - appear)}px)`,
          transform: `scale(${1.04 - 0.04 * appear})`,
        }}
      >
        <div style={{ height: WIN.bar, background: '#eef1f5', display: 'flex', alignItems: 'center', gap: 8, padding: '0 18px', borderBottom: '1px solid rgba(13,21,38,0.06)' }}>
          {[0, 1, 2].map((k) => (
            <span key={k} style={{ width: 12, height: 12, borderRadius: '50%', background: '#d5dae2' }} />
          ))}
          <span style={{ marginLeft: 18, fontFamily: MONO, fontSize: 15, color: C.muted }}>{url}</span>
        </div>
        <div style={{ position: 'absolute', left: 0, top: WIN.bar, width: WIN.width, height: 945 }}>{children}</div>
      </div>
    </div>
  )
}

export const shotStyle: CSSProperties = { position: 'absolute', left: 0, top: 0, width: WIN.width, height: 945 }
