"""VECTOR · los textos y las cotas de un DXF o un DWG (D-531), como texto editable y dibujo de siempre.

- `font_plan(rep)` (con Qt, en el hilo de la ventana): qué letra le toca a cada texto y lo que miden sus mayúsculas. Las letras de trazo de
  AutoCAD (.shx) no existen fuera de él: van con la más parecida que haya, y el informe lo dice.
- `text_nodes(textos, matriz, plan)`: cada texto como nodo de texto, con su alto, giro, alineación, ancho y espejo.
- `dimension_groups(rep, …)`: cada cota que trae su dibujo, un grupo con sus líneas, sus flechas y su número. Van en una capa **normal**,
  «Cotas»: en la técnica, sus líneas contarían como contornos de la pieza."""
from __future__ import annotations

import math
import os

import vector_model as VM
import vector_technical as VTE
from sketch2d import cadtext as CT
from sketch2d import vector_bridge as VB

DIM_LAYER = "Cotas"
FALLBACK = VM.TEXT_DEFAULTS["family"]
CAP = 0.7                             # alto de una mayúscula en tamaños de letra, si no se puede medir
FILES = {"arial": "Arial", "arialbd": "Arial", "ariali": "Arial", "arialn": "Arial Narrow", "ariblk": "Arial Black", "times": "Times New Roman",
         "cour": "Courier New", "calibri": "Calibri", "verdana": "Verdana", "tahoma": "Tahoma", "segoeui": "Segoe UI", "isocpeur": "ISOCPEUR",
         "isocteur": "ISOCTEUR", "cambria": "Cambria", "comic": "Comic Sans MS", "georgia": "Georgia", "trebuc": "Trebuchet MS"}


def all_texts(rep: dict) -> list[dict]:
    return list(rep.get("texts") or ()) + [t for g in rep.get("dim_draw") or () for t in g["texts"]]


def wanted(t: dict, styles: dict) -> str:
    """La letra que pide el archivo: una familia, o el nombre de su archivo."""
    if t["family"]:
        return t["family"]
    st = styles.get(t["style"].upper()) or {}
    f = os.path.basename(st.get("file", "").replace("\\", "/")).strip()
    stem, ext = os.path.splitext(f)
    return st.get("family") or (f if ext.lower() == ".shx" or not stem else FILES.get(stem.lower(), stem))


def font_plan(rep: dict, families=None) -> dict:
    """{letra pedida: (familia, alto de mayúscula, ¿es la suya?)}. `families`: las instaladas (pruebas)."""
    from PySide6.QtGui import QFont, QFontMetricsF
    if families is None:
        from PySide6.QtGui import QFontDatabase
        families = QFontDatabase.families()
    have = {f.lower().replace(" ", ""): f for f in families}
    out = {}
    for t in all_texts(rep):
        w = wanted(t, rep.get("styles") or {})
        if w in out:
            continue
        k = w.lower().replace(" ", "")
        fam = have.get(k) or have.get(os.path.splitext(k)[0] if k.endswith((".ttf", ".shx")) else "")
        own = bool(fam) and not k.endswith(".shx")
        if not fam:
            fam = have.get("isocpeur") if k.startswith("iso") else None
        fam = fam or FALLBACK
        f = QFont(fam)
        f.setPixelSize(100)
        cap = QFontMetricsF(f).capHeight() / 100
        out[w] = (fam, cap if 0.3 < cap < 1.2 else CAP, own)
    return out


def _width(n: dict, line: str) -> float:
    """Lo que mide una línea, en tamaños de letra."""
    from PySide6.QtGui import QFont, QFontMetricsF
    f = QFont(n["family"])
    f.setPixelSize(100)
    f.setWeight(QFont.Weight(n["weight"]))
    f.setItalic(n["italic"])
    return QFontMetricsF(f).horizontalAdvance(line) / 100


def _wrapped(n: dict, text: str, room: float) -> str:
    """Partido por palabras para que quepa en `room` (en tamaños de letra), como lo parte AutoCAD."""
    out = []
    for line in text.split("\n"):
        cur = ""
        for word in line.split(" "):
            new = f"{cur} {word}" if cur else word
            if cur and _width(n, new) > room:
                out.append(cur)
                cur = word
            else:
                cur = new
        out.append(cur)
    return "\n".join(out)


def text_node(t: dict, Mx, plan: dict, styles: dict) -> dict | None:
    """El nodo de texto. `Mx`: de mm a las coordenadas de la capa."""
    q = CT.place(t, Mx)
    h, wide = math.hypot(*q["v"]), math.hypot(*q["u"])
    if not (h > 1e-9 and wide > 1e-9):
        return None
    fam, cap, _ = plan.get(wanted(t, styles)) or (FALLBACK, CAP, False)
    size = h / cap
    n = VM.text(t["text"], 0.0, 0.0, VM.style(fill=VTE.INK["stroke"]), family=fam, size=size, weight=700 if t["bold"] else 400, italic=bool(t["italic"]),
                align={0.0: "left", 0.5: "center", 1.0: "right"}[t["ax"]], line_height=t["ls"] * cap)
    kx = wide / h
    if t["wrap"]:
        n["text"] = _wrapped(n, t["text"], t["wrap"] * h * cap / h * 1.02)
    if t["fit"]:
        w = _width(n, n["text"]) * size
        if w > 1e-9:
            if t["fit"][0] == "width":
                kx = q["fit"][1] / w
            else:                                          # todo a la vez: el alto también cambia
                n["size"] = size = size * q["fit"][1] / (w * kx)
                h = size * cap
    rows = n["text"].count("\n")
    total = h + rows * t["ls"] * h
    n["name"] = VM.text_name(n)
    y = {"base": 0.0, "top": h, "mid": h - total / 2, "bottom": h - total}[t["ay"]]        # de la primera línea, hacia abajo
    a = [x / wide for x in q["u"]]
    b = [-x / math.hypot(*q["v"]) for x in q["v"]]
    if abs(kx - 1) < 1e-6 and abs(a[0] - 1) < 1e-9 and abs(b[1] - 1) < 1e-9:              # derecho: sin matriz, más cómodo de mover
        n["x"], n["y"] = q["p"][0], q["p"][1] + y
        return n
    n["y"] = y
    n["transform"] = [a[0] * kx, a[1] * kx, b[0], b[1], q["p"][0], q["p"][1]]
    return n


def text_nodes(texts, Mx, plan: dict, styles: dict) -> list[dict]:
    return [n for n in (text_node(t, Mx, plan, styles) for t in texts) if n is not None]


def dimension_groups(draws, Mx, plan: dict, styles: dict) -> list[dict]:
    out = []
    for g in draws:
        kids = []
        for e in g["ents"]:
            n = VB.entity_node(VB.transform(e, Mx), VTE.ink())
            if n is not None:
                n.pop("sketch", None)                      # dibujo, no geometría de la pieza
                kids.append(n)
        for ps in g["fills"]:
            kids.append(VM.path([{"nodes": [VM.corner(*VB.ap(Mx, p)) for p in ps], "closed": True}], VM.style(fill=VTE.INK["stroke"], stroke=None), "Flecha"))
        words = text_nodes(g["texts"], Mx, plan, styles)
        kids += words
        if kids:
            out.append(VM.group(kids, name=f"Cota {words[0]['text']}".replace("\n", " ")[:40] if words else "Cota"))
    return out


def points(rep: dict) -> list[list[float]]:
    """Todo lo que ocupan los textos y las cotas (mm), para el tamaño de la mesa."""
    out = [q for t in all_texts(rep) for q in CT.box(t)]
    for g in rep.get("dim_draw") or ():
        for e in g["ents"]:
            out += [list(e[k]) for k in ("a", "b", "c", "p") if k in e and isinstance(e[k], (list, tuple))]
    return out


def counts(rep: dict) -> dict:
    """{own, changed: {letra: cuántos}, mixed, dims, dims_loose} para el informe."""
    plan, styles = rep.get("fonts") or {}, rep.get("styles") or {}
    own, changed = 0, {}
    for t in rep.get("texts") or ():
        w = wanted(t, styles)
        if (plan.get(w) or (0, 0, False))[2]:
            own += 1
        else:
            changed[w] = changed.get(w, 0) + 1
    drawn = len(rep.get("dim_draw") or ())
    return {"own": own, "changed": changed, "mixed": sum(t["mixed"] for t in rep.get("texts") or ()), "dims": drawn,
            "dims_loose": max(0, int(rep.get("dims") or 0) - drawn)}
