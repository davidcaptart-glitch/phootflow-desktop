"""Planos de REAL ESTATE STUDIO (F5). Sin Qt.

- **Importar** un plano: imagen (JPG, PNG, TIFF, WebP, BMP) o DXF. Se enlaza por referencia como ficha `plan` de la
  propiedad (nunca se copia ni se toca). Un DXF se dibuja a imagen en los resultados y trae su escala de sus unidades
  (`sketch2d.dxf`); si el DXF no dice sus unidades, se pide (`units`), nunca se supone.
- **Calibrar** con una medida: dos puntos del plano y su distancia real (`calibrate`). Sin calibrar, nada se mide.
- **Estancias**: un polígono por estancia con su nombre y tipo (`ROOMS` de la propiedad). La **superficie es la que
  mide el usuario** (`area_m2` + `area_source`, como los datos verificados); la del dibujo (`drawn_m2`) es
  orientativa y solo sirve para avisar si no cuadra con la medida (`MISMATCH`): nunca se escribe sola en ningún
  sitio, ni en los datos de la propiedad.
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
            "poly": poly, "area_m2": round(area, 2) if area else None,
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
                scale = {"a": a, "b": b, "m": L, "px_per_m": ppm, "from": RM._s(sc.get("from"), 40)}
        out.append({"id": p.get("id") if isinstance(p.get("id"), str) else RM.new_id("pl"),
                    "item": p["item"], "image": RM._s(p.get("image"), 600), "name": RM._s(p.get("name"), 120),
                    "floor": RM._s(p.get("floor"), 40), "scale": scale,
                    "rooms": [r for r in (_room(r) for r in p.get("rooms") or []) if r][:MAX_ROOMS]})
    return out


def plans(doc: dict) -> list[dict]:
    doc["plans"] = clean(doc.get("plans"))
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
    if ext not in IMG_EXT and ext != ".dxf":
        raise ValueError("Ese tipo de plano aún no se puede abrir aquí (imagen o DXF). "
                         "Un PDF o un DWG: guárdalo antes como imagen o DXF.")
    x = RM.add_file(doc, path, kind="plan", name=name)
    p = {"id": RM.new_id("pl"), "item": x["id"], "image": "", "name": name or x["name"], "floor": floor,
         "scale": None, "rooms": []}
    if ext == ".dxf":
        img, ppm = dxf_image(path, units)
        from realestate import store as RS
        out = RS.unique_path(results, (name or x["name"]) + "-plano", ".png")
        cv2.imencode(".png", img)[1].tofile(out)
        p["image"] = out
        p["scale"] = {"a": None, "b": None, "m": None, "px_per_m": ppm, "from": "dxf"}
    plans(doc).append(p)
    RM.log(doc, f"Plano añadido: {p['name']}")
    return p


def dxf_image(path: str, units: str | None = None) -> tuple[np.ndarray, float]:
    """(imagen BGR en blanco y negro, píxeles por metro) de un DXF en mm."""
    from sketch2d import dxf, geom
    sk, _rep = dxf.read(path, units=units)
    if sk is None:
        raise ValueError("needs_units: el DXF no dice en qué unidades está. Elige mm, cm, m, in o ft.")
    pts = []
    curves = []
    for e in sk["entities"]:
        if e.get("construction") or e.get("type") == "point":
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
def calibrate(p: dict, a, b, meters: float) -> float:
    """Escala con una medida real entre dos puntos. Devuelve píxeles por metro."""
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
    p["scale"] = {"a": a, "b": b, "m": m, "px_per_m": d / m, "from": "medida"}
    return p["scale"]["px_per_m"]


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
def add_room(p: dict, poly, name: str = "", room: str = "") -> dict:
    r = _room({"poly": poly, "name": name or RM.ROOMS.get(room, "") or "Estancia", "room": room})
    if r is None:
        raise ValueError("Una estancia necesita al menos tres puntos.")
    if len(p["rooms"]) >= MAX_ROOMS:
        raise ValueError("Demasiadas estancias en un plano.")
    p["rooms"].append(r)
    return r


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
        if d and abs(d - r["area_m2"]) / r["area_m2"] > MISMATCH:
            out.append({"level": "warn", "room": r["id"],
                        "text": f"{r['name']}: has medido {fmt_m2(r['area_m2'])} y en el plano salen unos "
                                f"{fmt_m2(d)}. Revisa la escala, el dibujo o la medida."})
    return out


def totals(doc: dict) -> dict:
    """Suma de lo medido por el usuario (nunca lo dibujado) y lo que falta por medir."""
    measured, missing = 0.0, []
    for p in plans(doc):
        for r in p["rooms"]:
            if r["area_m2"] is None:
                missing.append(f"{p['name']} · {r['name']}")
            else:
                measured += r["area_m2"]
    return {"measured_m2": round(measured, 2), "missing": missing}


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


def render(doc: dict, p: dict, max_px: int = 2400) -> np.ndarray:
    """El plano (RGB) con las estancias, sus nombres y superficies medidas y la barra de escala."""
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
    for r in p["rooms"]:
        q = [(x * k, y * k) for x, y in r["poly"]]
        dr.polygon(q, fill=(70, 120, 200, 40), outline=(40, 80, 160, 255))
        cx, cy = np.mean([x for x, _ in q]), np.mean([y for _, y in q])
        txt2 = fmt_m2(r["area_m2"]) if r["area_m2"] is not None else "sin medir"
        for t, f, dy in ((r["name"], f1, -fs * 0.6), (txt2, f2, fs * 0.55)):
            w = dr.textlength(t, font=f)
            dr.text((cx - w / 2, cy + dy - fs * 0.5), t, font=f, fill=(20, 30, 60, 255))
    im = Image.alpha_composite(im.convert("RGBA"), over)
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
