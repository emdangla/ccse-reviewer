import re, subprocess, json, sys, os
from pathlib import Path

# The manual PDF is not in the repo. Pass its path as the first argument or set CCSE_PDF.
BUILD = Path(__file__).resolve().parent
PDF = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CCSE_PDF", "")
if not Path(PDF).is_file():
    sys.exit(f"usage: python3 {Path(__file__).name} <manual-ccse-2027.pdf>   (or set CCSE_PDF)")
txt = subprocess.run(["pdftotext","-layout","-f","100","-l","104",PDF,"-"],capture_output=True,text=True).stdout
pairs = re.findall(r'(\d{4})\s+([abc])\b', txt)
sol = {}
dups = []
for n,l in pairs:
    n=int(n)
    if n in sol and sol[n]!=l: dups.append(n)
    sol[n]=l
qs = json.load(open(BUILD / "questions_raw.json"))
qids = {q["id"] for q in qs}
print("solution entries:", len(sol), file=sys.stderr)
print("conflicting dups:", dups, file=sys.stderr)
print("solutions with no question:", sorted(set(sol)-qids), file=sys.stderr)
print("questions with no solution:", sorted(qids-set(sol)), file=sys.stderr)
json.dump({str(k):v for k,v in sol.items()}, open(BUILD / "solutions.json", "w"))
