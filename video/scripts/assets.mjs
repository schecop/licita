// Copy the captures the video uses into remotion/public (gitignored), so a render starts from
// `npm run capture` output and nothing else. Music is optional (script.ts MUSIC).
import { copyFileSync, existsSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const video = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const pub = resolve(video, 'remotion/public')
mkdirSync(pub, { recursive: true })

const files = {
  'captures/discard.png': 'discard.png',
  'captures/discard-cited.png': 'discard-cited.png',
  'captures/fit.png': 'fit.png',
  'captures/stage-0.png': 'stage-0.png',
  'captures/stage-1.png': 'stage-1.png',
  'captures/stage-2.png': 'stage-2.png',
  'captures/stage-3.png': 'stage-3.png',
  'captures/clips/search.webm': 'search.webm',
  'assets/deliberate-thought.mp3': 'deliberate-thought.mp3',
  'assets/funkorama.mp3': 'funkorama.mp3',
  'assets/groove-grove.mp3': 'groove-grove.mp3',
}
let missing = 0
for (const [from, to] of Object.entries(files)) {
  const src = resolve(video, from)
  if (!existsSync(src)) {
    console.error(
      to.endsWith('.mp3')
        ? `missing ${from}: download it from incompetech.com (see assets/LICENSE-music.txt)`
        : `missing ${from}: run \`npm run capture\` in video/ first`,
    )
    missing++
    continue
  }
  copyFileSync(src, resolve(pub, to))
}
process.exit(missing ? 1 : 0)
