"""Material comercial de REAL ESTATE STUDIO (F6): ficha, folleto y publicación para redes. Sin ventanas.

Son **diseños de Graphics** (no exigen FLOW): se guardan en los diseños de Graphics y se abren allí para
retocarlos. Reglas:
- **Solo datos verificados con su fuente** (`model.FACTS`, la fuente de cada dato o la general): un dato que no
  dice de dónde sale no se pone y se avisa. Lo que falta no se nombra (la etiqueta energética que falta se avisa:
  `missing_energy`). La suma de las estancias solo como «superficie aproximada»; si no cuadra con la del documento,
  va la del documento (`plans.compare_document`). Nada se deduce de las fotos ni se inventa texto comercial: el texto
  de «Por dentro» es el que escribe el usuario (`doc["description"]`).
- La dirección, la que se elige enseñar (`model.shown_address`: solo la zona, la calle o completa).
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

KINDS = {"sheet": "Ficha A4", "brochure": "Folleto (4 páginas)", "social": "Publicación para redes 4:5",
         "window": "Ficha A3 para el escaparate"}
SHEET_STYLES = {"clear": "Clara", "plan": "Con plano", "window": "Escaparate"}
BROCHURE_STYLES = {"clear": "Folleto claro", "photo": "Folleto con foto grande"}
BROCHURE_PAGES = ("Portada", "Por dentro", "Plano", "Datos")
SHOWN = ("built_m2", "usable_m2", "bedrooms", "bathrooms", "year", "price", "energy", "community")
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


def value_text(doc: dict, key: str) -> str:
    if key == "energy":
        return doc["energy"]["letter"]
    v = doc["facts"].get(key)
    if v is None:
        return ""
    unit = RM.FACTS[key][1]
    if key == "price":
        return f"{v:,.0f}".replace(",", ".") + " €"
    txt = f"{v:,.0f}".replace(",", ".") if v >= 1000 and key != "year" else f"{coma(v):g}"
    return txt + (f" {unit}" if unit else "")


def rows(doc: dict) -> list[dict]:
    """La tabla «Datos comprobados y su fuente»: lo que hay y, siempre, la etiqueta energética y los gastos de
    comunidad (con «Falta» si no están). {key, label, value, source, missing}."""
    out = []
    for key in SHOWN + tuple(k for k in RM.FACTS if k not in SHOWN):
        label = "Etiqueta energética" if key == "energy" else RM.FACTS[key][0]
        has = bool(doc["energy"]["letter"]) if key == "energy" else key in doc["facts"]
        if not has and key not in ("energy", "community"):
            continue
        out.append({"key": key, "label": label, "value": value_text(doc, key) if has else "",
                    "source": RM.fact_source(doc, key) if has else "", "missing": not has})
    return out


def missing_energy(doc: dict) -> bool:
    return not doc["energy"]["letter"]


def facts(doc: dict) -> tuple[list[str], str, list[str]]:
    """(líneas de datos, línea de las fuentes, avisos). Un dato sin fuente no se pone."""
    warns, lines, by_src = [], [], {}
    cmp = PL.compare_document(doc)
    nosrc = []
    for r in rows(doc):
        if r["missing"]:
            continue
        if not r["source"]:
            nosrc.append(r["label"].lower())
            continue
        lines.append(f"{r['label']}: {r['value']}")
        by_src.setdefault(r["source"], []).append(r["label"].lower())
    if nosrc:
        warns.append(f"{', '.join(nosrc).capitalize()}: no dice de dónde sale, así que no se pone. Escribe la "
                     "fuente (nota simple, cliente…).")
    t = PL.totals(doc)
    if t["inside_m2"] and lines:
        lines.append(f"Superficie aproximada de las estancias: {PL.fmt_m2(t['inside_m2'])}")
    if t["outside_m2"] and lines:
        lines.append(f"Terraza y exteriores, aparte: {PL.fmt_m2(t['outside_m2'])}")
    if cmp:
        warns.append(f"La suma de las estancias ({PL.fmt_m2(cmp['sum'])}) no cuadra con la superficie {cmp['kind']} "
                     f"del documento: va la del documento y la suma solo como aproximada.")
    if len(by_src) == 1:
        src = f"Datos: {next(iter(by_src))}."
    elif by_src:
        src = "Datos: " + "; ".join(f"{k} ({', '.join(v)})" for k, v in by_src.items()) + "."
    else:
        src = ""
    if src and t["inside_m2"]:
        src += " La superficie aproximada, medida sobre el plano, sin paredes."
    return [x.replace(" m²", "\u00a0m²") for x in lines], src, warns     # la unidad, nunca sola en otra línea


def notices(doc: dict) -> list[str]:
    """Una frase por foto cambiada que lleva el material («El cielo de la terraza está cambiado, y se dice al
    pie»). El aviso no se puede quitar mientras la foto sea esa."""
    out = []
    for x in photos(doc):
        if not RM.disclosure(x):
            continue
        room = RM.ROOMS.get(x["room"], "") if x["room"] else ""
        where = f"de {('la ' if room.endswith('a') else 'el ')}{room.lower()}" if room else f"«{x['name']}»"
        if x["process"].get("op") == "lighting" and (x["process"].get("params") or {}).get("sky"):
            out.append(f"El cielo {where} está cambiado, y se dice al pie")
        elif x["process"].get("op") == "staging":
            out.append(f"La foto {where} lleva muebles virtuales, y se dice al pie")
        else:
            out.append(f"La foto {where} está cambiada ({RM.EDITS[x['edit']].lower()}), y se dice al pie")
    return out


def signature(doc: dict) -> str:
    """Huella de lo que lleva el material: datos, fuentes, características, dirección, fotos y planos."""
    data = [doc["name"], RM.shown_address(doc), doc["facts"], doc["facts_source"], doc["fact_src"], doc["energy"],
            doc["features"], doc["description"],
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


def _stamp(d, doc, kind, style=""):
    d["realestate"] = {"property": doc["id"], "kind": kind, "style": style, "sig": signature(doc), "t": time.time(),
                       "facts": dict(doc["facts"]), "energy": doc["energy"]["letter"],
                       "address": RM.shown_address(doc), "photos": [x["id"] for x in photos(doc)]}


ACCENT = "#1F8F5F"            # el verde de la lámina para el precio y la marca (contenido del folleto)


def _price(doc) -> str:
    return value_text(doc, "price") if "price" in doc["facts"] and RM.fact_source(doc, "price") else ""


def _agency(d, doc, x, y, w, size):
    if doc["client"]["agency"]:
        _text(d, doc["client"]["agency"], x, y, w, size, bold=True, color=ACCENT)


def sheet(doc: dict, style: str = "clear", size_mm=(210, 297)) -> tuple[dict, list[str]]:
    """Ficha vertical (A4; el escaparate, A3): título, precio, foto grande, tres pequeñas, datos y, «Con plano», el
    plano grande. Estilos `SHEET_STYLES`."""
    style = style if style in SHEET_STYLES else "clear"
    d = G.new_design(size_mm[0], size_mm[1], "mm", f"Ficha · {doc['name']}")
    W, H = d["w"], d["h"]
    m = W * 0.06
    lines, src, warns = facts(doc)
    notes: list[str] = []
    ph = photos(doc, 4)
    if not ph:
        warns.append("No hay fotos elegidas: la ficha sale sin fotos.")
    top = m
    big_h = H * (0.5 if style == "window" else 0.3)
    if ph:
        _photo(d, doc, ph[0], m, top, W - 2 * m, big_h, notes)
    y = top + big_h + H * 0.025
    _text(d, doc["name"], m, y, (W - 2 * m) * 0.65, W * 0.05, bold=True)
    price = _price(doc)
    if price:
        _text(d, price, m + (W - 2 * m) * 0.6, y, (W - 2 * m) * 0.4, W * 0.045, bold=True, color=ACCENT,
              align="right")
    addr = RM.shown_address(doc)
    sub = " · ".join(x for x in (addr, value_text(doc, "built_m2") + " construidos" if "built_m2" in doc["facts"]
                                 and RM.fact_source(doc, "built_m2") else "") if x)
    if sub:
        _text(d, sub, m, y + W * 0.07, W - 2 * m, W * 0.022, color=MUTED)
    y += W * 0.12
    if style != "window" and len(ph) > 1:
        sw = (W - 2 * m - 2 * W * 0.02) / 3
        for i, x in enumerate(ph[1:4]):
            _photo(d, doc, x, m + i * (sw + W * 0.02), y, sw, sw * 0.7, notes)
        y += sw * 0.7 + H * 0.035
    col = (W - 2 * m) / 2
    if lines:
        _text(d, "\n".join(lines), m, y, col - W * 0.02, W * 0.021)
    if doc["features"]:
        _text(d, "\n".join("· " + f for f in doc["features"][:10]), m + col, y, col, W * 0.02)
    plan = plan_image(doc)
    if plan and style == "plan":
        py = y + H * 0.15
        foot = H - m - 4 * H * 0.016 - H * 0.012           # el pie (fuente, avisos, agencia) va debajo
        if foot - py > H * 0.05:
            _plan(d, plan, m, py, W - 2 * m, foot - py)
    _footer(d, doc, src, notes, m)
    _stamp(d, doc, "window" if size_mm[0] > 250 else "sheet", style)
    G.sync_page(d)
    return d, warns


def window(doc: dict, style: str = "window") -> tuple[dict, list[str]]:
    """Ficha A3 con su foto grande, para el escaparate de la agencia."""
    return sheet(doc, "window", (297, 420))


def _page(d, i):
    d["pages"].append({"bg": "#FFFFFF", "elements": []})
    G.set_page(d, i)
    G.ensure_pages(d)


def brochure(doc: dict, style: str = "clear") -> tuple[dict, list[str]]:
    """Folleto A4 vertical de cuatro páginas (`BROCHURE_PAGES`): portada, por dentro (el texto que escribe el
    usuario y dos fotos), plano y datos. Estilos `BROCHURE_STYLES`."""
    style = style if style in BROCHURE_STYLES else "clear"
    d = G.new_design(210, 297, "mm", f"Folleto · {doc['name']}")
    W, H = d["w"], d["h"]
    m = W * 0.07
    lines, src, warns = facts(doc)
    notes: list[str] = []
    ph = photos(doc, 6)
    if not ph:
        warns.append("No hay fotos elegidas: el folleto sale sin fotos.")
    # 1 · portada
    cover = H * (0.82 if style == "photo" else 0.66)
    if ph:
        _photo(d, doc, ph[0], 0, 0, W, cover, notes)
    _text(d, doc["name"], m, cover + H * 0.03, W - 2 * m, W * 0.07, bold=True)
    if RM.shown_address(doc):
        _text(d, RM.shown_address(doc), m, cover + H * 0.03 + W * 0.1, W - 2 * m, W * 0.03, color=MUTED)
    _agency(d, doc, m, H - m - W * 0.04, W - 2 * m, W * 0.032)
    _stamp(d, doc, "brochure", style)
    G.sync_page(d)
    # 2 · por dentro: dos fotos y el texto escrito por el usuario (nada redactado por PhootFlow)
    _page(d, 1)
    for i, x in enumerate(ph[1:3]):
        _photo(d, doc, x, m, m + i * H * 0.31, W - 2 * m, H * 0.27, notes)
    _text(d, "Por dentro", m, m + H * 0.63, W - 2 * m, W * 0.05, bold=True)
    if doc["description"].strip():
        _text(d, doc["description"].strip(), m, m + H * 0.63 + W * 0.08, W - 2 * m, W * 0.026)
    else:
        warns.append("«Por dentro» no lleva texto: escríbelo tú (nada se redacta solo).")
    G.sync_page(d)
    # 3 · plano
    _page(d, 2)
    _text(d, "Plano", m, m, W - 2 * m, W * 0.05, bold=True)
    plan = plan_image(doc)
    if plan:
        _plan(d, plan, m, m + W * 0.1, W - 2 * m, H * 0.7)
    t = PL.totals(doc)
    if t["inside_m2"]:
        _text(d, "Superficies aproximadas, medidas sobre el plano. Superficie útil según "
              + (RM.fact_source(doc, "usable_m2") or "el documento") + "." if "usable_m2" in doc["facts"]
              else "Superficies aproximadas, medidas sobre el plano.", m, H - m - W * 0.06, W - 2 * m, W * 0.022,
              color=MUTED)
    G.sync_page(d)
    # 4 · datos
    _page(d, 3)
    if len(ph) > 3:
        _photo(d, doc, ph[3], 0, 0, W, H * 0.38, notes)
    _text(d, "Los datos", m, H * 0.42, W - 2 * m, W * 0.06, bold=True)
    if lines:
        _text(d, "\n".join(lines), m, H * 0.42 + W * 0.1, W - 2 * m, W * 0.03)
    if doc["features"]:
        _text(d, "\n".join("· " + f for f in doc["features"][:10]), m, H * 0.72, W - 2 * m, W * 0.025)
    _footer(d, doc, src, notes, m)
    G.sync_page(d)
    G.set_page(d, 0)
    G.ensure_pages(d)
    return d, warns


def social(doc: dict, style: str = "") -> tuple[dict, list[str]]:
    """Publicación 1080 × 1350 (4:5): foto, nombre y, si tienen fuente, dormitorios, baños y superficie."""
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
    for k, word in (("bedrooms", "dorm."), ("bathrooms", "baños"), ("built_m2", "m²")):
        if k in f and RM.fact_source(doc, k):
            bits.append(f"{coma(f[k]):g} {word}")
    if bits:
        _text(d, "  ·  ".join(bits), m, H * 0.84, W - 2 * m, W * 0.04, color=MUTED)
    _footer(d, doc, src, notes, m)
    _stamp(d, doc, "social")
    G.sync_page(d)
    return d, warns


BUILDERS = {"sheet": sheet, "brochure": brochure, "social": social, "window": window}


def make(cfg: str, doc: dict, kind: str, style: str = "") -> tuple[str, list[str]]:
    """Crea el diseño en Graphics y lo apunta en la propiedad. Devuelve (ruta, avisos)."""
    d, warns = BUILDERS[kind](doc, style) if style else BUILDERS[kind](doc)
    path = G.save(d, G.designs_dir(cfg))
    st = d["realestate"]
    doc["deliveries"].append({"id": RM.new_id("m"), "kind": "marketing", "what": kind, "style": st["style"],
                              "design": d["id"], "path": path, "sig": st["sig"], "t": time.time(),
                              "facts": st["facts"], "energy": st["energy"], "address": st["address"],
                              "photos": st["photos"]})
    RM.log(doc, f"{KINDS[kind]} en Graphics")
    return path, warns


def latest(doc: dict, kind: str) -> dict | None:
    xs = [x for x in doc["deliveries"] if x.get("kind") == "marketing" and x.get("what") == kind
          and not x.get("replaced")]
    return max(xs, key=lambda x: x.get("t", 0)) if xs else None


def outdated(doc: dict) -> list[dict]:
    """El material hecho antes de cambiar los datos, las fotos o los planos (se avisa; nada se rehace solo). «Dejarlos»
    (`keep`) lo da por bueno hasta el siguiente cambio."""
    sig = signature(doc)
    return [x for x in doc["deliveries"] if x.get("kind") == "marketing" and not x.get("replaced")
            and x.get("sig") != sig and x.get("kept") != sig]


def changes(doc: dict, entry: dict) -> list[str]:
    """Qué ha cambiado desde que se hizo (en palabras): «El precio ha cambiado: 245.000 → 239.000 €»."""
    out = []
    old = entry.get("facts") or {}
    for k, (label, _u, _) in RM.FACTS.items():
        a, b = old.get(k), doc["facts"].get(k)
        if a == b:
            continue
        if k == "price" and a is not None and b is not None:
            out.append(f"El precio ha cambiado: {a:,.0f} → {b:,.0f} €".replace(",", "."))
        elif b is None:
            out.append(f"Ya no hay {label.lower()}")
        else:
            out.append(f"{label} ha cambiado")
    if entry.get("energy", "") != doc["energy"]["letter"]:
        out.append("La etiqueta energética ha cambiado" if entry.get("energy") else "Ya hay etiqueta energética")
    if entry.get("address", None) not in (None, RM.shown_address(doc)):
        out.append("La dirección que se enseña ha cambiado")
    if entry.get("photos") is not None and entry["photos"] != [x["id"] for x in photos(doc)]:
        out.append("Han cambiado las fotos")
    if not out and entry.get("sig") != signature(doc):
        out.append("Han cambiado los datos o el plano")
    return out


def keep(doc: dict, entry: dict) -> None:
    """«Dejarlos»: se queda como está y no se vuelve a avisar hasta el siguiente cambio."""
    entry["kept"] = signature(doc)


def update(cfg: str, doc: dict, entry: dict) -> tuple[str, list[str]]:
    """«Ponerlos al día»: otro diseño con lo de ahora (el de antes no se borra ni se pisa)."""
    path, warns = make(cfg, doc, entry["what"], entry.get("style") or "")
    entry["replaced"] = doc["deliveries"][-1]["id"]
    return path, warns


def export_pdf(path: str, out: str) -> str:
    """El diseño a PDF (sin sangrado ni marcas: para la agencia y el móvil)."""
    d = G.load(path)
    return G.export_pdf(d, out, G.ImageCache(), bleed_mm=0.0, marks=False)


def preview(path: str, px: int = 900) -> list:
    """Las páginas del diseño como QImage (para ver cómo queda)."""
    d = G.load(path)
    out = []
    for pv in G.page_views(d) if d.get("pages") else [d]:
        out.append(G.render_image(pv, G.ImageCache(), px / max(pv["w"], pv["h"]), opaque=True))
    return out
