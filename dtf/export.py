"""Exportar una plancha de DTF PRODUCTION a tamaño real (sin Qt en la ventana; corre en un hilo).

Sale de los **diseños preparados a resolución completa**, nunca de miniaturas. Para no llenar la memoria:

1. Cada diseño se prepara una sola vez, se lleva a su tamaño × ppp, se calcula su blanco a esa resolución y se guarda
   en un archivo temporal, ya girado y en espejo (uno por giro). Solo hay un diseño en memoria a la vez.
2. La plancha se escribe por franjas de `STRIPE` filas en un PNG que se va comprimiendo (`PngWriter`), el color y la
   máscara a la par.
3. Se vuelve a leer lo escrito (`verify`): suma de control de cada bloque, medida, ppp y dónde cae cada copia.

Todo se escribe como `.part` y solo al final, si está todo bien, toma su nombre; si se cancela o falla no queda nada.
Nunca pisa: si ya hay algo con ese nombre, usa «-2». La máscara va aparte en grises; el canal de blanco con nombre
dentro del archivo no se hace hasta comprobarlo con un RIP real (D-115). El arte en PDF tampoco: el motor común no
escribe la transparencia que necesita el DTF.
"""
from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import temporales
import numpy as np

import production_core as PC
from dtf import cut as DC
from dtf import model as DM
from dtf import prep as DP
from dtf import profile as DPF
from dtf import sheet as DSH
from dtf import white as DW
from textos import claro, coma

STRIPE = 256
LEVEL = 3                    # compresión: más alta tarda mucho más y apenas ahorra
OPTIONS = {"mask": True, "svg": True, "dxf": False, "pdf": False, "zip": False}
PNG_SIG = b"\x89PNG\r\n\x1a\n"


class Cancelled(Exception):
    pass


class ExportError(Exception):
    """Con una frase que se puede enseñar."""


# ------------------------------------------------------------------ PNG por franjas
class PngWriter:
    """PNG de 8 bits (RGBA o grises) escrito por franjas; filtro «Up», ppp en pHYs y sRGB en el color."""

    def __init__(self, path: str, w: int, h: int, channels: int, dpi: float, level: int = LEVEL):
        self.w, self.h, self.ch, self.done = w, h, channels, 0
        self.f = open(path, "wb")
        self.z = zlib.compressobj(level)
        self.prev = np.zeros((1, w * channels), np.uint8)
        self.f.write(PNG_SIG)
        self._chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {1: 0, 4: 6}[channels], 0, 0, 0))
        if channels == 4:
            self._chunk(b"sRGB", b"\x01")                       # relativa colorimétrica
        ppm = int(round(dpi / PC.MM_PER_IN * 1000))
        self._chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))

    def _chunk(self, kind: bytes, data: bytes) -> None:
        self.f.write(struct.pack(">I", len(data)))
        self.f.write(kind)
        self.f.write(data)
        self.f.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(kind))))

    def write(self, rows: np.ndarray) -> None:
        a = rows.reshape(len(rows), -1)
        line = np.empty((len(a), a.shape[1] + 1), np.uint8)
        line[:, 0] = 2
        line[0, 1:] = a[0] - self.prev[0]
        np.subtract(a[1:], a[:-1], out=line[1:, 1:])
        self.prev = a[-1:].copy()
        self.done += len(a)
        data = self.z.compress(line)
        if data:
            self._chunk(b"IDAT", data)

    def close(self, ok: bool = True) -> None:
        if self.f.closed:
            return
        try:
            if ok:
                if self.done != self.h:
                    raise ExportError("El archivo ha quedado incompleto.")
                self._chunk(b"IDAT", self.z.flush())
                self._chunk(b"IEND", b"")
                self.f.flush()
                os.fsync(self.f.fileno())
        finally:
            self.f.close()


def read_png(path: str):
    """Lee por franjas un PNG de `PngWriter`: primero da su cabecera {w, h, ch, dpi} y luego (fila, píxeles). Comprueba la
    suma de control de cada bloque."""
    with open(path, "rb") as f:
        if f.read(8) != PNG_SIG:
            raise ExportError("No es un PNG.")
        head, z, buf, y, prev, ended = {}, zlib.decompressobj(), b"", 0, None, False
        while not ended:
            raw = f.read(8)
            if len(raw) < 8:
                raise ExportError("El archivo está cortado.")
            n, kind = struct.unpack(">I4s", raw)
            data = f.read(n)
            if len(data) != n or f.read(4) != struct.pack(">I", zlib.crc32(data, zlib.crc32(kind))):
                raise ExportError("El archivo está dañado.")
            if kind == b"IHDR":
                w, h, _, color = struct.unpack(">IIBB", data[:10])
                head = {"w": w, "h": h, "ch": 4 if color == 6 else 1, "dpi": 0.0}
            elif kind == b"pHYs":
                head["dpi"] = struct.unpack(">I", data[:4])[0] * PC.MM_PER_IN / 1000
            elif kind in (b"IDAT", b"IEND"):
                if prev is None:
                    line = head["w"] * head["ch"] + 1
                    prev = np.zeros((1, line - 1), np.uint8)
                    yield head
                ended = kind == b"IEND"
                buf += z.flush() if ended else z.decompress(data)
                k = len(buf) // line
                if k:
                    a = np.frombuffer(buf, np.uint8, k * line).reshape(k, line)
                    if (a[:, 0] != 2).any():
                        raise ExportError("El archivo está dañado.")
                    buf = buf[k * line:]
                    a = np.add.accumulate(np.vstack([prev, a[:, 1:]]), axis=0, dtype=np.uint8)[1:]
                    prev = a[-1:].copy()
                    yield y, a.reshape(k, head["w"], head["ch"])
                    y += k
        if y != head["h"] or buf:
            raise ExportError("El archivo ha quedado incompleto.")


# ------------------------------------------------------------------ un diseño a su tamaño final
def resample(rgba: np.ndarray, w: int, h: int) -> np.ndarray:
    """RGBA a w × h sin que el color de lo transparente manche los bordes. Canal a canal, para no llenar la memoria."""
    import cv2
    H, W = rgba.shape[:2]
    if (W, H) == (w, h):
        return rgba
    how = cv2.INTER_AREA if w < W and h < H else cv2.INTER_CUBIC
    a = rgba[..., 3]
    out = np.empty((h, w, 4), np.uint8)
    out[..., 3] = cv2.resize(np.ascontiguousarray(a), (w, h), interpolation=how)
    if a.min() == 255:
        for c in range(3):
            out[..., c] = cv2.resize(np.ascontiguousarray(rgba[..., c]), (w, h), interpolation=how)
        return out
    a16 = a.astype(np.uint16)
    den = np.maximum(cv2.resize(a16 * 255, (w, h), interpolation=how), 1)
    for c in range(3):
        p = cv2.resize(rgba[..., c] * a16, (w, h), interpolation=how)
        for y in range(0, h, 1024):                             # por trozos: aquí hacen falta decimales
            q = p[y:y + 1024].astype(np.float32) * 255.0 / den[y:y + 1024]
            out[y:y + 1024, :, c] = np.clip(q + 0.5, 0, 255)
    out[out[..., 3] == 0] = 0
    return out


def orient(a: np.ndarray, rot: int, mirror: bool) -> np.ndarray:
    """Espejo y luego giro en el sentido de las agujas: lo mismo que `sheet.place_points`."""
    return np.ascontiguousarray(np.rot90(a[:, ::-1] if mirror else a, -(rot // 90) % 4))


class Tile:
    """Un diseño ya colocable (color y blanco) en un archivo temporal, leído por filas."""

    def __init__(self, path: str, color: np.ndarray, mask: np.ndarray):
        self.h, self.w = mask.shape
        ys, xs = np.flatnonzero(color[..., 3].any(1)), np.flatnonzero(color[..., 3].any(0))
        self.bbox = (int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1) if len(xs) else None
        self.f = open(path, "w+b")
        for part in (color, mask):
            for y in range(0, self.h, 1024):
                self.f.write(part[y:y + 1024].tobytes())
        self.f.flush()

    def rows(self, y0: int, y1: int) -> tuple[np.ndarray, np.ndarray]:
        n = y1 - y0
        out = []
        for ch, start in ((4, 0), (1, self.w * self.h * 4)):
            self.f.seek(start + y0 * self.w * ch)
            out.append(np.frombuffer(self.f.read(n * self.w * ch), np.uint8).reshape(n, self.w, ch))
        return out[0], out[1][..., 0]


# ------------------------------------------------------------------ plan
def safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', " ", name or "").strip(" .")[:60] or "plancha"


def plan(doc: dict, sheet: dict, profile: dict | None) -> dict:
    """Medidas de lo que saldrá: mm, px, ppp, y lo que ocuparía sin comprimir."""
    D = DM.designs_by_id(doc)
    dpi = DPF.dpi(profile)
    L = DSH.used_length(sheet, D)
    w, h = PC.px_for_mm(sheet["width_mm"], dpi), PC.px_for_mm(L, dpi)
    seen = {(it["design"], it["rot"]) for it in sheet["items"]}
    temp = 0
    for did, rot in seen:
        box = DSH.design_box(D[did], rot) if did in D else None
        if box:
            temp += PC.px_for_mm(box[0], dpi) * PC.px_for_mm(box[1], dpi) * 5
    return {"width_mm": sheet["width_mm"], "length_mm": L, "w": w, "h": h, "dpi": dpi, "copies": len(sheet["items"]),
            "raw": w * h * 4, "temp": temp, "mirror": DPF.get(profile, "mirror") == "file",
            "dark": DPF.get(profile, "mask") == "dark"}


def _free(folder: str) -> int:
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return 1 << 62


def _part(path: str) -> str:
    """Nombre provisional, con la misma extensión (el corte la necesita para saber el formato)."""
    stem, ext = os.path.splitext(path)
    return f"{stem}.part{ext}"


def names(folder: str, stem: str, suffixes: list[str]) -> list[str]:
    """Nombres libres, todos con el mismo principio (nunca se pisa nada)."""
    n = 1
    while True:
        base = os.path.join(folder, stem if n == 1 else f"{stem}-{n}")
        out = [base + s for s in suffixes]
        if not any(os.path.exists(p) or os.path.exists(_part(p)) for p in out):
            return out
        n += 1


# ------------------------------------------------------------------ exportar
def export_plate(doc: dict, sheet_id: str, profile: dict | None, folder: str, options: dict | None = None,
                 cache=None, progress=None, cancelled=None) -> dict:
    """Exporta una plancha a `folder` y devuelve su ficha (para `doc["exports"]`). `progress(0..1, texto)`;
    `cancelled()` → True para parar (`Cancelled`). Los fallos con explicación son `ExportError`."""
    opt = dict(OPTIONS, **(options or {}))
    say = progress or (lambda *a: None)

    def check():
        if cancelled is not None and cancelled():
            raise Cancelled
    sheet = DM.sheet(doc, sheet_id)
    if sheet is None or not sheet["items"]:
        raise ExportError("La plancha está vacía.")
    D = DM.designs_by_id(doc)
    bad = sorted({D[it["design"]]["name"] for it in sheet["items"] if not D[it["design"]].get("size_mm")})
    if bad:
        raise ExportError("Hay diseños sin tamaño de impresión: " + ", ".join(bad) + ".")
    p = plan(doc, sheet, profile)
    os.makedirs(folder, exist_ok=True)
    if _free(tempfile.gettempdir()) < p["temp"] * 1.1 or _free(folder) < p["temp"] * 0.5:
        raise ExportError(f"Falta espacio en el disco: hacen falta unos {coma(p['temp'] * 1.6 / 1e9):.1f} GB libres mientras "
                          "se exporta.")
    cuts = {}
    formats = [k for k in ("svg", "dxf", "pdf") if opt[k]]
    if formats:
        for did in dict.fromkeys(it["design"] for it in sheet["items"]):
            s = DM.cut_settings(doc, D[did], profile)
            if s["on"]:
                check()
                cuts[did] = DC.design_cut(DM.design_asset(doc, D[did]), D[did], s, profile, cache, cancelled)[0]
    placed = DC.sheet_paths(doc, sheet, cuts, p["mirror"]) if cuts else []
    if not any(lines for _, lines in placed):
        formats = []
    if "pdf" in formats and max(p["width_mm"], p["length_mm"]) > DC.PDF_MAX_MM:
        raise ExportError(f"Un PDF no admite páginas de más de {coma(DC.PDF_MAX_MM / 1000):g} m: guarda el corte en SVG o DXF.")
    suffixes = ["_color.png"] + (["_blanco.png"] if opt["mask"] else []) + [f"_corte.{k}" for k in formats] + \
        ["_ficha.txt"] + ([".zip"] if opt["zip"] else [])
    finals = names(folder, f"{safe(doc['name'])}_{safe(sheet['name'])}", suffixes)
    parts = [_part(f) for f in finals]
    by = dict(zip(suffixes, parts))
    tmp = temporales.carpeta("phootflow_dtf_")
    tiles: dict[tuple, Tile] = {}
    moved: list[str] = []
    try:
        _tiles(doc, sheet, profile, p, tmp, tiles, cancelled, lambda f, t: say(0.4 * f, t), check)
        spots = _spots(sheet, D, p, tiles)
        ink = _write(p, spots, by["_color.png"], by.get("_blanco.png"), lambda f: say(0.4 + 0.35 * f, "Escribiendo la "
                     "plancha…"), check)
        checked = verify(by["_color.png"], p, spots, ink["color"], lambda f: say(0.75 + 0.15 * f, "Comprobando el "
                         "archivo…"), check)
        if "_blanco.png" in by:
            verify(by["_blanco.png"], p, None, ink["mask"], lambda f: say(0.9 + 0.06 * f, "Comprobando la máscara…"), check)
        for k in formats:
            check()
            DC.write(placed, p["width_mm"], p["length_mm"], by[f"_corte.{k}"], profile, doc["name"])
        say(0.97, "Terminando…")
        listed = [(f, q) for f, q in zip(finals, parts) if not f.endswith(("_ficha.txt", ".zip"))]
        files = [{"name": os.path.basename(f), "bytes": os.path.getsize(q), "sha256": _sha(q, check)} for f, q in listed]
        rec = {"when": time.time(), "sheet": sheet["id"], "sheet_name": sheet["name"], "path": finals[0], "files": files,
               "size_mm": [round(p["width_mm"], 2), round(p["length_mm"], 2)], "px": [p["w"], p["h"]], "dpi": p["dpi"],
               "copies": p["copies"], "mirror": p["mirror"], "mask": ("dark" if p["dark"] else "light") if opt["mask"]
               else None, "cut": formats, "profile": (profile or {}).get("name") or "", "checked": checked}
        with open(by["_ficha.txt"], "w", encoding="utf-8") as f:
            f.write(ticket(doc, sheet, profile, rec))
        if opt["zip"]:
            with zipfile.ZipFile(by[".zip"], "w", zipfile.ZIP_STORED, allowZip64=True) as z:
                for f, q in zip(finals, parts):
                    if not f.endswith(".zip"):
                        check()
                        z.write(q, os.path.basename(f))
        check()
        for q, f in zip(parts, finals):
            os.rename(q, f)                                     # en Windows nunca pisa: falla si ya existe
            moved.append(f)
        rec["all"] = finals
        say(1.0, "")
        return rec
    except BaseException as e:
        for f in parts + moved:
            try:
                os.remove(f)
            except OSError:
                pass
        if isinstance(e, InterruptedError):
            raise Cancelled from None
        if isinstance(e, OSError):
            full = e.errno == errno.ENOSPC or getattr(e, "winerror", 0) == 112
            raise ExportError("Se ha llenado el disco." if full else f"No se pudo escribir: {claro(e)}") from e
        if isinstance(e, MemoryError):
            raise ExportError("No hay memoria suficiente para uno de los diseños a su tamaño real.") from e
        raise
    finally:
        for t in tiles.values():
            t.f.close()
        shutil.rmtree(tmp, ignore_errors=True)                  # solo la carpeta temporal que se acaba de crear


def _tiles(doc, sheet, profile, p, tmp, tiles, cancel, say, check) -> None:
    D = DM.designs_by_id(doc)
    turns: dict[str, set] = {}
    for it in sheet["items"]:
        turns.setdefault(it["design"], set()).add((D[it["design"]]["rotation"] + it["rot"]) % 360)
    semi = DPF.semi(profile)
    for n, (did, rots) in enumerate(turns.items()):
        d = D[did]
        check()
        say(n / len(turns), f"Preparando «{d['name']}» a su tamaño real…")
        if not os.path.isfile(DM.design_asset(doc, d)["path"]):
            raise ExportError(f"No se encuentra el archivo de «{d['name']}». Búscalo en Diseños con «Buscar el archivo…».")
        try:
            res = DP.prepare(DM.design_asset(doc, d), d, p["dpi"], full=True, cancel=cancel)
        except (Cancelled, InterruptedError, MemoryError):
            raise
        except Exception as e:  # noqa: BLE001 — con el nombre del diseño
            raise ExportError(f"No se puede leer «{d['name']}»: {claro(e)}") from e
        if res.errors:
            raise ExportError(f"«{d['name']}»: un paso de Preparar no se pudo aplicar ({res.errors[0][1]}).")
        check()
        img = resample(res.img, PC.px_for_mm(d["size_mm"][0], p["dpi"]), PC.px_for_mm(d["size_mm"][1], p["dpi"]))
        del res
        w = DW.build(img, DM.white_settings(doc, d, profile), DW.px_per_mm(img.shape[1], d["size_mm"]), semi)
        for rot in sorted(rots):
            check()
            tiles[did, rot] = Tile(os.path.join(tmp, f"{n}_{rot}"), orient(w.color, rot, d["mirror"]),
                                   orient(w.mask, rot, d["mirror"]))
        del img, w


def _spots(sheet, D, p, tiles) -> list[tuple]:
    """[(tile, x px, y px, id)] de cada copia, sin espejo de plancha."""
    out = []
    for it in sheet["items"]:
        t = tiles[it["design"], (D[it["design"]]["rotation"] + it["rot"]) % 360]
        x, y = (int(round(it[k] / PC.MM_PER_IN * p["dpi"])) for k in ("x", "y"))
        if x < 0 or y < 0 or x + t.w > p["w"] + 1 or y + t.h > p["h"] + 1:
            raise ExportError(f"«{D[it['design']]['name']}» se sale de la plancha.")
        out.append((t, x, y, it["id"]))
    return out


def _over(dst: np.ndarray, src: np.ndarray) -> None:
    """Pone `src` encima de `dst` (RGBA sin premultiplicar), en su sitio."""
    top = src[..., 3] == 255
    clear = dst[..., 3] == 0
    put = top | (clear & (src[..., 3] > 0))
    dst[put] = src[put]
    mix = ~put & (src[..., 3] > 0)                               # dos copias que se pisan con bordes suaves
    if mix.any():
        s, d = src[mix].astype(np.float32), dst[mix].astype(np.float32)
        sa, da = s[:, 3:] / 255, d[:, 3:] / 255
        a = sa + da * (1 - sa)
        rgb = (s[:, :3] * sa + d[:, :3] * da * (1 - sa)) / a
        dst[mix] = np.clip(np.hstack([rgb, a * 255]) + 0.5, 0, 255).astype(np.uint8)


def _write(p: dict, spots: list, color_path: str, mask_path: str | None, say, check) -> dict:
    """Escribe el color y la máscara por franjas; devuelve los píxeles con tinta de cada uno."""
    W, H = p["w"], p["h"]
    ws = []
    ink = {"color": 0, "mask": 0}
    ok = False
    try:
        ws.append(PngWriter(color_path, W, H, 4, p["dpi"]))
        if mask_path:
            ws.append(PngWriter(mask_path, W, H, 1, p["dpi"]))
        with ThreadPoolExecutor(2) as pool:
            for y0 in range(0, H, STRIPE):
                check()
                y1 = min(H, y0 + STRIPE)
                c = np.zeros((y1 - y0, W, 4), np.uint8)
                m = np.zeros((y1 - y0, W), np.uint8)
                for t, x, y, _ in spots:
                    a, b = max(y0, y), min(y1, y + t.h)
                    if a >= b:
                        continue
                    tc, tm = t.rows(a - y, b - y)
                    n = min(t.w, W - x)
                    _over(c[a - y0:b - y0, x:x + n], tc[:, :n])
                    np.maximum(m[a - y0:b - y0, x:x + n], tm[:, :n], out=m[a - y0:b - y0, x:x + n])
                if p["mirror"]:
                    c, m = np.ascontiguousarray(c[:, ::-1]), np.ascontiguousarray(m[:, ::-1])
                ink["color"] += int(np.count_nonzero(c[..., 3]))
                if p["dark"]:
                    m = 255 - m
                ink["mask"] += int(np.count_nonzero(m))
                jobs = [pool.submit(w.write, a) for w, a in zip(ws, (c, m))]
                for j in jobs:
                    j.result()
                say(y1 / H)
        ok = True
    finally:
        for w in ws:
            w.close(ok)
    return ink


def verify(path: str, p: dict, spots: list | None, ink: int, say=lambda f: None, check=lambda: None) -> dict:
    """Lee el archivo escrito y comprueba medida, ppp, tinta total y dónde cae el dibujo de cada copia."""
    with closing(read_png(path)) as it:                         # cerrado también si se cancela: si no, no se puede borrar
        return _verify(it, p, spots, ink, say, check)


def _verify(it, p: dict, spots: list | None, ink: int, say, check) -> dict:
    head = next(it)
    if (head["w"], head["h"]) != (p["w"], p["h"]) or abs(head["dpi"] - p["dpi"]) > 0.02:
        raise ExportError("El archivo no ha salido con la medida que toca.")
    want = []
    for t, x, y, iid in spots or []:
        if t.bbox:
            bx = x + t.bbox[0]
            want.append([bx if not p["mirror"] else p["w"] - x - t.bbox[2], y + t.bbox[1], t.bbox[2] - t.bbox[0],
                         t.bbox[3] - t.bbox[1], iid])
    got = [[1 << 30, 1 << 30, 0, 0] for _ in want]
    total = 0
    for y0, rows in it:
        check()
        a = rows[..., -1] > 0
        total += int(np.count_nonzero(a))
        for (x, y, w, h, _), g in zip(want, got):
            r0, r1 = max(y, y0), min(y + h, y0 + len(a))
            if r0 >= r1:
                continue
            part = a[r0 - y0:r1 - y0, max(0, x):x + w]
            ys, xs = np.flatnonzero(part.any(1)), np.flatnonzero(part.any(0))
            if len(ys):
                g[:] = [min(g[0], x + int(xs[0])), min(g[1], r0 + int(ys[0])), max(g[2], x + int(xs[-1]) + 1),
                        max(g[3], r0 + int(ys[-1]) + 1)]
        say((y0 + len(a)) / p["h"])
    if total != ink:
        raise ExportError("El archivo escrito no coincide con la plancha.")
    for (x, y, w, h, _), g in zip(want, got):
        if (g[0], g[1]) != (max(0, x), y) or g[2] < min(p["w"], x + w) or g[3] < min(p["h"], y + h):
            raise ExportError("Una copia no ha quedado en su sitio.")
    k = PC.MM_PER_IN / head["dpi"]
    return {"width_mm": round(head["w"] * k, 2), "length_mm": round(head["h"] * k, 2), "dpi": round(head["dpi"], 2),
            "copies": len(want)}


def _sha(path: str, check) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            check()
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ ficha
UNVERIFIED = ("PhootFlow no ha comprobado estos archivos con ningún RIP ni con ninguna impresora. La máscara de blanco va en un "
              "archivo aparte: pregunta al taller cómo la quiere y haz una prueba pequeña antes de imprimir el pedido.")


def ticket(doc: dict, sheet: dict, profile: dict | None, rec: dict) -> str:
    """La ficha que acompaña a los archivos: qué es, cómo se ha hecho y con qué valores."""
    D = DM.designs_by_id(doc)
    L = [f"{doc['name']} — {sheet['name']}", time.strftime("%d/%m/%Y %H:%M", time.localtime(rec["when"]))]
    if doc.get("client"):
        L.append(f"Cliente: {doc['client']}")
    L += [f"Medida: {coma(rec['size_mm'][0]):g} × {coma(rec['size_mm'][1]):g} mm · {rec['px'][0]} × {rec['px'][1]} px a "
          f"{coma(rec['dpi']):g} ppp", "Espejo: " + ("la plancha ya va en espejo" if rec["mirror"] else
                                               "sin espejo (lo hace el RIP)")]
    if rec["mask"]:
        L.append("Máscara de blanco: " + ("lo oscuro lleva tinta blanca" if rec["mask"] == "dark" else
                                          "lo claro lleva tinta blanca"))
    L += ["", "COPIAS"]
    for it in sorted(sheet["items"], key=lambda i: (i["y"], i["x"])):
        box = DSH.design_box(D[it["design"]], it["rot"])
        L.append(f"  {D[it['design']]['name']}: {coma(box[0]):g} × {coma(box[1]):g} mm en x {coma(it['x']):g}, y {coma(it['y']):g} mm")
    L += ["", "ARCHIVOS"]
    for f in rec["files"]:
        L += [f"  {f['name']} ({coma(f['bytes'] / 1e6):.1f} MB)", f"    SHA-256 {f['sha256']}"]
    L += ["", f"VALORES DEL TALLER ({rec['profile'] or 'sin perfil'})"]
    L.append("  " + DPF.describe(profile))
    for k in (*DPF.NUMBERS, *DPF.CHOICES):
        v, src = DPF.value(profile, k)
        if v is not None:
            L.append(f"  {DPF.label(k)}: {f'{coma(v):g}' if isinstance(v, (int, float)) else DPF.CHOICES[k][2][v]}" +
                     ("" if src == DPF.SHOP else " (punto de partida, no lo ha dicho el taller)"))
    L += ["", UNVERIFIED, ""]
    return "\n".join(L)
