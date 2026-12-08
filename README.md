# Banco CCSE 2027

The 300 official CCSE questions with their correct answers, as a browsable reviewer.
Open `index.html` in a browser - no server, no build step.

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

Needs `pdftotext` (poppler). Run from this folder:

    python3 build/parse.py      # questions -> build/questions_raw.json
    python3 build/solutions.py  # answer key -> build/solutions.json
    python3 build/emit.py       # merged     -> questions.js

`parse.py` validates as it goes: per-tarea counts, no missing or duplicate ids,
option counts (3, or 2 for tarea 2's verdadero/falso).

When the 2028 manual lands, update `PDF` and the page ranges in `build/parse.py`.

## Files

- `index.html` - the reviewer. Filter by tarea, search, hide answers, mark
  "lo sé" / "repasar". Progress is kept in localStorage, per browser.
- `questions.js` - generated. `TAREAS` + `QUESTIONS` as JS globals, not JSON,
  so `index.html` still works when opened directly off the disk (`file://`
  blocks `fetch()` of local files). Don't convert it to JSON.
