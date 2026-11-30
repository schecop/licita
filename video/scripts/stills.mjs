// One still per beat of the Licita composition, tiled into one sheet, to review without a full render.
// Usage (from video/remotion): npm run stills -- [t1 t2 ...]   (seconds; defaults to one per beat)
import { spawnSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import ffmpeg from 'ffmpeg-static'

const times = process.argv.slice(2).map(Number)
const T = times.length ? times : [1.2, 6, 9.5, 14, 18.5, 23, 26, 31, 36, 41, 48, 55, 61, 70, 76, 82]
mkdirSync('../out/stills', { recursive: true })
for (const [i, t] of T.entries()) {
  const frame = Math.round(t * 30)
  const r = spawnSync('npx', ['remotion', 'still', 'src/index.ts', 'Licita', `../out/stills/s${String(i).padStart(2, '0')}.png`, `--frame=${frame}`, '--scale=0.5', '--log=error'], {
    stdio: 'inherit',
    shell: true,
  })
  if (r.status) process.exit(r.status)
}
const cols = 4
const r = spawnSync(
  ffmpeg,
  ['-hide_banner', '-loglevel', 'error', '-y', '-i', '../out/stills/s%02d.png', '-vf', `tile=${cols}x${Math.ceil(T.length / cols)}:padding=6`, '-frames:v', '1', '../out/stills/sheet.png'],
  { stdio: 'inherit' },
)
console.log('../out/stills/sheet.png', T.join(', '))
process.exit(r.status ?? 1)
