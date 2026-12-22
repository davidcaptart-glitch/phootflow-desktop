"""Pinceles de otros programas → `BrushDef` de PhootFlow (fase 3c, sin Qt y sin dependencias nuevas).

Lo que se lee (solo la **forma** de la punta y lo poco que se entiende sin adivinar; el resto toma los valores por
defecto de `draw.brush` y el pincel queda «importado» para retocarlo):

- Photoshop `.abr`: versiones 1 y 2 (puntas de muestra y calculadas: diámetro, dureza, redondez, ángulo,
  espaciado) y 6, 7 y 10 (la sección `samp` con las puntas de muestra en 8 o 16 bits, sin comprimir o en RLE; los
  nombres de `desc` solo si salen tantos como puntas). Los ajustes de dinámica de la sección `desc` no se leen.
- Procreate `.brush` y `.brushset` (zip): `Shape.png` como punta y `Grain.png` como grano; el nombre, del
  `Brush.archive` (plist binario de NSKeyedArchiver) si se encuentra.
- GIMP `.gbr` (gris = forma; RGBA = su alfa), `.gih` (la primera celda) y `.vbr` (paramétrico: radio, dureza,
  aspecto, ángulo, espaciado).

`read(ruta)` → lista de `Foreign` (nombre, dict del pincel sin `src` y la imagen de la punta/grano en memoria como
PNG): `draw.library.Library.import_file` guarda las imágenes en sus recursos. En las imágenes, blanco = tinta (como
`draw.tips`). Nada lanza otra cosa que `ValueError` con un motivo legible.
"""
from __future__ import annotations

import io
import os
import plistlib
import re
import struct
import zipfile
from dataclasses import dataclass, field

import cv2
import numpy as np

EXTS = (".abr", ".brush", ".brushset", ".gbr", ".gih", ".vbr")
MAX_TIP = 1024          # lado largo de una punta importada (se reduce con área)
MAX_FILE = 256 * 1024 * 1024
MAX_BRUSHES = 500


@dataclass
class Foreign:
    name: str
    brush: dict
    tip_png: bytes | None = None
    grain_png: bytes | None = None
    notes: list = field(default_factory=list)


def is_foreign(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in EXTS


def read(path: str) -> list[Foreign]:
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXTS:
        raise ValueError("Formato de pincel no reconocido")
    if os.path.getsize(path) > MAX_FILE:
        raise ValueError("El archivo de pinceles es demasiado grande")
    stem = os.path.splitext(os.path.basename(path))[0]
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        if ext == ".abr":
            out = read_abr(data, stem)
        elif ext in (".brush", ".brushset"):
            out = read_procreate(data, stem)
        elif ext == ".gbr":
            out = [read_gbr(data, stem)]
        elif ext == ".gih":
            out = [read_gih(data, stem)]
        else:
            out = [read_vbr(data, stem)]
    except (struct.error, IndexError, zipfile.BadZipFile, cv2.error, UnicodeDecodeError) as e:
        raise ValueError(f"El archivo está dañado o es de una versión que no se entiende ({type(e).__name__})") from None
    if not out:
        raise ValueError("No se ha encontrado ningún pincel que se pueda leer")
    return out[:MAX_BRUSHES]


# ------------------------------------------------------------------ comunes
def _png(gray: np.ndarray | None = None, rgba: np.ndarray | None = None) -> bytes:
    """PNG de la punta: gris (blanco = tinta) o RGBA (el alfa es la forma), reducido a `MAX_TIP`."""
    img = gray if gray is not None else rgba
    h, w = img.shape[:2]
    k = MAX_TIP / max(h, w)
    if k < 1:
        img = cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    if rgba is not None:
        img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGRA)
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("No se pudo convertir la punta")
    return buf.tobytes()


def _image_brush(name: str, w: int, h: int, spacing: float = 0.25, **extra) -> dict:
    b = {"name": name, "tip": {"kind": "image"}, "size": float(max(1, min(2000, max(w, h)))),
         "spacing": float(min(4.0, max(0.02, spacing))), "category": "Importados"}
    b.update(extra)
    return b


class _R:
    """Lector big-endian (Photoshop y GIMP guardan así)."""

    def __init__(self, data: bytes, pos: int = 0):
        self.d, self.p = data, pos

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.d):
            raise IndexError("fin de datos")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def u8(self) -> int:
        return self.take(1)[0]

    def i16(self) -> int:
        return struct.unpack(">h", self.take(2))[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self.take(4))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]


# ------------------------------------------------------------------ Photoshop .abr
def _rle(r: _R, w: int, h: int) -> np.ndarray:
    """PackBits por filas (como el PSD): primero el largo de cada fila comprimida."""
    lens = [r.u16() for _ in range(h)]
    out = np.zeros((h, w), np.uint8)
    for y, n in enumerate(lens):
        row = bytearray()
        end = r.p + n
        while r.p < end and len(row) < w:
            c = r.u8()
            if c > 127:
                c -= 256
            if c == -128:
                continue
            if c < 0:
                row += bytes([r.u8()]) * (1 - c)
            else:
                row += r.take(c + 1)
        r.p = end
        row = bytes(row[:w]).ljust(w, b"\0")
        out[y] = np.frombuffer(row, np.uint8)
    return out


def _sample(r: _R, top: int, left: int, bottom: int, right: int, depth: int, comp: int) -> np.ndarray | None:
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0 or w > 8000 or h > 8000:
        return None
    if depth == 16:
        if comp:
            return None                                  # RLE en 16 bits: no se ha visto en la práctica
        a = np.frombuffer(r.take(w * h * 2), ">u2").reshape(h, w)
        return (a >> 8).astype(np.uint8)
    if comp:
        return _rle(r, w, h)
    return np.frombuffer(r.take(w * h), np.uint8).reshape(h, w).copy()


def read_abr(data: bytes, stem: str) -> list[Foreign]:
    r = _R(data)
    version = r.i16()
    if version in (1, 2):
        return _abr_v12(r, version, stem)
    if version in (6, 7, 10):
        sub = r.i16()                                    # subversión: 1 o 2
        return _abr_v6(data, r.p, stem, sub)
    raise ValueError(f"Versión de .abr no admitida ({version})")


def _abr_v12(r: _R, version: int, stem: str) -> list[Foreign]:
    count = r.i16()
    out = []
    for i in range(max(0, count)):
        kind, size = r.i16(), r.i32()
        nxt = r.p + size
        if kind == 1:                                    # calculado
            r.i32()
            spacing, diameter, roundness, angle, hardness = (r.i16() for _ in range(5))
            name = f"{stem} {i + 1}"
            out.append(Foreign(name, {
                "name": name, "category": "Importados", "size": float(max(1, diameter)),
                "spacing": max(0.02, spacing / 100.0) if spacing else 0.25,
                "tip": {"kind": "round", "hardness": max(0.0, min(1.0, hardness / 100.0)),
                        "ratio": max(0.02, min(1.0, roundness / 100.0)), "angle": float(angle)}}))
        elif kind == 2:                                  # de muestra
            r.i32()
            spacing = r.i16()
            name = f"{stem} {i + 1}"
            if version == 2:
                n = r.i32()
                txt = r.take(n * 2).decode("utf-16-be", "replace").rstrip("\0").strip()
                name = txt or name
            r.u8()
            for _ in range(4):
                r.i16()
            top, left, bottom, right = (r.i32() for _ in range(4))
            depth, comp = r.i16(), r.u8()
            img = _sample(r, top, left, bottom, right, depth, comp)
            if img is not None and img.any():
                out.append(Foreign(name, _image_brush(name, img.shape[1], img.shape[0],
                                                      spacing / 100.0 if spacing else 0.25), _png(img)))
        r.p = nxt
    return out


def _sections(data: bytes, pos: int) -> dict[str, tuple[int, int]]:
    out = {}
    r = _R(data, pos)
    while r.p + 12 <= len(data):
        if r.take(4) != b"8BIM":
            break
        key = r.take(4).decode("latin-1")
        size = r.u32()
        out.setdefault(key, (r.p, r.p + size))
        r.p += size + (size & 1)
    return out


def _desc_names(data: bytes, start: int, end: int) -> list[str]:
    names = []
    for m in re.finditer(rb"Nm  TEXT", data[start:end]):
        r = _R(data, start + m.end())
        try:
            n = r.u32()
            if 0 < n < 512:
                names.append(r.take(n * 2).decode("utf-16-be", "replace").rstrip("\0").strip())
        except IndexError:
            break
    return names


def _abr_v6(data: bytes, pos: int, stem: str, sub: int) -> list[Foreign]:
    sec = _sections(data, pos)
    if "samp" not in sec:
        raise ValueError("El .abr no trae puntas de muestra (solo ajustes); no hay nada que importar")
    start, end = sec["samp"]
    r = _R(data, start)
    imgs = []
    while r.p + 4 <= end and len(imgs) < MAX_BRUSHES:
        size = r.u32()
        nxt = r.p + size + (-size % 4)
        try:
            # identificador (Pascal «$» + 36 de UUID) y lo que no se usa: 47 bytes en la subversión 1 (más la caja
            # corta y un short) y 301 en la 2; los mismos desplazamientos que usa GIMP al leerlos
            r.take(47 if sub == 1 else 301)
            top, left, bottom, right = (r.i32() for _ in range(4))
            depth, comp = r.i16(), r.u8()
            img = _sample(r, top, left, bottom, right, depth, comp)
        except IndexError:
            img = None
        if img is not None and img.any():
            imgs.append(img)
        r.p = nxt
    names = _desc_names(data, *sec["desc"]) if "desc" in sec else []
    use = names if len(names) == len(imgs) else []
    out = []
    for i, img in enumerate(imgs):
        name = (use[i] if use and use[i] else "") or f"{stem} {i + 1}"
        out.append(Foreign(name, _image_brush(name, img.shape[1], img.shape[0]), _png(img)))
    return out


# ------------------------------------------------------------------ Procreate
def _archive_name(blob: bytes) -> str:
    try:
        pl = plistlib.loads(blob)
    except Exception:  # noqa: BLE001  (plist dañado o de otra versión: sin nombre)
        return ""
    objs = pl.get("$objects") if isinstance(pl, dict) else None
    if not isinstance(objs, list):
        return ""
    for o in objs:
        if isinstance(o, dict) and "name" in o:
            v = o["name"]
            if isinstance(v, plistlib.UID) and v.data < len(objs) and isinstance(objs[v.data], str):
                return objs[v.data].strip()
            if isinstance(v, str):
                return v.strip()
    return ""


def _decode(blob: bytes) -> np.ndarray | None:
    img = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        return None
    if img.ndim == 3:
        if img.shape[2] == 4 and img[..., 3].min() < 255:
            return img[..., 3]
        img = cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY)
    if img.dtype != np.uint8:
        img = (img >> 8).astype(np.uint8)
    return img


def read_procreate(data: bytes, stem: str) -> list[Foreign]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_FILE:
            raise ValueError("El paquete de pinceles es demasiado grande")
        folders: dict[str, dict[str, str]] = {}
        for n in z.namelist():
            if n.endswith("/") or ".." in n.split("/"):
                continue
            d, base = os.path.split(n)
            if base in ("Shape.png", "Grain.png", "Brush.archive"):
                folders.setdefault(d, {})[base] = n
        out = []
        for i, d in enumerate(sorted(folders)):
            f = folders[d]
            if "Shape.png" not in f:
                continue
            shape = _decode(z.read(f["Shape.png"]))
            if shape is None or not shape.any():
                continue
            name = _archive_name(z.read(f["Brush.archive"])) if "Brush.archive" in f else ""
            name = name or (f"{stem} {i + 1}" if len(folders) > 1 else stem)
            b = _image_brush(name, shape.shape[1], shape.shape[0], 0.1)
            b["size"] = 40.0                              # Procreate guarda la punta a 512 px o más: tamaño de uso
            grain_png = None
            if "Grain.png" in f:
                g = _decode(z.read(f["Grain.png"]))
                if g is not None and g.min() < 250:
                    grain_png = _png(g)
                    b["grain"] = {"scale": 1.0, "depth": 0.6}
            out.append(Foreign(name, b, _png(shape), grain_png))
        return out


# ------------------------------------------------------------------ GIMP
def _gbr_at(data: bytes, pos: int, stem: str) -> tuple[Foreign, int]:
    r = _R(data, pos)
    hsize, version = r.u32(), r.u32()
    if version not in (1, 2) or hsize < 20 or hsize > 4096:
        raise ValueError("No es un pincel .gbr de GIMP")
    w, h, nb = r.u32(), r.u32(), r.u32()
    spacing = 25
    if version == 2:
        if r.take(4) != b"GIMP":
            raise ValueError("No es un pincel .gbr de GIMP")
        spacing = r.u32()
    name = data[r.p:pos + hsize].split(b"\0")[0].decode("utf-8", "replace").strip() or stem
    if not (0 < w <= 8000 and 0 < h <= 8000 and nb in (1, 4)):
        raise ValueError("Pincel .gbr con medidas imposibles")
    r.p = pos + hsize
    raw = np.frombuffer(r.take(w * h * nb), np.uint8)
    if nb == 1:
        png = _png(gray=raw.reshape(h, w))
    else:
        png = _png(rgba=raw.reshape(h, w, 4))
    return Foreign(name, _image_brush(name, w, h, spacing / 100.0 if spacing else 0.25), png), r.p


def read_gbr(data: bytes, stem: str) -> Foreign:
    return _gbr_at(data, 0, stem)[0]


def read_gih(data: bytes, stem: str) -> Foreign:
    nl = data.index(b"\n")
    name = data[:nl].decode("utf-8", "replace").strip() or stem
    nl2 = data.index(b"\n", nl + 1)
    f, _ = _gbr_at(data, nl2 + 1, stem)
    f.name = f.brush["name"] = name
    f.notes.append("De un pincel animado de GIMP se importa la primera celda")
    return f


def read_vbr(data: bytes, stem: str) -> Foreign:
    lines = [ln.strip() for ln in data.decode("utf-8", "replace").splitlines()]
    if not lines or lines[0] != "GIMP-VBR":
        raise ValueError("No es un pincel .vbr de GIMP")
    ver = lines[1]
    vals = lines[2:]
    name = vals[0] or stem
    if ver == "1.5":
        nums = [float(x) for x in vals[2:8]]             # forma, espaciado, radio, picos, dureza, aspecto, ángulo
        spacing, radius, hardness, aspect, angle = nums[0], nums[1], nums[3], nums[4], nums[5]
    else:
        spacing, radius, hardness, aspect, angle = (float(x) for x in vals[1:6])
    b = {"name": name, "category": "Importados", "size": float(max(1.0, min(2000.0, radius * 2))),
         "spacing": max(0.02, spacing / 100.0),
         "tip": {"kind": "round", "hardness": max(0.0, min(1.0, hardness)),
                 "ratio": max(0.02, min(1.0, 1.0 / max(1.0, aspect))), "angle": float(angle)}}
    return Foreign(name, b)
