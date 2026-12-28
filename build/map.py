# Builds the chuletas - the reference cards in extras.js - and the Spain maps
# two of them carry.
#
# Geometry: Code for America, "Click That 'Hood" (MIT), spain-communities.geojson
#   spain-provinces.geojson and africa.geojson (the coast Ceuta and Melilla sit on),
#   https://github.com/codeforgermany/click_that_hood -> public/data/. Rivers: Natural
#   Earth 10m rivers + lake centerlines and its Europe supplement (public domain).
#   None of the sources is in the repo. Pass their paths in that order (communities,
#   provinces, africa, rivers, rivers-europe), or let the script fetch them.
#
# What it does: projects lon/lat, throws away islets, simplifies the outlines
# (Douglas-Peucker) and rounds to one decimal, so 19 communities land in ~20 KB
# of path data instead of 1.2 MB. The Canaries are drawn separately, in an inset.
#
# Every fact here comes from the manual. Where the manual and the usual published
# maps disagree, the manual wins - that is what the exam marks against.

import json, math, os, re, sys, urllib.request
from pathlib import Path

BUILD = Path(__file__).resolve().parent
URL = ("https://raw.githubusercontent.com/codeforgermany/click_that_hood"
       "/main/public/data/spain-communities.geojson")
URL_PROV = URL.replace("communities", "provinces")
URL_AFRICA = URL.replace("spain-communities", "africa")   # for the coast Ceuta and Melilla sit on
# Rivers: Natural Earth 10m (public domain), the world centerlines plus the Europe
# supplement, which is where the Júcar lives. Named segments, one or more per river.
URL_RIOS = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
            "ne_10m_rivers_lake_centerlines.geojson")
URL_RIOS_EU = URL_RIOS.replace("rivers_lake_centerlines", "rivers_europe")
ESPANA = (-9.5, 35.9, 4.5, 43.9)   # lon/lat box: a river segment outside it is a namesake elsewhere

CANARIAS = "Canarias"           # drawn in its own inset box, far off the peninsula
APARTE = (CANARIAS, "Ceuta", "Melilla")   # not in the main map's frame
# the two ciudades autonomas: 19 and 12 km2, under a pixel here, so each is a disc
CIUDADES = [(-5.3213, 35.8894, "Ceuta"), (-2.9380, 35.2923, "Melilla")]
# the national parks the bank asks about, with where each name goes: lon, lat,
# name, label x, y, anchor. Two are in the Pyrenees, 50 units apart
PARQUES = [(-0.03, 42.64, "Ordesa",       474, 176, "end"),
           ( 0.95, 42.58, "Aigüestortes", 541, 180, "start"),
           (-5.98, 39.84, "Monfragüe",    195, 358, "start")]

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

def clip_rect(pts, x0, y0, x1, y1):
    """The part of a polygon inside a rectangle (Sutherland-Hodgman), so a
       neighbouring country drawn for context only costs the points in frame."""
    def clip(pts, inside, cross):
        out = []
        for i in range(len(pts)):
            cur, prev = pts[i], pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        return out
    def at_x(p, q, x):
        t = (x - p[0]) / (q[0] - p[0]); return (x, p[1] + t * (q[1] - p[1]))
    def at_y(p, q, y):
        t = (y - p[1]) / (q[1] - p[1]); return (p[0] + t * (q[0] - p[0]), y)
    for inside, cross in ((lambda p: p[0] >= x0, lambda p, q: at_x(p, q, x0)),
                          (lambda p: p[0] <= x1, lambda p, q: at_x(p, q, x1)),
                          (lambda p: p[1] >= y0, lambda p, q: at_y(p, q, y0)),
                          (lambda p: p[1] <= y1, lambda p, q: at_y(p, q, y1))):
        pts = clip(pts, inside, cross)
        if not pts:
            break
    return pts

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

# ---- the cards' own copy, Spanish first. Edit here, not in extras.js ----

PATRON_VASCO = ('<defs><pattern id="vasco" width="9" height="9" patternUnits="userSpaceOnUse" '
                'patternTransform="rotate(45)"><rect width="9" height="9" class="f-nav-bg"/>'
                '<line x1="0" y1="0" x2="0" y2="9" class="f-nav-raya"/></pattern></defs>')
# a thin hatch, for a province drawn over its community's tint
PATRON_PROV = ('<defs><pattern id="rayas" width="6" height="6" patternUnits="userSpaceOnUse" '
               'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="f-prov"/>'
               '</pattern></defs>')

# Manual p. 9 for the languages, pp. 10-11 for the police. The four autonomous
# forces go on the map, in the colour of the "pol" swatch, because they are the
# ones with a territory; the national and local bodies have none to colour, so
# they go in the table under the key, with what each one does.
LENGUAS = {
    "id": "lenguas",
    "titulo": "Lenguas cooficiales y policías autonómicas",
    "pagina": "9-11",
    "entrada": "El castellano, o español, es la lengua oficial de todo el Estado. "
               "Las demás lenguas españolas son también oficiales en las comunidades "
               "autónomas donde se usan, de acuerdo con sus respectivos estatutos. "
               "Cuatro comunidades tienen además su propia policía autonómica: País "
               "Vasco, Cataluña, Navarra y Canarias.",
    "en": "Castilian, or Spanish, is the official language of the whole state. The other "
          "Spanish languages are also official in the autonomous communities that use them, "
          "as their Statutes of Autonomy provide: Galician in Galicia, Basque in the Basque "
          "Country and Navarre, Catalan in Catalonia and the Balearic Islands, Catalan or "
          "Valencian in the Valencian Community, and Aranese in Catalonia. Four communities "
          "also have a police force of their own: the Ertzaintza in the Basque Country, the "
          "Mossos d'Esquadra in Catalonia, the Policía Foral in Navarre and the Policía "
          "Canaria in the Canaries. Nationwide, the Policía Nacional issues the DNI and the "
          "passport, handles immigration paperwork and checks passports at the borders, while "
          "the Guardia Civil watches the roads, ports, airports, borders and coasts. The "
          "Policía Local directs traffic in towns and cities.",
    "leyenda": [
        ("cas",  "Solo castellano",      "Y también Canarias, Ceuta y Melilla"),
        ("gal",  "Gallego",              "Galicia"),
        ("eus",  "Vasco o euskera",      "País Vasco"),
        ("nav",  "Vasco o euskera",      "Navarra, la parte rayada"),
        ("cat",  "Catalán",              "Cataluña e Islas Baleares"),
        ("val",  "Catalán o valenciano", "Comunidad Valenciana"),
        ("aran", "Aranés",               "Cataluña, en el Valle de Arán"),
        ("pol",  "Policía autonómica",   "País Vasco, Cataluña, Navarra y Canarias"),
    ],
    "tabla": [
        ("Policía Nacional (Cuerpo Nacional de Policía)",
         "Ámbito nacional, en toda España. Expide el DNI y el pasaporte, lleva la "
         "extranjería (documentos, autorizaciones, permisos de residencia y trabajo) y "
         "controla la entrada y salida del territorio nacional: el control de pasaportes "
         "en las fronteras"),
        ("Guardia Civil",
         "Ámbito nacional, en toda España. Vigila el tráfico en las carreteras (vías "
         "interurbanas) y en los puertos, aeropuertos, fronteras y costas"),
        ("Policías autonómicas",
         "Ertzaintza en el País Vasco, Mossos d'Esquadra en Cataluña, Policía Foral de "
         "Navarra y Cuerpo General de la Policía de Canarias"),
        ("Policía local",
         "Ámbito local, en pueblos y ciudades. Regula el tráfico urbano, protege las "
         "instituciones y autoridades locales y presta auxilio en caso de accidente"),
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
        "La Policía Nacional y la Guardia Civil son las Fuerzas y Cuerpos de Seguridad del "
        "Estado y su mando superior es el ministro del Interior. El reparto que más se "
        "confunde: los puertos, aeropuertos, fronteras y costas los vigila la Guardia "
        "Civil; el control de pasaportes en esas fronteras lo hace la Policía Nacional.",
        "Las Fuerzas Armadas (Ejército de Tierra, Ejército del Aire y Armada) no son "
        "policía: defienden la independencia y la integridad territorial de España. Su "
        "máxima autoridad es el rey y las dirige el Ministerio de Defensa.",
    ],
    "preguntas": [1006, 1007, 1008, 1032, 1033, 1034, 1036, 1040, 1059, 1075, 1077, 1078,
                  1080, 1081, 1083, 1086, 1110],
    "mapa": {
        "id": "mapa-lenguas",
        "titulo": "Mapa de las lenguas cooficiales y las policías autonómicas de España",
        "desc": "El castellano es oficial en toda Espana. Ademas son cooficiales: el gallego "
                "en Galicia, el euskera en el Pais Vasco y en la zona vascofona del norte de "
                "Navarra, el catalan en Cataluna y Baleares, el valenciano en la Comunidad "
                "Valenciana y el aranes en el Valle de Aran (Cataluna). Cuatro comunidades "
                "tienen policia autonomica propia: Ertzaintza en el Pais Vasco, Mossos "
                "d'Esquadra en Cataluna, Policia Foral en Navarra y Policia Canaria en Canarias.",
        "defs": PATRON_VASCO,
        "defecto": "cas",
        "grupo": {"Galicia": "gal", "Pais Vasco": "eus", "Navarra": "nav",
                  "Cataluña": "cat", "Baleares": "cat", "Valencia": "val"},
        # a comarca, far too small to fill, so it is pinned instead
        "pins": [(0.78, 42.72, "aran", 7, (636, 54))],
        # a third line, in the police colour, where the community has its own force
        "etiquetas": [
            ("Galicia",    ["Galicia", "gallego"],                                    78, 150, "middle", None),
            ("Pais Vasco", ["País Vasco", "vasco o euskera", ("Ertzaintza", "et-p")], 250,  36, "middle", (250, 76, 352, 113)),
            ("Navarra",    ["Navarra", "vasco o euskera", ("Policía Foral", "et-p")], 452,  30, "middle", (452, 70, 401, 135)),
            ("Cataluña",   ["Cataluña", "catalán y aranés", ("Mossos d'Esquadra", "et-p")], 596, 214, "middle", None),
            ("Baleares",   ["Baleares", "catalán"],                                  640, 316, "middle", None),
            ("Valencia",   ["C. Valenciana", "catalán o valenciano"],                608, 466, "middle", (527, 470, 497, 452)),
            ("Val d'Aran", ["Val d'Aran", "aranés"],                                 636,  44, "middle", None),
            # the Canaries sit in the inset, so their force is named under it
            ("Canarias",   [("Policía Canaria", "et-p")],                             91, 601, "middle", None),
        ],
    },
}

# Tabla 4 of the manual, pp. 41-43, verbatim on the four cases that trip people:
# Canarias shares its capitality, Castilla y Leon and the Pais Vasco have none
# declared, and the Galicia cell is simply blank - only question 3007 fills it.
CAPITALES = [
    ("Andalucía",                "Sevilla"),
    ("Aragón",                   "Zaragoza"),
    ("Principado de Asturias",   "Oviedo"),
    ("Islas Baleares",           "Palma"),
    ("Canarias",                 "Capitalidad compartida: Las Palmas de Gran Canaria y Santa Cruz de Tenerife"),
    ("Cantabria",                "Santander"),
    ("Castilla-La Mancha",       "Toledo"),
    ("Castilla y León",          "No hay capital oficial; la sede está en Valladolid"),
    ("Cataluña",                 "Barcelona"),
    ("Comunidad de Madrid",      "Madrid"),
    ("Comunidad Foral de Navarra", "Pamplona"),
    ("Comunidad Valenciana",     "Valencia"),
    ("Extremadura",              "Mérida"),
    ("Galicia",                  "Santiago de Compostela"),
    ("La Rioja",                 "Logroño"),
    ("País Vasco",               "No declarada; la sede está en Vitoria-Gasteiz"),
    ("Región de Murcia",         "Murcia"),
]

# lon, lat of each capital, for the pins on the map. "sede" draws the hollow pin:
# a seat of government the manual does not call a capital.
SEDES = [(-5.9845, 37.3891, "capital"),   # Sevilla
         (-0.8891, 41.6488, "capital"),   # Zaragoza
         (-5.8448, 43.3619, "capital"),   # Oviedo
         (2.6502, 39.5696, "capital"),    # Palma
         (-3.8099, 43.4623, "capital"),   # Santander
         (-4.0273, 39.8628, "capital"),   # Toledo
         (-4.7245, 41.6523, "sede"),      # Valladolid
         (2.1734, 41.3851, "capital"),    # Barcelona
         (-3.7038, 40.4168, "capital"),   # Madrid
         (-1.6432, 42.8125, "capital"),   # Pamplona
         (-0.3763, 39.4699, "capital"),   # Valencia
         (-6.3437, 38.9165, "capital"),   # Mérida
         (-8.5448, 42.8782, "capital"),   # Santiago de Compostela
         (-2.4450, 42.4650, "capital"),   # Logroño
         (-2.6730, 42.8467, "sede"),      # Vitoria-Gasteiz
         (-1.1307, 37.9922, "capital")]   # Murcia
SEDES_CANARIAS = [(-15.4134, 28.1235, "capital"),   # Las Palmas de Gran Canaria
                  (-16.2546, 28.4636, "capital")]   # Santa Cruz de Tenerife
# a city the bank asks about for what is in it, not as a capital: the same pin in
# its own colour, so it cannot be read as one more capital. The key names the class
HITOS = [(-4.7794, 37.8882, "hito"),   # Córdoba: la Mezquita (4010), la ciencia de Al-Ándalus (4030)
         (-3.5986, 37.1773, "hito"),   # Granada: la Alhambra (4011)
         (-2.9350, 43.2630, "hito")]   # Bilbao: el Museo Guggenheim (4031)

COMUNIDADES = {
    "id": "comunidades",
    "titulo": "Comunidades autónomas y sus capitales",
    "pagina": 41,
    "entrada": "España se divide en 17 comunidades autónomas y 2 ciudades autónomas, "
               "Ceuta y Melilla. Las comunidades se dividen en 50 provincias.",
    "en": "Spain is divided into 17 autonomous communities and 2 autonomous cities, Ceuta "
          "and Melilla, on the north coast of Africa. The communities are divided into 50 "
          "provinces. Andalusia is the most populated community. Each capital is pinned and "
          "named on the map; a hollow pin marks a seat of government that is not an "
          "official capital. The hatched areas are the provinces the question bank asks "
          "about: Cáceres and Badajoz in Extremadura, Guadalajara and Cuenca in "
          "Castilla-La Mancha, Burgos in Castilla y León, Huesca in Aragón and Almería "
          "in Andalusia. The two autonomous cities are the discs across the strait from "
          "Andalusia: their territory is too small to draw to shape at this scale. The "
          "three rivers the bank asks about are drawn in blue: the Ebro, the main river "
          "flowing into the Mediterranean, the Júcar, which also reaches the Mediterranean "
          "south of Valencia, and the Guadalquivir, which flows through Seville into the "
          "Atlantic. The green trees are the three national parks it asks about: Ordesa in "
          "Aragón and Aigüestortes in Catalonia, both in the Pyrenees, and Monfragüe in "
          "Extremadura. Córdoba, Granada and Bilbao each have a pin of their own, in "
          "teal: Córdoba's mosque is a World Heritage Site, and in Al-Andalus the city "
          "was a centre of science where medicine and astronomy were studied; Granada's "
          "Alhambra is a World Heritage Site too; and Bilbao, on the Basque coast, is "
          "home to the Guggenheim Museum. None of the three is a capital: Andalusia's is "
          "Seville, and the Basque Country's seat is Vitoria-Gasteiz.",
    "leyenda": [("", c, cap) for c, cap in CAPITALES],
    "notas": [
        "Dos comunidades no tienen capital en el manual: Castilla y León no tiene capital "
        "oficial y la sede de sus administraciones está en Valladolid; la del País Vasco "
        "no está declarada y su sede está en Vitoria-Gasteiz. En el mapa, las dos sedes "
        "llevan un marcador hueco.",
        "Canarias tiene capitalidad compartida entre Las Palmas de Gran Canaria y Santa "
        "Cruz de Tenerife, por eso lleva dos marcadores en el recuadro.",
        "La tabla del manual deja en blanco la casilla de Galicia. La pregunta 3007 la "
        "fija: Santiago de Compostela.",
        "Provincias por las que el banco pregunta: Cáceres y Badajoz están en Extremadura; "
        "Guadalajara y Cuenca, en Castilla-La Mancha; Burgos, en Castilla y León; Huesca, "
        "en Aragón; y Almería, en Andalucía. Van rayadas en el mapa.",
        "Andalucía es la comunidad autónoma más poblada.",
        "Las dos ciudades autónomas, Ceuta y Melilla, están en el norte de África, frente "
        "a la costa de Andalucía. En el mapa van como un círculo: a esta escala su "
        "territorio no llega a un punto.",
        "Ríos, en azul: el Ebro es el principal río que desemboca en el mar Mediterráneo, "
        "y el Júcar también desemboca en el Mediterráneo, al sur de Valencia. El "
        "Guadalquivir pasa por Sevilla y desemboca en el océano Atlántico. El Tajo y el "
        "Duero, que el banco usa de distractores, cruzan Portugal hasta el Atlántico.",
        "Parques nacionales, con un árbol: Ordesa (y Monte Perdido) está en Aragón, en el "
        "Pirineo de Huesca; Aigüestortes (i Estany de Sant Maurici), en Cataluña, también en "
        "el Pirineo; y Monfragüe, en Extremadura, en la provincia de Cáceres.",
        "Córdoba y Granada, con un marcador propio: la mezquita de Córdoba es Patrimonio "
        "de la Humanidad, y en Al-Ándalus la ciudad fue un centro científico donde se "
        "estudiaba medicina y astronomía; la Alhambra de Granada también es Patrimonio "
        "de la Humanidad. Ninguna de las dos es capital: la de Andalucía es Sevilla.",
        "Bilbao, con el mismo marcador, en la costa del País Vasco: allí está el Museo "
        "Guggenheim. Tampoco es capital: la sede del País Vasco está en Vitoria-Gasteiz.",
    ],
    "preguntas": [1027, 1097, 1118, 3001, 3002, 3005, 3006, 3007, 3008, 3009, 3010,
                  3012, 3013, 3014, 3015, 3017, 3018, 3019, 3021, 3023, 3024,
                  4010, 4011, 4030, 4031],
    "mapa": {
        "id": "mapa-comunidades",
        "titulo": "Mapa de las comunidades autónomas de España y sus capitales",
        "desc": "Las 17 comunidades autonomas, cada una con el marcador y el nombre de su capital: "
                "Galicia, Principado de Asturias, Cantabria, Pais Vasco, Comunidad Foral de "
                "Navarra, La Rioja, Aragon, Cataluna, Castilla y Leon, Comunidad de Madrid, "
                "Castilla-La Mancha, Comunidad Valenciana, Extremadura, Andalucia, Region de "
                "Murcia, Islas Baleares y Canarias. Rayadas, las siete provincias por las que "
                "pregunta el banco: Caceres, Badajoz, Guadalajara, Cuenca, Burgos, Huesca y "
                "Almeria. Las dos ciudades autonomas, Ceuta y Melilla, marcadas con un circulo "
                "en la costa norte de Africa, frente a Andalucia. En azul, tres rios: el Ebro, "
                "que desemboca en el Mediterraneo, el Jucar, que desemboca en el Mediterraneo "
                "al sur de Valencia, y el Guadalquivir, que pasa por Sevilla y desemboca en el "
                "Atlantico. Con un arbol, los tres parques nacionales: Ordesa en Aragon y "
                "Aiguestortes en Cataluna, los dos en los Pirineos, y Monfragüe en Extremadura. "
                "Con un marcador propio, Cordoba, a orillas del Guadalquivir, cuya mezquita es "
                "Patrimonio de la Humanidad; Granada, al sureste, donde esta la Alhambra; y "
                "Bilbao, en la costa del Pais Vasco, donde esta el Museo Guggenheim.",
        "defs": PATRON_PROV,
        # taller than the lenguas map: the frame runs on past the strait to Melilla
        "alto": 684,
        "defecto": "c1",
        # five tints, assigned so that no two neighbouring communities share one
        "grupo": {"Castilla-Leon": "c1", "Canarias": "c1",
                  "Castilla-La Mancha": "c2", "Galicia": "c2", "Cantabria": "c2",
                  "Navarra": "c2", "Cataluña": "c2",
                  "Aragon": "c3", "Asturias": "c3", "Pais Vasco": "c3",
                  "Murcia": "c3", "Extremadura": "c3",
                  "La Rioja": "c4", "Valencia": "c4", "Andalucia": "c4", "Madrid": "c4",
                  "Baleares": "c5"},
        "marcadores": SEDES + HITOS,
        "marcadores_canarias": SEDES_CANARIAS,
        "ciudades": CIUDADES,
        # the coast they sit on, for context only: drawn under everything, clipped to
        # the frame. Morocco alone - the frame's bottom edge cuts it right where the
        # border meets the sea, and Algeria's coast would run under the key
        "vecinos": ("Morocco",),
        # the provinces the bank asks about (the note lists them), hatched in place
        # with their name; x, y is the label
        "provincias": [("Cáceres", 150, 352), ("Badajoz", 160, 446), ("Guadalajara", 368, 288),
                       ("Cuenca", 405, 345), ("Burgos", 304, 190), ("Huesca", 482, 195),
                       ("Almería", 367, 528)],
        # the rivers the bank asks about, source to mouth, each named once beside its
        # course; the question is which sea they reach, so the two seas are named too
        "rios": [("Ebro", 490, 284), ("Guadalquivir", 300, 462), ("Júcar", 428, 384)],   # the Guadalquivir's name rides above its course: Córdoba's label has the space below
        "parques": PARQUES,
        # each community's name with its capital under it, next to the capital's pin.
        # The north is five small communities in a row, so four of them are called
        # out into the free band above, each leader ending on its pin's head. Bilbao
        # is called out too: its pin sits between Santander's and Vitoria's, with the
        # Burgos hatch below, and the País Vasco leader would cross a label to its
        # right, so the band holds five callouts in two rows, none under another.
        "etiquetas": [
            ("Galicia",            ["Galicia", "Santiago", "de Compostela"],   72, 176, "middle", None),
            ("Asturias",           ["Asturias", "Oviedo"],                    188,  70, "middle", (189, 90, 191.5, 106)),
            ("Cantabria",          ["Cantabria", "Santander"],                262,  30, "middle", (262, 52, 293.6, 100)),
            ("Pais Vasco",         ["País Vasco", "Vitoria-Gasteiz (sede)"],  426,  30, "middle", (426, 52, 350.6, 140)),
            ("Navarra",            ["Navarra", "Pamplona"],                   538,  30, "middle", (538, 52, 402.3, 142)),
            # the lower-row slot País Vasco left, right of Cantabria's leader
            ("Bilbao",             [("Bilbao", "et-h"), "Guggenheim"],        328,  70, "middle", (328, 92, 337.5, 112.8), "chica"),
            ("La Rioja",           ["La Rioja", "Logroño"],                   355, 208, "middle", None, "chica"),   # under the Ebro, its northern edge
            ("Aragon",             ["Aragón", "Zaragoza"],                    425, 264, "middle", None),   # left of the Ebro's bend
            ("Cataluña",           ["Cataluña", "Barcelona"],                 584, 245, "end",    None),
            ("Castilla-Leon",      ["Castilla y León", "Valladolid (sede)"],  244, 254, "middle", None),
            ("Madrid",             ["Madrid"],                                291, 292, "middle", None, "chica"),
            # too tight around Madrid for a block, and Guadalajara and Cuenca are hatched:
            # the capital sits under its pin and the name goes south, into the open
            ("Toledo",             [("Toledo", "et-l")],                      283, 366, "middle", None),
            ("Castilla-La Mancha", ["Castilla-La Mancha"],                    318, 430, "middle", None),
            ("Extremadura",        ["Extremadura"],                           185, 388, "middle", None),
            ("Merida",             [("Mérida", "et-l")],                      175, 408, "start",  None),
            ("Valencia",           ["C. Valenciana", "Valencia"],             475, 388, "start",  None),
            ("Murcia",             ["Murcia"],                                428, 490, "middle", None, "chica"),
            ("Andalucia",          ["Andalucía", "Sevilla"],                  205, 531, "start",  None),   # under and right of the river, which Sevilla sits on, and under Córdoba's label
            # the cities pinned for what is in them. Córdoba's label goes beside its pin,
            # under the river's course; Granada's under its pin (304), a touch left of
            # centre to clear the Almería hatch, in the gap between it and the Andalucía
            # block, where there is no room to the pin's sides
            ("Cordoba",            [("Córdoba", "et-h"), "Mezquita"],         255, 494, "start",  None, "chica"),
            ("Granada",            [("Granada", "et-h"), "Alhambra"],         301, 546, "middle", None, "chica"),
            ("Baleares",           ["Baleares", "Palma"],                     630, 332, "middle", None),
            ("Tenerife",           [("S. C. de Tenerife", "et-l")],            70, 525, "middle", None, "isla"),
            ("Gran Canaria",       [("Las Palmas", "et-l")],                  104, 572, "middle", None, "isla"),
            # the two ciudades autonomas, each beside its disc, and the coast they are on
            ("Ceuta",              ["Ceuta"],                                 229, 617, "start",  None, "chica"),
            ("Melilla",            ["Melilla"],                               348, 656, "start",  None, "chica"),
            ("Africa",             [("norte de África", "inset-t")],          290, 677, "middle", None),
            ("Atlantico",          [("océano Atlántico", "inset-t")],         90, 648, "middle", None),
            ("Mediterraneo",       [("mar Mediterráneo", "inset-t")],        600, 478, "middle", None),
        ],
        # seven rows now, so they sit 23 apart from 526 and end 16 units above the frame
        "clave": {"x": 470, "y": 526, "paso": 23,
                  "items": [("capital", "Capital de la comunidad"),
                            ("sede", "Sede, sin capital oficial"),
                            ("hito", "Ciudad que pregunta el banco"),
                            ("provincia", "Provincia que pregunta el banco"),
                            ("ciudad", "Ciudad autónoma"),
                            ("rio", "Río"),
                            ("parque", "Parque nacional")]},
    },
}

# Manual pp. 7-8 for the three powers and the Cortes, p. 10 for the judiciary and
# the Tribunal Constitucional, pp. 11-12 for the two bodies that hang off the
# Cortes. The one people get wrong: the Defensor del Pueblo and the Tribunal de
# Cuentas answer to the Cortes Generales, not to the Government.
ORGANOS = {
    "id": "organos",
    "titulo": "Los órganos del Estado",
    "pagina": 8,
    "entrada": "La Constitución establece la separación de los poderes ejecutivo, "
               "legislativo y judicial. El rey es el jefe del Estado: su papel es "
               "moderar y garantizar el buen funcionamiento de las instituciones.",
    "en": "The Constitution separates the executive, legislative and judicial powers. "
          "The king is the head of state and his role is to moderate and guarantee that "
          "the institutions work. The Cortes Generales are the Parliament, made up of the "
          "Congress of Deputies (350) and the Senate (266, the chamber of territorial "
          "representation). The Government is the highest body of the executive. Judges "
          "administer justice and take no instructions from the Government; the General "
          "Council of the Judiciary is their governing body. The Constitutional Court "
          "interprets the Constitution and is independent of all three powers.",
    "organigrama": {
        "corona": ("El rey",
                   "Jefe del Estado · modera el funcionamiento de las instituciones · "
                   "mando supremo de las Fuerzas Armadas"),
        "poderes": [
            {"clase": "leg", "titulo": "Poder legislativo",
             "principal": ("Cortes Generales", "el nombre oficial del Parlamento"),
             "hijos": [("Congreso de los Diputados", "350 diputados, por provincias"),
                       ("Senado", "266 senadores · cámara territorial")],
             "rotulo": "Dependen de las Cortes Generales",
             "cuelgan": [("Defensor del Pueblo", "quejas contra la Administración"),
                         ("Tribunal de Cuentas", "finanzas y presupuestos")]},
            {"clase": "eje", "titulo": "Poder ejecutivo",
             "principal": ("Gobierno", "el órgano superior del poder ejecutivo"),
             "hijos": [("Presidente", "vive en la Moncloa"),
                       ("Vicepresidentes", ""),
                       ("Ministros", "")],
             "rotulo": "Órganos consultivos del Gobierno",
             "cuelgan": [("Consejo de Estado", "y el Consejo Económico y Social")]},
            {"clase": "jud", "titulo": "Poder judicial",
             "principal": ("Jueces y magistrados", "administran la justicia"),
             "rotulo": "Su órgano de gobierno",
             "cuelgan": [("Consejo General del Poder Judicial",
                          "garantiza la independencia de jueces y tribunales")]},
        ],
        "aparte": ("Tribunal Constitucional",
                   "Interpreta la Constitución · es independiente de los poderes del Estado"),
    },
    "leyenda": [
        ("", "El rey", "Jefe del Estado. Modera el funcionamiento de las instituciones y "
                       "tiene el mando supremo de las Fuerzas Armadas"),
        ("", "Cortes Generales", "Representan al pueblo español. Elaboran y aprueban las "
                                 "leyes y los Presupuestos Generales del Estado, y controlan al Gobierno"),
        ("", "Congreso de los Diputados", "350 diputados, elegidos por provincias. Vota la "
                                          "investidura del presidente del Gobierno"),
        ("", "Senado", "266 senadores. Es la cámara de representación territorial"),
        ("", "Gobierno", "Dirige la política interior y exterior, la Administración civil y "
                         "militar y la defensa del Estado"),
        ("", "Jueces y magistrados", "Administran la justicia. No reciben indicaciones del Gobierno"),
        ("", "Consejo General del Poder Judicial", "El órgano de gobierno de los jueces y magistrados"),
        ("", "Tribunal Constitucional", "Interpreta la Constitución; es independiente de los "
                                        "poderes del Estado"),
        ("", "Defensor del Pueblo", "Atiende las quejas por el mal funcionamiento de las "
                                    "administraciones. Depende de las Cortes Generales"),
        ("", "Tribunal de Cuentas", "Controla las finanzas y los presupuestos, y la contabilidad "
                                    "de los partidos políticos. Depende de las Cortes Generales"),
        ("", "Consejo de Estado", "Órgano consultivo del Gobierno"),
    ],
    "notas": [
        "El Defensor del Pueblo y el Tribunal de Cuentas dependen los dos de las Cortes "
        "Generales, no del Gobierno. Es lo que más se falla de esta ficha.",
        "Al presidente del Gobierno lo elige el Congreso de los Diputados, a propuesta del "
        "rey. En las elecciones generales se vota a diputados y senadores, no al presidente.",
        "El presidente del Congreso de los Diputados es la tercera autoridad del Estado, "
        "después del rey y del presidente del Gobierno.",
        "Los ciudadanos pueden proponer una ley al Congreso con el apoyo de 500 000 firmas.",
        "Cualquier ciudadano, español o extranjero, puede presentar una queja al Defensor "
        "del Pueblo, y su intervención es gratuita.",
        "El rey vive en el Palacio de la Zarzuela y el presidente del Gobierno, en el de la "
        "Moncloa. La sede del Gobierno está en Madrid.",
    ],
    "preguntas": [1009, 1011, 1014, 1015, 1016, 1021, 1024, 1025, 1026, 1029, 1039, 1041,
                  1048, 1052, 1053, 1054, 1057, 1058, 1063, 1064, 1065, 1070, 1071, 1073,
                  1074, 1084, 1094, 1095, 1099, 1109, 1114, 1115, 1116, 1120, 2034],
}

# Manual pp. 12-14. The point the drawing has to carry: the three levels are not a
# chain of command - each governs its own interests - so they are stacked as equals.
ADMINISTRACION = {
    "id": "administracion",
    "titulo": "La Administración: sus tres niveles",
    "pagina": 12,
    "entrada": "Desde la Constitución de 1978, España se organiza en comunidades "
               "autónomas, provincias y municipios. La Administración se distingue en "
               "tres niveles: central, autonómica y local.",
    "en": "Since the 1978 Constitution, Spain has been organised into autonomous "
          "communities, provinces and municipalities. The Administration has three "
          "levels: central (the State), regional (the autonomous communities) and local "
          "(provinces and municipalities). Each level governs its own interests - none "
          "answers to another. The State keeps nationality, immigration, foreign affairs "
          "and the administration of justice; the communities run health and education; "
          "the town halls run water, street lighting and local facilities.",
    "niveles": [
        {"clase": "central", "titulo": "Administración central", "pie": "del Estado",
         "grupos": [{"rotulo": None, "cajas": [
             ("Gobierno y ministerios", "dirigen la Administración del Estado"),
             ("Delegado del Gobierno", "el representante del Estado en cada comunidad autónoma")]}],
         "competencias": "nacionalidad, extranjería, inmigración, emigración, las relaciones "
                         "internacionales y la administración de justicia."},
        {"clase": "autonomica", "titulo": "Administración autonómica",
         "pie": "17 comunidades y 2 ciudades autónomas",
         "grupos": [{"rotulo": None, "cajas": [
             ("Asamblea legislativa", "el parlamento autonómico, elegido en las elecciones autonómicas"),
             ("Consejo de gobierno", "el presidente y los consejeros"),
             ("Presidente", "dirige la comunidad y la representa")]}],
         "competencias": "la sanidad, la educación y la enseñanza de las lenguas cooficiales. "
                         "Su ley institucional básica es el Estatuto de Autonomía."},
        {"clase": "local", "titulo": "Administración local", "pie": "provincias y municipios",
         "grupos": [
             {"rotulo": "Provincias · 50", "cajas": [
                 ("Diputación", "el órgano de gobierno de la provincia"),
                 ("Cabildos", "en Canarias, en vez de diputaciones"),
                 ("Consejos insulares", "en las Islas Baleares")]},
             {"rotulo": "Municipios · 8132", "cajas": [
                 ("Ayuntamiento", "el alcalde y los concejales, elegidos en las elecciones municipales")]}],
         "competencias": "el suministro de agua y el alumbrado, el urbanismo, el medio ambiente, "
                         "el patrimonio histórico y las instalaciones culturales y deportivas."},
    ],
    "notas": [
        "En cada nivel las entidades de gobierno tienen autonomía para gestionar sus "
        "propios intereses: un nivel no manda sobre otro.",
        "El órgano de gobierno de la provincia es la Diputación, salvo en Canarias, donde "
        "son los cabildos, y en Baleares, donde son los consejos insulares.",
        "Las comunidades autónomas de una sola provincia, como Madrid, Murcia o La Rioja, "
        "no tienen diputación.",
        "En las elecciones autonómicas se vota a la asamblea legislativa de la comunidad; "
        "en las municipales, a alcaldes y concejales.",
        "Las leyes nacionales se publican en el Boletín Oficial del Estado (BOE), y cada "
        "comunidad autónoma tiene además su propio boletín.",
    ],
    "preguntas": [1012, 1019, 1020, 1022, 1031, 1035, 1051, 1088, 1089, 1092,
                  1096, 1098, 1101, 1102, 1104, 1105, 1106, 1107, 1108, 1117],
}

CHULETAS = [LENGUAS, COMUNIDADES, ORGANOS, ADMINISTRACION]
# ---- the drawing -------------------------------------------------------

VB_W, VB_H = 720, 620
MAP_BOX    = (15, 95, 690, 510)     # the peninsula sits below a band kept free for callouts
INSET_BOX  = (24, 518, 134, 52)     # the Canaries, on a panel over the empty southwest Atlantic

def _linea(l, clase):
    """A label line is a string in that line's usual class, or (string, class)."""
    return (l, clase) if isinstance(l, str) else l

def txt(lines, x, y, anchor, clase=""):
    head = '<text class="et %s" x="%d" y="%d" text-anchor="%s">' % (clase, x, y, anchor)
    t, c = _linea(lines[0], "et-n")
    head += '<tspan class="%s">%s</tspan>' % (c, t)
    for i, l in enumerate(lines[1:]):
        t, c = _linea(l, "et-l")
        head += '<tspan class="%s" x="%d" dy="%d">%s</tspan>' % (c, x, 15 if i == 0 else 18, t)
    return head + "</text>"

# A map pin, tip on the place and head 11 up: a leader that ends on it stops at
# the head's top, y - 16.5. The hollow one is drawn by CSS from the "sede" class.
PIN = ('<path d="M0 0C-1.5-3.9-5.5-7.1-5.5-11A5.5 5.5 0 1 1 5.5-11C5.5-7.1 1.5-3.9 0 0Z"/>'
       '<circle cy="-11" r="2.2"/>')

def pin(x, y, clase, escala=1):
    t = 'translate(%.1f %.1f)' % (x, y) + ('' if escala == 1 else ' scale(%g)' % escala)
    return '<g class="pin %s" transform="%s">%s</g>' % (clase, t, PIN)

# a ciudad autonoma: a territory, not a point, so a disc in a land tint rather
# than a pin - the pin head's radius, so the two sit at one weight
def ciudad(x, y):
    return '<g class="ciudad"><circle cx="%.1f" cy="%.1f" r="5.5"/></g>' % (x, y)

# a national park: a conifer, 13 wide and 18 tall, centred on the place rather
# than standing on it - two of them sit on the French border, and a tree planted
# on the point would poke into the blank beyond it
ARBOL = ('<path d="M0-10L5-2L2.6-2L6.5 5L1.4 5L1.4 8L-1.4 8L-1.4 5L-6.5 5L-2.6-2L-5-2Z"/>')

def parque(x, y, escala=1):
    t = 'translate(%.1f %.1f)' % (x, y) + ('' if escala == 1 else ' scale(%g)' % escala)
    return '<g class="parque" transform="%s">%s</g>' % (t, ARBOL)

def _caja(clase, titulo, pie):
    return ('<div class="caja %s"><b>%s</b>%s</div>'
            % (clase, titulo, "<small>%s</small>" % pie if pie else ""))

def organigrama(spec):
    """A box diagram, in HTML rather than SVG. An SVG one would carry its type at a
       fixed size and reflow into nothing on a phone; boxes of text do both for free."""
    o = ['<figure class="organigrama">', _caja("corona", *spec["corona"]), '<div class="poderes">']
    for p in spec["poderes"]:
        o.append('<section class="poder %s"><h3>%s</h3>' % (p["clase"], p["titulo"]))
        o.append(_caja("principal", *p["principal"]))
        if p.get("hijos"):
            o.append('<div class="hijos">%s</div>'
                     % "".join(_caja("", t, d) for t, d in p["hijos"]))
        if p.get("cuelgan"):
            o.append('<p class="rotulo">%s</p><div class="cuelgan">%s</div>'
                     % (p["rotulo"], "".join(_caja("", t, d) for t, d in p["cuelgan"])))
        o.append('</section>')
    o += ['</div>', _caja("aparte", *spec["aparte"]), '</figure>']
    return "".join(o)

def niveles(spec):
    """The three levels of the Administración. Stacked bands of equal weight, not
       nested or indented: the manual is explicit that each level governs its own
       interests, so a drawing that made one sit under another would teach a lie."""
    o = ['<figure class="niveles">']
    for n in spec:
        o.append('<section class="nivel %s"><h3>%s<small>%s</small></h3>' % (n["clase"], n["titulo"], n["pie"]))
        for g in n["grupos"]:
            if g["rotulo"]:
                o.append('<p class="rotulo">%s</p>' % g["rotulo"])
            o.append('<div class="cajas">%s</div>'
                     % "".join(_caja("", t, d) for t, d in g["cajas"]))
        o.append('<p class="competencias"><b>Se encarga de</b> %s</p></section>' % n["competencias"])
    o.append('</figure>')
    return "".join(o)

def mapa(F, P, A, R, m):
    """One map from a spec: how each community is filled, what is pinned on it,
       and where the labels go. Both chuletas draw the same 16 outlines; P holds
       the provinces, for the maps that single some out, A the neighbouring
       countries, for the one that reaches across the strait, and R the rivers."""
    land = [n for n in F if n not in APARTE]
    place = fit([F[n] for n in land], MIN_AREA, MAP_BOX)
    alto = m.get("alto", VB_H)
    o = ['<svg class="mapa %s" viewBox="0 0 %d %d" role="img" aria-labelledby="%s-t %s-d">'
         % (m["id"], VB_W, alto, m["id"], m["id"]),
         '<title id="%s-t">%s</title>' % (m["id"], m["titulo"]),
         '<desc id="%s-d">%s</desc>' % (m["id"], m["desc"]),
         m.get("defs", ""),
         '<g class="tierra">']
    # a neighbour's coast, so the two ciudades autonomas do not float in the sea.
    # Only what the frame shows (a margin keeps the cut edges just outside it)
    for n in m.get("vecinos", ()):
        d = []
        for ring in rings_of(A[n], MIN_AREA):
            pts = clip_rect([place(lon, lat) for lon, lat in ring], -4, -4, VB_W + 4, alto + 4)
            pts = simplify(pts, EPS) if len(pts) >= 3 else []
            if len(pts) >= 3:
                d.append("M" + "L".join("%.1f %.1f" % p for p in pts) + "Z")
        if d:
            o.append('<path class="vecino" d="%s"/>' % "".join(d))
    for n in sorted(land):
        o.append('<path class="r %s" d="%s"/>' % (m["grupo"].get(n, m["defecto"]),
                                                  path_of(F[n], place, MIN_AREA, EPS)))
    o.append('</g>')

    # provinces singled out, hatched over their community. Main ring only: Burgos
    # owns an exclave inside Álava that would only raise questions here.
    if m.get("provincias"):
        o.append('<g class="provincias">')
        for n, _x, _y in m["provincias"]:
            mayor = {"geometry": {"coordinates": [[rings_of(P[n], MIN_AREA)[0]]]}}
            o.append('<path class="prov" d="%s"/>' % path_of(mayor, place, MIN_AREA, EPS))
        o.append('</g>')

    # rivers, over the land and the hatching, under every marker and label. Each is
    # one path of as many subpaths as the source has segments (a reservoir's
    # centerline bridges the gap where the river widens into it). Simplified less
    # than the coasts: a river's whole character is in its bends
    if m.get("rios"):
        o.append('<g class="rios">')
        for n, _x, _y in m["rios"]:
            d = []
            for line in R[n]:
                pts = simplify([place(lon, lat) for lon, lat in line], 0.6)
                if len(pts) >= 2:
                    d.append("M" + "L".join("%.1f %.1f" % p for p in pts))
            o.append('<path class="rio" d="%s"/>' % "".join(d))
        o.append('</g>')

    # the ciudades autonomas, in place: a disc each, where the territory is too small to draw
    for lon, lat, _n in m.get("ciudades", []):
        o.append(ciudad(*place(lon, lat)))

    # the national parks, a tree each
    for lon, lat, _n, _x, _y, _a in m.get("parques", []):
        o.append(parque(*place(lon, lat)))

    # the Canaries: too far out to draw in place, so an inset says where they are not
    ip = fit([F[CANARIAS]], MIN_AREA, INSET_BOX)
    ix, iy, iw, ih = INSET_BOX
    o += ['<g class="inset">',
          '<rect x="%d" y="%d" width="%d" height="%d" rx="8"/>' % (ix - 10, iy - 26, iw + 20, ih + 36),
          '<path class="r %s" d="%s"/>' % (m["grupo"].get(CANARIAS, m["defecto"]),
                                           path_of(F[CANARIAS], ip, MIN_AREA, 0.6)),
          '<text class="inset-t" x="%d" y="%d">Canarias</text>' % (ix + iw / 2, iy - 10)]
    for lon, lat, clase in m.get("marcadores_canarias", []):
        px, py = ip(lon, lat)
        o.append(pin(px, py, clase, .75))   # smaller: in there a full pin covers an island
    o.append('</g>')

    # rings: a comarca like the Val d'Aran, too small to fill
    for lon, lat, clase, r, leader in m.get("pins", []):
        px, py = place(lon, lat)
        o.append('<g class="%s"><circle cx="%.1f" cy="%.1f" r="%d"/>' % (clase, px, py, r))
        if leader:
            o.append('<line x1="%.1f" y1="%.1f" x2="%d" y2="%d"/>' % (px, py - r, leader[0], leader[1]))
        o.append('</g>')

    # the capitals, and any other city the bank asks about, each a pin with its tip on the city
    for lon, lat, clase in m.get("marcadores", []):
        px, py = place(lon, lat)
        o.append(pin(px, py, clase))

    # a key for the kinds of marker, on the empty sea
    if "clave" in m:
        c = m["clave"]
        o.append('<g class="clave">')
        for i, (clase, texto) in enumerate(c["items"]):
            y = c["y"] + c.get("paso", 26) * i
            if clase == "provincia":
                o.append('<rect class="prov" x="%.1f" y="%d" width="11" height="11" rx="1.5"/>'
                         % (c["x"] - 5.5, y - 10))
            elif clase == "ciudad":
                o.append(ciudad(c["x"], y - 5))
            elif clase == "parque":
                o.append(parque(c["x"], y - 4.5, .8))
            elif clase == "rio":   # a short bend of river
                o.append('<path class="rio" d="M%.1f %dC%.1f %d %.1f %d %.1f %d"/>'
                         % (c["x"] - 7, y - 2, c["x"] - 3, y - 10, c["x"] + 3, y + 1, c["x"] + 7, y - 7))
            else:
                o.append(pin(c["x"], y + 6, clase))
            o.append('<text x="%d" y="%d">%s</text>' % (c["x"] + 13, y, texto))
        o.append('</g>')

    o.append('<g class="etiquetas">')
    for e in m["etiquetas"]:
        _name, lines, x, y, anchor, leader = e[:6]
        if leader:
            o.append('<line class="guia" x1="%d" y1="%d" x2="%d" y2="%d"/>' % leader)
        o.append(txt(lines, x, y, anchor, e[6] if len(e) > 6 else ""))
    for n, x, y in m.get("provincias", []):
        o.append(txt([(n, "et-v")], x, y, "middle"))
    for n, x, y in m.get("rios", []):
        o.append(txt([(n, "et-r")], x, y, "middle"))
    for _lon, _lat, n, x, y, anchor in m.get("parques", []):
        o.append(txt([(n, "et-pn")], x, y, anchor))
    o.append('</g></svg>')
    return "".join(o)

def _leer(src, url):
    if Path(src).is_file():
        return open(src, "rb").read()
    print("fetching %s" % url, file=sys.stderr)
    return urllib.request.urlopen(url, timeout=60).read()

def cargar(src, url):
    """A geojson, by name, from the given path or else fetched."""
    return {f["properties"]["name"]: f for f in json.loads(_leer(src, url))["features"]}

def cargar_rios(fuentes):
    """Named river lines from Natural Earth: name -> list of lon/lat lines, every
       segment that carries the name and touches Spain (a river comes in pieces,
       and a name like Segura can also belong to a river on another continent)."""
    x0, y0, x1, y1 = ESPANA
    R = {}
    for src, url in fuentes:
        for f in json.loads(_leer(src, url))["features"]:
            g = f["geometry"]
            lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            for line in lines:
                if any(x0 < lon < x1 and y0 < lat < y1 for lon, lat in line):
                    R.setdefault(f["properties"]["name"], []).append(line)
    return R

def main():
    args = sys.argv[1:]
    F = cargar(args[0] if args else os.environ.get("SPAIN_GEOJSON", ""), URL)
    P = {}
    if any("provincias" in c.get("mapa", {}) for c in CHULETAS):
        P = cargar(args[1] if len(args) > 1 else os.environ.get("SPAIN_PROVINCES_GEOJSON", ""), URL_PROV)
    A = {}
    if any("vecinos" in c.get("mapa", {}) for c in CHULETAS):
        A = cargar(args[2] if len(args) > 2 else os.environ.get("AFRICA_GEOJSON", ""), URL_AFRICA)
    R = {}
    if any("rios" in c.get("mapa", {}) for c in CHULETAS):
        R = cargar_rios([(args[3] if len(args) > 3 else os.environ.get("NE_RIVERS_GEOJSON", ""), URL_RIOS),
                         (args[4] if len(args) > 4 else os.environ.get("NE_RIVERS_EUROPE_GEOJSON", ""), URL_RIOS_EU)])

    fichas = []
    for c in CHULETAS:
        if "mapa" in c:
            missing = ([n for n in list(c["mapa"]["grupo"]) + [CANARIAS] if n not in F]
                       + [n for n, _x, _y in c["mapa"].get("provincias", []) if n not in P]
                       + [n for n in c["mapa"].get("vecinos", ()) if n not in A]
                       + [n for n, _x, _y in c["mapa"].get("rios", []) if n not in R])
            if missing:
                sys.exit("%s: not in the source data: %s" % (c["id"], ", ".join(missing)))
        ficha = {k: v for k, v in c.items() if k not in ("mapa", "organigrama", "niveles")}
        if "mapa" in c:
            ficha["figura"] = mapa(F, P, A, R, c["mapa"])
        elif "organigrama" in c:
            ficha["figura"] = organigrama(c["organigrama"])
        else:
            ficha["figura"] = niveles(c["niveles"])
        ficha["leyenda"] = [{"clase": k, "titulo": t, "detalle": d} for k, t, d in c.get("leyenda", [])]
        if "tabla" in c:
            ficha["tabla"] = [{"titulo": t, "detalle": d} for t, d in c["tabla"]]
        fichas.append(ficha)

    # a chuleta that points at a question which is not in the bank is worse than
    # one that points at none, so the build refuses to write it
    banco = re.findall(r'"id":\s*(\d+),\s*"tarea":\s*(\d+)', (BUILD.parent / "questions.js").read_text())
    tarea_de = {int(i): int(t) for i, t in banco}
    ids = set(tarea_de)
    seen = {}
    for f in fichas:
        for q in f["preguntas"]:
            if q not in ids:
                sys.exit("%s: question %d is not in questions.js" % (f["id"], q))
            if q in seen:
                sys.exit("question %d is claimed by both %s and %s" % (q, seen[q], f["id"]))
            seen[q] = f["id"]

    out = ("// CCSE 2027 - chuletas: lo que el banco pregunta suelto, en una ficha.\n"
           "// Fuente del contenido: Instituto Cervantes, 'Manual de preparacion de la prueba\n"
           "//   CCSE 2027'. Cada ficha lleva su pagina y las preguntas que cubre.\n"
           "// Geometria de los mapas: Code for America, \"Click That 'Hood\" (MIT),\n"
           "//   spain-communities.geojson, simplificada. Ceuta y Melilla van como un circulo:\n"
           "//   a esta escala su territorio no llega a un pixel. Rios: Natural Earth 10m.\n"
           "// Generado por build/map.py - no editar a mano.\n\n"
           "const CHULETAS = ")
    out += json.dumps(fichas, ensure_ascii=False, indent=1) + ";\n"
    (BUILD.parent / "extras.js").write_text(out)
    print("extras.js: %d chuletas, %.1f KB" % (len(fichas), len(out) / 1024), file=sys.stderr)
    for f in fichas:
        print("  %-15s p.%-5s %2d preguntas  figura %.1f KB"
              % (f["id"], f["pagina"], len(f["preguntas"]), len(f["figura"]) / 1024), file=sys.stderr)
    # what is still uncovered is the useful half of this report
    print("  covered: %d of %d questions" % (len(seen), len(ids)), file=sys.stderr)
    for t in sorted(set(tarea_de.values())):
        total = sum(1 for q, tt in tarea_de.items() if tt == t)
        hecho = sum(1 for q in seen if tarea_de[q] == t)
        print("    tarea %d: %2d/%d" % (t, hecho, total), file=sys.stderr)

if __name__ == "__main__":
    main()
