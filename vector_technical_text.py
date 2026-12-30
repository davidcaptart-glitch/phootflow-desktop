"""VECTOR · los textos y las cotas de un DXF o un DWG (D-531), como texto editable y dibujo de siempre.

- `font_plan(rep)` (con Qt, en el hilo de la ventana): qué letra le toca a cada texto y lo que miden sus mayúsculas. Las letras de trazo de
  AutoCAD (.shx) no existen fuera de él: van con la más parecida que haya, y el informe lo dice.
- `text_nodes(textos, matriz, plan)`: cada texto como nodo de texto, con su alto, giro, alineación, ancho y espejo.
- `dimension_groups(rep, …)`: cada cota que trae su dibujo, un grupo con sus líneas, sus flechas y su número. Van en una capa **normal**,
  «Cotas»: en la técnica, sus líneas contarían como contornos de la pieza. Cada grupo guarda en `cad` lo que decía el archivo y la huella
  de su dibujo: si nadie lo ha tocado, vuelve al DXF como cota; si no, como lo que se ve.
- `outgoing(doc)`: al revés, los textos y las cotas del documento en mm para `sketch2d.dxf.write`."""
from __future__ import annotations

import functools
import hashlib
import json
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


@functools.lru_cache(maxsize=256)
def _cap(family: str, weight: int, italic: bool) -> float:
    from PySide6.QtGui import QFont, QFontMetricsF
    f = QFont(family)
    f.setPixelSize(100)
    f.setWeight(QFont.Weight(weight))
    f.setItalic(italic)
    c = QFontMetricsF(f).capHeight() / 100
    return c if 0.3 < c < 1.2 else CAP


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
    st = styles.get(t["style"].upper()) or {}
    n = VM.text(t["text"], 0.0, 0.0, VM.style(fill=VTE.INK["stroke"]), family=fam, size=size, weight=700 if t["bold"] or st.get("bold") else 400, italic=bool(t["italic"] or st.get("italic")),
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
    n["cad_font"] = {"family": fam, "font": wanted(t, styles)}      # al guardar vuelve a pedir su letra, si no la has cambiado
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
    out, back = [], VB.inv(Mx)
    for g in draws:
        kids = []
        for e in g["ents"]:
            n = VB.entity_node(VB.transform(e, Mx), VTE.ink())
            if n is not None:
                n["cad_sketch"] = n.pop("sketch")          # dibujo, no geometría de la pieza; al guardar, el arco sigue siendo un arco
                kids.append(n)
        for ps in g["fills"]:
            kids.append(VM.path([{"nodes": [VM.corner(*VB.ap(Mx, p)) for p in ps], "closed": True}], VM.style(fill=VTE.INK["stroke"], stroke=None), "Flecha"))
        words = text_nodes(g["texts"], Mx, plan, styles)
        kids += words
        if kids:
            what = "Flecha" if g.get("kind") == "leader" else "Cota"
            grp = VM.group(kids, name=f"{what} {words[0]['text']}".replace("\n", " ")[:40] if words else what)
            grp["cad"] = {"kind": g.get("kind", "dim"), "layer": g["layer"]}
            if g.get("dim"):
                grp["cad"].update(dim=g["dim"], sig=_drawing_sig(_drawing(grp, back, None)))
            out.append(grp)
    return out


# ------------------------------------------------------------------ al guardar

def _text_lines(n: dict, Mx, lost: list | None) -> list[dict]:
    """Un nodo de texto como líneas TEXT en mm (el DXF R12 no tiene párrafos)."""
    if n.get("on_path") or not str(n.get("text", "")).strip():
        if n.get("on_path") and lost is not None:
            lost.append("Textos en un trazado")
        return []
    M = VB.mul(Mx, n.get("transform", VM.IDENTITY))
    size, wt, it = float(n["size"]), int(n.get("weight", 400)), bool(n.get("italic"))
    u, v = (M[0], M[1]), (-M[2], -M[3])
    lu = math.hypot(*u)
    det = u[0] * v[1] - u[1] * v[0]
    if not (lu > 1e-12 and abs(det) > 1e-18 and size > 0):
        return []
    up = abs(det) / lu                                              # lo que sube una unidad, a escuadra con el renglón
    slant = math.degrees(math.atan2((u[0] * v[0] + u[1] * v[1]) / lu, up))
    font = n.get("cad_font") or {}
    font = font["font"] if font.get("family") == n["family"] and font.get("font") else n["family"]
    shx = font.lower().endswith(".shx")
    base = {"h": size * _cap(n["family"], wt, it) * up, "ang": math.degrees(math.atan2(u[1], u[0])) % 360.0, "wide": lu / up, "flip": det < 0,
            "slant": slant if abs(slant) > 1e-6 else 0.0, "ax": {"center": 0.5, "right": 1.0}.get(n.get("align"), 0.0),
            "file": font if shx else next((k for k, f in FILES.items() if f == font), font.lower().replace(" ", "")) + ".ttf",
            "family": "" if shx else font, "bold": wt >= 600, "italic": it}
    out = []
    for i, line in enumerate(str(n["text"]).split("\n")):
        if not line.strip():
            continue
        x, y = float(n["x"]), float(n["y"]) + i * float(n.get("line_height", 1.2)) * size
        q = list(VB.ap(M, (x, y)))
        w = _width(n, line) * size * base["ax"]
        out.append(dict(base, text=line, q=q, p=list(VB.ap(M, (x - w, y)))))
    return out


def _is_fill(n: dict) -> bool:
    st = n.get("style") or {}
    s = n.get("subs") or ()
    return bool(n["type"] == "path" and st.get("fill") and not st.get("stroke") and len(s) == 1 and s[0].get("closed") and 3 <= len(s[0]["nodes"]) <= 4
                and all(c["p"] == c["i"] == c["o"] for c in s[0]["nodes"]))


def _drawing(grp: dict, Mx, lost: list | None) -> dict:
    """Lo que se ve en un grupo, en mm: {ents, fills, texts}."""
    out = {"ents": [], "fills": [], "texts": []}

    def walk(n, M):
        if not n.get("visible", True):
            return
        if n["type"] == "text":
            out["texts"] += _text_lines(n, M, lost)
            return
        M = VB.mul(M, n.get("transform", VM.IDENTITY))
        if n["type"] == "group":
            for c in n.get("children", ()):
                walk(c, M)
        elif _is_fill(n):
            out["fills"].append([list(VB.ap(M, c["p"])) for c in n["subs"][0]["nodes"]])
        else:
            data = n.get("cad_sketch")
            exact = data and data.get("sig") == VB._sig(n)
            ents = [{k: v for k, v in data.items() if k not in ("v", "sig")}] if exact else VB.node_entities(n)
            if not ents and lost is not None:
                lost.append(VM.TYPE_NAMES.get(n["type"], n["type"]))
            out["ents"] += [VB.transform(e, M) for e in ents]
    walk(grp, Mx)
    return out


def _drawing_sig(d: dict) -> str:
    def flat(x):
        if isinstance(x, bool) or x is None or isinstance(x, str):
            return x
        if isinstance(x, (int, float)):
            return round(float(x), 3) + 0.0
        if isinstance(x, dict):
            return {k: flat(v) for k, v in x.items() if k not in ("id", "pids", "from")}
        return [flat(v) for v in x]
    return hashlib.sha1(json.dumps(flat(d), sort_keys=True).encode()).hexdigest()[:16]


def is_dimension_layer(L: dict) -> bool:
    """La capa normal de las cotas: la que hizo VECTOR al abrir un plano (en los dibujos de antes, por su nombre)."""
    return not VTE.is_technical(L) and (bool(L.get("cad_dims")) or L.get("name") == DIM_LAYER or any(c.get("cad") for c in L.get("children", ())))


def outgoing(doc: dict) -> dict:
    """Los textos de las capas técnicas a la vista y lo de la capa «Cotas», en mm: {texts, drawings, lost: {qué: cuántos}, lines}."""
    texts, draws, lost, many = [], [], [], 0
    root = doc["root"].get("transform", VM.IDENTITY)
    tops = [L for L in VTE.technical_layers(doc) if L.get("visible", True)]

    def walk(n, M, layer):
        nonlocal many
        if not n.get("visible", True):
            return
        if n["type"] == "group":
            M = VB.mul(M, n.get("transform", VM.IDENTITY))
            for c in n.get("children", ()):
                walk(c, M, layer)
        elif n["type"] == "text":
            got = _text_lines(n, M, lost)
            many += len(got) > 1
            texts.extend(dict(x, layer=layer) for x in got)
    for L in tops:
        walk(L, VB.mul(VB.px_to_mm(L["sketch_meta"]["origin"]), root), L.get("dxf_layer") or L.get("name") or "0")
    if tops:
        to_mm = VB.mul(VB.px_to_mm(tops[-1]["sketch_meta"]["origin"]), root)
        for L in VM.layers(doc):
            if not L.get("visible", True) or not is_dimension_layer(L):
                continue
            M = VB.mul(to_mm, L.get("transform", VM.IDENTITY))
            for c in L.get("children", ()):
                if not c.get("visible", True):
                    continue
                if c["type"] == "text":
                    walk(c, M, L["name"])
                    continue
                d = _drawing(c, M, lost)
                if not (d["ents"] or d["fills"] or d["texts"]):
                    continue
                cad = c.get("cad") or {}
                dim = cad.get("dim") if cad.get("sig") and cad["sig"] == _drawing_sig(d) else None
                draws.append(dict(d, kind=cad.get("kind", "dim"), layer=cad.get("layer") or L["name"], dim=dim))
    left = {}
    for k in lost:
        left[k] = left.get(k, 0) + 1
    return {"texts": texts, "drawings": draws, "lost": left, "many": many}


def points(rep: dict) -> list[list[float]]:
    """Todo lo que ocupan los textos y las cotas (mm), para el tamaño de la mesa."""
    out = [q for t in all_texts(rep) for q in CT.box(t)]
    for g in rep.get("dim_draw") or ():
        for e in g["ents"]:
            out += [list(e[k]) for k in ("a", "b", "c", "p") if k in e and isinstance(e[k], (list, tuple))]
    return out


def counts(rep: dict) -> dict:
    """{own, changed: {letra: cuántos}, mixed, dims, dims_loose, leaders} para el informe."""
    plan, styles = rep.get("fonts") or {}, rep.get("styles") or {}
    own, changed = 0, {}
    for t in rep.get("texts") or ():
        w = wanted(t, styles)
        if (plan.get(w) or (0, 0, False))[2]:
            own += 1
        else:
            changed[w] = changed.get(w, 0) + 1
    drawn = sum(g.get("kind") != "leader" for g in rep.get("dim_draw") or ())
    return {"own": own, "changed": changed, "mixed": sum(t["mixed"] for t in rep.get("texts") or ()), "dims": drawn, "leaders": len(rep.get("dim_draw") or ()) - drawn,
            "dims_loose": max(0, int(rep.get("dims") or 0) - drawn)}
