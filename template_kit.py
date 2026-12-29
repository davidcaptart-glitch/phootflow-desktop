"""Biblioteca de plantillas de GRAPHICS como datos (D-434/D-435): composición + estilo + receta → diseño de GRAPHICS.

- `assets/graphics/kit/composiciones.json`: dónde va cada pieza, en unidades de 1080 de ancho, para cada medida
  (`post` 4:5, `square`, `story`, `a3`). Los colores y las letras se nombran por su papel, nunca por su valor.
- `assets/graphics/kit/estilos.json`: qué color y qué letra es cada papel, y cómo se trata.
- `assets/graphics/kit/recetas.json`: uso + espacio + composición + estilo + textos → una plantilla.

El texto se coloca por la letra, no por la caja: `y` es el borde alto de las mayúsculas de la primera línea
(o, con `"at": "base"`, la línea base de la última). La caja admite `lines` líneas; lo que no cabe baja de tamaño (D-426).
"""
from __future__ import annotations

import copy
import functools
import json
import os

import graphics_engine as G
import graphics_versions as GV
import template_art as TA

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(HERE, "assets", "graphics", "kit")
FONTS = os.path.join(HERE, "assets", "graphics", "fuentes")
OUT = os.path.join(HERE, "assets", "graphics", "plantillas")
UNIT = 1080.0
SIZES = {"post": ("Post 4:5", 1080, 1350), "square": ("Cuadrado", 1080, 1080), "story": ("Historia", 1080, 1920), "a3": ("Cartel A3", 3508, 4961)}
VERSIONS = ("square", "story", "a3")


def tall(size: str) -> float:
    """El alto de la página en unidades de 1080 de ancho."""
    _, w, h = SIZES[size]
    return h * UNIT / w


@functools.lru_cache(maxsize=1)
def register_fonts() -> tuple:
    """Da a Qt las letras que vienen con el programa (`graphics_fonts`) y devuelve sus familias."""
    import graphics_fonts
    return graphics_fonts.load()


def load(name: str) -> dict:
    """{id: ficha} de la biblioteca: `<nombre>.json` y los lotes, `<nombre>_*.json`."""
    out = {}
    for file in sorted(os.listdir(KIT)):
        if file == name + ".json" or file.startswith(name + "_") and file.endswith(".json"):
            with open(os.path.join(KIT, file), encoding="utf-8") as f:
                for x in json.load(f)["items"]:
                    if x["id"] in out:
                        raise ValueError(f"«{x['id']}» está dos veces en la biblioteca ({file}).")
                    out[x["id"]] = {**x, "file": file[:-5]}
    return out


# ------------------------------------------------------------------ piezas
def _color(style: dict, c):
    """«ink» → #RRGGBB; «ink/40» = con 40 % de opacidad; un color escrito se queda igual. «=tee» = la palabra «tee», no un color."""
    if isinstance(c, list):
        return [_color(style, x) for x in c]
    if not isinstance(c, str) or c.startswith("#"):
        return c
    if c.startswith("="):
        return c[1:]
    name, _, a = c.partition("/")
    if name not in style["colors"]:
        raise KeyError(f"El estilo «{style['id']}» no tiene el color «{name}».")
    return style["colors"][name] + (f"{round(int(a) * 2.55):02X}" if a else "")


def _cap(el: dict) -> tuple:
    """(alto de la caja, borde alto y borde bajo de una mayúscula) de una línea de ese texto."""
    one = {**el, "text": "H", "w": 9000.0, "runs": None}
    r = G.text_outline(one).boundingRect()
    return G.text_height(one), r.top(), r.bottom()


def _width(el: dict) -> float:
    """Hasta dónde llega su línea más larga, sin partirla."""
    return max(G.text_outline({**el, "text": t, "w": 90000.0, "runs": None, "align": "left"}).boundingRect().right() for t in el["text"].split("\n") if t.strip())


def _text(el: dict, box: dict, s: float) -> dict:
    """Tamaño, sitio y tope de un texto en una medida."""
    e = {**el, "fit_w": True, "w": box["w"] * s, "size": box["size"] * s}
    e.pop("fit_h", None)
    e.pop("size_max", None)
    if box.get("fill"):                                                                      # a todo el ancho, sin pasar de `size`
        e["size"] = round(min(e["size"], e["size"] * e["w"] * .985 / max(_width(e), 1.0)), 2)
    one, top, bottom = _cap(e)
    n = int(box.get("lines", 1))
    room = G.text_height({**e, "text": "\n".join("H" * n), "runs": None})
    e["size_max"], e["fit_h"] = e["size"], round(room + 1.0, 2)
    y = box["y"] * s
    G.fit_text(e)
    if box.get("at") == "base":
        e["y"] = y - (e["h"] - (one - bottom) * e["size"] / e["size_max"])
    else:
        e["y"] = y - top * e["size"] / e["size_max"]
    e["x"] = box["x"] * s
    return {k: round(e[k], 2) for k in ("x", "y", "w", "h", "size", "size_max", "fit_h")}


def _boxes(p: dict, size: str) -> dict | None:
    """El sitio de una pieza en una medida; el A3 sale del post si no dice otra cosa (`pin`: a qué borde se agarra)."""
    b = p.get(size)
    if b is None and size == "a3" and p.get("post"):
        b = dict(p["post"])
        extra = tall("a3") - tall("post")
        pin = p.get("pin", "top")
        if pin == "stretch":
            b["h"] += extra
        else:
            b["y"] += {"top": 0, "mid": extra / 2, "bottom": extra}[pin]
        return b
    if b in (None, False):
        return None
    return {**(p.get("post") or {}), **b}


def place(p: dict, el: dict, size: str) -> dict:
    """Geometría de una pieza en una medida (`hidden` si esa medida no la lleva)."""
    b = _boxes(p, size)
    if b is None:
        return {"hidden": True}
    s = SIZES[size][1] / UNIT
    if el["type"] == "text":
        g = _text(el, b, s)
    else:
        g = {k: round(b[k] * s, 2) for k in ("x", "y", "w", "h")}
        for k in ("radius", "stroke_w"):
            if k in b or el.get(k):
                g[k] = round(b.get(k, p.get(k, 0)) * s, 2)
    g["rot"] = float(b.get("rot", 0.0))
    g["hidden"] = False
    return g


def _element(d: dict, p: dict, style: dict, texts: dict, rid: str) -> dict:
    kind, name = p["kind"], p.get("name") or p["id"]
    base = {"id": f"{rid}-{p['id']}", "name": name, "role": p.get("role", "free")}
    if kind == "text":
        f = style["fonts"][p.get("font", "text")]
        el = G.text_el(d, str(texts[p["id"]]), h=10.0, font=f["family"], bold=bool(f.get("bold")), italic=bool(f.get("italic")), align=p.get("align", "left"),
                       line=p.get("line", f.get("line", 1.15)), spacing=p.get("spacing", f.get("spacing", 0.0)), upper=bool(p.get("upper", f.get("upper"))),
                       color=_color(style, p["color"]))
        for k in ("curve", "outline_w", "stretch"):
            if k in p:
                el[k] = p[k]
        if p.get("outline"):
            el["outline"] = _color(style, p["outline"])
        if p.get("shadow"):
            el["shadow"] = {**p["shadow"], "color": _color(style, p["shadow"]["color"])}
    elif kind == "art":
        el = G.vector_el(TA.ART[p["art"]](**{k: _color(style, v) for k, v in p.get("args", {}).items()}), 0, 0, 10, 10)
    elif kind == "qr":
        el = G.qr_el(d, str(texts[p["id"]]), _color(style, p["color"]), _color(style, p.get("back", "#FFFFFF")))
    elif kind == "photo":
        el = G.image_el(d, "", **{k: p[k] for k in ("zoom", "fx", "fy", "bw", "clip", "radius") if k in p})
        el["slot"] = p.get("slot", "photo")
    else:
        el = G.shape_el(d, p.get("shape", "rect"), fill=_color(style, p.get("fill", "#00000000")), stroke=_color(style, p.get("stroke", "#00000000")),
                        stroke_w=float(p.get("stroke_w", 0)), radius=float(p.get("radius", 0)))
        if p.get("grad"):
            el["grad"] = {k: _color(style, v) for k, v in p["grad"].items()}
    if "opacity" in p:
        el["opacity"] = p["opacity"]
    el.update(base)
    return el


# ------------------------------------------------------------------ la plantilla
def build(recipe: dict, comps=None, styles=None, texts=None) -> dict:
    """El diseño de una receta, con sus cuatro medidas. `texts` cambia los textos de ejemplo (para probar otros)."""
    register_fonts()
    comp, style = (comps or load("composiciones"))[recipe["composition"]], (styles or load("estilos"))[recipe["style"]]
    words = {**recipe["texts"], **(texts or {})}
    _, w, h = SIZES["post"]
    d = G.new_design(w, h, name=recipe["name"], bg=_color(style, comp["bg"]))
    d["id"] = recipe["id"]
    d["created"] = d["modified"] = 0
    parts = [(p, _element(d, p, style, words, recipe["id"])) for p in comp["parts"]]
    d["elements"] = [e for _, e in parts]
    for e in d["elements"]:
        if e["type"] == "text":
            e["fit_w"] = True
    G.sync_page(d)
    for p, e in parts:
        g = place(p, e, "post")
        if g.get("hidden"):                                                                  # solo existe en otra medida: se guarda con la de allí
            alt = next(z for z in VERSIONS if _boxes(p, z))
            g = {**place(p, e, alt), "hidden": True}
        e.update(g)
    for i, z in enumerate(VERSIONS):
        name, vw, vh = SIZES[z]
        v = GV.add(d, name, vw, vh, placer=lambda _d, _w, _h, z=z: {e["id"]: place(p, e, z) for p, e in parts})
        old, v["id"] = v["id"], z
        v["created"] = v["updated"] = 0
        assert old != z
    for k in list((d.get("version_added") or {})):
        d["version_added"][k] = 0
    return d


_USES: dict = {}


def use_name(use: str) -> str:
    """El nombre de un uso («partido» → «Partido»), de `usos.json`."""
    if not _USES:
        with open(os.path.join(KIT, "usos.json"), encoding="utf-8") as f:
            _USES.update({u["id"]: u["name"] for u in json.load(f)["uses"]})
    return _USES[use]


def fields(recipe: dict, comp: dict) -> list:
    """Los campos que se rellenan: cada uno con el nombre de su texto; ninguno bloqueado."""
    ids = {}
    for p in comp["parts"]:
        if p.get("field"):
            ids.setdefault(p["field"], []).append(f"{recipe['id']}-{p['id']}")
    label = {"title": "Título", "info": "Datos", "photo": "Foto", "colors": "Colores", "sponsor": "Patrocinador", "crest": "Escudo", "qr": "Enlace del QR", "photo2": "Segunda foto", "photo3": "Tercera foto"}
    out = [{"key": k, "label": label.get(k, k), "ids": v, "locked": False} for k, v in ids.items()]
    if "colors" not in ids:
        out.append({"key": "colors", "label": label["colors"], "ids": [], "locked": False})
    return out


def entry(recipe: dict, comps=None, styles=None) -> dict:
    comps, styles = comps or load("composiciones"), styles or load("estilos")
    e = {"id": recipe["id"], "name": recipe["name"], "trade": recipe["trade"], "tags": recipe["tags"], "locked": [],
         "design": build(recipe, comps, styles), "fields": fields(recipe, comps[recipe["composition"]]),
         "palette": [c for c in styles[recipe["style"]]["colors"].values()],
         "use": recipe["use"], "use_name": use_name(recipe["use"]), "space": recipe["space"], "composition": recipe["composition"], "style": recipe["style"]}
    if recipe.get("photo"):
        e["examples"] = {"photo": recipe["photo"]}
    if recipe.get("logos"):
        e["examples"] = {**e.get("examples", {}), **recipe["logos"]}
    e["thumb"] = f"miniaturas/{recipe['id']}.jpg"
    return e


def with_examples(d: dict, recipe: dict) -> dict:
    """El diseño con su foto de ejemplo puesta (para la vista y la hoja)."""
    d = copy.deepcopy(d)
    G.ensure_pages(d)
    logo = {f["key"]: f["ids"] for f in fields(recipe, load("composiciones")[recipe["composition"]])} if recipe.get("logos") else {}
    for e in d["elements"]:
        if e["type"] == "image" and e.get("slot") == "photo" and recipe.get("photo"):
            e["path"] = os.path.join(OUT, recipe["photo"])
        for field, file in (recipe.get("logos") or {}).items():                              # los logos, por su campo
            if e["id"] in logo.get(field, []):
                e["path"] = os.path.join(OUT, file)
    G.sync_page(d)
    return d
