// Everything the video says, in one place. Every number cites where it comes from;
// nothing on screen that the README or a capture does not show.
// v2 (27 Nov): after a cold review as customer / investor (scores: hook 5, clarity 6, CTA 2).

/** a public URL, if the app is ever deployed (cut on 27 Nov, ADR-0011): the end card changes with this one line */
export const PUBLIC_URL: string | null = null
export const REPO = 'github.com/schecop/licita'
/**
 * Music in two parts (Pablo, 30 Nov: "según el momento puede pegar más un estilo u otro"):
 * A under the problem and the analysis (0-41 s), B with more energy from the MCP chapter (41.8 s) on.
 * Equal-power crossfade ending as «Pregunte lo que quiera…» appears. Gains measured once with ffmpeg
 * volumedetect over the part each track plays: A at -19.5 dB mean, B 1.5 dB above (more energy); no gain above 0 dB, so Remotion's volume stays <= 1.
 * Tracks by Kevin MacLeod (incompetech.com), CC BY 4.0: credits in video/assets/LICENSE-music.txt.
 * The mp3 files live in video/assets/ (gitignored); `npm run assets` copies them to public/.
 */
type Track = { file: string; startFrom: number; gainDb: number }
const DELIBERATE_THOUGHT: Track = { file: 'deliberate-thought.mp3', startFrom: 0, gainDb: 0 } // mean -19.5 dB over 0-40.6 s
// past its soft intro and the drum stop at ~15 s, which otherwise fell right after the switch; mean -16.9 dB
const FUNKORAMA: Track = { file: 'funkorama.mp3', startFrom: 15.8, gainDb: -1.1 }
const GROOVE_GROVE: Track = { file: 'groove-grove.mp3', startFrom: 8, gainDb: -7.5 } // past a short break; mean -10.5 dB
/** the same tracks entered right on their own downbeat (measured: a clean hit after a break), for a cut */
const FUNKORAMA_HIT: Track = { ...FUNKORAMA, startFrom: 15.75 } // re-entry hit after its drum stop at ~15.1-15.7 s
const GROOVE_GROVE_HIT: Track = { ...GROOVE_GROVE, startFrom: 9.0 } // hit after a decay at 8-9 s

export type Music = {
  a: Track
  b: Track
  aOut: number // A is silent from here (s)…
  aFade: number // …after fading out this long
  bIn: number // B starts here (s)…
  bFade: number // …fading in this long (0: straight in, on its downbeat)
  bRampDb: number // B starts this many dB under its level…
  bRamp: number // …and reaches it this many seconds after bIn
  fadeIn: number
  fadeOut: number
}
const EDGES = { fadeIn: 1.5, fadeOut: 2.5 }
const CHAPTER = 41.8 // «Pregunte lo que quiera…» appears
/**
 * Ways of switching (Pablo, 30 Nov: "la transición es muy brusca", twice). The alternatives end A first and
 * bring B in on a hit; a cut with a synthesized swoosh was also tried. Pablo compared 18 s excerpts of each
 * and kept the crossfade. Pick one with MUSIC_DEFAULT, or render any with --props='{"music":"<name>"}'.
 */
export const MUSIC_VARIANTS: Record<string, Music> = {
  // v2: 3 s equal-power crossfade from A's own dip, B 4 dB under, easing up over 7 s (chosen, 30 Nov)
  crossfade: { a: DELIBERATE_THOUGHT, b: FUNKORAMA, aOut: CHAPTER, aFade: 3, bIn: CHAPTER - 3, bFade: 3, bRampDb: -4, bRamp: 7, ...EDGES },
  // A fades away, half a second of silence under the chapter change, Funkorama lands on its downbeat
  corte: { a: DELIBERATE_THOUGHT, b: FUNKORAMA_HIT, aOut: CHAPTER - 0.5, aFade: 1.8, bIn: CHAPTER, bFade: 0, bRampDb: 0, bRamp: 0, ...EDGES },
  // the cut, with Groove Grove (a calmer groove) instead of Funkorama
  groove: { a: DELIBERATE_THOUGHT, b: GROOVE_GROVE_HIT, aOut: CHAPTER - 0.5, aFade: 1.8, bIn: CHAPTER, bFade: 0, bRampDb: 0, bRamp: 0, ...EDGES },
}
export const MUSIC_DEFAULT: keyof typeof MUSIC_VARIANTS | null = 'crossfade'

export const FPS = 30

/** scene lengths in seconds. v3 (Pablo, 27 Nov): no overlap: a text leaves completely before the next
 *  one arrives (the ground never changes, so there is no cut) */
export const OVERLAP = 0
export const SCENES = {
  hook: 8.0,
  title: 4.2,
  search: 8.6,
  discard: 11.6,
  fit: 9.4,
  mcp: 12.2, // v5: the answer is seen being written, not read: ~1 s on it once complete
  numbers: 9.2,
  cta: 5.8,
  end: 5,
} as const

export const HOOK = {
  // the funnel on screen (real search over the 21 Nov feed): 2.848 open tenders
  line1: 'Hoy hay 2.848 licitaciones abiertas en España',
  // README: "Checking them takes hours per tender, so most are never read"
  // v4: «puede ganar» was said twice in a row (here and in the title's claim)
  line2: '¿Cuáles son para su empresa? Revisar cada una lleva horas',
}

export const TITLE = {
  name: 'Licita',
  claim: 'Las licitaciones que su empresa puede ganar, con la cláusula que lo demuestra',
}

export const SEARCH = {
  // the log on screen: 2.848 abiertas -> 112 del sector de la empresa (CPV) -> 77 pasan todas las reglas -> 20 analysed
  funnel: [
    { n: '2.848', label: 'abiertas hoy' },
    { n: '112', label: 'de su sector' },
    { n: '77', label: 'cumplen sus reglas' },
    { n: '20', label: 'leídas a fondo' },
  ],
  cap: 'Cada mañana, solo las que de verdad interesan a su empresa',
}

export const DISCARD = {
  chapter: 'Las descartadas, con su prueba.',
  cap1: 'Licita lee el pliego y cita la cláusula exacta',
  cap2: 'resaltada en el documento original',
  cap2Tag: 'Pliego técnico · p. 20',
  cap3: 'Cláusula del pliego + dato de su empresa =',
  cap3Verdict: 'descartada',
}

export const FIT = {
  cap1: 'Las que encajan, con sus razones a favor y en contra', // «a favor» in green, «en contra» in red
  // a candidate is never presented as a sure win: the company decides what to follow (Pablo's wording, 27 Nov)
  cap2: 'Usted decide a cuáles dar seguimiento',
}

export const MCP = {
  chapter: 'Pregunte lo que quiera sobre cualquier licitación',
  sub: 'desde Claude, con las citas de Licita',
}

// README "How I know it works"
export const NUMBERS = [
  { value: '85 %', label: 'licitaciones bien clasificadas', note: '45 % antes de revisar cada error' },
  { value: '0', label: 'licitaciones ganables descartadas', note: 'en las 20 de la prueba' },
  { value: '100 %', label: 'de los descartes del modelo, con prueba', note: 'la cláusula y el dato de la empresa, verificados' },
  // README: ~$0.011 per tender, end to end, which is about €0.01 (Pablo: euros, not "1 cént.")
  { value: '~0,01 €', label: 'por licitación analizada', note: 'de principio a fin' },
]
// README caveat: "20 labels ... More go and borderline labels are the next step"
export const NUMBERS_FOOT = 'Medido en 20 licitaciones revisadas a mano · siguiente paso: una muestra mayor'

// v3 (Pablo: "Próximo paso" felt forced): a question to the viewer, then where Licita goes next
// (PLAN, 26 Nov: multi-client is the project's next step, not built yet, so "lo siguiente", not "ya")
// v5 (Pablo: invite to use Licita): an invitation to what Licita does today; the multi-client line went,
// since "use Licita to see which client fits" would invite to a feature that is not built
export const CTA = {
  ask: '¿Su empresa vende al sector público?',
  next: 'Deje que Licita lea los pliegos por usted.',
}

export const END = {
  pill: PUBLIC_URL ?? 'Prototipo funcional con datos reales de PLACSP',
}
