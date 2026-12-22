"""Espacios de color RGB para el revelado amplio de Studio (sin Qt).

Todo el revelado trabaja en lineal. La referencia es sRGB lineal (blanco D65), que es lo que da
`engine.load_linear`; con `clip=False` puede traer valores fuera de 0..1 (colores fuera de sRGB). Aquí:

- `matrix(a, b)`: 3×3 de lineal en `a` a lineal en `b` (ProPhoto, de blanco D50, se adapta con Bradford: el gris
  sigue gris).
- `luma_row(e)`: coeficientes de la luminancia Y (relativa a D65) en las primarias de `e`; da la misma Y física en
  cualquier espacio.
- `encode(lin, e)` / `decode(v, e)`: curva de transferencia de cada espacio.
- `icc(e)`: perfil ICC v2 de matriz y curva escrito aquí (sin archivos de terceros) para incrustarlo al exportar.
"""
from __future__ import annotations

import struct
from functools import lru_cache

import numpy as np

# id: (nombre, primarias xy R G B, blanco, curva, se puede elegir para la salida)
SPACES = {
    "srgb": ("sRGB", ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06)), "D65", "srgb", True),
    "p3": ("Display P3", ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060)), "D65", "srgb", True),
    "adobe": ("Adobe RGB (1998)", ((0.64, 0.33), (0.21, 0.71), (0.15, 0.06)), "D65", "adobe", True),
    "rec2020": ("Rec. 2020", ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046)), "D65", "rec2020", False),
    "prophoto": ("ProPhoto RGB", ((0.7347, 0.2653), (0.1596, 0.8404), (0.0366, 0.0001)), "D50", "prophoto", True),
}
WORKING = ("srgb", "p3", "adobe", "rec2020", "prophoto")
OUTPUT = tuple(k for k, v in SPACES.items() if v[4])
DEFAULT = "srgb"

WHITES = {"D65": (0.3127, 0.3290), "D50": (0.3457, 0.3585)}
D50_XYZ = np.array([0.9642, 1.0, 0.8249])
_BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])
ADOBE_GAMMA = 563 / 256


def name(e: str) -> str:
    return SPACES.get(e, SPACES[DEFAULT])[0]


def valid(e, output: bool = False) -> str:
    """El id si existe (y vale para la salida si se pide), si no sRGB."""
    return e if e in SPACES and (not output or SPACES[e][4]) else DEFAULT


def _xyz(xy) -> np.ndarray:
    x, y = xy
    return np.array([x / y, 1.0, (1 - x - y) / y])


def _adapt(src_xy, dst_xy) -> np.ndarray:
    """Bradford de un blanco a otro (XYZ → XYZ)."""
    s, d = _BRADFORD @ _xyz(src_xy), _BRADFORD @ _xyz(dst_xy)
    return np.linalg.inv(_BRADFORD) @ np.diag(d / s) @ _BRADFORD


@lru_cache(None)
def _to_xyz_native(e: str) -> np.ndarray:
    """RGB lineal → XYZ con su propio blanco."""
    _n, prim, white, _c, _o = SPACES[valid(e)]
    P = np.stack([_xyz(p) for p in prim], 1)
    S = np.linalg.solve(P, _xyz(WHITES[white]))
    return P * S


@lru_cache(None)
def to_xyz(e: str) -> np.ndarray:
    """RGB lineal → XYZ relativo a D65 (ProPhoto, adaptado de D50)."""
    m = _to_xyz_native(e)
    white = SPACES[valid(e)][2]
    return m if white == "D65" else _adapt(WHITES[white], WHITES["D65"]) @ m


@lru_cache(None)
def _matrix(a: str, b: str) -> np.ndarray:
    return np.linalg.inv(to_xyz(b)) @ to_xyz(a)


def matrix(a: str, b: str) -> np.ndarray:
    return _matrix(valid(a), valid(b)).copy()


def luma_row(e: str) -> np.ndarray:
    return to_xyz(valid(e))[1].copy()


def convert(img: np.ndarray, a: str, b: str) -> np.ndarray:
    """Lineal de `a` a `b` (float32, sin recortar)."""
    a, b = valid(a), valid(b)
    if a == b:
        return img
    import cv2
    return cv2.transform(np.ascontiguousarray(img, np.float32), matrix(a, b).astype(np.float32))


# ------------------------------------------------------------------ curvas

def encode(lin: np.ndarray, e: str) -> np.ndarray:
    x = np.clip(lin, 0, 1)
    c = SPACES[valid(e)][3]
    if c == "adobe":
        return np.power(x, 1 / ADOBE_GAMMA)
    if c == "prophoto":
        return np.where(x < 1 / 512, 16 * x, np.power(x, 1 / 1.8))
    if c == "rec2020":
        return np.where(x < 0.0181, 4.5 * x, 1.0993 * np.power(x, 0.45) - 0.0993)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def decode(v: np.ndarray, e: str) -> np.ndarray:
    x = np.clip(v, 0, 1)
    c = SPACES[valid(e)][3]
    if c == "adobe":
        return np.power(x, ADOBE_GAMMA)
    if c == "prophoto":
        return np.where(x < 16 / 512, x / 16, np.power(x, 1.8))
    if c == "rec2020":
        return np.where(x < 4.5 * 0.0181, x / 4.5, np.power((x + 0.0993) / 1.0993, 1 / 0.45))
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


@lru_cache(None)
def encode_lut(e: str, n: int = 65536) -> np.ndarray:
    return encode(np.linspace(0, 1, n, dtype=np.float64), e).astype(np.float32)


def encode_fast(lin: np.ndarray, e: str) -> np.ndarray:
    lut = encode_lut(valid(e))
    return lut[(np.clip(lin, 0, 1) * (len(lut) - 1) + 0.5).astype(np.int32)]


def gamut_map(lin: np.ndarray, e: str) -> np.ndarray:
    """Lleva a 0..1 lo que se sale hacia su luminancia, sin oscurecer (como `studio_engine.color_stage`)."""
    yl = np.clip(lin @ luma_row(e).astype(np.float32), 0, 1)[..., None]
    mx, mn = lin.max(-1, keepdims=True), lin.min(-1, keepdims=True)
    t = np.maximum(np.where(mx > 1, (mx - 1) / np.maximum(mx - yl, 1e-6), 0),
                   np.where(mn < 0, -mn / np.maximum(yl - mn, 1e-6), 0))
    return np.clip(lin + (yl - lin) * np.clip(t, 0, 1), 0, 1).astype(np.float32)


# ------------------------------------------------------------------ ICC v2

def _s15(v: float) -> bytes:
    return struct.pack(">i", int(round(v * 65536)))


def _xyz_tag(xyz) -> bytes:
    return b"XYZ " + b"\0" * 4 + b"".join(_s15(v) for v in xyz)


def _curve_tag(e: str) -> bytes:
    c = SPACES[valid(e)][3]
    if c == "adobe":
        return b"curv" + b"\0" * 4 + struct.pack(">I", 1) + struct.pack(">H", 563)  # 2,19921875 en u8Fixed8
    t = decode(np.linspace(0, 1, 1024), e)
    return b"curv" + b"\0" * 4 + struct.pack(">I", len(t)) + np.round(t * 65535).astype(">u2").tobytes()


def _desc_tag(text: str) -> bytes:
    a = text.encode("ascii", "replace") + b"\0"
    return b"desc" + b"\0" * 4 + struct.pack(">I", len(a)) + a + b"\0" * 4 + b"\0" * 4 + b"\0" * 3 + b"\0" * 67


def _text_tag(text: str) -> bytes:
    return b"text" + b"\0" * 4 + text.encode("ascii", "replace") + b"\0"


@lru_cache(None)
def icc(e: str) -> bytes:
    """Perfil ICC v2 de pantalla (matriz + curva) del espacio `e`, con los colorantes adaptados a D50."""
    e = valid(e)
    nm, _p, white, _c, _o = SPACES[e]
    m50 = _adapt(WHITES[white], WHITES["D50"]) @ _to_xyz_native(e) if white != "D50" else _to_xyz_native(e)
    chad = _adapt(WHITES[white], WHITES["D50"]) if white != "D50" else np.eye(3)
    curve = _curve_tag(e)
    tags = [(b"desc", _desc_tag(f"{nm} (PhootFlow)")), (b"cprt", _text_tag("No copyright, use freely")),
            (b"wtpt", _xyz_tag(D50_XYZ)),
            (b"chad", b"sf32" + b"\0" * 4 + b"".join(_s15(v) for v in chad.flatten())),
            (b"rXYZ", _xyz_tag(m50[:, 0])), (b"gXYZ", _xyz_tag(m50[:, 1])), (b"bXYZ", _xyz_tag(m50[:, 2])),
            (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)]
    head, table, body = 128, 4 + 12 * len(tags), b""
    entries, seen = [], {}
    for sig, data in tags:
        if data in seen:  # las tres curvas comparten el mismo bloque
            entries.append((sig, *seen[data]))
            continue
        off = head + table + len(body)
        seen[data] = (off, len(data))
        entries.append((sig, off, len(data)))
        body += data + b"\0" * (-len(data) % 4)
    size = head + table + len(body)
    hdr = (struct.pack(">I", size) + b"lcms" + bytes([2, 0x10, 0, 0]) + b"mntrRGB XYZ "
           + struct.pack(">6H", 2026, 1, 1, 0, 0, 0) + b"acspMSFT" + b"\0" * 4 + b"\0" * 8 + b"\0" * 8
           + struct.pack(">I", 0) + b"".join(_s15(v) for v in D50_XYZ) + b"PhFl" + b"\0" * 44)
    assert len(hdr) == 128
    tab = struct.pack(">I", len(entries)) + b"".join(sig + struct.pack(">II", o, n) for sig, o, n in entries)
    return hdr + tab + body


# ------------------------------------------------------------------ guardar con el perfil incrustado

def save(img: np.ndarray, path: str, e: str, quality: int = 95, exif: bytes = b"") -> str:
    """Guarda `img` (0..1, ya codificada en `e`) con su ICC: .tif/.tiff en 16 bits (deflate), lo demás en JPEG.
    Escribe en `<ruta>.part` y lo cambia de nombre al acabar (un corte nunca deja un archivo a medias)."""
    import os
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    if path.lower().endswith((".tif", ".tiff")):
        write_tiff16(tmp, (np.clip(img, 0, 1) * 65535 + 0.5).astype(np.uint16), icc(e))
    else:
        from PIL import Image
        kw = {"exif": exif} if exif else {}
        import jpeg_out
        jpeg_out.save(Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)), tmp, quality=quality,
                      subsampling=0, optimize=True, icc_profile=icc(e), **kw)
    os.replace(tmp, path)
    return path


def write_tiff16(path: str, rgb16: np.ndarray, icc_bytes: bytes = b"", rows: int = 64) -> None:
    """TIFF RGB de 16 bits por canal, compresión deflate por franjas, con el ICC (etiqueta 34675)."""
    import zlib
    h, w = rgb16.shape[:2]
    data = np.ascontiguousarray(rgb16[..., :3], "<u2")
    strips = [zlib.compress(data[y:y + rows].tobytes(), 6) for y in range(0, h, rows)]
    tags_n = 12 + (1 if icc_bytes else 0)
    ifd_off = 8
    ifd_size = 2 + 12 * tags_n + 4
    extra = ifd_off + ifd_size
    bps_pos = extra                                   # BitsPerSample: 3 × SHORT
    off_pos = bps_pos + 6                             # StripOffsets: n × LONG
    cnt_pos = off_pos + 4 * len(strips)               # StripByteCounts: n × LONG
    icc_pos = cnt_pos + 4 * len(strips)
    data_pos = icc_pos + len(icc_bytes) + (len(icc_bytes) & 1)
    offs, p = [], data_pos
    for s in strips:
        offs.append(p)
        p += len(s)
    one = len(strips) == 1
    entries = [(256, 4, 1, w), (257, 4, 1, h), (258, 3, 3, bps_pos), (259, 3, 1, 8), (262, 3, 1, 2),
               (273, 4, len(strips), offs[0] if one else off_pos), (277, 3, 1, 3), (278, 4, 1, rows),
               (279, 4, len(strips), len(strips[0]) if one else cnt_pos), (284, 3, 1, 1), (296, 3, 1, 1),
               (339, 3, 1, 1)]                    # SampleFormat: entero sin signo
    if icc_bytes:
        entries.append((34675, 7, len(icc_bytes), icc_pos))
    entries.sort()
    out = bytearray(b"II*\0" + struct.pack("<I", ifd_off))
    out += struct.pack("<H", len(entries))
    for tag, typ, count, val in entries:
        if typ == 3 and count == 1:
            out += struct.pack("<HHIHH", tag, typ, count, val, 0)
        else:
            out += struct.pack("<HHII", tag, typ, count, val)
    out += struct.pack("<I", 0)
    assert len(out) == extra
    out += struct.pack("<3H", 16, 16, 16)
    out += b"".join(struct.pack("<I", o) for o in offs) + b"".join(struct.pack("<I", len(s)) for s in strips)
    out += icc_bytes + (b"\0" if len(icc_bytes) & 1 else b"")
    assert len(out) == data_pos
    with open(path, "wb") as f:
        f.write(out)
        for s in strips:
            f.write(s)
