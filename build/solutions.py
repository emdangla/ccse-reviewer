import re, subprocess, json, sys
PDF = "/Users/emmacbook/Library/CloudStorage/GoogleDrive-emdangla@gmail.com/My Drive/Spain/CCSE/CCSE study materials 2027/manual-ccse-2027.pdf"
txt = subprocess.run(["pdftotext","-layout","-f","100","-l","104",PDF,"-"],capture_output=True,text=True).stdout
pairs = re.findall(r'(\d{4})\s+([abc])\b', txt)
sol = {}
dups = []
for n,l in pairs:
    n=int(n)
    if n in sol and sol[n]!=l: dups.append(n)
    sol[n]=l
qs = json.load(open("/Users/emmacbook/dev/ccse-reviewer/build/questions_raw.json"))
qids = {q["id"] for q in qs}
print("solution entries:", len(sol), file=sys.stderr)
print("conflicting dups:", dups, file=sys.stderr)
print("solutions with no question:", sorted(set(sol)-qids), file=sys.stderr)
print("questions with no solution:", sorted(qids-set(sol)), file=sys.stderr)
json.dump({str(k):v for k,v in sol.items()}, open("/Users/emmacbook/dev/ccse-reviewer/build/solutions.json","w"))
