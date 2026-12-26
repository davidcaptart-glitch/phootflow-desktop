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
import time

import cv2
import numpy as np

import flow_assets as FA
import tattoo.model as TM
from tattoo.surface import MAX_SIDE, Patch, Surface, SurfaceError

KINDS = {"body": "Cuerpo", "scan": "Escaneo", "character": "Personaje", "object": "Objeto"}
NOTICE, STRONG = 0.08, 0.20                  # desde cuánto se avisa. Punto de partida: se afina con pruebas sobre piel
MISSING = 1.0                                # mm² de tinta sin piel debajo que se pasan por alto
MAX_PX = 12000
COPY_PX = 2048                               # lado largo de la copia del dibujo
INK_PX = 2048                                # lado largo al medir dónde hay tinta (`ink_box`)
_INK: dict = {}
ADULTS = "TATTOO solo trabaja con personas adultas: hay que confirmarlo antes de añadir el modelo."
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
        raise SurfaceError(ADULTS)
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
    c = p.get("crop")
    try:
        c = [float(x) for x in c] if c is not None else None
        c = c if c and len(c) == 4 and 0 <= c[0] < c[2] <= 1 and 0 <= c[1] < c[3] <= 1 else None
    except (TypeError, ValueError):
        c = None
    if "crop" in p:                                    # sin la clave = una colocación de antes de D-353: mide la mesa entera
        out["crop"] = c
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
    box, nat = drawn_mm(path, board)                   # lo dibujado, no la mesa (D-353)
    w = float(w_mm) if w_mm else nat[0] * (d["size_mm"][0] / natural_mm(path, board)[0] if d["size_mm"] else 1)   # el escrito es el de la mesa entera
    size = [w, w * nat[1] / nat[0]]
    if not (0 < min(size) and max(size) <= MAX_SIDE):
        raise SurfaceError("El tamaño del tatuaje tiene que estar entre 0 y 2000 mm.")
    p = _clean({"asset": d["asset"], "design": did, "name": d["name"], "anchor": anchor, "size_mm": size, "rot": rot, "board": board,
                "sig": signature(path, board), "seen": list(FA._stat(path)), "crop": box})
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
def natural_mm(path: str, board: int = 0, live: dict | None = None) -> tuple[float, float]:
    """Lo que mide el original: la mesa de VECTOR, el SVG o la imagen con sus puntos por pulgada (sin ellos, 300). `live`: el documento
    de VECTOR tal como está abierto, aún sin guardar."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pfvector":
        import graphics_vector_link as GL
        ab = GL._board(live or GL._load(path), board)
        return ab["w"] / TM.MM_PX, ab["h"] / TM.MM_PX
    if ext == ".svg":
        from dtf.prep import _svg_size_mm
        size = _svg_size_mm(path)                          # con su unidad: un SVG de «40mm» mide 40 mm
        if size and min(size) > 0:
            return size[0], size[1]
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


def ink_box(path: str, board: int = 0, live: dict | None = None) -> list[float] | None:
    """La parte de la mesa (o del SVG, o de la imagen) que tiene tinta, en fracciones [x0, y0, x1, y1] de arriba a la izquierda;
    None si no hay nada dibujado. Se mide pintándolo a `INK_PX` de lado largo (±½ píxel: 0,015 mm en una mesa de 60 mm)."""
    key = None if live is not None else (os.path.normcase(os.path.abspath(path)), board, signature(path, board))
    if key is not None and key in _INK:
        return _INK[key]
    nat = natural_mm(path, board, live)
    k = INK_PX / max(nat)
    a = _picture(path, max(1, round(nat[0] * k)), max(1, round(nat[1] * k)), board, live)
    ys, xs = np.nonzero(a[..., 3] > 127)                     # el borde de la tinta: donde cubre más de medio píxel
    if not len(xs):
        ys, xs = np.nonzero(a[..., 3] > 8)                   # solo trazos más finos que un píxel
    if not len(xs):
        box = None
    else:
        hgt, wid = a.shape[:2]
        box = [xs.min() / wid, ys.min() / hgt, (xs.max() + 1) / wid, (ys.max() + 1) / hgt]
        box = None if box == [0.0, 0.0, 1.0, 1.0] else [round(v, 6) for v in box]
    if key is not None:
        if len(_INK) > 64:
            _INK.clear()
        _INK[key] = box
    return box


def drawn_mm(path: str, board: int = 0, live: dict | None = None) -> tuple[list[float] | None, tuple[float, float]]:
    """(`ink_box`, lo que mide lo dibujado en mm). Sin nada dibujado, la mesa entera."""
    nat = natural_mm(path, board, live)
    box = ink_box(path, board, live)
    if box is None:
        return None, nat
    return box, (nat[0] * (box[2] - box[0]), nat[1] * (box[3] - box[1]))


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
    if "crop" in p:                                    # mide lo dibujado (D-353); las de antes, la mesa
        p["crop"], nat = drawn_mm(path, p["board"])
    else:
        nat = natural_mm(path, p["board"])
    p["size_mm"] = TM._size([p["size_mm"][0], p["size_mm"][0] * nat[1] / nat[0]])
    p["sig"], p["seen"] = sig, list(FA._stat(path))
    return p


def keep_copy(doc: dict, p: dict, folder: str) -> str:
    """Guarda en el proyecto el último dibujo visto (`p["copy"]`): si el archivo desaparece, o el tatuaje está bloqueado y el original
    cambia, se sigue viendo este. '' si no se pudo."""
    if not p["sig"]:
        return ""
    name = f"{p['sig'][:16]}-{p['board']}{'-t' if p.get('crop') else ''}.png"
    out = os.path.join(folder, name)
    if not os.path.isfile(out):
        from PIL import Image
        a = art(doc["assets"][p["asset"]]["path"], p["size_mm"], COPY_PX / max(p["size_mm"]), p["board"], crop=p.get("crop"))
        os.makedirs(folder, exist_ok=True)
        Image.fromarray(a).save(out + ".part", "PNG", compress_level=4)
        os.replace(out + ".part", out)
    p["copy"] = name
    return name


def follow(doc: dict, m: dict, folder: str) -> list[dict]:
    """Pone al día las colocaciones con sus dibujos (D-306): mismo sitio, giro y ancho. Devuelve lo que ha pasado con cada una que no
    está igual: {"id", "what"}: «updated» (con `size_mm` si cambia la medida), «locked» (tiene el candado: no se toca) o «missing»."""
    out = []
    for p in m["placements"]:
        try:
            st = state(doc, p)
            if st == "missing":
                out.append({"id": p["id"], "what": "missing"})
            elif st == "changed" and p["locked"]:
                out.append({"id": p["id"], "what": "locked"})
            elif st == "changed":
                was = list(p["size_mm"])
                update(doc, p)
                keep_copy(doc, p, folder)
                out.append({"id": p["id"], "what": "updated", **({"size_mm": p["size_mm"]} if abs(was[1] - p["size_mm"][1]) > 0.05 else {})})
            elif not p.get("copy") or not os.path.isfile(os.path.join(folder, p["copy"])):
                keep_copy(doc, p, folder)
        except (SurfaceError, OSError, ValueError, KeyError):                                # un dibujo a medio guardar: queda el de antes
            out.append({"id": p["id"], "what": "missing" if p.get("copy") else "unreadable"})
    return out


def picture(doc: dict, p: dict, ppmm: float, folder: str, live: dict | None = None) -> tuple[np.ndarray, bool]:
    """(el dibujo que toca, si es la copia reducida). `live`: el documento de VECTOR abierto."""
    path = (doc["assets"].get(p["asset"]) or {}).get("path", "")
    if live is not None and not p["locked"]:
        return art(path, p["size_mm"], ppmm, p["board"], live, p.get("crop")), False
    kept = os.path.join(folder, p["copy"]) if p.get("copy") else ""
    st = state(doc, p)
    if kept and os.path.isfile(kept) and (st == "missing" or st == "changed" and p["locked"]):
        return art(kept, p["size_mm"], ppmm), True
    if st == "missing":
        raise SurfaceError(f"No se encuentra «{p['name']}».")
    return art(path, p["size_mm"], ppmm, p["board"], crop=p.get("crop")), False


def art(path: str, size_mm, ppmm: float, board: int = 0, live: dict | None = None, crop=None) -> np.ndarray:
    """El dibujo a ese tamaño y resolución (px por mm): RGBA uint8 sin premultiplicar. En una imagen sin transparencia, el blanco es
    papel y no se tatúa. `live`: el documento de VECTOR abierto, en vez del guardado. `crop`: la parte del original que se tatúa
    (`ink_box`): `size_mm` es lo que mide esa parte."""
    w, h = (max(1, round(v * ppmm)) for v in size_mm)
    if max(w, h) > MAX_PX:
        raise SurfaceError("El tatuaje es demasiado grande para esa resolución.")
    if crop and path.lower().endswith(".pfvector"):              # de VECTOR se pinta solo el trozo con tinta
        import graphics_vector_link as GL
        doc = live or GL._load(path)
        ab = GL._board(doc, board)
        x0, y0, x1, y1 = crop
        part = {**ab, "x": ab["x"] + x0 * ab["w"], "y": ab["y"] + y0 * ab["h"], "w": (x1 - x0) * ab["w"], "h": (y1 - y0) * ab["h"]}
        a = _picture(path, w, h, 0, {**doc, "artboards": [part]})
    elif crop:
        x0, y0, x1, y1 = crop
        fw, fh = max(1, round(w / (x1 - x0))), max(1, round(h / (y1 - y0)))
        if max(fw, fh) > 2 * MAX_PX:
            raise SurfaceError("El tatuaje es demasiado grande para esa resolución.")
        a = _picture(path, fw, fh, board, live)
        ah, aw = a.shape[:2]
        a = a[min(ah - 1, int(y0 * ah)):max(int(y0 * ah) + 1, round(y1 * ah)), min(aw - 1, int(x0 * aw)):max(int(x0 * aw) + 1, round(x1 * aw))]
    else:
        a = _picture(path, w, h, board, live)
    if a.shape[:2] != (h, w):
        f = a.astype(np.float32)
        f[..., :3] *= f[..., 3:] / 255
        f = cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA if w < a.shape[1] else cv2.INTER_CUBIC)
        k = np.clip(f[..., 3:], 0, 255)
        a = np.dstack([np.clip(f[..., :3] * 255 / np.maximum(k, 1), 0, 255), k]).round().astype(np.uint8)
    return a


def _picture(path: str, w: int, h: int, board: int = 0, live: dict | None = None) -> np.ndarray:
    """El original entero, pintado a (w, h) si es de VECTOR o SVG; una imagen, a su tamaño (ya sin el papel)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pfvector":
        import graphics_vector_link as GL
        import vector_render as VR
        from PySide6.QtGui import QImage
        doc = live or GL._load(path)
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
    m, foot = round(12 * ppmm), round(5 * ppmm)
    bar = 50 if size_mm[0] >= 40 else 20
    h, w = im.shape[:2]
    side = max(0, round(((bar + 6) * ppmm - w) / 2))
    page = np.ones((h + 2 * m + foot, w + 2 * (m + side), 3), np.float32)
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
    text = f"{sheet_side(mirror).upper()}   {size_mm[0]:.0f} x {size_mm[1]:.0f} mm"             # siempre escrito: del derecho o en espejo
    k = min(1.0, page.shape[1] * 0.96 / cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, ppmm * 0.09, thin)[0][0]) * ppmm * 0.09
    tw = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, k, thin)[0][0]
    cv2.putText(page, text, ((page.shape[1] - tw) // 2, y + mm(7.2)), cv2.FONT_HERSHEY_SIMPLEX, k, black, thin, cv2.LINE_AA)
    return (np.clip(page, 0, 1) * 255).round().astype(np.uint8)


def sheet_side(mirror: bool) -> str:
    return "En espejo" if mirror else "Del derecho"


def sheet(doc: dict, p: dict, dpi: int = 300, mirror: bool = False, patch: Patch | None = None, folder: str = "") -> np.ndarray:
    ppmm = dpi / 25.4
    a = picture(doc, p, ppmm, folder)[0]
    return flat_sheet(a, p["size_mm"], ppmm, mirror, patch.raster(0.5) if patch is not None else None)


def save_flat(path: str, doc: dict, p: dict, dpi: int = 300, mirror: bool = False, patch: Patch | None = None, folder: str = "") -> str:
    """Guarda la hoja a tamaño real como PNG con sus puntos por pulgada."""
    from PIL import Image
    Image.fromarray(sheet(doc, p, dpi, mirror, patch, folder)).save(path, "PNG", dpi=(dpi, dpi))
    return path


def note_sheet(doc: dict, p: dict, path: str, mirror: bool, widths: list | None = None) -> dict:
    """Apunta en el proyecto la hoja guardada, con sus anchos. La hoja no se vuelve a tocar: `sheet_state` dice si es del dibujo de ahora."""
    path = os.path.abspath(path)
    doc["stencils"] = [s for s in doc["stencils"] if s.get("path") != path]
    r = {"id": TM.new_id("h"), "placement": p["id"], "path": path, "sig": p["sig"], "size_mm": list(p["size_mm"]), "mirror": bool(mirror),
         "widths": [float(w) for w in widths or [p["size_mm"][0]]], "when": time.time()}
    doc["stencils"].append(r)
    return r


def sheets(doc: dict, p: dict) -> list[dict]:
    return sorted((s for s in doc["stencils"] if s.get("placement") == p["id"]), key=lambda s: -float(s.get("when") or 0))


def sheet_state(p: dict, s: dict) -> str:
    """«ok», «old» (se guardó con otra versión del dibujo), «size» (con otra medida) o «missing»."""
    if not os.path.isfile(str(s.get("path"))):
        return "missing"
    if s.get("sig") != p["sig"]:
        return "old"
    return "ok" if any(abs(w - p["size_mm"][0]) < 0.06 for w in s.get("widths") or [(s.get("size_mm") or [0])[0]]) else "size"
