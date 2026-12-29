"""SIGNAGE STUDIO · Lámina por cara (fase 2b, sin Qt al importar): el diseño del rotulado en 2D, a tamaño real.

Una **lámina** es la de una propuesta del proyecto: un diseño de **Graphics** por cara del vehículo, guardado en
`proyectos/<id>/laminas/<propuesta>/<cara>.json` (formato de Graphics, `graphics_engine.save`). Se edita con la vista de
Graphics que presta el Shell: no hay editor propio. Decisiones (docs/signage_studio_arquitectura.md, «fase 2b»):

- **Escala**: 1 px del diseño = 1 mm del vehículo (`dpi` = `SHEET_DPI` = 25,4). El diseño está en `mm`, Graphics
  muestra medidas reales y su PDF sale a tamaño real sin redondeos; una cara de 5 m no son 60 000 px de lienzo.
- **Coordenadas**: la página es la caja de la cara (`rect_mm` del catálogo); x = u − u0, y = v1 − v (la cara se mira
  desde fuera, como en `signage.parametric`). El origen usado se guarda en `d["signage"]["origin"]`, así que si la
  ficha del vehículo cambia, el arte se queda **en el mismo sitio del vehículo** al resincronizar (`sync`).
- **Plantilla**: contorno, paneles, juntas, cristales, zonas no imprimibles o con restricciones y obstáculos como
  elementos vector de Graphics con `guide: True` (Graphics los pinta al editar, no deja tocarlos y no los imprime) y
  `sg_template` = qué son. Van encima del arte, para verlos siempre. `sync` los rehace; el arte no se toca nunca.
- **Avisos** (`zone_hits`): arte que cae sobre un cristal, una zona no imprimible o con restricciones o un obstáculo.
  Es una ayuda al diseñar; el preflight de rotulación es la fase 7.
- **Salida de esta fase**: pruebas (`export_proof_pdf` a escala, `export_face_png`), siempre marcadas como prueba:
  los archivos de producción salen del panelado (fase 7), nunca de aquí.
"""
from __future__ import annotations

import errno
import os
import re
import shutil
import time

import graphics_engine as G
from signage import catalog as C
from signage import parametric as P
from signage import store as SS
from textos import claro

SHEET_DPI = 25.4                 # 1 px = 1 mm
FORMAT = "signage-sheet"
PROOF_MARK = "PRUEBA DE DISEÑO — NO APTA PARA PRODUCCIÓN"
ZONE_KINDS = ("glass", "no_print", "restricted", "obstacle")
ZONE_TEXT = {"glass": "un cristal", "no_print": "una zona no imprimible", "restricted": "una zona con restricciones",
             "obstacle": "un obstáculo (rueda, retrovisor, manilla…)"}
HIT_MIN_MM2 = 100.0              # menos de 1 cm² de solape no se avisa

# capas de la plantilla: (clave, nombre, relleno, trazo, grosor en mm, discontinuo)
LAYERS = (
    ("glass", "Plantilla · Cristales", "#9FC3E673", "#6F95BC", 3.0, None),
    ("no_print", "Plantilla · No imprimible", "#F2A0A066", "#D04545", 4.0, [3, 2]),
    ("restricted", "Plantilla · Con restricciones", "#F2C14E55", "#C9962A", 4.0, [3, 2]),
    ("obstacle", "Plantilla · Obstáculos", "#2A2F3A80", "#2A2F3A", 2.0, None),
    ("panels", "Plantilla · Paneles", "#00000000", "#9AA3B8", 3.0, [4, 3]),
    ("gaps", "Plantilla · Juntas", "#00000000", "#3A4256", 6.0, None),
    ("outline", "Plantilla · Contorno", "#00000000", "#1B2133", 8.0, None),
)


# ------------------------------------------------------------------ dónde
def sheet_dir(cfg: str, pid: str, vid: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid or ""):
        raise ValueError("propuesta sin id válido")
    return os.path.join(SS.sheets_dir(cfg, pid), vid)


def face_path(cfg: str, pid: str, vid: str, face: str) -> str:
    if face not in C.FACES:
        raise ValueError(f"cara desconocida: {face}")
    return os.path.join(sheet_dir(cfg, pid, vid), face + ".json")


def faces_of(v: dict | None) -> list[str]:
    """Las caras del vehículo que tienen geometría, en el orden del catálogo."""
    return [f for f in C.FACES if v and (v.get("faces") or {}).get(f, {}).get("outline_mm")]


# ------------------------------------------------------------------ plantilla
def _box(v: dict, face: str) -> tuple[float, float, float, float]:
    u0, v0, u1, v1 = (float(x) for x in v["faces"][face]["rect_mm"])
    return u0, v0, u1, v1


def _nodes(poly, u0: float, v1: float) -> list[dict]:
    out = []
    for u, w in poly:
        q = [round(float(u) - u0, 2), round(v1 - float(w), 2)]
        out.append({"p": q, "i": list(q), "o": list(q)})
    return out


def template_elements(v: dict, face: str, d: dict | None = None) -> list[dict]:
    """La plantilla de una cara como elementos de Graphics (guías bloqueadas, en mm del diseño)."""
    u0, _, _, v1 = _box(v, face)
    dd = d or {"w": 1.0, "h": 1.0}
    polys: dict[str, list] = {k: [] for k, *_ in LAYERS}
    polys["outline"].append((v["faces"][face]["outline_mm"], True))
    for p in (v.get("panels") or {}).values():
        if p.get("face") == face and p.get("poly_mm"):
            polys["panels"].append((p["poly_mm"], True))
    for z in v.get("zones") or []:
        if z.get("face") == face and z.get("kind") in ZONE_KINDS and z.get("poly_mm"):
            polys[z["kind"]].append((z["poly_mm"], True))
    for gp in v.get("gaps") or []:
        if gp.get("face") == face and gp.get("line_mm"):
            polys["gaps"].append((gp["line_mm"], False))
    out = []
    for key, name, fill, stroke, sw, dash in LAYERS:
        subs = [{"nodes": _nodes(poly, u0, v1), "closed": closed} for poly, closed in polys[key]]
        if not subs:
            continue
        el = G.path_el(dd, subs, fill=fill, stroke=stroke, stroke_w=sw, closed_fill=key not in ("gaps",))
        if el is None:
            continue
        if dash:
            for sp in el["paths"]:
                sp["dash"] = list(dash)
        el.update(name=name, locked=True, guide=True, sg_template=key)
        out.append(el)
    return out


def is_template(el: dict) -> bool:
    return bool(el.get("sg_template"))


def art_elements(d: dict) -> list[dict]:
    return [e for e in d.get("elements", []) if not is_template(e)]


def _base_color(variant: dict | None) -> str:
    c = (variant or {}).get("base_color") or ""
    return c if re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else "#FFFFFF"


def new_face_design(v: dict, face: str, variant: dict | None = None) -> dict:
    """Diseño de Graphics vacío para una cara, con la plantilla encima."""
    u0, v0, u1, v1 = _box(v, face)
    d = G.new_design(u1 - u0, v1 - v0, name="", bg=_base_color(variant))
    d.update(id=face, unit="mm", dpi=SHEET_DPI, w=round(u1 - u0, 2), h=round(v1 - v0, 2))
    d["signage"] = {"format": FORMAT, "face": face, "variant": (variant or {}).get("id", ""), "origin": [u0, v1]}
    d["name"] = _name(v, face, variant)
    sync(d, v, face)
    return d


def _name(v: dict, face: str, variant: dict | None) -> str:
    fn = (v["faces"][face].get("name") or C.FACES[face])
    return f"{variant['name']} · {fn}" if variant else fn


def sync(d: dict, v: dict, face: str) -> bool:
    """Pone la plantilla del vehículo actual (encima del arte) y ajusta la página a la cara. El arte conserva su
    sitio en el vehículo. Devuelve True si la geometría cambió respecto a la que tenía el diseño."""
    G.ensure_pages(d)
    u0, v0, u1, v1 = _box(v, face)
    meta = d.setdefault("signage", {"format": FORMAT, "face": face})
    old = meta.get("origin") or [u0, v1]
    dx, dy = float(old[0]) - u0, v1 - float(old[1])
    changed = meta.get("sha256") not in (None, v.get("sha256")) or abs(dx) > 1e-6 or abs(dy) > 1e-6 \
        or abs(float(d.get("w", 0)) - (u1 - u0)) > 0.01 or abs(float(d.get("h", 0)) - (v1 - v0)) > 0.01
    art = [e for e in d["elements"] if not is_template(e)]
    if abs(dx) > 1e-6 or abs(dy) > 1e-6:
        for e in art:
            e["x"] = float(e["x"]) + dx
            e["y"] = float(e["y"]) + dy
    d.update(w=round(u1 - u0, 2), h=round(v1 - v0, 2), unit="mm", dpi=SHEET_DPI)
    d["elements"][:] = art + template_elements(v, face, d)
    G.sync_page(d)
    meta.update(face=face, origin=[u0, v1], vehicle=v.get("id", ""), sha256=v.get("sha256", ""),
                model_version=v.get("model_version", 1), precision=C.face_precision(v, face),
                outline=[list(map(float, p)) for p in v["faces"][face]["outline_mm"]])
    return changed


def _outside(d: dict, outline_mm, origin) -> dict[str, float]:
    """{elemento del arte: qué parte de él (0..1) cae fuera del contorno}."""
    from signage import parametric as P
    poly = [(u - origin[0], origin[1] - w) for u, w in outline_mm]
    out = {}
    for e in art_elements(d):
        r = _el_box(e)
        size = (r[2] - r[0]) * (r[3] - r[1])
        if not e.get("hidden") and size > 0:
            out[e["id"]] = 1 - min(1.0, abs(P.area(P.clip_rect(poly, *r)) if poly else 0) / size)
    return out


def adopt(cfg: str, doc: dict, v: dict) -> list[dict]:
    """El proyecto pasa a usar la ficha `v` (la que has medido, u otra versión de la suya). El arte de cada lámina se queda **en su sitio en
    mm** (desde el suelo y el punto medio entre ejes): ni se mueve ni se escala. Devuelve lo que hay que mirar, [{"variant", "face", "element",
    "message"}]: lo que ha quedado fuera de la cara y antes no lo estaba, las caras que ya no existen y las propuestas aprobadas, que no se tocan."""
    out = []
    for var in doc["variants"]:
        add = lambda msg, face="", el="": out.append({"variant": var["id"], "face": face, "element": el, "message": msg})  # noqa: B023,E731
        if var.get("approved"):
            add(f"«{var['name']}» está aprobada y se queda como estaba. Para producirla con el vehículo nuevo, duplícala.")
            continue
        for face in C.FACES:
            d = load_face(cfg, doc["id"], var["id"], face)
            if d is None:
                continue
            title = f"{var['name']} · {C.FACES[face]}"
            if face not in faces_of(v):
                if art_elements(d):
                    add(f"{title}: el vehículo nuevo no tiene esta cara. La lámina se conserva, pero no se usa.", face)
                continue
            G.ensure_pages(d)
            meta = d.get("signage") or {}
            org = meta.get("origin") or [0.0, float(d["h"])]
            was = _outside(d, meta.get("outline") or [(org[0], org[1]), (org[0] + d["w"], org[1]), (org[0] + d["w"], org[1] - d["h"]), (org[0], org[1] - d["h"])], org)
            sync(d, v, face)
            now = _outside(d, v["faces"][face]["outline_mm"], d["signage"]["origin"])
            names = {e["id"]: e.get("name") or (e.get("text") or "")[:24].strip() or _kind_name(e) for e in art_elements(d)}
            for k, x in now.items():
                if x - was.get(k, 0) > 0.005:
                    add(f"{title}: «{names[k]}» ha quedado " + ("entero fuera de la cara." if x > 0.995 else f"fuera de la cara en un {x * 100:.0f} %."), face, k)
            save_face(cfg, doc["id"], var["id"], d)
    doc["vehicle"] = {**(doc.get("vehicle") or {}), **C.ref_of(v)}
    return out


def is_stale(d: dict, v: dict) -> bool:
    """La plantilla del diseño es de otra versión del vehículo (o de otro vehículo)."""
    m = d.get("signage") or {}
    return m.get("vehicle") != v.get("id") or m.get("sha256") != v.get("sha256")


# ------------------------------------------------------------------ disco
class Damaged(ValueError):
    """El archivo de una cara está, pero no se puede leer."""


def _read(path: str) -> dict:
    try:
        return G.load(path)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Damaged("la lámina está dañada") from e


def load_face(cfg: str, pid: str, vid: str, face: str) -> dict | None:
    path = face_path(cfg, pid, vid, face)
    if not os.path.exists(path):
        return None
    try:
        d = _read(path)
    except Damaged as e:
        raise Damaged(f"La lámina «{C.FACES[face]}» está dañada y no se puede leer. En Diseño se puede recuperar.") from e
    d["id"] = face                 # el nombre del archivo manda: Graphics guarda en <id>.json
    return d


def save_face(cfg: str, pid: str, vid: str, d: dict) -> str:
    folder = sheet_dir(cfg, pid, vid)
    os.makedirs(folder, exist_ok=True)
    return G.save(d, folder)


def damaged(cfg: str, doc: dict, variant: dict) -> list[str]:
    """Las caras de la propuesta cuyo archivo está, pero no se puede leer."""
    out = []
    for f in C.FACES:
        try:
            load_face(cfg, doc["id"], variant["id"], f)
        except (OSError, ValueError):
            out.append(f)
    return out


def keep_copy(cfg: str, pid: str, vid: str, face: str) -> None:
    """La cara como estaba antes de editarla, por si el archivo se estropea. Solo si se lee."""
    path = face_path(cfg, pid, vid, face)
    try:
        if os.path.exists(path):
            _read(path)
            shutil.copy2(path, path[:-5] + ".copia")
    except (OSError, ValueError):
        pass


def recover_face(cfg: str, doc: dict, variant: dict, v: dict, face: str) -> float | None:
    """Pone en su sitio la última copia buena de una cara dañada y devuelve de cuándo es; sin copia, la cara vacía y None.
    El archivo dañado se aparta con otro nombre: no se borra."""
    path = face_path(cfg, doc["id"], variant["id"], face)
    tries = [path[:-5] + ".copia"] + [os.path.join(x["path"] + SS.ART, variant["id"], face + ".json") for x in SS.STORE.versions(cfg, doc["id"])]
    good, when = None, None
    for p in sorted((p for p in tries if os.path.isfile(p)), key=os.path.getmtime, reverse=True):
        try:
            good, when = _read(p), os.path.getmtime(p)
            break
        except (OSError, ValueError):
            continue
    if os.path.exists(path):
        aside, k = path[:-5] + time.strftime("-%Y%m%d-%H%M%S"), 1
        while os.path.exists(f"{aside}-{k}.dañado"):
            k += 1
        os.replace(path, f"{aside}-{k}.dañado")
    if good is None:
        good = _with_brand(cfg, doc, new_face_design(v, face, variant))
    good["id"] = face
    save_face(cfg, doc["id"], variant["id"], good)
    return when


# ------------------------------------------------------------------ fotos que ya no están en su sitio
def _images(x) -> list[dict]:
    """Lo que apunta a un archivo, esté donde esté dentro del diseño."""
    if isinstance(x, dict):
        return ([x] if isinstance(x.get("path"), str) and x["path"] else []) + [y for k in x.values() for y in _images(k)]
    return [y for k in x for y in _images(k)] if isinstance(x, list) else []


def lost_images(d: dict) -> list[str]:
    """Rutas de las fotos y los logos del arte que no se encuentran."""
    return sorted({x["path"] for e in art_elements(d) for x in _images(e) if not os.path.isfile(x["path"])})


def lost(cfg: str, doc: dict) -> list[str]:
    """Lo que falta en todas las láminas del proyecto."""
    out = set()
    for var in doc["variants"]:
        for f in C.FACES:
            try:
                out.update(lost_images(load_face(cfg, doc["id"], var["id"], f) or {}))
            except (OSError, ValueError):
                continue
    return sorted(out)


def relink(cfg: str, doc: dict, folder: str) -> int:
    """Busca por su nombre, en `folder` y lo que tenga dentro, las fotos que faltan. Con dos del mismo nombre no elige."""
    names: dict[str, list[str]] = {}
    want = {os.path.basename(p).lower() for p in lost(cfg, doc)}
    for base, dirs, files in os.walk(folder) if want else ():
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for n in files:
            if n.lower() in want:
                names.setdefault(n.lower(), []).append(os.path.join(base, n))
    found = set()
    for var in doc["variants"] if names else ():
        for f in C.FACES:
            try:
                d = load_face(cfg, doc["id"], var["id"], f)
            except (OSError, ValueError):
                continue
            hit = False
            for x in _images(art_elements(d or {})):
                got = names.get(os.path.basename(x["path"]).lower()) or []
                if len(got) == 1 and not os.path.isfile(x["path"]):
                    found.add(x["path"])
                    x["path"], hit = got[0], True
            if hit:
                save_face(cfg, doc["id"], var["id"], d)
    return len(found)


def create(cfg: str, doc: dict, variant: dict, v: dict) -> list[str]:
    """Crea la lámina de una propuesta: un diseño por cara que aún no lo tenga (nunca pisa uno que exista).
    Con marca en el proyecto (`doc["brand"]`) cada cara la toma, para el panel «Marca» de Graphics.
    Devuelve las caras creadas y deja `variant["sheet"]`."""
    if variant.get("approved"):
        raise ValueError("La propuesta está aprobada: duplícala para diseñar otra.")
    if not faces_of(v):
        raise ValueError("Este vehículo no tiene caras dibujadas.")
    made = []
    for face in faces_of(v):
        if os.path.exists(face_path(cfg, doc["id"], variant["id"], face)):
            continue
        save_face(cfg, doc["id"], variant["id"], _with_brand(cfg, doc, new_face_design(v, face, variant)))
        made.append(face)
    variant["sheet"] = variant["id"]
    return made


def _with_brand(cfg: str, doc: dict, d: dict) -> dict:
    if doc.get("brand"):
        from brand_core import ecosystem as BE
        from brand_core import store as BS
        if BS.exists(cfg, doc["brand"]):
            BE.stamp(d, BS.load(cfg, doc["brand"]))
    return d


def duplicate(cfg: str, pid: str, src: dict, dst: dict) -> bool:
    """Copia la lámina de `src` a la propuesta nueva `dst` (sin pisar nada). False si `src` no tenía."""
    if not src.get("sheet"):
        return False
    a, b = sheet_dir(cfg, pid, src["id"]), sheet_dir(cfg, pid, dst["id"])
    if not os.path.isdir(a) or os.path.exists(b):
        return False
    os.makedirs(b)
    for name in os.listdir(a):
        face = os.path.splitext(name)[0]
        if face not in C.FACES:
            continue
        if name.endswith(".json"):
            try:
                d = _read(os.path.join(a, name))
            except Damaged:                                   # se copia tal cual: se recupera o se rehace en la copia
                shutil.copy2(os.path.join(a, name), os.path.join(b, name))
                continue
            d["id"] = face
            d.setdefault("signage", {})["variant"] = dst["id"]
            if " · " in d.get("name", ""):
                d["name"] = f"{dst['name']} · {d['name'].split(' · ', 1)[1]}"
            G.save(d, b)
        elif name.endswith(".png"):
            shutil.copy2(os.path.join(a, name), os.path.join(b, name))
    dst["sheet"] = dst["id"]
    return True


# ------------------------------------------------------------------ avisos y estado
def _el_box(e: dict) -> tuple[float, float, float, float]:
    """Caja del elemento (girado, la caja que lo contiene) en coordenadas del diseño."""
    import math
    x, y, w, h = float(e["x"]), float(e["y"]), float(e["w"]), float(e["h"])
    r = math.radians(float(e.get("rot", 0.0) or 0.0))
    if abs(r) < 1e-9:
        return x, y, x + w, y + h
    cx, cy = x + w / 2, y + h / 2
    c, s = abs(math.cos(r)), abs(math.sin(r))
    hw, hh = (w * c + h * s) / 2, (w * s + h * c) / 2
    return cx - hw, cy - hh, cx + hw, cy + hh


def zone_hits(d: dict, v: dict, face: str) -> list[dict]:
    """Arte que cae sobre cristales, zonas no imprimibles o con restricciones u obstáculos (por la caja del
    elemento: es un aviso para revisar, no una medida)."""
    u0, _, _, v1 = _box(v, face)
    zones = [z for z in v.get("zones") or [] if z.get("face") == face and z.get("kind") in ZONE_KINDS]
    out = []
    for e in art_elements(d):
        if e.get("hidden"):
            continue
        x0, y0, x1, y1 = _el_box(e)
        rect = (x0 + u0, v1 - y1, x1 + u0, v1 - y0)          # a mm del vehículo (u, v)
        for z in zones:
            a = abs(P.area(P.clip_rect([tuple(q) for q in z["poly_mm"]], *rect)))
            if a >= HIT_MIN_MM2:
                out.append({"element": e["id"], "name": e.get("name") or _kind_name(e), "zone": z["kind"],
                            "role": z.get("role", ""), "area_mm2": round(a, 1)})
    return out


def _kind_name(e: dict) -> str:
    return {"text": "Texto", "image": "Imagen", "shape": "Forma", "vector": "Vector"}.get(e.get("type"), "Elemento")


def hits_text(hits: list[dict]) -> str:
    seen, lines = set(), []
    for h in hits:
        k = (h["name"], h["zone"])
        if k not in seen:
            seen.add(k)
            lines.append(f"«{h['name']}» cae sobre {ZONE_TEXT[h['zone']]}")
    return "\n".join(lines)


def state(cfg: str, pid: str, variant: dict, v: dict | None) -> list[dict]:
    """Cómo está la lámina de una propuesta, cara a cara (lo que la vista enseña)."""
    out = []
    for face in faces_of(v):
        u0, v0, u1, v1 = _box(v, face)
        row = {"face": face, "name": v["faces"][face].get("name") or C.FACES[face],
               "size_mm": (round(u1 - u0), round(v1 - v0)), "exists": False, "art": 0, "stale": False,
               "hits": [], "lost": [], "precision": C.face_precision(v, face), "error": ""}
        try:
            d = load_face(cfg, pid, variant["id"], face) if variant.get("sheet") else None
        except (OSError, ValueError) as ex:
            d, row["error"] = None, claro(ex)
        if d is not None:
            row.update(exists=True, art=len(art_elements(d)), stale=is_stale(d, v), hits=zone_hits(d, v, face), lost=lost_images(d))
        out.append(row)
    return out


# ------------------------------------------------------------------ salida (pruebas; Qt solo aquí)
def _paint_face(p, d: dict, v: dict, face: str, cache, k: float, guides: bool = True) -> None:
    """Pinta la cara en el pintor `p` (1 mm del diseño = `k` unidades del dispositivo): el color de la
    propuesta y el arte recortados al contorno, y la plantilla encima."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF
    u0, _, _, v1 = _box(v, face)
    poly = QPolygonF([QPointF(float(u) - u0, v1 - float(w)) for u, w in v["faces"][face]["outline_mm"]])
    clip = QPainterPath()
    clip.addPolygon(poly)
    clip.closeSubpath()
    p.save()
    p.scale(k, k)
    p.save()
    p.setClipPath(clip)
    G.paint_design(p, d, cache, img_px=k, max_img=12000, elements=art_elements(d))
    p.restore()
    if guides:
        for el in d["elements"]:
            if is_template(el):
                p.save()
                p.translate(el["x"], el["y"])
                G.paint_element(p, el, cache, editing=True, img_px=k)
                p.restore()
    p.restore()


def render_face(d: dict, v: dict, face: str, px_per_mm: float = 0.2, guides: bool = True, cache=None):
    """La cara como QImage con transparencia fuera del contorno."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    cache = cache or G.ImageCache()
    W, H = max(1, round(d["w"] * px_per_mm)), max(1, round(d["h"] * px_per_mm))
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    _paint_face(p, d, v, face, cache, px_per_mm, guides)
    p.end()
    return img


def export_face_png(d: dict, v: dict, face: str, path: str, px_per_mm: float = 2.0, guides: bool = True) -> str:
    from signage.stage3d import stamp
    img = stamp(render_face(d, v, face, px_per_mm, guides), PROOF_MARK, keep_alpha=True)
    img.setDotsPerMeterX(round(px_per_mm * 1000))
    img.setDotsPerMeterY(round(px_per_mm * 1000))
    if not img.save(path, "PNG"):
        raise OSError(f"No se pudo guardar {path}")
    return path


def export_proof_pdf(pages: list[tuple[dict, str]], v: dict, path: str, scale: int = 10, title: str = "",
                     res: int = 150) -> str:
    """Prueba de diseño en PDF: una página por cara a escala 1:`scale`, con la plantilla encima y la marca de
    prueba. `pages` = [(diseño, cara)]. No es un archivo de producción (fase 7)."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter
    if not pages:
        raise ValueError("No hay caras que exportar.")
    if scale < 1:
        raise ValueError("Escala no válida.")
    cache = G.ImageCache()
    margin, head = 10.0, 16.0                               # mm de la hoja
    tmp = path + ".parte"                                     # si no se puede escribir, el que hubiera se queda como estaba
    w = QPdfWriter(tmp)
    w.setResolution(res)
    w.setCreator("PhootFlow · SIGNAGE STUDIO")
    w.setTitle(title or "Prueba de diseño")
    p = None
    dev = res / 25.4                                          # unidades del PDF por mm de la hoja
    for i, (d, face) in enumerate(pages):
        fw, fh = d["w"] / scale, d["h"] / scale
        size = QPageSize(QSizeF(fw + 2 * margin, fh + 2 * margin + head), QPageSize.Millimeter, "",
                         QPageSize.ExactMatch)
        layout = QPageLayout(size, QPageLayout.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
        if i == 0:
            w.setPageLayout(layout)
            p = QPainter(w)
            if not p.isActive():
                raise PermissionError(errno.EACCES, "no se puede escribir", path)
        else:
            w.setPageLayout(layout)
            w.newPage()
        name = v["faces"][face].get("name") or C.FACES[face]
        f = QFont()
        f.setPixelSize(max(1, round(4.2 * dev)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(27, 33, 51))
        p.drawText(QRectF(margin * dev, margin * 0.6 * dev, (fw + margin) * dev, 6 * dev),
                   Qt.AlignLeft | Qt.AlignVCenter, f"{title} · {name}" if title else name)
        f.setBold(False)
        f.setPixelSize(max(1, round(3.0 * dev)))
        p.setFont(f)
        p.drawText(QRectF(margin * dev, (margin * 0.6 + 6) * dev, (fw + margin) * dev, 5 * dev),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   f"Escala 1:{scale} · cara de {d['w']:.0f} × {d['h']:.0f} mm · "
                   f"{C.precision_label(C.face_precision(v, face))}")
        p.setPen(QColor(208, 69, 69))
        p.drawText(QRectF(margin * dev, (margin * 0.6 + 6) * dev, (fw + margin) * dev, 5 * dev),
                   Qt.AlignRight | Qt.AlignVCenter, PROOF_MARK)
        p.save()
        p.translate(margin * dev, (margin + head) * dev)
        _paint_face(p, d, v, face, cache, dev / scale)
        p.restore()
    done = p.end()
    del p, w
    try:
        if not done:
            raise OSError(f"No se pudo guardar {path}")
        os.replace(tmp, path)
    except OSError as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise OSError(e.errno, e.strerror or str(e), path) from e        # el nombre que ha elegido la persona, no el de paso
    return path

