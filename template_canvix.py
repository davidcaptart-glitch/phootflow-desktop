"""Plantillas que parten de diseños de Canvix (MIT, © 2026 Ashiq Hussain Mir, github.com/mir-ashiq/canvix), rehechas para GRAPHICS.

`original.json` = las piezas de los diseños elegidos tal como están allí (sitio, color y texto en inglés); `cambios.json` = lo nuestro:
textos en español, letras incluidas con el programa, dibujos propios en lugar de emojis, huecos de foto y retoques de sitio.
`build(id)` junta las dos cosas en un diseño de GRAPHICS a su medida real. Sin ventanas."""
from __future__ import annotations

import json
import os

import graphics_engine as G
import template_art as TA
import template_kit as K

HERE = os.path.join(os.path.dirname(K.KIT), "canvix")
ORIGIN = {"project": "Canvix", "url": "https://github.com/mir-ashiq/canvix", "license": "MIT", "copyright": "© 2026 Ashiq Hussain Mir"}
# Las letras de allí → las que vienen con el programa (todas en su peso de verdad: la negrita pasa a ser una letra gruesa).
FONTS = {"Inter": "Work Sans", "Lora": "Spectral", "Playfair Display": "Young Serif", "Cormorant Garamond": "Crimson Text", "DM Mono": "JetBrains Mono",
         "Outfit": "Jost", "Quicksand": "Baloo 2", "Bodoni Moda": "Prata", "Abril Fatface": "Young Serif", "Montserrat": "Jost", "Space Mono": "Courier Prime"}
BOLD = {"Inter": "Archivo Black", "Space Grotesk": "Archivo Black", "Outfit": "Archivo Black", "Manrope": "Archivo Black", "Archivo": "Archivo Black",
        "Montserrat": "Archivo Black", "Cormorant Garamond": "Young Serif", "Quicksand": "Chewy", "DM Mono": "JetBrains Mono"}
WIDER = {"Archivo Black": .90, "JetBrains Mono": .94}                                           # más anchas que las de allí: bajan un poco


def _json(name: str) -> dict:
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def load() -> dict:
    """{id: ficha} con la original dentro (`source`)."""
    src = _json("original.json")["templates"]
    return {x["id"]: {**x, "source": src[x["from"]]} for x in _json("cambios.json")["templates"]}


def _font(e: dict, t: dict) -> tuple:
    f = e["fontFamily"]
    own = (t.get("fonts") or {}).get(f + ("*" if e.get("bold") else ""))
    out = own or (BOLD.get(f) if e.get("bold") else None) or FONTS.get(f, f)
    return out, (1.0 if own else WIDER.get(out, 1.0))


def _shape(d: dict, e: dict, k: float) -> dict:
    none = "#00000000"
    fill, stroke = e.get("fill", none), e.get("stroke") or none
    return G.shape_el(d, e.get("shape", "rect"), fill=none if fill == "transparent" else fill, stroke=stroke, stroke_w=float(e.get("strokeWidth", 0) if stroke != none else 0) * k,
                      radius=float(e.get("cornerRadius", 0)) * k, opacity=float(e.get("opacity", 1.0)))


def build(t: dict) -> dict:
    """El diseño de una ficha: una página por página, a su medida."""
    K.register_fonts()
    src, z = t["source"], t["size"]
    d = G.new_design(z["w"], z["h"], z.get("unit", "px"), t["name"], "#FFFFFF")
    d["id"], d["created"], d["modified"] = t["id"], 0, 0
    k = d["w"] / src["width"]
    H = d["h"] / k                                                                             # el alto de aquí, en unidades de allí
    grow = H / src["height"] if t.get("stretch") else 1.0
    drop, texts, box, color, names, swap = set(t.get("drop", [])), t["texts"], t.get("box", {}), t.get("color", {}), t.get("names", {}), t.get("swap", {})
    pages = []
    for n, page in enumerate(src["pages"]):
        els = []

        def put(key, el, g, name, role="free"):
            x, y, w, h = g[:4]
            el.update(id=f"{t['id']}-{key.replace('.', '-')}", name=name, role=role, x=round(x * k, 2), y=round(y * k, 2), w=round(w * k, 2), h=round(h * k, 2))
            if el["type"] == "text":                                                             # si se escribe más, la letra baja para caber en su sitio
                el["fit_w"] = True                                                              # también a lo ancho, si es una palabra sola
                el["h"] = round(G.text_height(el), 2)
                el["fit_h"], el["size_max"] = round(el["h"] * 1.02 + .01, 2), el["size"]
            els.append(el)

        def extra(when):
            for i, a in enumerate(t.get("add", [])):
                if a["page"] != n or a.get("after") != when:
                    continue
                key = a.get("id") or f"{n}.x{i}"
                if a["kind"] == "art":
                    el = G.vector_el(TA.ART[a["art"]](**a.get("args", {})), 0, 0, 10, 10, opacity=float(a.get("opacity", 1)))
                elif a["kind"] == "photo":
                    el = G.image_el(d, "", radius=float(a.get("radius", 0)) * k)
                    el["slot"], el["fy"] = a.get("slot", "photo"), float(a.get("fy", .5))
                elif a["kind"] == "text":
                    el = _text(d, a, k, a["font"], a["box"][4], texts[key].split("|", 1)[1])
                else:
                    el = _shape(d, a, k)
                put(key, el, a["box"], a.get("name") or texts[key].split("|", 1)[0], a.get("role", "info" if a["kind"] == "text" else "free"))
        extra(None)
        for i, e in enumerate(page["elements"]):
            key = f"{n}.{i}"
            if key not in drop and e["kind"] in ("text", "shape", "line"):                      # los iconos y emojis de allí se cambian por dibujos nuestros
                g = list(box.get(key) or (e["x"], e["y"] * grow, e["width"], e["height"] if e["kind"] != "shape" else e["height"] * grow))
                part = "stroke" if e["kind"] == "line" else "fill"
                e = {**e, part: color.get(key) or swap.get(e.get(part), e.get(part, "transparent"))}
                if e["kind"] == "text":
                    name, words = texts[key].split("|", 1)
                    fam, q = _font(e, t)
                    el = _text(d, e, k, fam, g[4] if len(g) > 4 else e["fontSize"] * q, words)
                    put(key, el, g, name, "title" if key in t.get("title", []) else "info")
                elif e["kind"] == "line":
                    w = max(float(e.get("strokeWidth", 2)), 1)
                    put(key, G.shape_el(d, "rect", fill=e["stroke"], stroke="#00000000", stroke_w=0.0), (g[0], g[1], g[2], w), names.get(key, "Línea"))
                else:
                    put(key, _shape(d, e, k), g, names.get(key, "Forma"))
            extra(key)
        b = (t.get("bg") or {}).get(str(n)) or page["bg"]
        pages.append({"bg": b, "elements": els})
    d["pages"], d["page"], d["elements"], d["bg"] = pages, 0, pages[0]["elements"], pages[0]["bg"]
    G.ensure_pages(d)
    return d


def _text(d: dict, e: dict, k: float, font: str, size: float, words: str) -> dict:
    return G.text_el(d, words, h=10.0, font=font, bold=False, italic=False, align=e.get("align") or "left", size=round(size * k, 2), color=e["fill"],
                     line=float(e.get("lineHeight", 1.2)) / 1.12, spacing=round(min(float(e.get("letterSpacing", 0)) * 20 / e.get("fontSize", 20), 5), 2), w=e.get("width", 100) * k)


def fields(t: dict, d: dict) -> list:
    """Título, datos, fotos y colores; ninguno bloqueado."""
    els = [e for p in d["pages"] for e in p["elements"]]
    out = []
    for key, label, pick in (("title", "Título", lambda e: e["type"] == "text" and e["role"] == "title"), ("info", "Datos", lambda e: e["type"] == "text" and e["role"] != "title"),
                             ("photo", "Foto", lambda e: e["type"] == "image" and e.get("slot") == "photo"), ("crest", "Logo", lambda e: e["type"] == "image" and e.get("slot") == "logo")):
        ids = [e["id"] for e in els if pick(e)]
        if ids:
            out.append({"key": key, "label": label, "ids": ids, "locked": False})
    return out + [{"key": "colors", "label": "Colores", "ids": [], "locked": False}]


def palette(d: dict) -> list:
    out = []
    for p in d["pages"]:
        for c in [p["bg"]] + [e.get("fill") or e.get("color") for e in p["elements"] if e["type"] in ("shape", "text")]:
            if isinstance(c, str) and c.startswith("#") and c not in out and len(c) == 7:
                out.append(c)
    return out


def entry(t: dict) -> dict:
    d = build(t)
    return {"id": t["id"], "name": t["name"], "trade": t["trade"], "tags": t["tags"], "locked": [], "design": d, "fields": fields(t, d), "palette": palette(d), "use": t["use"], "use_name": K.use_name(t["use"]),
            "space": t["space"], "origin": {**ORIGIN, "template": t["from"]}, "thumb": f"miniaturas/{t['id']}.jpg", **({"notice": t["notice"]} if t.get("notice") else {}), **({"examples": t["examples"]} if t.get("examples") else {})}


def with_examples(d: dict, t: dict) -> dict:
    """El diseño con sus fotos de ejemplo (solo para la vista y la hoja)."""
    import copy
    d = copy.deepcopy(d)
    todo = {"photo": list((t.get("examples") or {}).get("photos", []) or filter(None, [(t.get("examples") or {}).get("photo")])), "logo": list(filter(None, [(t.get("examples") or {}).get("crest")]))}
    for p in d["pages"]:
        for e in p["elements"]:
            if e["type"] == "image" and todo.get(e.get("slot")):
                q = todo[e["slot"]]
                e["path"] = os.path.join(K.OUT, q[0])
                q.append(q.pop(0))
    d["elements"] = d["pages"][0]["elements"]
    return d


LONG = 1.3


def m_(v: dict) -> float:
    """El margen que un texto no pisa."""
    return .018 * v["w"]


def check(t: dict, cache=None) -> list:
    """Lo que se puede medir: nada fuera, textos que no se pisan (tampoco si uno se alarga un 30 %: baja de letra), contraste, letras y nombres."""
    import template_check as TC
    cache, out = cache or G.ImageCache(), []
    d = build(t)
    keys = {f"{n}.{i}" for n, p in enumerate(t["source"]["pages"]) for i, e in enumerate(p["elements"]) if e["kind"] == "text"} - set(t.get("drop", []))
    out += [f"{x}: falta su texto en español" for x in sorted(keys - set(t["texts"]))]
    if t.get("examples"):
        d = with_examples(d, t)
    own = set(K.register_fonts())
    for n, v in enumerate(G.page_views(d)):
        v.pop("pages", None)
        v = {**v, "pages": [{"bg": v["bg"], "elements": v["elements"]}], "page": 0}
        tx = [e for e in v["elements"] if e["type"] == "text"]
        for e in tx:
            x, y, w, h = TC.ink(e)
            m = m_(v)
            if x < m or y < m or x + w > v["w"] - m or y + h > v["h"] - m:
                out.append(f"p{n + 1} · {e['name']}: demasiado al borde")
            if e["font"] not in own:
                out.append(f"p{n + 1} · {e['name']}: la letra {e['font']} no viene con el programa")
        ink = {e["id"]: TC.ink(e) for e in tx}
        eps = 4 * (v["w"] / 1240) ** 2
        for i, a in enumerate(tx):
            for b in tx[i + 1:]:
                if TC._overlap(ink[a["id"]], ink[b["id"]]) > eps:
                    out.append(f"p{n + 1} · {b['name']} pisa a {a['name']}")
        for a in tx:                                                                         # cada texto, él solo, un 30 % más largo
            q = G.fit_text({**a, "text": TC.longer(a["text"], LONG)})
            if q["text"] == a["text"]:
                continue
            x, y, w, h = z = TC.ink(q)
            hit = [b["name"] for b in tx if b is not a and TC._overlap(z, ink[b["id"]]) > eps]
            if hit or y + h > v["h"] - m_(v) or x < m_(v) or x + w > v["w"] - m_(v):
                out.append(f"p{n + 1} · {a['name']}, más largo: " + (f"pisa a {hit[0]}" if hit else "se sale"))
        out += [f"p{n + 1} · {f['name']}: {f['text']}" for f in TC.contrast({**v, "w": v["w"]}, "post", cache)]
    return out
