# Style: what the reference teaches, translated to Licita

Reference: Reforma Digital MCPs launch (x.com/disamdev, 21 Nov 2026), local copy `ref/reference.mp4` (gitignored), contact sheets in `ref/sheets/`. 86 s, 30 fps, with music.

## The reference, second by second

| s | Beat | How it is shown |
|---|---|---|
| 0-4 | Cold open: context everyone knows (a viral "Renfe CLI" post) | the post itself, slow push-in |
| 4-8 | The question that opens the story: grey bubble «¿cómo hago que mi agente lo tenga siempre…?», red answer bubble «con el MCP de Reforma Digital» | each bubble arrives through blur, one idea at a time |
| 8-11 | Title card: «Introducing» / **Reforma Digital** + accent word **MCPs** in brand red / one-line subtitle | large centred type, blur transition |
| 12-17 | A phone appears and the camera zooms into the app | camera move, no cut |
| 18-62 | One story in a chat: four requests, each answered through a **tool chip** (brand icon · server name · `tool_name` in mono · check) and a rich card (options, a list of trains, petrol stations, a seat chart) | chips show first "Consultando…" with a spinner, then the check; the camera follows the newest message |
| 63-69 | **The limit as a CTA**: chip «Aún no hay MCP de cita previa ✕» → «¿quieres que cree uno?» → a pull request card | the same chat grammar, with a failure chip |
| 70-79 | The catalogue and where it works (Claude, ChatGPT, Cursor…) | cards drifting up, blurred edges |
| 80-85 | End card: logo + URL in mono + pill «Link en el hilo» on a red→orange gradient | static, 5 s |

## Rules taken from it
- **One idea per screen**, 3-6 s each; nothing is read twice.
- **Blur is the transition**: elements arrive and leave through a gaussian blur (~12-20 px) plus opacity, never a hard cut, never a slide.
- **Big type**: chat text ≈ 4.5 % of the frame height; title ≈ 9 %. Works muted.
- **Tool chips are the protagonist**: white pill, thin tinted border, icon, bold server name, mono tool name in grey, round check in the accent colour. A spinner state before the check.
- **Light background with a warm glow** at the bottom edge (radial, orange→yellow, heavily blurred) and a soft accent-coloured blur behind the title.
- **The camera moves, the UI doesn't jump**: slow push-ins and follow scrolls on real UI.
- **The ending is the only saturated frame**: full brand gradient, logo, URL in mono.

## Licita's translation (16:9, 1920×1080, Spanish)
- **Palette** (from `web/src/index.css`): ink `#0d1526` (brand), accent `#2e4fd6` (primary), seal green `#10a37f` (the check in the logo, «Encaja»), danger `#c2410c` (descartada), muted `#5a6577`, surface `#f6f7f9`.
- **Glow**: blue→green instead of orange→yellow (`#2e4fd6` → `#10a37f`, 25 % opacity, blur 120 px), so the frame reads as Licita, not as Reforma Digital.
- **Type**: Inter (the app's font) 600 for titles, 500 for text; JetBrains Mono for tool names, URLs, page refs.
- **Title card**: «Licita» in ink + accent word «con prueba» in blue; subtitle «las licitaciones que su empresa puede ganar, con la cláusula que lo demuestra».
- **Real UI, not a phone**: the product is a desktop web app, so captures go inside a browser frame (rounded window, thin chrome), and the camera pushes into the part that matters (the quote, the highlighted PDF line). The MCP scene uses the chat grammar of the reference (bubbles + chips), since that is how a consultant meets it.
- **Chips**: «Licita · `list_tenders` ✓», «Licita · `get_tender` ✓», «Licita · `search_pliego` ✓» with the Licita mark as the icon; spinner «Consultando Licita…» first.
- **The limit as a CTA**: a ✕ chip «Hoy, una empresa» → «Lo siguiente: ¿cuál de sus clientes encaja?».
- **End card**: ink→blue gradient, logo, `github.com/schecop/licita` in mono, pill «URL pública: próximamente» (one constant).
- **Not copied**: their emoji, red, phone frame, cold-open meme, iMessage look. The structure and the grammar are what we borrow.
