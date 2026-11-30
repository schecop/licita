// Run the pinned HyperFrames CLI with the bundled ffmpeg/ffprobe and telemetry off.
// Usage (from video/): node scripts/hf.mjs <command> [args...]   e.g. node scripts/hf.mjs check --json
import { spawnSync } from 'node:child_process'
import { dirname, delimiter, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import ffmpeg from 'ffmpeg-static'
import ffprobe from 'ffprobe-static'

const CLI_VERSION = '0.9.104'
const here = dirname(fileURLToPath(import.meta.url))
const launcher = resolve(here, '../.agents/skills/hyperframes/scripts/plugin-cli.mjs')
const project = resolve(here, '../hyperframes')

// Windows names it `Path`: reuse the existing key, or the child sees two and keeps the old one
const pathKey = Object.keys(process.env).find((k) => k.toUpperCase() === 'PATH') ?? 'PATH'
const env = {
  ...process.env,
  HYPERFRAMES_NO_TELEMETRY: '1',
  // automatic discovery skips binaries under the project tree; explicit paths are the documented way
  HYPERFRAMES_FFMPEG_PATH: ffmpeg,
  HYPERFRAMES_FFPROBE_PATH: ffprobe.path,
  [pathKey]: [dirname(ffmpeg), dirname(ffprobe.path), process.env[pathKey]].join(delimiter),
}
const r = spawnSync(process.execPath, [launcher, '--cli-version', CLI_VERSION, ...process.argv.slice(2)], {
  cwd: project,
  env,
  stdio: 'inherit',
})
process.exit(r.status ?? 1)
