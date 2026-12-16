# Banco CCSE 2027

The 300 official CCSE questions with their correct answers, as a browsable reviewer.
Live at https://ccse-reviewer.pages.dev (Cloudflare Pages, deploys on every push to
`main`). `index.html` also opens straight off the disk - then progress stays in that
browser only.

<p align="center">
  <img src="docs/light.png" width="49%" alt="Banco CCSE 2027 in the light theme: one chip per tarea, the progress bar, the first question cards">
  <img src="docs/dark.png" width="49%" alt="The same page in the dark theme">
</p>

Not affiliated with Instituto Cervantes. An unofficial study aid; see Licence below.

## What's in here

- One HTML file: no framework, no build step, no dependencies. Light and dark themes.
- An API on Cloudflare Pages Functions with one D1 row per person: Google sign-in with
  the ID token verified against Google's published keys, a signed HttpOnly session
  cookie, progress merged across devices.
- A Python pipeline that parses the official PDF with `pdftotext` and validates counts,
  ids and option shapes before anything is emitted.
- English renderings of every question and its correct answer.
- Chuletas: reference cards that gather into one picture what the bank asks a fact
  at a time, with a button through to the questions each one covers. Where the manual
  and the usual published maps disagree, the card follows the manual and says so.
- Simulacro: a mock exam drawn from the questions you have already marked. 25 with
  the real split (10 / 3 / 2 / 3 / 7 by tarea), a clock at the exam's pace (45 minutes
  for 25, so 1 min 48 s a question), answered by clicking an option and scored as a
  percentage against the 60% pass mark. A tarea you have not marked yet comes out
  short rather than borrowed from, so the exam is as wide as what you have studied.
  A miss counts as a fail, like pressing Repasar; a hit changes no mark. The
  "con refuerzo" switch fills half of each tarea from your most-failed questions
  first, for drilling - the score then reads lower than the real exam would.

## Where the data comes from

Source of truth: `Spain/CCSE/CCSE study materials 2027/manual-ccse-2027.pdf`
(Instituto Cervantes, *Manual de preparación de la prueba CCSE 2027*, 104 pp.)

| tarea | questions | ids | manual pages |
|---|---|---|---|
| 1 Gobierno, legislación y participación ciudadana | 120 | 1001-1120 | 18-26 |
| 2 Derechos y deberes fundamentales (V/F) | 36 | 2001-2036 | 33-35 |
| 3 Organización territorial. Geografía | 24 | 3001-3024 | 44-45 |
| 4 Cultura e historia de España | 36 | 4001-4036 | 66-69 |
| 5 Sociedad española | 84 | 5001-5084 | 93-99 |

Answers come from the solucionario, pp. 100-104.

**Erratum in the manual:** the solucionario on p. 100 prints `1125` in the slot that
belongs to `1025`. Corrected in the build. (1025 = b. legislativo, which checks out.)

## Regenerating

Needs `pdftotext` (poppler) and the manual PDF, which is not in the repo. Pass its
path as the first argument, or set `CCSE_PDF`:

    python3 build/parse.py "path/to/manual-ccse-2027.pdf"      # questions -> build/questions_raw.json
    python3 build/solutions.py "path/to/manual-ccse-2027.pdf"  # answer key -> build/solutions.json
    python3 build/emit.py                                       # merged     -> questions.js

`parse.py` validates as it goes: per-tarea counts, no missing or duplicate ids,
option counts (3, or 2 for tarea 2's verdadero/falso). `build/extract.py` lists the
pages that hold questions, for when the page ranges move.

The chuletas are built separately, from their own geometry source:

    python3 build/map.py            # fetches the communities GeoJSON -> extras.js
    python3 build/map.py spain-communities.geojson   # or pass a local copy

`map.py` also refuses to write a card that points at a question which is not in
`questions.js`, or at one another card already claims, and prints what the cards
cover per tarea - the uncovered half being the point of the report. For the maps, it projects the
outlines, drops the islets, simplifies with Douglas-Peucker and
rounds to one decimal, which turns 1.2 MB of GeoJSON into ~30 KB of SVG paths per map.
Both maps draw the same 16 outlines and differ only in their spec: how each community
is filled, what is pinned on it, and where the labels go. Each card's Spanish copy
lives at the top of the same file, next to its label positions, which are hand-placed
- a centroid puts "Galicia" in the sea, and a label has to clear its own capital dot.

When the 2028 manual lands, pass the new PDF and update the page ranges in
`build/parse.py`.

## Files

- `index.html` - the reviewer. Filter by tarea, search, hide answers, mark
  "lo sé" / "repasar". Progress is kept in localStorage and, once signed in with
  Google, in the account too (see below). The simulacro lives here as well: the
  draw and the clock stay in memory for the visit, only the marks you make inside
  it are saved.
- `translations.js` - `EN`, the English rendering of each question and its correct
  answer, shown after "Ver respuesta".
- `functions/api/[[path]].js` - the API behind sign-in and sync (Cloudflare Pages
  Functions). `_routes.json` keeps it to `/api/*` so the static files never invoke it.
- `wrangler.toml` - the Pages config: D1 binding `DB` and the `GOOGLE_CLIENT_ID` var.
- `db/schema.sql` - the one table, `progress`: one row per person, the marks as JSON.
- `questions.js` - generated. `TAREAS` + `QUESTIONS` as JS globals, not JSON,
  so `index.html` still works when opened directly off the disk (`file://`
  blocks `fetch()` of local files). Don't convert it to JSON.
- `extras.js` - generated by `build/map.py`. `CHULETAS`, the reference cards: a map
  as inline SVG, its legend, a table, or both, the notes the map cannot draw, and the ids of
  the questions each one covers. A JS global for the same reason as `questions.js`.
  Four so far: the co-official languages with the four autonomous police forces, the communities and their capitals, the
  organs of the state, and the three levels of the Administración. A card's figure is
  a map where geography is the point and plain HTML boxes where it is not - an SVG
  diagram carries its type at a fixed size and reflows into nothing on a phone. The
  table under the figure is optional; some cards are a figure and its notes.
- `docs/` - the README screenshots.

## Sign-in and sync

Progress lives in localStorage, as before. Signing in with Google ("Continuar con
Google" under the progress bar) also keeps it in a D1 row keyed by Google's stable
user id, so the phone and the laptop show the same marks. The page works unchanged
without signing in.

How it fits together:

- Google's own "Sign in with Google" button, redirect mode: Google posts the ID token
  to `POST /api/session`, which checks the signature against Google's published keys,
  the audience, the issuer and the expiry, then sets a 30-day signed cookie
  (`ccse_session`, HMAC-SHA256 with `SESSION_SECRET`) and sends the browser back to `/`.
- `GET /api/progress` and `PUT /api/progress` read and replace the signed-in person's
  row. Whole-row, last write wins; writes are debounced in the page.
- First sign-in on a device merges what that browser already had: the account wins
  where both have a mark, the browser fills the gaps, and the union goes back up.
  After that the account is the source of truth; the page pulls on load and whenever
  the tab comes back into view, and only redraws the cards if the marks actually
  changed, so revealed answers and option order stay put.

Cloudflare side (account "Em"): Pages project `ccse-reviewer`; D1 database
`ccse-reviewer` (schema in `db/schema.sql`); `SESSION_SECRET` set on the Pages
project as a secret, production and preview. Rotating it signs everyone out and
nothing else.

Google side: an OAuth 2.0 client ID of type Web application in Google Cloud Console,
with authorized JavaScript origins `https://ccse-reviewer.pages.dev` and
`http://localhost:8788`, and authorized redirect URIs
`https://ccse-reviewer.pages.dev/api/session` and `http://localhost:8788/api/session`.
The client id (public) goes in `wrangler.toml` under `[vars]`; there is no client
secret in this flow.

## Local development

    npx wrangler@4 d1 execute ccse-reviewer --local --file db/schema.sql   # once
    npx wrangler@4 pages dev . --port 8788

`.dev.vars` (gitignored) holds a local `SESSION_SECRET` and `GOOGLE_CLIENT_ID`.
Opening `index.html` directly still works; the sign-in row then just says the
progress is kept in this browser.

## Licence

The code is MIT (see `LICENSE`). The question text and the answer key in `questions.js`
are © Instituto Cervantes, from the public *Manual de preparación de la prueba CCSE
2027*, reproduced here for study; they are not covered by the MIT licence. The English
renderings in `translations.js` are derived from that text and carry the same caveat.
The map geometry in `extras.js` is derived from Code for America's "Click That 'Hood"
(`spain-communities.geojson`), which is MIT.
This project is not affiliated with or endorsed by Instituto Cervantes.
