// The company asks Claude about a tender; Claude calls Licita's MCP server.
// Every chip, result line and citation comes from capture/mcp_transcript.json (real tool outputs);
// v2 (cold review: "a developer's screen"): plain-language labels, the question in the company's voice,
// the tool name kept only as a small tag.
import type { ReactNode } from 'react'
import { AbsoluteFill } from 'remotion'
import transcript from '../../../capture/mcp_transcript.json'
import { C, E, MONO, Mark, SceneFade, Words, tw, useT } from '../lib'
import { MCP, SCENES } from '../script'

type Tool = keyof typeof transcript.calls_screen & ('list_tenders' | 'get_tender' | 'search_pliego')
const A = transcript.answer_screen

const Spinner = ({ t }: { t: number }) => (
  <svg width="34" height="34" viewBox="0 0 34 34" style={{ transform: `rotate(${(t * 540) % 360}deg)` }}>
    <circle cx="17" cy="17" r="13" fill="none" stroke={C.accentSoft} strokeWidth="4" />
    <path d="M17 4a13 13 0 0 1 13 13" fill="none" stroke={C.accent} strokeWidth="4" strokeLinecap="round" />
  </svg>
)
const Check = () => (
  <svg width="34" height="34" viewBox="0 0 34 34">
    <circle cx="17" cy="17" r="16" fill={C.seal} />
    <path d="m10.5 17.5 4.2 4.2 8.8-9.2" fill="none" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

/** a tool chip, the reference's grammar: icon · what it looks up · spinner, then a check and what it found */
const Chip = ({ t, at, done, tool }: { t: number; at: number; done: number; tool: Tool }) => {
  const c = transcript.calls_screen[tool]
  return (
    <div>
      <div
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 16,
          padding: '12px 22px 12px 14px',
          borderRadius: 999,
          background: '#fff',
          boxShadow: `0 0 0 2px ${t < done ? 'rgba(46,79,214,0.22)' : 'rgba(16,163,127,0.28)'}, 0 6px 18px rgba(13,21,38,0.06)`,
          fontSize: 34,
        }}
      >
        <Mark size={40} />
        <span style={{ fontWeight: 700 }}>Licita</span>
        <span style={{ fontWeight: 500, color: C.muted }}>· {c.label}</span>
        {t < done ? <Spinner t={t - at} /> : <Check />}
      </div>
      <div style={{ marginTop: 10, marginLeft: 24, fontSize: 30, fontWeight: 500, color: C.muted, opacity: tw(t, done, done + 0.3, 0, 1, E.expo) }}>↳ {c.result}</div>
    </div>
  )
}

const Cite = ({ children }: { children: ReactNode }) => (
  <span style={{ fontFamily: MONO, fontSize: 28, color: C.accent, background: C.accentSoft, padding: '3px 10px', borderRadius: 10, marginLeft: 12, whiteSpace: 'nowrap' }}>{children}</span>
)

type Item = { at: number; h: number; node: (t: number) => ReactNode }

export const Mcp = () => {
  const t = useT()
  const show = (a: number) => {
    const p = tw(t, a, a + 0.25, 0, 1, E.expo)
    return { opacity: p, filter: `blur(${8 * (1 - p)}px)` }
  }
  const items: Item[] = [
    {
      at: 4.05,
      h: 235,
      node: () => (
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <div style={{ maxWidth: 880, background: C.accent, color: '#fff', padding: '22px 30px', borderRadius: '30px 30px 8px 30px', fontSize: 38, fontWeight: 500, lineHeight: 1.3 }}>{transcript.question_screen}</div>
        </div>
      ),
    },
    { at: 5.05, h: 120, node: (t) => <Chip t={t} at={5.05} done={5.55} tool="list_tenders" /> },
    { at: 5.85, h: 120, node: (t) => <Chip t={t} at={5.85} done={6.35} tool="get_tender" /> },
    { at: 6.65, h: 120, node: (t) => <Chip t={t} at={6.65} done={7.35} tool="search_pliego" /> },
    {
      at: 7.85,
      h: 430,
      node: () => (
        <div style={{ maxWidth: 1224, background: '#eef1f5', padding: '24px 30px', borderRadius: '30px 30px 30px 8px', fontSize: 32, lineHeight: 1.32, fontWeight: 500 }}>
          <div style={{ fontWeight: 700 }}>{A.lead}</div>
          {A.points.map((p, i) => (
            <div key={i} style={{ ...show(8.35 + i * 0.45), marginTop: 14 }}>
              · {p.text}
              <Cite>{p.cite}</Cite>
            </div>
          ))}
          <div style={{ ...show(10.15), marginTop: 20 }}>
            {A.sub.text}
            <Cite>{A.sub.cite}</Cite>
          </div>
          <div style={{ ...show(10.95), marginTop: 14, color: C.danger }}>{A.unverified}</div>
        </div>
      ),
    },
  ]
  // the chat follows the newest message: content grows with each arrival, the column scrolls past the viewport
  // panel - header - top pad - bottom room; at the end the question has scrolled out whole, the chips stay
  const VIEW = 940 - 84 - 36 - 28
  const grown = items.reduce((sum, it) => sum + it.h * tw(t, it.at, it.at + 0.45, 0, 1, E.out4), 0)
  const scroll = Math.max(0, grown - VIEW)
  const panel = tw(t, 3.6, 4.15, 0, 1, E.out4)

  return (
    <SceneFade dur={SCENES.mcp}>
      {t < 3.6 && (
        <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', padding: '0 200px', textAlign: 'center' }}>
          <Words t={t} text={MCP.chapter} end={3.6} accent={['cualquier']} style={{ fontSize: 88, fontWeight: 700, letterSpacing: '-0.035em', lineHeight: 1.08 }} />
          {/* v4: the subtitle starts once the title has finished writing */}
          <Words t={t} text={MCP.sub} start={1.8} end={3.6} style={{ marginTop: 26, fontSize: 42, fontWeight: 500, color: C.muted }} />
        </AbsoluteFill>
      )}
      {t >= 3.6 && (
        <div
          style={{
            position: 'absolute',
            left: 300,
            top: 70,
            width: 1320,
            height: 940,
            borderRadius: 28,
            background: '#fff',
            boxShadow: '0 30px 80px rgba(13,21,38,0.16), 0 0 0 1px rgba(13,21,38,0.07)',
            overflow: 'hidden',
            opacity: panel,
            filter: `blur(${14 * (1 - panel)}px)`,
          }}
        >
          <div style={{ height: 84, display: 'flex', alignItems: 'center', gap: 16, padding: '0 36px', borderBottom: '1px solid rgba(13,21,38,0.07)', fontSize: 30, fontWeight: 600 }}>
            <span>Claude</span>
            <span style={{ fontSize: 28, fontWeight: 500, color: C.muted }}>· con los datos de Licita</span>
          </div>
          {/* the message area clips under the header, like a real chat */}
          <div style={{ position: 'absolute', left: 0, right: 0, top: 84, bottom: 0, overflow: 'hidden' }}>
            <div style={{ position: 'absolute', left: 48, right: 48, top: 36, transform: `translateY(${-scroll}px)` }}>
              {items.map((it, i) => {
                const p = tw(t, it.at, it.at + 0.45, 0, 1, E.out4)
                return (
                  <div key={i} style={{ height: it.h * p, opacity: p, filter: `blur(${10 * (1 - p)}px)` }}>
                    {t >= it.at && it.node(t)}
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}
    </SceneFade>
  )
}
