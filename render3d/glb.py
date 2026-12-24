"""El único motor GLB (glTF 2.0 binario) de PhootFlow: `json` + `struct` + numpy, sin dependencias. Sin Qt.

- `Writer`: arma un GLB por partes (`accessor`, `image`, `sampler`…) y `bytes()` lo cierra: JSON + bloque binario, cada
  vista alineada a 4 bytes. Lo usan FASHION (`fashion_export3d`), los cargadores (`loaders`) y las escenas (`scene_glb`).
- `read(datos)`: (JSON, bloque binario) con cabecera, longitudes y vistas comprobadas; `accessor_array` = un accesor en
  numpy, con saltos (`byteStride`) y enteros normalizados. Un archivo que miente da `GlbError` (es un ValueError):
  nunca se lee fuera del bloque, no se siguen rutas externas y nada del archivo se ejecuta.
- `write(ruta, datos)`: a un `.part` y se cambia de golpe; un corte nunca deja un archivo a medias.
"""
from __future__ import annotations

import json
import os
import struct

import numpy as np
from textos import claro

MAGIC = 0x46546C67               # «glTF»
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
FLOAT, U8, U16, U32 = 5126, 5121, 5123, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
MAX_BYTES = 512 * 1024 * 1024
MAX_COUNT = 50_000_000           # elementos de un accesor: por encima, el archivo miente o no cabe en memoria
TYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


class GlbError(ValueError):
    pass


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    c = min(1.0, max(0.0, float(c)))
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgba(hexcol: str | None) -> list[float]:
    """«#RRGGBB[AA]» → [r, g, b, a] lineales (lo que pide `baseColorFactor`)."""
    s = (hexcol or "#FFFFFF").lstrip("#")
    try:
        r, g, b = (int(s[i:i + 2], 16) / 255 for i in (0, 2, 4))
        a = int(s[6:8], 16) / 255 if len(s) >= 8 else 1.0
    except ValueError:
        r = g = b = a = 1.0
    return [round(srgb_to_linear(r), 5), round(srgb_to_linear(g), 5), round(srgb_to_linear(b), 5), round(a, 5)]


def hexcolor(lin) -> str:
    """[r, g, b] lineales → «#RRGGBB»."""
    return "#" + "".join(f"{round(linear_to_srgb(c) * 255):02X}" for c in list(lin)[:3])


# ------------------------------------------------------------------ escribir
class Writer:
    """`gl` es el JSON que se va llenando (lo que sobre lo quita `bytes`); los accesores e imágenes van al binario."""

    def __init__(self, generator: str = "PhootFlow", **tables):
        self.gl: dict = {"asset": {"version": "2.0", "generator": generator}, **tables}
        self.parts: list[bytes] = []
        self.size = 0
        self.views: list[dict] = []

    def add(self, table: str, item: dict) -> int:
        t = self.gl.setdefault(table, [])
        t.append(item)
        return len(t) - 1

    def view(self, data: bytes, target: int | None = None) -> int:
        pad = (-self.size) % 4
        if pad:
            self.parts.append(b"\0" * pad)
            self.size += pad
        v = {"buffer": 0, "byteOffset": self.size, "byteLength": len(data)}
        if target:
            v["target"] = target
        self.parts.append(data)
        self.size += len(data)
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, arr: np.ndarray, kind: str, target: int, minmax: bool = False) -> int:
        comp = {np.dtype(np.float32): FLOAT, np.dtype(np.uint16): U16, np.dtype(np.uint32): U32}[arr.dtype]
        a = {"bufferView": self.view(np.ascontiguousarray(arr).tobytes(), target), "componentType": comp,
             "count": int(arr.shape[0]) if kind != "SCALAR" else int(arr.size), "type": kind}
        if minmax:
            a["min"] = [float(v) for v in arr.min(axis=0)]
            a["max"] = [float(v) for v in arr.max(axis=0)]
        return self.add("accessors", a)

    def indices(self, tri, n_vertices: int) -> int:
        """Índices en 16 bits si caben."""
        idx = np.asarray(tri).reshape(-1).astype(np.uint16 if n_vertices < 65536 else np.uint32)
        return self.accessor(idx, "SCALAR", ELEMENT_ARRAY_BUFFER)

    def image(self, data: bytes, mime: str, name: str) -> int:
        return self.add("images", {"bufferView": self.view(data), "mimeType": mime, "name": name})

    def bytes(self) -> bytes:
        gl = {k: v for k, v in self.gl.items() if v != [] or k in ("nodes", "meshes", "scenes")}
        binary = b"".join(self.parts)
        binary += b"\0" * ((-len(binary)) % 4)
        gl["buffers"] = [{"byteLength": len(binary)}]
        gl["bufferViews"] = self.views
        js = json.dumps(gl, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        js += b" " * ((-len(js)) % 4)
        total = 12 + 8 + len(js) + 8 + len(binary)
        return (struct.pack("<III", MAGIC, 2, total) + struct.pack("<II", len(js), CHUNK_JSON) + js
                + struct.pack("<II", len(binary), CHUNK_BIN) + binary)


def write(path: str, data: bytes) -> str:
    tmp = path + ".part"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return path


# ------------------------------------------------------------------ leer
def read(data: bytes, strict: bool = True) -> tuple[dict, bytes]:
    """(JSON, bloque binario). Con `strict=False` se admite lo que otros programas hacen mal sin perder nada: relleno
    al final, longitud total distinta y bloques desconocidos."""
    if len(data) < 20:
        raise GlbError("GLB demasiado corto")
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != MAGIC:
        raise GlbError("no es un glTF binario")
    if version != 2:
        raise GlbError(f"glTF {version} no admitido")
    if strict and total != len(data):
        raise GlbError("la longitud del archivo no es la que dice")
    off, gl, binary = 12, None, b""
    while off + 8 <= len(data):
        ln, kind = struct.unpack_from("<II", data, off)
        if off + 8 + ln > len(data) or (strict and ln % 4):
            raise GlbError("bloque mal formado")
        chunk = data[off + 8:off + 8 + ln]
        if gl is None:
            if kind != CHUNK_JSON:
                raise GlbError("falta el bloque JSON")
            try:
                gl = json.loads(chunk.decode("utf-8"))
            except (ValueError, RecursionError) as e:
                raise GlbError(f"JSON dañado: {claro(e)}") from None
        elif kind == CHUNK_BIN and not binary:
            binary = chunk
        elif strict:
            raise GlbError("bloque desconocido")
        off += 8 + ln + (0 if strict else (-ln) % 4)
    if not isinstance(gl, dict):
        raise GlbError("sin JSON")
    if strict:
        for i in range(len(gl.get("bufferViews", []))):
            view_bytes(gl, binary, i)
    return gl, binary


def _item(gl: dict, table: str, i) -> dict:
    t = gl.get(table)
    if not isinstance(t, list) or not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(t) \
            or not isinstance(t[i], dict):
        raise GlbError(f"{table}[{i}] no existe")
    return t[i]


def _int(d: dict, k: str, default=None) -> int:
    v = d.get(k, default)
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        raise GlbError(f"«{k}» no válido")
    return v


def _span(gl: dict, binary: bytes, i) -> tuple[int, int, dict]:
    v = _item(gl, "bufferViews", i)
    b = _int(v, "buffer", 0)
    if b != 0 or (gl.get("buffers") and "uri" in _item(gl, "buffers", 0)):
        raise GlbError("buffer externo")
    start, n = _int(v, "byteOffset", 0), _int(v, "byteLength")
    if start + n > len(binary):
        raise GlbError("una vista se sale del bloque binario")
    return start, n, v


def view_bytes(gl: dict, binary: bytes, i) -> bytes:
    start, n, _ = _span(gl, binary, i)
    return binary[start:start + n]


def accessor_array(gl: dict, binary: bytes, i, normalize: bool = True) -> np.ndarray:
    """El accesor en numpy: (n, k), o (n,) si es escalar. Los enteros `normalized` salen en 0..1 / −1..1."""
    a = _item(gl, "accessors", i)
    dt, nc = TYPES.get(a.get("componentType")), WIDTH.get(a.get("type"))
    if dt is None or nc is None:
        raise GlbError("tipo de accesor no válido")
    if "sparse" in a:
        raise GlbError("accesor disperso no admitido")
    dt, cnt = np.dtype(dt), _int(a, "count")
    if cnt > MAX_COUNT:
        raise GlbError("accesor demasiado grande")
    if "bufferView" not in a or cnt == 0:
        arr = np.zeros((cnt, nc), dt)
    else:
        start, length, v = _span(gl, binary, a["bufferView"])
        size = dt.itemsize * nc
        stride = _int(v, "byteStride", 0) or size
        off = _int(a, "byteOffset", 0)
        if stride < size or off + stride * (cnt - 1) + size > length:
            raise GlbError("un accesor se sale de su vista")
        if stride == size:
            arr = np.frombuffer(binary, dt, cnt * nc, start + off).reshape(cnt, nc)
        else:
            raw = np.frombuffer(binary, np.uint8, stride * (cnt - 1) + size, start + off)
            arr = np.lib.stride_tricks.as_strided(raw, (cnt, size), (stride, 1), writeable=False)
            arr = np.ascontiguousarray(arr).view(dt).reshape(cnt, nc)
    if normalize and a.get("normalized") and dt.kind in "iu":
        arr = np.maximum(arr.astype(np.float32) / np.iinfo(dt).max, -1.0)
    return arr if nc > 1 else arr.reshape(-1)
