"""Material comercial de REAL ESTATE STUDIO (F6): ficha, folleto y publicación para redes. Sin ventanas.

Son **diseños de Graphics** (no exigen FLOW): se guardan en los diseños de Graphics y se abren allí para
retocarlos. Reglas:
- **Solo datos verificados con su fuente** (`model.FACTS` + `facts_source`): si los datos no dicen de dónde salen,
  no se ponen y se avisa. Lo que falta no se nombra. Superficies de estancias: solo las medidas por el usuario
  (`plans.totals`), nunca las dibujadas. Nada se deduce de las fotos ni se inventa texto comercial.
- Fotos: las elegidas (`pick` = yes); de una foto con resultados (HDR, perspectiva, luz) va el resultado más nuevo.
  Una imagen `composite` o `generative` lleva su aviso (`model.disclosure`) debajo, y el pie lo repite.
- Cada diseño recuerda de qué propiedad sale y la huella de sus datos (`d["realestate"]`); `outdated` avisa si
  los datos cambiaron después. Nunca se rehace solo: rehacer crea otro diseño.
"""
from __future__ import annotations

import hashlib
import json
import time

import graphics_engine as G
import realestate.model as RM
import realestate.plans as PL
from textos import coma

KINDS = {"sheet": "Ficha A4", "brochure": "Folleto (3 páginas)", "social": "Publicación para redes 4:5"}
ROOM_ORDER = ("fachada", "salon", "cocina", "comedor", "dormitorio", "bano", "terraza", "jardin", "piscina",
              "vistas")
INK, MUTED, WARN = "#1D2433", "#5B6475", "#8A5A00"
FONT = "Segoe UI"


# ------------------------------------------------------------------ qué va
def photos(doc: dict, n: int = 12) -> list[dict]:
    """Las elegidas, con el resultado más nuevo en lugar de su original, por estancia y valoración."""
    chosen = [x for x in RM.items(doc, "photo") if x["pick"] == "yes"]
    out = []
    for x in chosen:
        res = [y for y in RM.items(doc, "photo") if x["id"] in y["derived_from"]]
        out.append(max(res, key=lambda y: y["added"]) if res else x)
    seen, uniq = set(), []
    for x in out:
        if x["id"] not in seen:
            seen.add(x["id"])
            uniq.append(x)

    def rank(x):
        r = x["room"]
        return (ROOM_ORDER.index(r) if r in ROOM_ORDER else len(ROOM_ORDER), -x["rating"], x["added"])
    return sorted(uniq, key=rank)[:n]


def facts(doc: dict) -> tuple[list[str], str, list[str]]:
    """(líneas de datos, línea de la fuente, avisos). Sin fuente, sin datos."""
    lines = RM.fact_lines(doc)
    warns = []
    if lines and not doc["facts_source"].strip():
        warns.append("Los datos no dicen de dónde salen: no se ponen. Escribe la fuente (nota simple, cliente…).")
        lines = []
    t = PL.totals(doc)
    if t["measured_m2"] and doc["facts_source"].strip():
        lines.append(f"Estancias medidas: {PL.fmt_m2(t['measured_m2'])}")
    src = f"Datos: {doc['facts_source'].strip()}." if lines else ""
    return lines, src, warns


def signature(doc: dict) -> str:
    """Huella de lo que lleva el material: datos, fuente, características, dirección, fotos y planos."""
    data = [doc["name"], doc["address"], doc["facts"], doc["facts_source"], doc["features"],
            [x["id"] for x in photos(doc)], [(p["id"], [(r["name"], r["area_m2"]) for r in p["rooms"]])
                                             for p in PL.plans(doc)]]
    return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]


def plan_image(doc: dict) -> str:
    """El plano con estancias más nuevo (de `plans.save_render`), si lo hay."""
    xs = [x for x in RM.items(doc, "plan") if x["process"].get("op") == "plan"]
    return RM.item_path(doc, max(xs, key=lambda x: x["added"])) if xs else ""


# ------------------------------------------------------------------ piezas
def _text(d, text, x, y, w, size, bold=False, color=INK, align="left"):
    el = G.text_el(d, text, "body", x=x, y=y, w=w, size=round(size, 1), bold=bold, color=color, align=align,
                   font=FONT)
    d["elements"].append(el)
    return el


def _photo(d, doc, x_item, x, y, w, h, notes: list[str]):
    el = G.base_el("image", x, y, w, h, path=RM.item_path(doc, x_item), zoom=1.0, fx=0.5, fy=0.5, radius=0.0,
                   bw=False, name=RM.ROOMS.get(x_item["room"], "") or x_item["name"])
    d["elements"].append(el)
    warn = RM.disclosure(x_item)
    if warn:
        _text(d, warn, x, y + h + h * 0.01, w, max(8.0, min(d["w"], d["h"]) * 0.011), color=WARN)
        if warn not in notes:
            notes.append(warn)
    return el


def _plan(d, path, x, y, w, h):
    """El plano entero dentro de la caja (Graphics llena el marco: el marco toma la proporción del plano)."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            iw, ih = im.size
    except OSError:
        return None
    k = min(w / iw, h / ih)
    pw, ph = iw * k, ih * k
    el = G.base_el("image", x + (w - pw) / 2, y + (h - ph) / 2, pw, ph, path=path, zoom=1.0, fx=0.5, fy=0.5,
                   radius=0.0, bw=False, name="Plano")
    d["elements"].append(el)
    return el


def _footer(d, doc, src, notes, m):
    lines = [s for s in [src] + notes if s]
    agency = doc["client"]["agency"]
    if agency:
        lines.append(agency)
    if lines:
        _text(d, "\n".join(lines), m, d["h"] - m - len(lines) * d["h"] * 0.016, d["w"] - 2 * m,
              min(d["w"], d["h"]) * 0.013, color=MUTED)


def _stamp(d, doc, kind):
    d["realestate"] = {"property": doc["id"], "kind": kind, "sig": signature(doc), "t": time.time()}


def sheet(doc: dict) -> tuple[dict, list[str]]:
    """Ficha A4 vertical: foto grande, tres pequeñas, datos, características y plano."""
    d = G.new_design(210, 297, "mm", f"Ficha · {doc['name']}")
    W, H = d["w"], d["h"]
    m = W * 0.06
    lines, src, warns = facts(doc)
    notes: list[str] = []
    ph = photos(doc, 4)
    if not ph:
        warns.append("No hay fotos elegidas: la ficha sale sin fotos.")
    _text(d, doc["name"], m, m, W - 2 * m, W * 0.05, bold=True)
    if doc["address"]:
        _text(d, doc["address"], m, m + W * 0.07, W - 2 * m, W * 0.025, color=MUTED)
    top = m + W * 0.12
    big_h = H * 0.33
    if ph:
        _photo(d, doc, ph[0], m, top, W - 2 * m, big_h, notes)
    small_y = top + big_h + H * 0.03
    sw = (W - 2 * m - 2 * W * 0.02) / 3
    for i, x in enumerate(ph[1:4]):
        _photo(d, doc, x, m + i * (sw + W * 0.02), small_y, sw, sw * 0.7, notes)
    y = small_y + sw * 0.7 + H * 0.04
    col = (W - 2 * m) / 2
    if lines:
        _text(d, "\n".join(lines), m, y, col - W * 0.02, W * 0.024)
    if doc["features"]:
        _text(d, "\n".join("· " + f for f in doc["features"][:12]), m + col, y, col, W * 0.022)
    plan = plan_image(doc)
    if plan:
        py = y + H * 0.16
        foot = H - m - 4 * H * 0.016 - H * 0.012           # el pie (fuente, avisos, agencia) va debajo
        if foot - py > H * 0.05:
            _plan(d, plan, m, py, W - 2 * m, foot - py)
    _footer(d, doc, src, notes, m)
    _stamp(d, doc, "sheet")
    G.sync_page(d)
    return d, warns


def brochure(doc: dict) -> tuple[dict, list[str]]:
    """Folleto A4 horizontal de tres páginas: portada, galería y datos con el plano."""
    d = G.new_design(297, 210, "mm", f"Folleto · {doc['name']}")
    W, H = d["w"], d["h"]
    m = H * 0.07
    lines, src, warns = facts(doc)
    notes: list[str] = []
    ph = photos(doc, 7)
    if not ph:
        warns.append("No hay fotos elegidas: el folleto sale sin fotos.")
    # 1 · portada
    if ph:
        _photo(d, doc, ph[0], 0, 0, W, H * 0.78, notes)
    _text(d, doc["name"], m, H * 0.81, W - 2 * m, H * 0.065, bold=True)
    if doc["address"]:
        _text(d, doc["address"], m, H * 0.9, W - 2 * m, H * 0.032, color=MUTED)
    _stamp(d, doc, "brochure")
    G.sync_page(d)
    # 2 · galería (hasta 6)
    d["pages"].append({"bg": "#FFFFFF", "elements": []})
    G.set_page(d, 1)
    G.ensure_pages(d)
    cw, ch = (W - 2 * m - 2 * m * 0.4) / 3, (H - 2 * m - m * 0.8) / 2
    for i, x in enumerate(ph[1:7]):
        cx, cy = m + (i % 3) * (cw + m * 0.4), m + (i // 3) * (ch + m * 0.8)
        _photo(d, doc, x, cx, cy, cw, ch * 0.86, notes)
        if x["room"]:
            _text(d, RM.ROOMS[x["room"]], cx, cy + ch * 0.9, cw, H * 0.022, color=MUTED)
    G.sync_page(d)
    # 3 · datos y plano
    d["pages"].append({"bg": "#FFFFFF", "elements": []})
    G.set_page(d, 2)
    G.ensure_pages(d)
    col = (W - 2 * m) * 0.42
    _text(d, "El inmueble", m, m, col, H * 0.05, bold=True)
    if lines:
        _text(d, "\n".join(lines), m, m + H * 0.1, col, H * 0.03)
    if doc["features"]:
        _text(d, "\n".join("· " + f for f in doc["features"][:14]), m, m + H * 0.42, col, H * 0.026)
    plan = plan_image(doc)
    if plan:
        _plan(d, plan, m + col + m, m, W - 3 * m - col, H - 2 * m - H * 0.12)
    _footer(d, doc, src, notes, m)
    G.sync_page(d)
    G.set_page(d, 0)
    G.ensure_pages(d)
    return d, warns


def social(doc: dict) -> tuple[dict, list[str]]:
    """Publicación 1080 × 1350 (4:5): foto, nombre y, si están verificados, dormitorios, baños y superficie."""
    d = G.new_design(1080, 1350, "px", f"Redes · {doc['name']}")
    W, H = d["w"], d["h"]
    m = W * 0.06
    _lines, src, warns = facts(doc)
    notes: list[str] = []
    ph = photos(doc, 1)
    if ph:
        _photo(d, doc, ph[0], 0, 0, W, H * 0.72, notes)
    else:
        warns.append("No hay fotos elegidas.")
    _text(d, doc["name"], m, H * 0.76, W - 2 * m, W * 0.06, bold=True)
    f = doc["facts"]
    bits = []
    if src:
        for k, word in (("bedrooms", "dorm."), ("bathrooms", "baños"), ("built_m2", "m²")):
            if k in f:
                bits.append(f"{coma(f[k]):g} {word}")
    if bits:
        _text(d, "  ·  ".join(bits), m, H * 0.84, W - 2 * m, W * 0.04, color=MUTED)
    _footer(d, doc, src, notes, m)
    _stamp(d, doc, "social")
    G.sync_page(d)
    return d, warns


BUILDERS = {"sheet": sheet, "brochure": brochure, "social": social}


def make(cfg: str, doc: dict, kind: str) -> tuple[str, list[str]]:
    """Crea el diseño en Graphics y lo apunta en la propiedad. Devuelve (ruta, avisos)."""
    d, warns = BUILDERS[kind](doc)
    path = G.save(d, G.designs_dir(cfg))
    doc["deliveries"].append({"kind": "marketing", "what": kind, "design": d["id"], "path": path,
                              "sig": d["realestate"]["sig"], "t": time.time()})
    RM.log(doc, f"{KINDS[kind]} en Graphics")
    return path, warns


def outdated(doc: dict) -> list[dict]:
    """El material hecho antes de cambiar los datos, las fotos o los planos (se avisa; nada se rehace solo)."""
    sig = signature(doc)
    return [x for x in doc["deliveries"] if x.get("kind") == "marketing" and x.get("sig") != sig]
