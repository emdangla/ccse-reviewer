import json, io
qs = json.load(open("/Users/emmacbook/dev/ccse-reviewer/build/questions_raw.json"))
sol = json.load(open("/Users/emmacbook/dev/ccse-reviewer/build/solutions.json"))
sol["1025"] = sol.pop("1125")   # manual typo: solucionario p.100 prints 1125 in the 1025 slot

TAREAS = {1:"Gobierno, legislación y participación ciudadana",
          2:"Derechos y deberes fundamentales",
          3:"Organización territorial de España. Geografía física y política",
          4:"Cultura e historia de España",
          5:"Sociedad española"}

out=[]
for q in sorted(qs, key=lambda x:x["id"]):
    letra = sol[str(q["id"])]
    opts=[]
    for o in q["opciones"]:
        opts.append({"letra":o["letra"], "texto":o["texto"], "correcta": o["letra"]==letra})
    assert sum(o["correcta"] for o in opts)==1, q["id"]
    out.append({"id":q["id"],"tarea":q["tarea"],"pagina":q["pagina"],
                "formato":"verdadero_falso" if len(opts)==2 else "opcion_multiple",
                "pregunta":q["pregunta"],"opciones":opts})

f=io.StringIO()
f.write("// CCSE 2027 - banco oficial de 300 preguntas\n")
f.write("// Fuente: Instituto Cervantes, 'Manual de preparacion de la prueba CCSE 2027' (104 pp.)\n")
f.write("//   preguntas: pp. 18-26 / 33-35 / 44-45 / 66-69 / 93-99   respuestas: solucionario pp. 100-104\n")
f.write("// Nota: el solucionario de la p.100 imprime '1125' en la casilla de la 1025 (erratum del manual); corregido aqui.\n")
f.write("// Generado por build/ - no editar a mano.\n\n")
f.write("const TAREAS = %s;\n\n" % json.dumps(TAREAS, ensure_ascii=False, indent=2))
f.write("const QUESTIONS = ")
f.write(json.dumps(out, ensure_ascii=False, indent=1))
f.write(";\n")
open("/Users/emmacbook/dev/ccse-reviewer/questions.js","w").write(f.getvalue())

print("300 questions written" if len(out)==300 else "COUNT ERROR %d" % len(out))
for t in TAREAS: print(f"  tarea {t}: {sum(1 for q in out if q['tarea']==t)}")
