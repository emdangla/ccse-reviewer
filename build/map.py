# Builds the Spain map used by the "Lenguas cooficiales" chuleta into extras.js.
#
# Geometry: Code for America, "Click That 'Hood" (MIT), spain-communities.geojson
#   https://github.com/codeforgermany/click_that_hood  -> public/data/spain-communities.geojson
# The 1.2 MB source is not in the repo. Pass its path, or let the script fetch it.
#
# What it does: projects lon/lat, throws away islets, simplifies the outlines
# (Douglas-Peucker) and rounds to one decimal, so 19 communities land in ~20 KB
# of path data instead of 1.2 MB. The Canaries are drawn separately, in an inset.

import json, math, os, sys, urllib.request
from pathlib import Path

BUILD = Path(__file__).resolve().parent
URL = ("https://raw.githubusercontent.com/codeforgermany/click_that_hood"
       "/main/public/data/spain-communities.geojson")

# ---- the chuleta's own copy, Spanish first. Edit here, not in extras.js ----

GRUPO = {               # community -> language group (anything missing is castellano only)
    "Galicia":    "gal",
    "Pais Vasco": "eus",
    "Navarra":    "nav",
    "Cataluña":   "cat",
    "Baleares":   "cat",
    "Valencia":   "val",
}

CANARIAS = "Canarias"   # drawn in its own inset box, far off the peninsula

# The card's own words. Everything here follows the manual's p. 9, which lists:
# Galicia (gallego), Navarra y Pais Vasco (vasco o euskera), Cataluna (catalan y
# aranes), Islas Baleares (catalan), Comunidad Valenciana (catalan o valenciano).
CHULETA = {
    "id": "lenguas",
    "titulo": "Lenguas cooficiales",
    "pagina": 9,
    "entrada": "El castellano, o español, es la lengua oficial de todo el Estado. "
               "Las demás lenguas españolas son también oficiales en las comunidades "
               "autónomas donde se usan, de acuerdo con sus respectivos estatutos.",
    "en": "Castilian, or Spanish, is the official language of the whole state. The other "
          "Spanish languages are also official in the autonomous communities that use them, "
          "as their Statutes of Autonomy provide: Galician in Galicia, Basque in the Basque "
          "Country and Navarre, Catalan in Catalonia and the Balearic Islands, Catalan or "
          "Valencian in the Valencian Community, and Aranese in Catalonia.",
    "leyenda": [
        ("cas",  "Solo castellano",      "Y también Canarias, Ceuta y Melilla"),
        ("gal",  "Gallego",              "Galicia"),
        ("eus",  "Vasco o euskera",      "País Vasco"),
        ("nav",  "Vasco o euskera",      "Navarra, la parte rayada"),
        ("cat",  "Catalán",              "Cataluña e Islas Baleares"),
        ("val",  "Catalán o valenciano", "Comunidad Valenciana"),
        ("aran", "Aranés",               "Cataluña, en el Valle de Arán"),
    ],
    "notas": [
        "La Constitución da a todos los españoles el derecho de usar el castellano y el "
        "deber de conocerlo.",
        "El manual nombra a Navarra junto al País Vasco, sin más. Por ley foral el euskera "
        "solo es cooficial en la zona vascófona del norte, que aquí va rayada; para el "
        "examen basta con Navarra = euskera.",
        "Si preguntan dónde se habla aranés, la respuesta del examen es Cataluña, no el "
        "Valle de Arán.",
        "La enseñanza de las lenguas cooficiales es competencia de cada comunidad autónoma.",
    ],
    "preguntas": [1006, 1032, 1033, 1034, 1036, 1059, 1110],
}

# ---- geometry ----------------------------------------------------------

LAT0 = 40.0                      # Spain's middle latitude: the parallel we keep true
MIN_AREA = 0.004                 # deg^2; below this it is an islet, not a place (Formentera survives)
EPS = 0.9                        # Douglas-Peucker tolerance, in output units

def project(lon, lat):
    return lon * math.cos(math.radians(LAT0)), -lat

def ring_area(ring):
    a = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2

def simplify(pts, eps):
    """Douglas-Peucker, iterative, so a 9000-point coastline cannot blow the stack."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        x1, y1 = pts[i]; x2, y2 = pts[j]
        dx, dy = x2 - x1, y2 - y1
        n = math.hypot(dx, dy)
        far, best = -1, 0.0
        for k in range(i + 1, j):
            x, y = pts[k]
            d = (abs(dy * x - dx * y + x2 * y1 - y2 * x1) / n) if n else math.hypot(x - x1, y - y1)
            if d > best:
                best, far = d, k
        if best > eps:
            keep[far] = True
            stack.append((i, far)); stack.append((far, j))
    return [p for p, k in zip(pts, keep) if k]

def rings_of(feature, min_area):
    """Outer rings worth drawing, biggest first. Holes are dropped: at this scale
       the only ones are reservoirs, and a hole reads as a mistake."""
    out = []
    for poly in feature["geometry"]["coordinates"]:
        ring = poly[0]
        if ring_area(ring) >= min_area:
            out.append(ring)
    out.sort(key=ring_area, reverse=True)
    return out

def fit(features, min_area, box):
    """Projected bbox of these features scaled into box=(x, y, w, h), aspect kept."""
    xs, ys = [], []
    for f in features:
        for ring in rings_of(f, min_area):
            for lon, lat in ring:
                x, y = project(lon, lat)
                xs.append(x); ys.append(y)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    bx, by, bw, bh = box
    s = min(bw / (x1 - x0), bh / (y1 - y0))
    ox = bx + (bw - (x1 - x0) * s) / 2 - x0 * s
    oy = by + (bh - (y1 - y0) * s) / 2 - y0 * s
    return lambda lon, lat: (lambda p: (p[0] * s + ox, p[1] * s + oy))(project(lon, lat))

def path_of(feature, place, min_area, eps):
    d = []
    for ring in rings_of(feature, min_area):
        pts = simplify([place(lon, lat) for lon, lat in ring], eps)
        if len(pts) < 3:
            continue
        d.append("M" + "L".join("%.1f %.1f" % p for p in pts) + "Z")
    return "".join(d)

def centroid(feature, place, min_area):
    """Centre of the biggest ring, as a starting point for a label."""
    ring = rings_of(feature, min_area)[0]
    pts = [place(lon, lat) for lon, lat in ring]
    a = cx = cy = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % len(pts)]
        f = x1 * y2 - x2 * y1
        a += f; cx += (x1 + x2) * f; cy += (y1 + y2) * f
    a *= 0.5
    return (cx / (6 * a), cy / (6 * a)) if a else pts[0]

# ---- the drawing -------------------------------------------------------

VB_W, VB_H = 720, 620
MAP_BOX    = (15, 95, 690, 510)     # the peninsula sits below a band kept free for callouts
INSET_BOX  = (24, 518, 134, 52)     # the Canaries, on a panel over the empty southwest Atlantic

# name -> (label lines, x, y, text-anchor, leader segment or None). Hand-placed: a
# centroid puts "Galicia" in the sea and "Navarra" on top of its neighbour, and a
# leader has to leave from the side of the label, not from under its own second line.
ETIQUETAS = [
    ("Galicia",    ["Galicia", "gallego"],                      78, 150, "middle", None),
    ("Pais Vasco", ["País Vasco", "vasco o euskera"],          250,  40, "middle", (250, 48, 352, 113)),
    ("Navarra",    ["Navarra", "vasco o euskera"],             452,  30, "middle", (452, 38, 401, 135)),
    ("Cataluña",   ["Cataluña", "catalán y aranés"],           596, 214, "middle", None),
    ("Baleares",   ["Baleares", "catalán"],                    640, 316, "middle", None),
    ("Valencia",   ["C. Valenciana", "catalán o valenciano"],  608, 466, "middle", (527, 470, 497, 452)),
]
ARAN = (0.78, 42.72, ["Val d'Aran", "aranés"], 636, 44)   # lon, lat, lines, label x, y

def svg(F):
    main = [n for n in F if n not in (CANARIAS, "Ceuta", "Melilla")]
    place = fit([F[n] for n in main], MIN_AREA, MAP_BOX)
    o = ['<svg class="mapa" viewBox="0 0 %d %d" role="img" aria-labelledby="mapa-t mapa-d">' % (VB_W, VB_H),
         '<title id="mapa-t">Mapa de las lenguas cooficiales de España</title>',
         '<desc id="mapa-d">El castellano es oficial en toda España. Ademas son cooficiales: '
         'el gallego en Galicia, el euskera en el Pais Vasco y en la zona vascofona del norte de '
         'Navarra, el catalan en Cataluna y Baleares, el valenciano en la Comunidad Valenciana y '
         'el aranes en el Valle de Aran (Cataluna).</desc>',
         '<defs><pattern id="vasco" width="9" height="9" patternUnits="userSpaceOnUse" '
         'patternTransform="rotate(45)"><rect width="9" height="9" class="f-nav-bg"/>'
         '<line x1="0" y1="0" x2="0" y2="9" class="f-nav-raya"/></pattern></defs>',
         '<g class="tierra">']
    for n in sorted(main):
        o.append('<path class="r %s" d="%s"/>' % (GRUPO.get(n, "cas"), path_of(F[n], place, MIN_AREA, EPS)))
    o.append('</g>')

    # the Canaries: too far out to draw in place, so an inset says where they are not
    ip = fit([F[CANARIAS]], MIN_AREA, INSET_BOX)
    ix, iy, iw, ih = INSET_BOX
    o += ['<g class="inset">',
          '<rect x="%d" y="%d" width="%d" height="%d" rx="8"/>' % (ix - 10, iy - 26, iw + 20, ih + 36),
          '<path class="r cas" d="%s"/>' % path_of(F[CANARIAS], ip, MIN_AREA, 0.6),
          '<text class="inset-t" x="%d" y="%d">Canarias</text>' % (ix + iw / 2, iy - 10),
          '</g>']

    # Val d'Aran: a comarca, far too small to fill, so it is pinned instead
    ax, ay = place(ARAN[0], ARAN[1])
    o.append('<g class="aran"><circle cx="%.1f" cy="%.1f" r="7"/>'
             '<line x1="%.1f" y1="%.1f" x2="%d" y2="%d"/></g>'
             % (ax, ay, ax, ay - 7, ARAN[3], ARAN[4] + 10))

    o.append('<g class="etiquetas">')
    for name, lines, x, y, anchor, leader in ETIQUETAS:
        if leader:
            o.append('<line class="guia" x1="%d" y1="%d" x2="%d" y2="%d"/>' % leader)
        o.append(txt(lines, x, y, anchor))
    o.append(txt(ARAN[2], ARAN[3], ARAN[4], "middle"))
    o.append('</g></svg>')
    return "".join(o)

def txt(lines, x, y, anchor):
    head = '<text class="et" x="%d" y="%d" text-anchor="%s">' % (x, y, anchor)
    head += '<tspan class="et-n">%s</tspan>' % lines[0]
    for i, l in enumerate(lines[1:]):
        head += '<tspan class="et-l" x="%d" dy="%d">%s</tspan>' % (x, 15 if i == 0 else 13, l)
    return head + "</text>"

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SPAIN_GEOJSON", "")
    if Path(src).is_file():
        raw = open(src, "rb").read()
    else:
        print("fetching %s" % URL, file=sys.stderr)
        raw = urllib.request.urlopen(URL, timeout=60).read()
    F = {f["properties"]["name"]: f for f in json.loads(raw)["features"]}
    missing = [n for n in list(GRUPO) + [CANARIAS] if n not in F]
    if missing:
        sys.exit("not in the source data: %s" % ", ".join(missing))

    ficha = dict(CHULETA)
    ficha["svg"] = svg(F)
    ficha["leyenda"] = [{"clase": c, "lengua": l, "donde": d} for c, l, d in CHULETA["leyenda"]]

    out = ("// CCSE 2027 - chuletas: lo que el banco pregunta suelto, en una ficha.\n"
           "// Fuente del contenido: Instituto Cervantes, 'Manual de preparacion de la prueba\n"
           "//   CCSE 2027', p. %d. Las preguntas que cubre van en 'preguntas'.\n"
           "// Geometria del mapa: Code for America, \"Click That 'Hood\" (MIT),\n"
           "//   spain-communities.geojson, simplificada. Ceuta y Melilla no se dibujan:\n"
           "//   a esta escala no llegan a un pixel. Van dichas en la leyenda.\n"
           "// Generado por build/map.py - no editar a mano.\n\n"
           "const CHULETAS = " % CHULETA["pagina"])
    out += json.dumps([ficha], ensure_ascii=False, indent=1) + ";\n"
    (BUILD.parent / "extras.js").write_text(out)
    print("extras.js: 1 chuleta, %.1f KB (mapa %.1f KB)"
          % (len(out) / 1024, len(ficha["svg"]) / 1024), file=sys.stderr)

if __name__ == "__main__":
    main()
