import re, subprocess, json, sys, os
from pathlib import Path

# The manual PDF is not in the repo. Pass its path as the first argument or set CCSE_PDF.
BUILD = Path(__file__).resolve().parent
PDF = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CCSE_PDF", "")
if not Path(PDF).is_file():
    sys.exit(f"usage: python3 {Path(__file__).name} <manual-ccse-2027.pdf>   (or set CCSE_PDF)")

def col(page, x, w):
    return subprocess.run(["pdftotext","-layout","-f",str(page),"-l",str(page),
        "-x",str(x),"-y","0","-W",str(w),"-H","850", PDF, "-"],
        capture_output=True, text=True).stdout

def page_text(page):
    return col(page,0,300) + "\n\n" + col(page,300,300)

# 1. find pages holding questions
qpages=[]
for p in range(1,105):
    t = page_text(p)
    if len(re.findall(r'(?m)^\s*([1-5]\d{3})\s', t)) >= 3:
        qpages.append(p)
print("question pages:", qpages, file=sys.stderr)
json.dump(qpages, open(BUILD / "qpages.json", "w"))
