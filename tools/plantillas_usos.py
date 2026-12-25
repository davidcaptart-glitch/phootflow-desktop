"""Escribe docs/graphics_plantillas_usos.md desde assets/graphics/kit/usos.json: `python tools/plantillas_usos.py`."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "graphics", "kit", "usos.json")
OUT = os.path.join(ROOT, "docs", "graphics_plantillas_usos.md")
GOAL = 1100


def load(path=SRC):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def counts(d):
    uses = {u["id"]: u for u in d["uses"] if u["family"] != "fuera"}
    pairs = [(s["id"], u) for s in d["spaces"] for u in s["uses"] if u in uses]
    return uses, pairs


def text(d):
    uses, pairs = counts(d)
    out = [u for u in d["uses"] if u["family"] == "fuera"]
    seen = sum(u["seen"] for u in d["uses"])
    n = [f"# Plantillas de GRAPHICS: para qué se usan (D-434, D-435)", "",
         "Lo genera `python tools/plantillas_usos.py` desde `assets/graphics/kit/usos.json`: se edita allí.", "",
         f"Sale de ordenar {seen} fichas de trabajos vistos, que solo han servido para saber **qué se hace**: ni diseño, ni texto, ni imagen",
         "de ninguna está aquí ni en el programa.", "", "## Los números, sin adornos", "",
         f"- Usos distintos, sin repetidos: **{len(uses)}**.",
         f"- Parejas espacio × uso (el mismo uso en otro oficio pide otros textos y otra foto): **{len(pairs)}**, en {len(d['spaces'])} espacios.",
         f"- Fuera, por no ser una plantilla: {', '.join('%s (%d)' % (u['name'].lower(), u['seen']) for u in out)}.",
         f"- La meta es {GOAL}: salen a unos {GOAL / len(pairs):.1f} diseños de verdad distintos por pareja. No hay {GOAL} usos: hay {len(uses)}.", "",
         "## Los usos, con sus campos", "", "«Visto» = en cuántas fichas aparece. Los campos son los que se rellenan; el diseño se edita entero.", ""]
    fam = {}
    for u in uses.values():
        fam.setdefault(u["family"], []).append(u)
    for f in sorted(fam, key=lambda f: -sum(u["seen"] for u in fam[f])):
        n += [f"### {f[:1].upper() + f[1:]}", "", "| Uso | Campos | Formatos | Visto |", "|---|---|---|---|"]
        for u in sorted(fam[f], key=lambda u: -u["seen"]):
            n.append(f"| {u['name']} | {', '.join(u['fields'])} | {', '.join(u['formats'])} | {u['seen']} |")
        n.append("")
    n += ["## Por espacio", ""]
    for s in sorted(d["spaces"], key=lambda s: -len([u for u in s["uses"] if u in uses])):
        mine = [u for u in s["uses"] if u in uses]
        n += [f"**{s['name']}** · {len(mine)} usos: " + ", ".join(f"{uses[u]['name'].lower()}" for u in mine) + ".", ""]
    return "\n".join(n)


if __name__ == "__main__":
    data = load()
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text(data))
    u, p = counts(data)
    print(len(u), "usos ·", len(p), "parejas ·", OUT)
