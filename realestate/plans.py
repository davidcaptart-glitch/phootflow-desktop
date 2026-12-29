"""Planos de REAL ESTATE STUDIO (F5). Sin Qt.

- **Importar** un plano: imagen (JPG, PNG, TIFF, WebP, BMP), PDF (la primera página, con el lector de Windows,
  `pdf_page`), SVG (saneado) o DXF. Se enlaza por referencia como ficha `plan` de la propiedad (nunca se copia ni se
  toca); lo que no es imagen se dibuja a una en los resultados. Un DXF trae su escala de sus unidades
  (`sketch2d.dxf`); si el DXF no dice sus unidades, se pide (`units`), nunca se supone.
- **Calibrar** con una medida: dos puntos del plano y su distancia real (`calibrate`, con quién midió y cuándo).
  Sin calibrar, nada se mide. `check_measure` = una segunda medida conocida para comprobar la escala («cuadra»).
- **Estancias**: un polígono (o rectángulo, `add_rect_room`, que se ajusta arrastrando las esquinas) por estancia con
  su nombre y tipo, que pone el usuario: nada se adivina mirando el plano. Su superficie es **la que mide el
  usuario**: la que sale de sus esquinas sobre el plano que él ha puesto a escala (fuente `SCALE_SRC`, se rehace al
  mover las esquinas o cambiar la escala) o la que escribe con su fuente («medida con láser»); si las dos no cuadran,
  se avisa (`MISMATCH`). Nunca se escribe sola en los datos de la propiedad: si la suma no cuadra con la superficie
  del documento, en la ficha y el folleto va la del documento y la suma solo como «superficie aproximada»
  (`compare_document`).
- `render` = el plano con los nombres, las superficies medidas («sin medir» si falta) y una barra de escala, para la
  ficha, el folleto y la entrega. Va a los resultados como imagen derivada del plano.

Coordenadas de los puntos: píxeles de la imagen del plano (x a la derecha, y hacia abajo).
"""
from __future__ import annotations

import math
import os

import cv2
import numpy as np

import realestate.model as RM

IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
DRAWN_EXT = {".pdf", ".svg", ".dxf"}      # se dibujan a imagen en los resultados
SCALE_SRC = "plano a escala"             # la superficie sale de las esquinas sobre el plano a escala
CHECK_OK_M, CHECK_OK_REL = 0.05, 0.02    # una medida de comprobación «cuadra» si difiere ≤ 5 cm o ≤ 2 %
DOC_DIFF = 0.01                          # la suma de estancias «no cuadra» con el documento si difiere > 1 %
SHOW = ("measures", "names", "colors", "furniture")
# colores de cada estancia en el plano dibujado (contenido del plano, no de la interfaz): tonos claros
ROOM_COLORS = {"salon": "#BDE8CF", "comedor": "#BDE8CF", "cocina": "#F7E3BF", "dormitorio": "#C9DAF5",
               "bano": "#C6EDF2", "recibidor": "#D6D9E0", "pasillo": "#E3E5EA", "terraza": "#F5CFE0",
               "balcon": "#F5CFE0", "jardin": "#CFE9C4", "despacho": "#E2D4F2", "garaje": "#DCDCDC",
               "trastero": "#DCDCDC", "": "#E3E5EA"}
DRAWN_ROOM = {"dormitorio": "#D9D2F7"}   # el segundo dormitorio, otro tono (como la lámina)
MISMATCH = 0.10            # avisa si lo dibujado y lo medido difieren más de un 10 %
DXF_PX = 3000              # lado largo de la imagen de un DXF
MAX_ROOMS = 200


# ------------------------------------------------------------------ saneado
def _pt(p) -> list[float] | None:
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return None
    return [x, y] if math.isfinite(x) and math.isfinite(y) else None


def _room(r: dict) -> dict | None:
    if not isinstance(r, dict):
        return None
    poly = [q for q in (_pt(p) for p in r.get("poly") or []) if q]
    if len(poly) < 3:
        return None
    area = RM._num(r.get("area_m2"), None, 0, 1e6)
    return {"id": r.get("id") if isinstance(r.get("id"), str) else RM.new_id("r"),
            "name": RM._s(r.get("name"), 80), "room": r.get("room") if r.get("room") in RM.ROOMS else "",
            "poly": poly, "rect": bool(r.get("rect")) and len(poly) == 4,
            "area_m2": round(area, 2) if area else None,
            "area_source": RM._s(r.get("area_source"), 200) if area else ""}


def clean(plans) -> list[dict]:
    out = []
    for p in plans or []:
        if not isinstance(p, dict) or not isinstance(p.get("item"), str):
            continue
        sc = p.get("scale") if isinstance(p.get("scale"), dict) else None
        scale = None
        if sc:
            a, b, L = _pt(sc.get("a")), _pt(sc.get("b")), RM._num(sc.get("m"), None, 1e-4, 1e5)
            ppm = RM._num(sc.get("px_per_m"), None, 1e-6, 1e9)
            if ppm:
                scale = {"a": a, "b": b, "m": L, "px_per_m": ppm, "from": RM._s(sc.get("from"), 40),
                         "who": RM._s(sc.get("who"), 80), "when": RM._num(sc.get("when"), None)}
        ck = p.get("check") if isinstance(p.get("check"), dict) else None
        check = None
        if ck and _pt(ck.get("a")) and _pt(ck.get("b")) and RM._num(ck.get("m"), None, 1e-4, 1e5):
            check = {"a": _pt(ck["a"]), "b": _pt(ck["b"]), "m": RM._num(ck["m"], None, 1e-4, 1e5),
                     "what": RM._s(ck.get("what"), 80)}
        show = p.get("show") if isinstance(p.get("show"), dict) else {}
        out.append({"id": p.get("id") if isinstance(p.get("id"), str) else RM.new_id("pl"),
                    "item": p["item"], "image": RM._s(p.get("image"), 600), "name": RM._s(p.get("name"), 120),
                    "floor": RM._s(p.get("floor"), 40), "scale": scale, "check": check,
                    "units": RM._s(p.get("units"), 8), "ack": RM._s(p.get("ack"), 40),
                    "show": {k: bool(show.get(k, True)) for k in SHOW},
                    "rooms": [r for r in (_room(r) for r in p.get("rooms") or []) if r][:MAX_ROOMS]})
    return out


def plans(doc: dict) -> list[dict]:
    ps = clean(doc.get("plans"))
    if ps != doc.get("plans"):          # si ya estaban bien, los mismos: quien está cambiando uno no se queda con una copia vieja
        doc["plans"] = ps
    return doc["plans"]


def plan(doc: dict, plid: str) -> dict | None:
    return next((p for p in plans(doc) if p["id"] == plid), None)


# ------------------------------------------------------------------ importar
def image_path(doc: dict, p: dict) -> str:
    """La imagen sobre la que se dibuja: la del DXF dibujado o el propio archivo."""
    return p["image"] or RM.item_path(doc, RM.item(doc, p["item"]))


def import_plan(doc: dict, path: str, results: str, name: str = "", floor: str = "",
                units: str | None = None) -> dict:
    """Añade el plano. Un DXF sin unidades lanza ValueError con `needs_units` en el mensaje: se pregunta."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMG_EXT and ext not in DRAWN_EXT:
        raise ValueError("Ese tipo de plano aún no se puede abrir aquí (imagen, PDF, SVG o DXF). "
                         "Un DWG: guárdalo antes como DXF o PDF.")
    img, ppm = None, None
    if ext == ".dxf":
        img, ppm = dxf_image(path, units)       # antes de apuntar nada: sin unidades, se pregunta
    elif ext == ".svg":
        img = svg_image(path)
    x = RM.add_file(doc, path, kind="plan", name=name)
    p = {"id": RM.new_id("pl"), "item": x["id"], "image": "", "name": name or x["name"], "floor": floor,
         "scale": None, "rooms": [], "units": units or ""}
    if ext in DRAWN_EXT:
        from realestate import store as RS
        out = RS.unique_path(results, (name or x["name"]) + "-plano", ".png")
        if ext == ".pdf":
            import pdf_page
            try:
                pdf_page.render(path, out, DXF_PX)
                pdf_page.flatten(out)
            except ValueError:
                doc["items"].remove(x)
                raise
        else:
            cv2.imencode(".png", img)[1].tofile(out)
        p["image"] = out
        if ppm:
            p["scale"] = {"a": None, "b": None, "m": None, "px_per_m": ppm, "from": "dxf", "who": "",
                          "when": None}
    p = clean([p])[0]
    plans(doc).append(p)
    RM.log(doc, f"Plano añadido: {p['name']}")
    return p


FURNITURE_LAYERS = ("mueble", "mobil", "furn", "equip", "sanit")


def svg_image(path: str) -> np.ndarray:
    """Un SVG (saneado: sin enlaces, scripts ni entidades) dibujado a imagen BGR sobre blanco."""
    from ai_core.vectorize import render as VR
    from ai_core.vectorize.sanitize import sanitize
    with open(path, "rb") as f:
        res = sanitize(f.read(), optimize=False)
    svg = res.svg
    w, h = (res.viewbox[2], res.viewbox[3]) if res.viewbox and res.viewbox[2] > 0 else (res.width, res.height)
    W, H = VR.fit(w, h, DXF_PX)
    rgba = VR.render(svg, W, H, background=(255, 255, 255, 255))
    return np.ascontiguousarray(rgba[..., 2::-1])


def dxf_image(path: str, units: str | None = None, furniture: bool = True) -> tuple[np.ndarray, float]:
    """(imagen BGR en blanco y negro, píxeles por metro) de un DXF en mm. `furniture=False` deja fuera las capas de
    muebles y sanitarios (por el nombre de la capa)."""
    from sketch2d import dxf, geom
    sk, _rep = dxf.read(path, units=units)
    if sk is None:
        raise ValueError("needs_units: el DXF no dice en qué unidades está. Elige mm, cm, m, in o ft.")
    pts = []
    curves = []
    for e in sk["entities"]:
        if e.get("construction") or e.get("type") == "point":
            continue
        if not furniture and any(w in str(e.get("layer") or "").lower() for w in FURNITURE_LAYERS):
            continue
        c = geom.curve(sk, e)
        n = 64 if e["type"] != "line" else 2
        seg = [c.point(t) for t in np.linspace(0, 1, n)]
        curves.append(seg)
        pts += seg
    if not pts:
        raise ValueError("El DXF no tiene líneas que dibujar.")
    P = np.array(pts, float)
    lo, hi = P.min(0), P.max(0)
    span = max(hi - lo)
    if span <= 0:
        raise ValueError("El DXF no tiene tamaño.")
    k = (DXF_PX - 80) / span                    # px por mm
    W, H = int((hi[0] - lo[0]) * k) + 80, int((hi[1] - lo[1]) * k) + 80
    img = np.full((H, W, 3), 255, np.uint8)
    for seg in curves:
        q = np.array([[(x - lo[0]) * k + 40, H - ((y - lo[1]) * k + 40)] for x, y in seg], np.int32)
        cv2.polylines(img, [q], False, (30, 30, 30), 2, cv2.LINE_AA)
    return img, k * 1000.0


# ------------------------------------------------------------------ escala y medidas
def calibrate(p: dict, a, b, meters: float, who: str = "") -> float:
    """Escala con una medida real entre dos puntos. Devuelve píxeles por metro. Las superficies que salen del plano
    (`SCALE_SRC`) se rehacen con la escala nueva."""
    a, b = _pt(a), _pt(b)
    if a is None or b is None:
        raise ValueError("Faltan los dos puntos.")
    d = math.dist(a, b)
    if d < 5:
        raise ValueError("Los dos puntos están demasiado juntos: elige una medida más larga.")
    try:
        m = float(meters)
    except (TypeError, ValueError):
        raise ValueError("Escribe la medida en metros.") from None
    if not (0 < m < 1e5):
        raise ValueError("Escribe la medida en metros.")
    p["scale"] = {"a": a, "b": b, "m": m, "px_per_m": d / m, "from": "medida", "who": RM._s(who, 80),
                  "when": __import__("time").time()}
    sync_areas(p)
    return p["scale"]["px_per_m"]


def check_measure(p: dict, a, b, meters, what: str = "") -> dict:
    """Una segunda medida que conoces, para comprobar la escala. Devuelve `check_state`."""
    a, b = _pt(a), _pt(b)
    if a is None or b is None or math.dist(a, b) < 5:
        raise ValueError("Traza la segunda medida de un extremo a otro.")
    try:
        m = float(str(meters).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("Escribe la medida en metros.") from None
    if not (0 < m < 1e5):
        raise ValueError("Escribe la medida en metros.")
    p["check"] = {"a": a, "b": b, "m": m, "what": RM._s(what, 80)}
    return check_state(p)


def check_state(p: dict) -> dict | None:
    """{plan_m, real_m, diff_m, ok} de la medida de comprobación, o None si no la hay o no hay escala."""
    ck = p.get("check")
    if not ck or not calibrated(p):
        return None
    on_plan = distance_m(p, ck["a"], ck["b"])
    diff = abs(on_plan - ck["m"])
    return {"plan_m": on_plan, "real_m": ck["m"], "diff_m": diff, "what": ck.get("what") or "",
            "ok": diff <= max(CHECK_OK_M, CHECK_OK_REL * ck["m"])}


def calibrated(p: dict) -> bool:
    return bool(p.get("scale") and p["scale"].get("px_per_m"))


def distance_m(p: dict, a, b) -> float | None:
    if not calibrated(p):
        return None
    return math.dist(_pt(a), _pt(b)) / p["scale"]["px_per_m"]


def drawn_m2(p: dict, poly) -> float | None:
    """Superficie del polígono según la escala: **orientativa** (solo para avisar)."""
    if not calibrated(p):
        return None
    q = np.array(poly, float)
    a = 0.5 * abs(np.dot(q[:, 0], np.roll(q[:, 1], 1)) - np.dot(q[:, 1], np.roll(q[:, 0], 1)))
    return a / p["scale"]["px_per_m"] ** 2


# ------------------------------------------------------------------ estancias
def add_room(p: dict, poly, name: str = "", room: str = "", rect: bool = False) -> dict:
    r = _room({"poly": poly, "name": name or RM.ROOMS.get(room, "") or "Estancia", "room": room, "rect": rect})
    if r is None:
        raise ValueError("Una estancia necesita al menos tres puntos.")
    if len(p["rooms"]) >= MAX_ROOMS:
        raise ValueError("Demasiadas estancias en un plano.")
    p["rooms"].append(r)
    if calibrated(p):                            # sus esquinas sobre el plano a escala: la medida del usuario
        r["area_m2"], r["area_source"] = round(float(drawn_m2(p, r["poly"])), 2), SCALE_SRC
    return r


def add_rect_room(p: dict, a, b, name: str = "", room: str = "") -> dict:
    """Estancia rectangular de la esquina `a` a la `b` (se ajusta luego arrastrando las esquinas)."""
    a, b = _pt(a), _pt(b)
    if a is None or b is None or abs(a[0] - b[0]) < 4 or abs(a[1] - b[1]) < 4:
        raise ValueError("Arrastra de una esquina de la estancia a la opuesta.")
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    return add_room(p, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], name, room, rect=True)


def move_corner(p: dict, rid: str, i: int, pt) -> dict:
    """Mueve una esquina. En un rectángulo, las dos de al lado la siguen para que siga siéndolo."""
    r = room(p, rid)
    q = _pt(pt)
    if r is None or q is None or not 0 <= i < len(r["poly"]):
        raise ValueError("Esa esquina no existe.")
    if r["rect"]:
        x0, y0 = r["poly"][0]
        x1, y1 = r["poly"][2]
        xs, ys = [x0, x1], [y0, y1]
        xs[0 if i in (0, 3) else 1] = q[0]
        ys[0 if i in (0, 1) else 1] = q[1]
        (x0, x1), (y0, y1) = sorted(xs), sorted(ys)
        if x1 - x0 < 4 or y1 - y0 < 4:
            raise ValueError("La estancia se queda sin tamaño.")
        r["poly"] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    else:
        r["poly"][i] = q
    if r["area_source"] == SCALE_SRC:
        r["area_m2"] = round(float(drawn_m2(p, r["poly"])), 2) if calibrated(p) else None
    return r


def sync_areas(p: dict) -> None:
    """Las superficies que salen del plano, con la escala de ahora (las escritas a mano no se tocan)."""
    for r in p["rooms"]:
        if r["area_source"] == SCALE_SRC or (r["area_m2"] is None and calibrated(p)):
            r["area_m2"], r["area_source"] = round(float(drawn_m2(p, r["poly"])), 2), SCALE_SRC


def dims_m(p: dict, r: dict) -> tuple[float, float] | None:
    """(ancho, fondo) en metros de una estancia rectangular a escala."""
    if not (r["rect"] and calibrated(p)):
        return None
    k = p["scale"]["px_per_m"]
    (x0, y0), (x1, y1) = r["poly"][0], r["poly"][2]
    return abs(x1 - x0) / k, abs(y1 - y0) / k


def is_outside(r: dict) -> bool:
    return r["room"] in RM.EXTERIOR


def room(p: dict, rid: str) -> dict | None:
    return next((r for r in p["rooms"] if r["id"] == rid), None)


def set_area(p: dict, rid: str, value, source: str) -> dict:
    """La superficie que ha medido el usuario, con de dónde sale («medida con láser», «escritura»…).
    Vacío = sin medir. Sin fuente no se acepta."""
    r = room(p, rid)
    if r is None:
        raise KeyError(rid)
    if value in ("", None):
        r["area_m2"], r["area_source"] = None, ""
        return r
    v = RM._num(value, None, 0.01, 1e6)
    if v is None:
        raise ValueError("Escribe la superficie en m².")
    if not str(source or "").strip():
        raise ValueError("Di de dónde sale la medida (por ejemplo «medida con láser» o «nota simple»).")
    r["area_m2"], r["area_source"] = round(v, 2), RM._s(source, 200)
    return r


def remove_room(p: dict, rid: str) -> bool:
    n = len(p["rooms"])
    p["rooms"] = [r for r in p["rooms"] if r["id"] != rid]
    return len(p["rooms"]) < n


def check(p: dict) -> list[dict]:
    """Avisos del plano: sin escala, estancias sin medir, medida que no cuadra con el dibujo."""
    out = []
    if not calibrated(p):
        out.append({"level": "warn", "text": "Sin escala: marca una medida que conozcas (una puerta, una pared)."})
    for r in p["rooms"]:
        if r["area_m2"] is None:
            out.append({"level": "info", "room": r["id"], "text": f"{r['name']}: sin medir."})
            continue
        d = drawn_m2(p, r["poly"])
        if r["area_source"] != SCALE_SRC and d and abs(d - r["area_m2"]) / r["area_m2"] > MISMATCH:
            out.append({"level": "warn", "room": r["id"],
                        "text": f"{r['name']}: has medido {fmt_m2(r['area_m2'])} y en el plano salen unos "
                                f"{fmt_m2(d)}. Revisa la escala, el dibujo o la medida."})
    return out


def totals(doc: dict) -> dict:
    """Suma de lo medido por el usuario y lo que falta por medir; lo de dentro y lo de fuera (terraza, balcón,
    jardín…), aparte."""
    inside, outside, missing = 0.0, 0.0, []
    for p in plans(doc):
        for r in p["rooms"]:
            if r["area_m2"] is None:
                missing.append(f"{p['name']} · {r['name']}")
            elif is_outside(r):
                outside += r["area_m2"]
            else:
                inside += r["area_m2"]
    return {"measured_m2": round(inside + outside, 2), "inside_m2": round(inside, 2),
            "outside_m2": round(outside, 2), "missing": missing}


DOC_AREAS = (("usable_m2", "útil"),)      # la construida lleva paredes y zonas comunes: no se compara


def compare_document(doc: dict) -> dict | None:
    """Si la suma de dentro no cuadra con la superficie útil del documento: {sum,
    value, kind, source}. En la ficha y el folleto va la del documento; la suma solo como «superficie aproximada»."""
    t = totals(doc)
    if not t["inside_m2"]:
        return None
    for key, kind in DOC_AREAS:
        v = doc["facts"].get(key)
        if v:
            if abs(t["inside_m2"] - v) / v > DOC_DIFF:
                return {"sum": t["inside_m2"], "value": v, "kind": kind, "key": key,
                        "source": RM.fact_source(doc, key)}
            return None
    return None


def fmt_m2(v: float) -> str:
    return f"{v:,.1f}".replace(",", " ").replace(".", ",").replace(" ", ".") + " m²"


# ------------------------------------------------------------------ dibujar
def _font(size: int):
    from PIL import ImageFont
    for f in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def room_color(p: dict, r: dict) -> str:
    """Color de la estancia en el plano: por su tipo; el segundo dormitorio, otro tono."""
    if r["room"] == "dormitorio":
        same = [x["id"] for x in p["rooms"] if x["room"] == "dormitorio"]
        if same.index(r["id"]) % 2:
            return DRAWN_ROOM["dormitorio"]
    return ROOM_COLORS.get(r["room"], ROOM_COLORS[""])


def can_hide_furniture(p: dict) -> bool:
    """Solo un DXF tiene los muebles aparte (en su capa); en una imagen o un PDF son parte del dibujo."""
    return bool(p["image"]) and bool(p.get("scale") and p["scale"].get("from") == "dxf")


def set_show(doc: dict, p: dict, key: str, on: bool) -> None:
    """Qué se ve en el plano dibujado: medidas, nombres, colores y (solo en un DXF) los muebles."""
    if key not in SHOW:
        raise KeyError(key)
    if key == "furniture":
        if not can_hide_furniture(p):
            raise ValueError("Los muebles solo se quitan en un DXF que los tenga en su capa.")
        img, _ = dxf_image(RM.item_path(doc, RM.item(doc, p["item"])), p.get("units") or None, furniture=on)
        cv2.imencode(".png", img)[1].tofile(p["image"])        # la imagen es nuestra (resultados)
    p["show"][key] = bool(on)


def render(doc: dict, p: dict, max_px: int = 2400) -> np.ndarray:
    """El plano (RGB) con las estancias (color, nombre y superficie medida, según `p["show"]`) y la barra de
    escala."""
    from PIL import Image, ImageDraw
    src = image_path(doc, p)
    a = cv2.imdecode(np.fromfile(src, np.uint8), cv2.IMREAD_COLOR)
    if a is None:
        raise ValueError(f"No se puede leer el plano: {os.path.basename(src)}")
    k = min(1.0, max_px / max(a.shape[:2]))
    if k < 1:
        a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    im = Image.fromarray(a[..., ::-1]).convert("RGB")
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(over)
    fs = max(14, int(max(im.size) / 70))
    f1, f2 = _font(fs), _font(int(fs * 0.8))
    show = p["show"]
    for r in p["rooms"]:
        q = [(x * k, y * k) for x, y in r["poly"]]
        if show["colors"]:
            c = room_color(p, r)
            rgb = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
            dr.polygon(q, fill=rgb + (150,), outline=(40, 50, 70, 255))
        else:
            dr.polygon(q, outline=(40, 50, 70, 255))
    im = Image.alpha_composite(im.convert("RGBA"), over)
    dr = ImageDraw.Draw(im)
    for r in p["rooms"]:                         # los textos, encima del color (se leen enteros)
        q = [(x * k, y * k) for x, y in r["poly"]]
        cx, cy = np.mean([x for x, _ in q]), np.mean([y for _, y in q])
        lines = []
        if show["names"]:
            lines.append((r["name"], f1))
        if show["measures"]:
            lines.append((fmt_m2(r["area_m2"]) if r["area_m2"] is not None else "sin medir", f2))
        y = cy - len(lines) * fs * 0.55
        for t, f in lines:
            w = dr.textlength(t, font=f)
            dr.text((cx - w / 2, y), t, font=f, fill=(20, 30, 60, 255))
            y += fs * 1.15
    if calibrated(p):                           # barra de escala de un número redondo de metros
        ppm = p["scale"]["px_per_m"] * k
        meters = next((m for m in (1, 2, 5, 10, 20, 50, 100) if m * ppm >= im.size[0] * 0.12), 100)
        dr = ImageDraw.Draw(im)
        x0, y0 = fs, im.size[1] - fs * 2
        dr.rectangle((x0, y0, x0 + meters * ppm, y0 + fs * 0.35), fill=(20, 30, 60, 255))
        dr.text((x0, y0 - fs * 1.2), f"{meters} m", font=f2, fill=(20, 30, 60, 255))
    return np.asarray(im.convert("RGB"))


def save_render(doc: dict, p: dict, results: str) -> dict:
    """El plano dibujado como imagen derivada del plano (resultados; nunca pisa)."""
    from realestate import store as RS
    img = render(doc, p)
    out = RS.unique_path(results, p["name"] + "-plano-estancias", ".png")
    cv2.imencode(".png", img[..., ::-1])[1].tofile(out)
    # un plano con rótulos no es una foto: ficha `plan`, original, que recuerda de qué plano sale
    return RM.add_file(doc, out, kind="plan", module="realestate", derived_from=[p["item"]],
                       process={"op": "plan", "plan": p["id"]}, name=p["name"] + " · estancias")
