# ADR-0010: The demo video is generated from code with Remotion

- **Date:** 2026-11-27
- **Status:** accepted

## Context
The project needs a 2-minute demo video. Decided on 22 Nov: Claude Code generates it from code, with no manual screen recording; real UI comes from automated captures (`video/capture/capture.ts`, Playwright on the real front, demo data); the video code lives in `video/`, with nothing in `src/` or `web/`. Two tools were candidates, so we ran a bake-off: the same ~20 s scene («Descartada con prueba»: title, the browser window with the real captures, a push into the decision's quote, the citation opening the technical pliego, the camera on the highlighted line, the verdict), with the same captures, timings and eases, in both.

## Decision
**Remotion 4.0.547** (React/TSX) renders the video: `video/remotion/`, one scene per file, every text and number in `src/script.ts` with its source, and the MCP scene read from the real tool outputs in `video/capture/mcp_transcript.json`. Pablo watched both renders side by side and saw no difference; the choice is mine, made on the process.

| | HyperFrames 0.9.104 | Remotion 4.0.547 |
|---|---|---|
| Output | the same: frames at 0, 5.5, 11, 16.7 s match | the same |
| Render, 20 s at 1080p30 | 36 s | 39 s warm (113 s cold: Chrome download) |
| Fix rounds | 1 from its own check + 1 visual (soft captures under zoom: now 2x, shared) | 0, but written second, from the already-solved design: not a fair count |
| Tool friction | 3: no ffprobe; Windows `Path` key; it refuses an ffmpeg under the project tree (fix: `HYPERFRAMES_FFMPEG_PATH` / `_FFPROBE_PATH`) | none |
| Built-in review | `check` + `snapshot`: caught 5 real issues (empty first frame, contrast, 15 px text, two dead stretches) | none; frames extracted with ffmpeg |
| Authoring | HTML + GSAP | React/TSX, the stack of `web/`; typed data into scenes |
| Extras | usage telemetry (turned off with `HYPERFRAMES_NO_TELEMETRY=1`), third-party skills with full agent permissions, desktop app and cloud prompts | plain pinned npm deps |
| Licence | Apache 2.0 | free for individuals and companies of up to 3 people |

## Alternatives considered
- **HyperFrames:** same picture, and its `check` is the best part (an agent sees layout, contrast and motion faults without watching). Not chosen for the friction above and because the full video is data-driven (transcript, numbers), which TSX with types does more simply. Its checklist is kept as a manual review list: a first frame with content, reading text ≥ 28 px, contrast, nothing still for over 3 s. The bake-off scene stays in `video/hyperframes/` (re-run: `npx skills add heygen-com/hyperframes`, then `node scripts/hf.mjs render`).
- **A screen recording:** ruled out on 22 Nov (not reproducible, not editable as code).

## Consequences
- The video re-renders from scratch with `npm run capture` (front and API running) and `cd remotion && npm run render` (~3 min, $0). Any text, or a public URL if the app is ever deployed (cut, ADR-0011), is one line in `script.ts`.
- v2 after a cold review by a context-free agent playing a customer and an investor (hook 5, clarity 6, CTA 2 of 10): the funnel as a big graphic, a hook with a stake, plain-language MCP chips, no red ✕, verdict kept zoomed on the proof, shorter holds; 81 s → 70 s. Not applied, for lack of a measured number: "hours saved".
- Captures run on the installed Chrome: Playwright's bundled Chromium 131 crashed the tender page (`FAILURES.md`, 27 Nov).
- Pacing (Pablo, 27 Nov, after the bake-off: "mucha pausa entre el texto y el movimiento"): captions now arrive during camera moves and hold ~0.5 s + 0.3 s a word; the discard scene went from 20 s to 11.2 s.
- Rodalies Radar can start from this folder: the scene helpers (`lib.tsx`), the script file and the capture script.
