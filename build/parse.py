import re, subprocess, json, sys, os
from pathlib import Path

# The manual PDF is not in the repo. Pass its path as the first argument or set CCSE_PDF.
BUILD = Path(__file__).resolve().parent
PDF = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CCSE_PDF", "")
if not Path(PDF).is_file():
    sys.exit(f"usage: python3 {Path(__file__).name} <manual-ccse-2027.pdf>   (or set CCSE_PDF)")
TAREAS = {1:(range(18,27), "Gobierno, legislación y participación ciudadana"),
          2:(range(33,36), "Derechos y deberes fundamentales"),
          3:(range(44,46), "Organización territorial de España. Geografía física y política"),
          4:(range(66,70), "Cultura e historia de España"),
          5:(range(93,100),"Sociedad española")}
COUNTS = {1:120, 2:36, 3:24, 4:36, 5:84}

def pdftext(page, x=None, w=None):
    cmd = ["pdftotext","-layout","-f",str(page),"-l",str(page)]
    if x is not None: cmd += ["-x",str(x),"-y","0","-W",str(w),"-H","850"]
    cmd += [PDF,"-"]
    return subprocess.run(cmd, capture_output=True, text=True).stdout

NOISE = re.compile(r'''^\s*(?:
      PREGUNTAS
    | \d{1,3}\s+Instituto\ Cervantes
    | Instituto\ Cervantes\s+\d{1,3}
    | Manual\ de\ preparación\ de\ la\ prueba\ CCSE.*
    | Tarea\ \d\s{2,}\S.*
    | SOLUCIONES.*
  )\s*$''', re.X)

def clean(s):
    s = s.replace('­','').replace('\t',' ')
    s = re.sub(r'\s*\d{0,3}\s*(?:Instituto Cervantes|Manual de preparación de la prueba CCSE\s*\d{4})\s*\d{0,3}\s*$','',s)
    return re.sub(r'\s+',' ', s).strip()

def parse_text(text, tarea, page):
    """Walk lines; a line starting with the NEXT expected id opens a new question."""
    lo = tarea*1000
    out, cur, buf = [], None, []
    def flush():
        if cur is None: return
        body = '\n'.join(buf)
        parts = re.split(r'(?m)^\s*([abc])\.[ \t]', body)
        stem = clean(parts[0])
        opts = [{"letra":parts[i], "texto":clean(parts[i+1])} for i in range(1,len(parts),2)]
        out.append({"id":cur,"tarea":tarea,"pagina":page,"pregunta":stem,"opciones":opts})
    for l in text.split('\n'):
        m = re.match(r'^\s*(\d{4})[\s\t]+(\S.*)$', l)
        nid = int(m.group(1)) if m else None
        expected = (parse_text.last + 1) if parse_text.last else None
        if nid is not None and (nid == expected or (expected is None and lo < nid <= lo+999)):
            flush()
            cur = nid; parse_text.last = nid; buf = [m.group(2)]
        elif cur is not None:
            if not NOISE.match(l):
                buf.append(l)
    flush()
    return out

allq = []
for t,(pages,name) in TAREAS.items():
    parse_text.last = None
    got=[]
    for p in pages:
        full = pdftext(p)
        two_col = any(len(re.findall(r'\b\d{4}\s', ln))>=2 for ln in full.split('\n'))
        if two_col:
            got += parse_text(pdftext(p,0,300), t, p)
            got += parse_text(pdftext(p,300,296), t, p)
        else:
            got += parse_text(full, t, p)
    got.sort(key=lambda q:q["id"])
    ids=[q["id"] for q in got]
    exp_opts = 2 if t==2 else 3
    problems=[]
    if len(got)!=COUNTS[t]: problems.append(f"count {len(got)} != {COUNTS[t]}")
    missing=[i for i in range(t*1000+1, t*1000+COUNTS[t]+1) if i not in ids]
    if missing: problems.append(f"missing {missing}")
    dup=sorted({i for i in ids if ids.count(i)>1})
    if dup: problems.append(f"dups {dup}")
    bad=[q["id"] for q in got if len(q["opciones"])!=exp_opts]
    if bad: problems.append(f"opt-count {bad}")
    empty=[q["id"] for q in got if not q["pregunta"] or any(not o["texto"] for o in q["opciones"])]
    if empty: problems.append(f"empty-text {empty}")
    print(f"tarea {t}: {len(got)} q, ids {ids[0]}-{ids[-1]} :: {'OK' if not problems else ' | '.join(problems)}", file=sys.stderr)
    allq += got

print("TOTAL:", len(allq), file=sys.stderr)
json.dump(allq, open(BUILD / "questions_raw.json", "w"), ensure_ascii=False, indent=1)
