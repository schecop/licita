// Extract frames from a video with the bundled ffmpeg (no system install).
// Usage: npm run frames -- <input.mp4> <out_dir> [fps=1]
import { spawnSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import ffmpeg from 'ffmpeg-static'

const [input, outDir, fps = '1'] = process.argv.slice(2)
if (!input || !outDir) {
  console.error('usage: npm run frames -- <input.mp4> <out_dir> [fps]')
  process.exit(2)
}
mkdirSync(outDir, { recursive: true })
const r = spawnSync(
  ffmpeg,
  ['-hide_banner', '-loglevel', 'error', '-i', input, '-vf', `fps=${fps},scale=960:-2`, `${outDir}/f_%03d.png`],
  { stdio: 'inherit' },
)
process.exit(r.status ?? 1)
