"""Tatuajes colocados sobre un cuerpo, un escaneo o un objeto (sin ventanas).

    m = add_map(doc, ruta, "scan", adult=True)     # el modelo sobre el que se prueba
    p = place(doc, m, id del diseño, ancla, w_mm)  # el diseño enlazado, a su tamaño real
    r = report(patch, art(…))                      # cuánto se deforma, qué zonas y si se puede colocar ahí
    save_flat(ruta, …)                             # el dibujo plano a tamaño real, para el stencil

Vive en `doc["bodymaps"]` del proyecto: modelo + lista de colocaciones, la última encima. Cada una guarda el diseño (su ficha en
`doc["assets"]`), el ancla, el tamaño y el giro, **nunca píxeles**: se vuelve a pintar desde el original. `sig` es la huella de lo
que se ve del original, así que guardarlo sin cambiar nada no avisa.

Solo personas adultas (`adult`), y un escaneo de una persona es siempre privado (`private`): no se duplica con el proyecto.
"""
from __future__ import annotations

import copy
import hashlib
import math
import os

import cv2
import numpy as np

import flow_assets as FA
import tattoo.model as TM
from tattoo.surface import MAX_SIDE, Patch, Surface, SurfaceError

KINDS = {"body": "Cuerpo", "scan": "Escaneo", "character": "Personaje", "object": "Objeto"}
NOTICE, STRONG = 0.08, 0.20                  # desde cuánto se avisa. Punto de partida: se afina con pruebas sobre piel
MISSING = 1.0                                # mm² de tinta sin piel debajo que se pasan por alto
MAX_PX = 12000
ROWS, COLS = ("arriba", "en el centro", "abajo"), ("a la izquierda", "", "a la derecha")


def zone_name(row: int, col: int) -> str:
    if row == 1:
        return COLS[col] or "en el centro"
    return f"{ROWS[row]} {COLS[col]}".strip()


# ------------------------------------------------------------------ el modelo
def add_map(doc: dict, path: str, kind: str, adult: bool = False, name: str = "") -> dict:
    """Un modelo donde probar tatuajes, por referencia. `adult`: quien lo añade confirma que es una persona adulta."""
    if kind not in KINDS:
        raise ValueError("No se conoce ese tipo de modelo.")
    if kind != "object" and not adult:
        raise SurfaceError("TATTOO solo trabaja con personas adultas: hay que confirmarlo antes de añadir el modelo.")
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    m = clean_map({"kind": kind, "adult": bool(adult), "path": os.path.abspath(path),
                   "name": name or os.path.splitext(os.path.basename(path))[0]})
    doc["bodymaps"].append(m)
    return m


def clean_map(m: dict) -> dict:
    """Completa y dentro de sus límites; lo que no conoce se conserva."""
    m = copy.deepcopy(m)
    m["id"] = m["id"] if isinstance(m.get("id"), str) else TM.new_id("m")
    m["kind"] = m["kind"] if m.get("kind") in KINDS else "body"
    m["adult"] = m.get("adult") is True
    m["private"] = m["kind"] == "scan" or bool(m.get("private"))
    m["name"], m["path"] = str(m.get("name") or KINDS[m["kind"]])[:120], str(m.get("path") or "")
    m["placements"] = [q for q in (_clean(p) for p in m.get("placements") or []) if q]
    return m


def _clean(p) -> dict | None:
    if not isinstance(p, dict) or not isinstance(p.get("asset"), str):
        return None
    a = p.get("anchor")
    try:
        a = {"topo": str(a["topo"]), "tri": int(a["tri"]), "bary": [float(x) for x in a["bary"]], "up": [float(x) for x in a["up"]]}
        ok = len(a["bary"]) == 3 and len(a["up"]) == 2 and a["tri"] >= 0 and np.isfinite(a["bary"] + a["up"]).all() and any(a["up"])
    except (TypeError, KeyError, ValueError):
        ok = False
    size = TM._size(p.get("size_mm"))
    if not ok or size is None:
        return None
    out = {**p, "id": p["id"] if isinstance(p.get("id"), str) else TM.new_id("c"), "anchor": a, "size_mm": size,
           "name": str(p.get("name") or "Tatuaje")[:120], "rot": round(TM._num(p.get("rot"), 0.0, -1e6, 1e6) % 360, 3),
           "opacity": TM._num(p.get("opacity"), 1.0, 0.0, 1.0), "visible": p.get("visible") is not False,
           "locked": bool(p.get("locked")), "board": int(TM._num(p.get("board"), 0, 0, 999)), "sig": str(p.get("sig") or "")}
    s = p.get("seen")
    out["seen"] = [float(s[0]), int(s[1])] if isinstance(s, (list, tuple)) and len(s) == 2 and all(TM._num(x) is not None for x in s) else None
    return out


def usable(m: dict) -> None:
    if m["kind"] != "object" and not m["adult"]:
        raise SurfaceError("TATTOO solo trabaja con personas adultas: falta confirmarlo en este modelo.")


# ------------------------------------------------------------------ las colocaciones
def get(m: dict, pid: str) -> dict:
    return next(p for p in m["placements"] if p["id"] == pid)


def place(doc: dict, m: dict, did: str, anchor: dict, w_mm: float | None = None, rot: float = 0.0, board: int = 0) -> dict:
    """Pone un diseño del proyecto encima de los demás. Sin `w_mm`, a su tamaño: el escrito en el proyecto o el del original."""
    usable(m)
    d = TM.design(doc, did)
    if d is None:
        raise KeyError(did)
    path = doc["assets"][d["asset"]]["path"]
    nat = natural_mm(path, board)
    w = float(w_mm) if w_mm else (d["size_mm"] or nat)[0]
    size = [w, w * nat[1] / nat[0]]
    if not (0 < min(size) and max(size) <= MAX_SIDE):
        raise SurfaceError("El tamaño del tatuaje tiene que estar entre 0 y 2000 mm.")
    p = _clean({"asset": d["asset"], "design": did, "name": d["name"], "anchor": anchor, "size_mm": size, "rot": rot, "board": board,
                "sig": signature(path, board), "seen": list(FA._stat(path))})
    if p is None:
        raise SurfaceError("Ese sitio no es válido.")
    m["placements"].append(p)
    return p


def change(m: dict, pid: str, **kw) -> dict:
    """Cambia sitio (`anchor`), giro, tamaño (`w_mm`: el alto va con él), opacidad, nombre, candado o si se ve."""
    p = get(m, pid)
    if p["locked"] and set(kw) - {"locked", "visible", "name"}:
        raise SurfaceError(f"«{p['name']}» está bloqueado.")
    w = kw.pop("w_mm", None)
    if w is not None:
        kw["size_mm"] = [float(w), float(w) * p["size_mm"][1] / p["size_mm"][0]]
        if not (0 < min(kw["size_mm"]) and max(kw["size_mm"]) <= MAX_SIDE):
            raise SurfaceError("El tamaño del tatuaje tiene que estar entre 0 y 2000 mm.")
    new = _clean({**p, **kw})
    if new is None:
        raise SurfaceError("Ese sitio no es válido.")
    p.clear()
    p.update(new)
    return p


def remove(m: dict, pid: str) -> None:
    m["placements"].remove(get(m, pid))


def reorder(m: dict, pid: str, to: int) -> None:
    """A la posición `to` de la pila (0 = debajo de todos)."""
    p = get(m, pid)
    m["placements"].remove(p)
    m["placements"].insert(max(0, min(to, len(m["placements"]))), p)


def lay(surface: Surface, p: dict, quick: bool = False) -> Patch:
    return surface.lay(p["anchor"], *p["size_mm"], p["rot"], quick)


# ------------------------------------------------------------------ el original
def natural_mm(path: str, board: int = 0) -> tuple[float, float]:
    """Lo que mide el original: la mesa de VECTOR, el SVG o la imagen con sus puntos por pulgada (sin ellos, 300)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pfvector":
        import graphics_vector_link as GL
        ab = GL._board(GL._load(path), board)
        return ab["w"] / TM.MM_PX, ab["h"] / TM.MM_PX
    if ext == ".svg":
        r = _svg(path)
        return (r.width or 300) / TM.MM_PX, (r.height or 300) / TM.MM_PX
    from PIL import Image
    try:
        with Image.open(path) as im:
            dpi = im.info.get("dpi", (300, 300))
            x, y = (float(v) if 30 <= float(v) <= 2400 else 300.0 for v in dpi[:2])
            return im.width / x * 25.4, im.height / y * 25.4
    except (OSError, TypeError, ValueError) as e:
        raise SurfaceError("Ese diseño no se puede poner en un modelo: usa un dibujo de VECTOR, un SVG o una imagen.") from e


def _svg(path: str):
    from ai_core.vectorize.sanitize import sanitize
    with open(path, "rb") as f:
        data = f.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise SurfaceError("Ese SVG es demasiado grande.")
    return sanitize(data)


def signature(path: str, board: int = 0) -> str:
    """Huella de lo que se ve del original; '' si no se puede leer."""
    if path.lower().endswith(".pfvector"):
        import graphics_vector_link as GL
        return GL.vector_sig(path, board)
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return ""


def state(doc: dict, p: dict) -> str:
    """«ok», «changed» (el original ha cambiado) o «missing» (ya no está)."""
    rec = doc["assets"].get(p["asset"]) or {}
    path = rec.get("path", "")
    if not os.path.isfile(path):
        return "missing"
    if p["seen"] and list(FA._stat(path)) == p["seen"]:
        return "ok"
    return "ok" if signature(path, p["board"]) == p["sig"] else "changed"


def update(doc: dict, p: dict) -> dict:
    """Acepta el original de ahora: mismo sitio, giro y ancho; el alto, el que tenga el dibujo nuevo."""
    path = doc["assets"][p["asset"]]["path"]
    sig = signature(path, p["board"])
    if not sig:
        raise SurfaceError("El diseño original no se puede leer.")
    nat = natural_mm(path, p["board"])
    p["size_mm"] = TM._size([p["size_mm"][0], p["size_mm"][0] * nat[1] / nat[0]])
    p["sig"], p["seen"] = sig, list(FA._stat(path))
    return p


def art(path: str, size_mm, ppmm: float, board: int = 0) -> np.ndarray:
    """El dibujo a ese tamaño y resolución (px por mm): RGBA uint8 sin premultiplicar. En una imagen sin transparencia, el blanco es
    papel y no se tatúa."""
    w, h = (max(1, round(v * ppmm)) for v in size_mm)
    if max(w, h) > MAX_PX:
        raise SurfaceError("El tatuaje es demasiado grande para esa resolución.")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pfvector":
        import graphics_vector_link as GL
        import vector_render as VR
        from PySide6.QtGui import QImage
        doc = GL._load(path)
        ab = GL._board(doc, board)
        img = VR.render_image(doc, next(i for i, x in enumerate(doc["artboards"]) if x is ab), max(w / ab["w"], h / ab["h"]), True).convertToFormat(QImage.Format_RGBA8888)
        a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 4].reshape(img.height(), img.width(), 4).copy()
    elif ext == ".svg":
        from ai_core.vectorize.render import render
        a = render(_svg(path).svg, w, h)
    else:
        from PIL import Image, ImageOps
        try:
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im)
                clear = "A" in im.getbands() or "transparency" in im.info
                a = np.array(im.convert("RGBA"))
        except (OSError, ValueError) as e:
            raise SurfaceError("El diseño original no se puede leer.") from e
        if not clear:
            a = _no_paper(a)
    if a.shape[:2] != (h, w):
        f = a.astype(np.float32)
        f[..., :3] *= f[..., 3:] / 255
        f = cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA if w < a.shape[1] else cv2.INTER_CUBIC)
        k = np.clip(f[..., 3:], 0, 255)
        a = np.dstack([np.clip(f[..., :3] * 255 / np.maximum(k, 1), 0, 255), k]).round().astype(np.uint8)
    return a


def _no_paper(a: np.ndarray) -> np.ndarray:
    c = a[..., :3].astype(np.float32) / 255
    k = 1 - c.min(axis=2)
    k = np.clip((k - 0.04) / 0.96, 0, 1)                                                    # el papel de una foto nunca es blanco del todo
    ink = np.clip((c - (1 - k[..., None])) / np.maximum(k[..., None], 1e-3), 0, 1)
    return (np.dstack([ink, k]) * 255).round().astype(np.uint8)


# ------------------------------------------------------------------ cuánto se deforma
def report(patch: Patch, picture: np.ndarray | None = None, surface: Surface | None = None, step: float = 0.5) -> dict:
    """Lo que le pasa al dibujo ahí. `picture`: el dibujo (cuenta solo la tinta; sin él, todo el recuadro). `surface`: la misma malla
    en otra postura, para saber cuánto se estira al doblar.

    `worst` y `mean`: lo que cambia una medida (0.1 = 10 %); el peor es el del 1 % de tinta que más se deforma. `zones`: las nueve
    partes del dibujo. `real_mm`: ancho y alto medidos sobre la piel (None si cruzan un hueco). `can`: si se puede colocar ahí."""
    step = max(step, max(patch.size) / 1200)
    f = patch.raster(step)
    tall, wide = f.shape
    ink = np.ones(f.shape, np.float32) if picture is None else cv2.resize(picture[..., 3].astype(np.float32) / 255, (wide, tall), interpolation=cv2.INTER_AREA)
    cell = patch.size[0] * patch.size[1] / f.size
    total = float(ink.sum()) * cell
    on = (f >= 0) & (ink > 0.02)
    s = patch.stretch(surface)
    change = np.maximum(s[:, 0], 1 / np.maximum(s[:, 1], 1e-6)) - 1
    change[patch.folded()] = np.inf
    missing = float(ink[f < 0].sum()) * cell
    twice = _twice(patch, f, ink, on) * cell
    out = {"ink_mm2": total, "missing_mm2": missing, "twice_mm2": twice, "zones": []}
    out["worst"], out["mean"] = _worst(change, f[on], ink[on])
    for r in range(3):
        for c in range(3):
            y, x = slice(r * tall // 3, (r + 1) * tall // 3), slice(c * wide // 3, (c + 1) * wide // 3)
            k = on[y, x]
            if k.any():
                a, b = _worst(change, f[y, x][k], ink[y, x][k])
                out["zones"].append({"name": zone_name(r, c), "row": r, "col": c, "worst": a, "mean": b})
    w, h = patch.size
    e = 1e-3
    out["real_mm"] = [patch.length((-w / 2 + w * e, 0), (w / 2 - w * e, 0), surface) / (1 - 2 * e),
                      patch.length((0, -h / 2 + h * e), (0, h / 2 - h * e), surface) / (1 - 2 * e)]
    out["real_mm"] = [v if math.isfinite(v) else None for v in out["real_mm"]]              # None: esa línea cruza un hueco
    out["notes"] = _notes(out)
    out["can"] = not any(n["level"] == "error" for n in out["notes"])
    return out


def _worst(change, f, k) -> tuple[float, float]:
    if not len(f):
        return 0.0, 0.0
    c = change[f]
    o = np.argsort(c)
    q = np.cumsum(k[o])
    fin = np.isfinite(c)
    return float(c[o][min(np.searchsorted(q, 0.99 * q[-1]), len(c) - 1)]), float((c[fin] * k[fin]).sum() / max(k[fin].sum(), 1e-9))


def _twice(patch: Patch, f, ink, on) -> float:
    """Cuadros de tinta que caen en un trozo de piel donde ya hay otra parte del mismo dibujo."""
    who, n = np.unique(patch.faces, return_counts=True)
    many = np.isin(patch.faces, who[n > 1])
    y, x = np.nonzero(on)
    k = many[f[y, x]]
    y, x = y[k], x[k]
    if not len(y):
        return 0.0
    tall, wide = f.shape
    w, h = patch.size
    q = np.column_stack([(x + 0.5) / wide * w - w / 2, h / 2 - (y + 0.5) / tall * h])
    me = f[y, x]
    a = patch.at[me]
    e = np.stack([a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]], 2)
    det = e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0]
    d = q - a[:, 0]
    s, t = (d[:, 0] * e[:, 1, 1] - d[:, 1] * e[:, 0, 1]) / det, (e[:, 0, 0] * d[:, 1] - e[:, 1, 0] * d[:, 0]) / det
    of: dict = {}
    for i in np.nonzero(many)[0]:
        of.setdefault(int(patch.faces[i]), []).append(int(i))
    most = max(map(len, of.values()))
    other = np.array([(of[int(g)] + [-1] * most)[:most] for g in patch.faces[me]])
    hit = np.zeros(len(me), bool)
    for j in range(most):
        o = other[:, j]
        ok = (o >= 0) & (o != me)
        b = patch.at[o]
        p = b[:, 0] + s[:, None] * (b[:, 1] - b[:, 0]) + t[:, None] * (b[:, 2] - b[:, 0])
        px, py = np.floor((p[:, 0] + w / 2) / w * wide).astype(int), np.floor((h / 2 - p[:, 1]) / h * tall).astype(int)
        ok &= (px >= 0) & (px < wide) & (py >= 0) & (py < tall)
        hit[ok] |= (ink[py[ok], px[ok]] > 0.02) & (f[py[ok], px[ok]] == o[ok])
    return float(hit.sum()) / 2


def _pct(v: float) -> str:
    return f"{v * 100:.0f} %"


def _notes(r: dict) -> list[dict]:
    out = []
    if r["ink_mm2"] <= 0:
        return [{"level": "error", "text": "El diseño está vacío."}]
    if r["missing_mm2"] > max(MISSING, 0.001 * r["ink_mm2"]):
        out.append({"level": "error", "text": f"Un {_pct(max(r['missing_mm2'] / r['ink_mm2'], 0.01))} del dibujo cae donde no hay piel o no hay datos. "
                                              "Muévelo o hazlo más pequeño."})
    if r["twice_mm2"] > max(MISSING, 0.005 * r["ink_mm2"]):
        out.append({"level": "warn", "text": "El dibujo da la vuelta y se pisa a sí mismo."})
    if not math.isfinite(r["worst"]):
        out.append({"level": "warn", "text": "Hay un pliegue muy cerrado: ahí el dibujo se dobla sobre sí mismo."})
    elif r["worst"] >= NOTICE:
        bad = [z["name"] for z in sorted(r["zones"], key=lambda z: -z["worst"]) if z["worst"] >= NOTICE][:3]
        head = "Se deforma mucho" if r["worst"] >= STRONG else "Se deforma un poco"
        out.append({"level": "warn" if r["worst"] >= STRONG else "info", "text": f"{head} (hasta un {_pct(r['worst'])}): {', '.join(bad)}."})
    return out


# ------------------------------------------------------------------ plano, a tamaño real
def flat_sheet(picture: np.ndarray, size_mm, ppmm: float, mirror: bool = False, cut: np.ndarray | None = None) -> np.ndarray:
    """La hoja para el stencil (RGB): el dibujo a tamaño real sobre blanco, marcas en el centro de cada lado y una regla de comprobación.
    `mirror`: del revés, para calcar por contacto. `cut`: dónde no hay piel (de `Patch.raster`), en rojo claro."""
    a = picture.astype(np.float32) / 255
    k = a[..., 3:]
    im = a[..., :3] * k + (1 - k)
    if cut is not None:
        no = cv2.resize((cut < 0).astype(np.uint8), im.shape[1::-1], interpolation=cv2.INTER_NEAREST)[..., None] > 0
        im = np.where(no, im * 0.5 + np.array([1.0, 0.72, 0.72], np.float32) * 0.5, im)
    if mirror:
        im = im[:, ::-1]
    m = round(12 * ppmm)
    bar = 50 if size_mm[0] >= 40 else 20
    h, w = im.shape[:2]
    side = max(0, round(((bar + 6) * ppmm - w) / 2))
    page = np.ones((h + 2 * m, w + 2 * (m + side), 3), np.float32)
    x0 = m + side
    page[m:m + h, x0:x0 + w] = im
    thin, mm = max(1, round(0.15 * ppmm)), lambda v: round(v * ppmm)
    gray, black = (0.55,) * 3, (0.0,) * 3
    page = np.ascontiguousarray(page)
    cx, cy = x0 + w // 2, m + h // 2
    for p, q in (((cx, m - mm(7)), (cx, m - mm(2))), ((cx, m + h + mm(2)), (cx, m + h + mm(5))),
                 ((x0 - mm(7), cy), (x0 - mm(2), cy)), ((x0 + w + mm(2), cy), (x0 + w + mm(7), cy))):
        cv2.line(page, p, q, gray, thin)
    cv2.polylines(page, [np.array([[cx - mm(1.2), m - mm(5.6)], [cx, m - mm(7)], [cx + mm(1.2), m - mm(5.6)]])], False, gray, thin)
    y, a0 = m + h + mm(8), cx - round(bar * ppmm / 2)                                        # la regla: si al imprimir no mide esto, la hoja no vale
    cv2.line(page, (a0, y), (a0 + round(bar * ppmm), y), black, thin)
    for v in range(0, bar + 1, 10):
        cv2.line(page, (a0 + mm(v), y - mm(1.5)), (a0 + mm(v), y), black, thin)
    tw = cv2.getTextSize(f"{bar} mm", cv2.FONT_HERSHEY_SIMPLEX, ppmm * 0.09, thin)[0][0]
    cv2.putText(page, f"{bar} mm", (a0 + round(bar * ppmm) - tw - mm(1), y + mm(3.2)), cv2.FONT_HERSHEY_SIMPLEX, ppmm * 0.09, black, thin, cv2.LINE_AA)
    return (np.clip(page, 0, 1) * 255).round().astype(np.uint8)


def save_flat(path: str, doc: dict, p: dict, dpi: int = 300, mirror: bool = False, patch: Patch | None = None) -> str:
    """Guarda la hoja a tamaño real como PNG con sus puntos por pulgada."""
    from PIL import Image
    ppmm = dpi / 25.4
    a = art(doc["assets"][p["asset"]]["path"], p["size_mm"], ppmm, p["board"])
    cut = patch.raster(0.5) if patch is not None else None
    Image.fromarray(flat_sheet(a, p["size_mm"], ppmm, mirror, cut)).save(path, dpi=(dpi, dpi))
    return path
