import re, subprocess, json, sys

PDF = "/Users/emmacbook/Library/CloudStorage/GoogleDrive-emdangla@gmail.com/My Drive/Spain/CCSE/CCSE study materials 2027/manual-ccse-2027.pdf"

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
json.dump(qpages, open("/Users/emmacbook/dev/ccse-reviewer/build/qpages.json","w"))
