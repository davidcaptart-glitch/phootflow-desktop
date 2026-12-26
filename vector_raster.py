"""VECTOR: nodo «raster» — píxeles pintables dentro de un documento de Vector (ILLUSTRATION STUDIO, fase 1b).

El nodo guarda dónde está y cómo se ve; los píxeles viven aparte, en una `draw.raster.TileSurface`:

    {"type": "raster", "id", "name", "x", "y", "scale", "px": [ancho, alto], "src": carpeta de las teselas,
     "transform", "opacity", "blend", "lock_alpha", "role", "bounds": [x0, y0, x1, y1] | None}

`x`, `y` = dónde cae el píxel (0, 0) en coordenadas locales del nodo y `scale` = tamaño de un píxel en unidades del
documento; `px` = el lienzo nominal (la mesa al crearlo); se puede pintar fuera: la superficie crece. `bounds` =
píxeles pintados (lo pone cada trazo), para cajas e imán. Las teselas van en `src`
(`vectores\\recursos\\raster\\<id del nodo>\\<tx>_<ty>.png`, alfa normal) y solo se escriben las cambiadas.

Deshacer: cada trazo es una operación «fn» del historial de Vector (`tx.custom`) que repone las teselas de antes;
además cambia `bounds` y `rev` del nodo con `tx.set`, así el lienzo sabe que hay que repintar.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import uuid

import cv2
import numpy as np

from draw import raster as DR
from draw.paint import Edit, Stroke

ROLES = ("sketch", "construction", "ink", "color", "light", "reference")
NO_EXPORT = ("construction", "reference")


def make(x: float, y: float, w_px: int, h_px: int, scale: float = 1.0, name: str = "Pintura",
         role: str = "color") -> dict:
    import vector_model as VM
    return {"type": "raster", "id": VM.new_id("r"), "name": name, "visible": True, "locked": False,
            "opacity": 1.0, "transform": list(VM.IDENTITY), "x": float(x), "y": float(y),
            "scale": float(scale), "px": [int(w_px), int(h_px)], "src": "", "blend": "normal",
            "lock_alpha": False, "role": role if role in ROLES else "color", "bounds": None, "rev": 0}


def normalize(n: dict) -> None:
    n.setdefault("x", 0.0)
    n.setdefault("y", 0.0)
    n.setdefault("scale", 1.0)
    n.setdefault("px", [1, 1])
    n.setdefault("src", "")
    n.setdefault("blend", "normal")
    n.setdefault("lock_alpha", False)
    n.setdefault("role", "color")
    n.setdefault("bounds", None)
    n.setdefault("rev", 0)
    n.pop("style", None)


# ------------------------------------------------------------------ superficies en memoria
class Pixels:
    """La superficie de un nodo y lo que falta por guardar."""

    def __init__(self, src: str = ""):
        self.surface = DR.TileSurface()
        self.dirty: set = set()        # teselas cambiadas desde el último guardado (también las quitadas)
        self.home = src                # la carpeta que tiene estos mismos píxeles
        self.version: dict = {}        # tesela -> contador (caché de imágenes del pintor)
        self.damaged: set = set()      # teselas que están en el disco y no se pueden leer: se ven vacías
        if src and os.path.isdir(src):
            keys = [(k, os.path.join(src, f)) for f in os.listdir(src) if (k := _key_of(f)) is not None]
            for (key, _f), t in zip(keys, _each(_read_tile, [f for _k, f in keys])):
                if t is None:
                    self.damaged.add(key)
                elif t[..., 3].any():
                    self.surface.tiles[key] = t

    def touch(self, keys) -> None:
        for k in keys:
            self.dirty.add(k)
            self.version[k] = self.version.get(k, 0) + 1


_PIXELS: dict[str, Pixels] = {}


def pixels(n: dict) -> Pixels:
    """Los píxeles del nodo (se leen del disco la primera vez).

    `n["pix_of"]` = de qué nodo son los píxeles: una copia (duplicar, pegar, portapapeles propio) lleva el id del
    original y la primera vez copia sus teselas en memoria (aunque el original aún no se haya guardado)."""
    p = _PIXELS.get(n["id"])
    if p is None:
        src_id = n.get("pix_of")
        orig = _PIXELS.get(src_id) if src_id and src_id != n["id"] else None
        if orig is not None:
            p = Pixels()
            p.surface.tiles = {k: t.copy() for k, t in orig.surface.tiles.items()}
            p.touch(list(p.surface.tiles))
        else:
            p = Pixels(n.get("src", ""))
        _PIXELS[n["id"]] = p
        n["pix_of"] = n["id"]
    return p


def forget(nid: str | None = None) -> None:
    """Suelta de memoria los píxeles de un nodo (o todos), p. ej. al cerrar el documento."""
    if nid is None:
        _PIXELS.clear()
    else:
        _PIXELS.pop(nid, None)
    for k in [k for k in _QCACHE if nid is None or k[0] == nid]:
        _QCACHE.pop(k)


def adopt(n: dict, surface: DR.TileSurface) -> None:
    """Pone una superficie hecha (pruebas, pegar, importar) como píxeles del nodo, todo por guardar."""
    p = Pixels()
    p.surface = surface
    p.touch(list(surface.tiles))
    _PIXELS[n["id"]] = p
    n["pix_of"] = n["id"]
    n["bounds"] = _bounds(surface)


def from_rgba(n: dict, rgba: np.ndarray, x0: int = 0, y0: int = 0) -> None:
    """Pone una imagen RGBA (alfa normal, uint8) como píxeles del nodo, con su esquina en el píxel (x0, y0)."""
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    pm = np.concatenate([np.rint(rgba[..., :3].astype(np.float32) * a), rgba[..., 3:4]], -1).astype(np.uint8)
    surf = DR.TileSurface()
    h, w = pm.shape[:2]
    for ty in range(y0 // DR.TILE, (y0 + h - 1) // DR.TILE + 1):
        for tx in range(x0 // DR.TILE, (x0 + w - 1) // DR.TILE + 1):
            X, Y = tx * DR.TILE, ty * DR.TILE
            sx0, sy0 = max(X, x0), max(Y, y0)
            sx1, sy1 = min(X + DR.TILE, x0 + w), min(Y + DR.TILE, y0 + h)
            if sx1 <= sx0 or sy1 <= sy0:
                continue
            part = pm[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0]
            if not part[..., 3].any():
                continue
            t = surf.tile((tx, ty), create=True)
            t[sy0 - Y:sy1 - Y, sx0 - X:sx1 - X] = part
    adopt(n, surf)


# ------------------------------------------------------------------ coordenadas
def local_to_px(n: dict, lx: float, ly: float) -> tuple[float, float]:
    s = float(n.get("scale", 1.0)) or 1.0
    return (lx - n["x"]) / s, (ly - n["y"]) / s


def world_to_px(n: dict, world_m, wx: float, wy: float) -> tuple[float, float]:
    """Punto del mundo -> píxel del nodo. `world_m` = matriz mundo del nodo (VG.world_matrix, con su transform)."""
    import vector_geom as VG
    lx, ly = VG.apply(VG.inv(world_m), wx, wy)
    return local_to_px(n, lx, ly)


def px_scale(world_m, n: dict) -> float:
    """Unidades del mundo por píxel del nodo (media de los ejes)."""
    import vector_geom as VG
    d = VG.decompose(world_m)
    return float(n.get("scale", 1.0)) * (abs(d["sx"]) + abs(d["sy"])) / 2


def local_box(n: dict):
    """Caja de lo pintado en coordenadas locales (x0, y0, x1, y1) o None."""
    b = n.get("bounds")
    if not b:
        return None
    s = float(n.get("scale", 1.0))
    return (n["x"] + b[0] * s, n["y"] + b[1] * s, n["x"] + b[2] * s, n["y"] + b[3] * s)


def _bounds(surface: DR.TileSurface):
    b = surface.bounds()
    return list(b) if b else None


def alpha_at(n: dict, lx: float, ly: float) -> int:
    """Alfa (0..255) del píxel bajo un punto local (para seleccionar por lo pintado)."""
    px, py = local_to_px(n, lx, ly)
    ix, iy = int(np.floor(px)), int(np.floor(py))
    t = pixels(n).surface.tiles.get((ix // DR.TILE, iy // DR.TILE))
    return 0 if t is None else int(t[iy % DR.TILE, ix % DR.TILE, 3])


# ------------------------------------------------------------------ pintar
def begin(n: dict, brush: dict, color="#000000", erase: bool = False) -> Stroke:
    from draw.paint import make_stroke   # normal, mezcla de color o acuarela según el pincel
    return make_stroke(pixels(n).surface, brush, color, erase=erase, lock_alpha=bool(n.get("lock_alpha")))


def flushed(n: dict, box) -> list:
    """Tras `Stroke.flush()`: marca como cambiadas las teselas del rectángulo; devuelve sus claves."""
    if box is None:
        return []
    keys = list(DR.tiles_in(*box))
    pixels(n).touch(keys)
    return keys


def commit(tx, n: dict, edit: Edit | None) -> bool:
    """Registra el trazo terminado en la transacción de Vector (deshacer/rehacer sus teselas)."""
    if edit is None:
        return False
    nid = n["id"]

    def apply(which: str):
        p = _PIXELS.get(nid)
        if p is None:
            return
        (edit.undo if which == "undo" else edit.redo)(p.surface)
        p.touch(list(edit.keys()))

    pixels(n).touch(list(edit.keys()))
    tx.custom(lambda: apply("undo"), lambda: apply("redo"))
    tx.set(n, "bounds", _bounds(pixels(n).surface))
    tx.set(n, "rev", int(n.get("rev", 0)) + 1)
    return True


# ------------------------------------------------------------------ guardar
def _key_of(fname: str):
    base, ext = os.path.splitext(fname)
    if ext.lower() != ".png" or "_" not in base:
        return None
    try:
        a, b = base.split("_", 1)
        return int(a), int(b)
    except ValueError:
        return None


_PNG_END = b"IEND\xaeB`\x82"


def _read_tile(path: str):
    try:
        data = np.fromfile(path, np.uint8)
        if data[-8:].tobytes() != _PNG_END:                        # vacío o cortado: OpenCV daría media tesela o un error
            return None
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    except (OSError, cv2.error):
        return None
    if img is None or img.shape[:2] != (DR.TILE, DR.TILE) or img.ndim != 3 or img.shape[2] != 4:
        return None
    return _by_alpha(cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA), _tables()[0])      # en disco con alfa normal; en memoria premultiplicado


def _write_tile(path: str, t: np.ndarray) -> None:
    out = cv2.cvtColor(_by_alpha(np.ascontiguousarray(t), _tables()[1]), cv2.COLOR_RGBA2BGRA)
    ok, buf = cv2.imencode(".png", out, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    if ok:
        tmp = path + ".tmp"
        buf.tofile(tmp)
        os.replace(tmp, path)


_LUT: list = []


def _tables() -> list:
    """[premultiplicar, deshacerlo]: 256 × 256 (alfa, valor), con el mismo redondeo de siempre."""
    if not _LUT:
        a, c = np.mgrid[0:256, 0:256].astype(np.float32)
        un = np.where(a > 0, c * np.float32(255.0) / np.maximum(a, 1), 0)
        _LUT[:] = [np.rint(c * (a / np.float32(255.0))).astype(np.uint8).ravel(), np.clip(np.rint(un), 0, 255).astype(np.uint8).ravel()]
    return _LUT


def _by_alpha(rgba: np.ndarray, table: np.ndarray) -> np.ndarray:
    a = rgba[..., 3]
    if a.min() == 255:
        return rgba.copy()
    out = np.empty_like(rgba)
    out[..., :3] = table[(a[..., None].astype(np.uint16) << 8) | rgba[..., :3]]
    out[..., 3] = a
    return out


def _each(fn, items: list) -> list:
    """`fn` a cada una; si son muchas, entre varios hilos (OpenCV y el disco trabajan a la vez)."""
    if len(items) < 8:
        return [fn(x) for x in items]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
        return list(ex.map(fn, items))


# De quién es la carpeta de teselas: `n["own"]` = «id del nodo|ruta del dibujo». Solo se escribe en una carpeta propia. Un dibujo copiado
# (duplicado antes de este arreglo, «Guardar como», una copia hecha en el Explorador) lleva la carpeta del otro: lee de ella y, para guardar,
# estrena la suya. Sin `own` (dibujos de antes) no se sabe si la comparte: esa carpeta no se vuelve a tocar y lo primero que se pinta va a otra.
def _same(a: str, b: str) -> bool:
    (i, p), (j, q) = str(a).partition("|")[::2], str(b).partition("|")[::2]
    return i == j and _norm(p) == _norm(q)


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


def _owner(n: dict, path: str | None) -> str:
    return f"{n['id']}|{os.path.abspath(path) if path else ''}"


def _new_folder(parent: str, nid: str) -> str:
    d = os.path.join(parent, nid)
    while os.path.exists(d):
        d = os.path.join(parent, f"{nid}-{uuid.uuid4().hex[:6]}")
    return d


def save(n: dict, resources_dir: str | None = None, path: str | None = None) -> int:
    """Escribe las teselas cambiadas (y borra las que ya no hay). Devuelve cuántas tocó. `path` = el dibujo que se guarda."""
    p, src, own = _PIXELS.get(n["id"]), n.get("src") or "", _owner(n, path)
    copied = n.get("pix_of") not in (None, n["id"])             # recién duplicado o pegado: aún con los píxeles del otro
    mine = bool(src) and _same(n.get("own") or "", own)
    if src and not copied and (mine or not n.get("own")) and (p is None or (p.home == src and not p.dirty)):
        return 0
    if not (mine and p is not None and p.home == src):          # la carpeta no es suya: todo a una nueva
        p = pixels(n)
        if not p.surface.tiles and not p.dirty:
            return 0                                             # nada que guardar (o su carpeta no está ahora): no se pierde el enlace
        if not src and not resources_dir:
            raise ValueError("el nodo raster no tiene carpeta de teselas")
        src = _new_folder(os.path.dirname(os.path.normpath(src)) if src else os.path.join(resources_dir, "raster"), n["id"])
        p.touch(list(p.surface.tiles))
    os.makedirs(src, exist_ok=True)
    done, todo = 0, []
    for k in list(p.dirty):
        f = os.path.join(src, f"{k[0]}_{k[1]}.png")
        t = p.surface.tiles.get(k)
        if k in p.damaged:                                       # la que no se podía leer se aparta, no se pisa
            p.damaged.discard(k)
            if os.path.exists(f):
                os.replace(f, f + ".dañada")
        if t is None:
            try:
                os.remove(f)
            except OSError:
                pass
        else:
            todo.append((f, t))
        done += 1
    _each(lambda x: _write_tile(*x), todo)
    p.dirty.clear()
    p.home = n["src"] = src
    n["own"] = own
    return done


_LEAF_KEYS = ("subs", "style", "pts", "runs", "transform", "bounds", "px")


def everywhere(x) -> list[dict]:
    """Todos los nodos raster, también en máscaras, símbolos, patrones y dibujos deformados."""
    out, todo = [], [x]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            if x.get("type") == "raster" and x.get("id"):
                out.append(x)
            todo += [v for k, v in x.items() if k not in _LEAF_KEYS and isinstance(v, (dict, list))]
        else:
            todo += [v for v in x if isinstance(v, (dict, list))]
    return out[::-1]


def separate(doc: dict, path: str, folder: str | None = None, made: list | None = None) -> dict:
    """`doc` es la copia de un dibujo ya guardado y va a guardarse en `path`: sus pinturas pasan a tener id y carpeta propios (en `folder`
    o junto a la del original, que solo se lee). → {id de antes: id nuevo}. `made` recibe las carpetas creadas, para quitarlas si algo falla."""
    ids: dict[tuple, tuple] = {}
    for n in everywhere(doc):
        k = (n["id"], n.get("src") or "")
        if k not in ids:
            nid, src = "r" + uuid.uuid4().hex[:10], k[1]
            if src and os.path.isdir(src):
                src = os.path.join(folder or os.path.dirname(os.path.normpath(src)), nid)
                if made is not None:
                    made.append(src)
                shutil.copytree(k[1], src)
            ids[k] = (nid, src, f"{nid}|{os.path.abspath(path)}" if src != k[1] else "?|")
        n["id"], n["src"], n["own"] = ids[k]
        n.pop("pix_of", None)
    return {k[0]: v[0] for k, v in ids.items()}


def home_for(path: str, default: str) -> str:
    """Dónde guarda sus pinturas el dibujo `path`: el de un proyecto de Ilustración (`<proyecto>/dibujo/…`), dentro de su proyecto, para que
    la carpeta entera se pueda copiar o llevar a otro equipo."""
    d = os.path.dirname(os.path.abspath(path)) if path else ""
    pro = os.path.dirname(d)
    if os.path.basename(d) == "dibujo" and os.path.isfile(os.path.join(pro, "proyecto.pfillustration")):
        return os.path.join(pro, "pintura")
    return default


def near(doc: dict, path: str) -> dict:
    """Las pinturas que están junto al dibujo (`<proyecto>/pintura`) mandan sobre la ruta apuntada: la carpeta se ha podido mover o copiar."""
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(path))), "pintura")
    if os.path.isdir(d):
        for n in everywhere(doc):
            b = os.path.basename(os.path.normpath((n.get("src") or "").replace("\\", "/")))
            for c in (os.path.join(d, "raster", b), os.path.join(d, b)):
                if b not in ("", ".", "..") and os.path.isdir(c):
                    n["src"] = c
                    break
    return doc


def problems(doc: dict) -> str:
    """Lo que falta de la pintura, en una frase; "" si está todo. Lee las pinturas (quedan en memoria, que es donde se van a usar)."""
    lost, bad = [], []
    for la in doc["root"]["children"]:                              # por el nombre de su capa
        for n in raster_nodes({"root": la}):
            name, src = la.get("name") or "Pintura", n.get("src") or ""
            if src and not os.path.isdir(src) and not pixels(n).surface.tiles:
                lost.append(name)
            elif src and pixels(n).damaged:
                bad.append(name)
    q = lambda xs: ", ".join(f"«{x}»" for x in dict.fromkeys(xs))  # noqa: E731
    out = []
    if lost:
        out.append(f"No se encuentra la carpeta con lo pintado en {q(lost)}.")
    if bad:
        out.append(f"Una parte de lo pintado en {q(bad)} está dañada y se ve vacía. Lo demás está bien, y el archivo dañado no se borra.")
    return " ".join(out)


def claim(doc: dict, path: str) -> dict:
    """Al abrir `path`: las pinturas que no son suyas estrenan id, para que en memoria no se mezclen con las del otro dibujo que las usa.
    No escribe nada, y el id es siempre el mismo al volver a abrir. También separa dos máscaras del mismo dibujo que compartían los píxeles
    (al duplicar un objeto con máscara de pintura, antes de este arreglo)."""
    times: dict[str, int] = {}
    shown = raster_nodes(doc)
    here = {id(n) for n in shown}
    for n in shown + [x for x in everywhere(doc) if id(x) not in here]:
        old, src = n["id"], n.get("src") or ""
        k = times.get(old, 0) if id(n) in here else 0
        times[old] = k + 1
        if src and (k or not _same(n.get("own") or "", _owner(n, path))):
            n["id"] = "r" + hashlib.sha1(f"{src}|{_norm(path)}|{k}".encode("utf-8")).hexdigest()[:10]
            n.pop("pix_of", None)
    return doc


def raster_nodes(doc: dict):
    """Todos los nodos raster del documento."""
    out = []

    def rec(n):
        if n.get("type") == "raster":
            out.append(n)
        mk = n.get("mask")
        if isinstance(mk, dict) and mk.get("type") == "raster":   # máscaras de pintura (vector_layer_ops)
            out.append(mk)
        for c in n.get("children", ()):
            rec(c)
    rec(doc["root"])
    return out


def save_all(doc: dict, resources_dir: str, path: str | None = None) -> int:
    """Las pinturas del dibujo que se va a guardar en `path`."""
    done, seen = 0, {}
    for n in raster_nodes(doc) + everywhere(doc):
        first = seen.setdefault(n["id"], n)
        if first is n:
            done += save(n, resources_dir, path)
        elif first.get("src"):                                   # el original de un símbolo: la misma pintura que su copia
            n["src"], n["own"] = first["src"], first.get("own", "")
    return done


def flatten(n: dict) -> tuple[np.ndarray, tuple] | None:
    """Lo pintado del nodo en alfa normal (RGBA uint8) y su caja en píxeles; para exportar o SVG."""
    b = n.get("bounds") or _bounds(pixels(n).surface)
    if not b:
        return None
    return pixels(n).surface.read_straight(*b), tuple(b)


# ------------------------------------------------------------------ Qt (solo el pintor)
_QCACHE: dict = {}


def tile_qimage(n: dict, key):
    """QImage premultiplicada de una tesela (en caché por versión)."""
    from PySide6.QtGui import QImage
    p = pixels(n)
    t = p.surface.tiles.get(key)
    if t is None:
        return None
    ck = (n["id"], key)
    ver = p.version.get(key, 0)
    hit = _QCACHE.get(ck)
    if hit is not None and hit[0] == ver and hit[2] is t:
        return hit[1]
    buf = np.ascontiguousarray(t)
    img = QImage(buf.data, DR.TILE, DR.TILE, DR.TILE * 4, QImage.Format_RGBA8888_Premultiplied)   # la misma memoria: sin otra copia
    _QCACHE[ck] = (ver, img, t, buf)
    if len(_QCACHE) > 4096:
        for k in list(_QCACHE)[:1024]:
            _QCACHE.pop(k, None)
    return img


def paint(p, n: dict, opacity: float = 1.0) -> None:
    """Pinta el nodo con el QPainter `p` (ya con la matriz del nodo). Solo las teselas visibles."""
    from PySide6.QtCore import QRectF
    surf = pixels(n).surface
    if not surf.tiles:
        return
    s = float(n.get("scale", 1.0))
    x0, y0 = float(n["x"]), float(n["y"])
    T = DR.TILE * s
    vis = None
    try:
        inv, ok = p.worldTransform().inverted()
        if ok and p.device() is not None:
            r = inv.mapRect(QRectF(0, 0, p.device().width(), p.device().height()))
            vis = (r.left(), r.top(), r.right(), r.bottom())
    except Exception:  # noqa: BLE001
        vis = None
    p.setOpacity(opacity)
    for (tx, ty) in list(surf.tiles):
        lx, ly = x0 + tx * T, y0 + ty * T
        if vis is not None and (lx > vis[2] or ly > vis[3] or lx + T < vis[0] or ly + T < vis[1]):
            continue
        img = tile_qimage(n, (tx, ty))
        if img is not None:
            # un poco más grande para que no se vea la junta entre teselas al escalar con suavizado
            p.drawImage(QRectF(lx, ly, T + 0.02 * s, T + 0.02 * s), img)
