"""FASHION: la prenda en 3D fuera de PhootFlow (fase 4 de docs/fashion_arquitectura.md), sin ventanas.

- **GLB** (glTF 2.0 binario) para tiendas en línea y realidad aumentada: la prenda **ya caída** (la malla que tiene el
  visor), una malla por pieza con posiciones en metros (Y arriba, como glTF), normales, UV y su material: color
  (`baseColorFactor`, en lineal) o, si la pieza lleva arte, una textura PNG con el color de la pieza y el arte encima,
  pintada a `ppm` px por mm sobre el rectángulo de la pieza (`fashion_design.piece_rect`, el mismo del visor). Tela
  mate (rugosidad alta, sin metal) y de dos caras. Escritor propio en numpy: JSON + bloque binario alineado a 4.
  `read_glb` es el lector mínimo (pruebas, y para comprobar un archivo).
- **Vídeo girando** (MP4 mp4v de OpenCV, como `export_video` de Graphics): una vuelta completa con
  `fashion_gl.OffscreenRenderer`, la cámara alrededor de la prenda.

Lo que no va al GLB: arrugas de detalle del sombreador, el punto de la tela, el lavado y la forma recortada de la
etiqueta (son del visor); la geometría y el arte, sí.
"""
from __future__ import annotations

import json
import math
import os
import struct

import numpy as np

GLB_MAGIC = 0x46546C67           # «glTF»
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
GLB_PPM = 4.0                    # px por mm de las texturas (≈100 ppp: de sobra para verla en una pantalla)
MAX_TEX = 4096                   # lado máximo de una textura (lo que admite cualquier visor)
MM = 0.001                       # glTF va en metros

FLOAT, U16, U32 = 5126, 5123, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


# ------------------------------------------------------------------ utilidades

def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _rgba(hexcol: str | None) -> list[float]:
    """«#RRGGBB[AA]» → [r, g, b, a] lineales (lo que pide `baseColorFactor`)."""
    s = (hexcol or "#FFFFFF").lstrip("#")
    try:
        r, g, b = (int(s[i:i + 2], 16) / 255 for i in (0, 2, 4))
        a = int(s[6:8], 16) / 255 if len(s) >= 8 else 1.0
    except ValueError:
        r = g = b = a = 1.0
    return [round(_srgb_to_linear(r), 5), round(_srgb_to_linear(g), 5), round(_srgb_to_linear(b), 5), round(a, 5)]


def _normals(pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Normales por vértice ponderadas por área (con el sentido de los triángulos)."""
    n = np.zeros_like(pos)
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    f = np.cross(b - a, c - a)
    for k in range(3):
        np.add.at(n, tri[:, k], f)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), [0.0, 0.0, 1.0])
    return n.astype(np.float32)


class _Bin:
    """Bloque binario del GLB: cada vista empieza alineada a 4 bytes."""

    def __init__(self):
        self.parts: list[bytes] = []
        self.size = 0
        self.views: list[dict] = []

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

    def bytes(self) -> bytes:
        out = b"".join(self.parts)
        return out + b"\0" * ((-len(out)) % 4)


def _png(img) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


def piece_texture(color: str | None, art: tuple | None, rect: tuple, ppm: float):
    """QImage RGBA del rectángulo `rect` (mm) de la pieza: su color y, encima, el arte (`art` = (QImage, rect) de
    `fashion_design.render_piece`). Fila 0 = arriba del patrón (y1), como en el visor."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    x0, y0, x1, y1 = rect
    k = min(ppm, MAX_TEX / max(x1 - x0, y1 - y0, 1e-6))
    W, H = max(4, int(math.ceil((x1 - x0) * k))), max(4, int(math.ceil((y1 - y0) * k)))
    img = QImage(W, H, QImage.Format_RGBA8888)
    img.fill(QColor(color or "#FFFFFF"))
    if art:
        a_img, (ax0, ay0, ax1, ay1) = art
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF((ax0 - x0) * W / (x1 - x0), (y1 - ay1) * H / (y1 - y0),
                           (ax1 - ax0) * W / (x1 - x0), (ay1 - ay0) * H / (y1 - y0)), a_img)
        p.end()
    return img


# ------------------------------------------------------------------ GLB

def glb_bytes(g: dict, defn: dict, mesh: dict, pieces: list | None = None, ppm: float = GLB_PPM,
              name: str | None = None) -> bytes:
    """El GLB de la prenda `g` con su malla `mesh` (la ya caída del visor). `pieces` = las piezas de la prenda (con
    su forma: `FashionView.pieces_of`); sin ellas, las de la malla."""
    import fashion_design as DZ
    import fashion_doc as FD
    looks = FD.looks(g, defn, mesh)
    by_id = {p["id"]: p for p in (pieces or [pc["piece"] for pc in mesh["pieces"].values() if pc.get("piece")])}
    art = DZ.art_textures(g, list(by_id.values()), ppm) if by_id else {}
    b = _Bin()
    gl = {"asset": {"version": "2.0", "generator": "PhootFlow Fashion"},
          "scene": 0, "scenes": [{"name": name or g.get("name", "Prenda"), "nodes": []}],
          "nodes": [], "meshes": [], "materials": [], "accessors": [], "textures": [], "images": [], "samplers": []}

    def accessor(arr: np.ndarray, kind: str, target: int, minmax: bool = False) -> int:
        comp = {np.dtype(np.float32): FLOAT, np.dtype(np.uint16): U16, np.dtype(np.uint32): U32}[arr.dtype]
        a = {"bufferView": b.view(np.ascontiguousarray(arr).tobytes(), target), "componentType": comp,
             "count": int(arr.shape[0]) if kind != "SCALAR" else int(arr.size), "type": kind}
        if minmax:
            a["min"] = [float(v) for v in arr.min(axis=0)]
            a["max"] = [float(v) for v in arr.max(axis=0)]
        gl["accessors"].append(a)
        return len(gl["accessors"]) - 1

    for pid, pc in mesh["pieces"].items():
        pos = np.asarray(pc["pos"], np.float64)
        tri = np.asarray(pc["tri"], np.int64)
        if not len(pos) or not len(tri):
            continue
        uv = np.asarray(pc["uv"], np.float64)
        lk = looks.get(pid) or {}
        mat = {"name": pc.get("name", pid), "doubleSided": True,
               "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.92}}
        prim: dict = {"mode": 4}
        piece = by_id.get(pid) or pc.get("piece")
        tex = art.get(pid)
        if tex and piece:
            rect = DZ.piece_rect(piece)
            x0, y0, x1, y1 = rect
            img = piece_texture(lk.get("color"), tex, rect, ppm)
            gl["images"].append({"bufferView": b.view(_png(img)), "mimeType": "image/png",
                                 "name": f"{pid}.png"})
            if not gl["samplers"]:
                gl["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
            gl["textures"].append({"sampler": 0, "source": len(gl["images"]) - 1})
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": len(gl["textures"]) - 1}
            st = np.stack([(uv[:, 0] - x0) / max(x1 - x0, 1e-9), (y1 - uv[:, 1]) / max(y1 - y0, 1e-9)], axis=1)
            prim.setdefault("attributes", {})["TEXCOORD_0"] = accessor(st.astype(np.float32), "VEC2", ARRAY_BUFFER)
        else:
            mat["pbrMetallicRoughness"]["baseColorFactor"] = _rgba(lk.get("color"))
        gl["materials"].append(mat)
        p32 = (pos * MM).astype(np.float32)
        nrm = pc.get("nrm")
        nrm = _normals(p32, tri) if nrm is None or len(nrm) != len(pos) else \
            (np.asarray(nrm, np.float64) / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)) \
            .astype(np.float32)
        attrs = prim.setdefault("attributes", {})
        attrs["POSITION"] = accessor(p32, "VEC3", ARRAY_BUFFER, minmax=True)
        attrs["NORMAL"] = accessor(nrm, "VEC3", ARRAY_BUFFER)
        idx = tri.reshape(-1).astype(np.uint16 if len(pos) < 65536 else np.uint32)
        prim["indices"] = accessor(idx, "SCALAR", ELEMENT_ARRAY_BUFFER)
        prim["material"] = len(gl["materials"]) - 1
        gl["meshes"].append({"name": pc.get("name", pid), "primitives": [prim]})
        gl["nodes"].append({"name": pc.get("name", pid), "mesh": len(gl["meshes"]) - 1})
        gl["scenes"][0]["nodes"].append(len(gl["nodes"]) - 1)
    if not gl["meshes"]:
        raise ValueError("La prenda no tiene malla")
    for k in ("textures", "images", "samplers"):
        if not gl[k]:
            del gl[k]
    binary = b.bytes()
    gl["buffers"] = [{"byteLength": len(binary)}]
    gl["bufferViews"] = b.views
    js = json.dumps(gl, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)
    return (struct.pack("<III", GLB_MAGIC, 2, total) + struct.pack("<II", len(js), CHUNK_JSON) + js
            + struct.pack("<II", len(binary), CHUNK_BIN) + binary)


def export_glb(path: str, g: dict, defn: dict, mesh: dict, pieces: list | None = None, ppm: float = GLB_PPM) -> str:
    data = glb_bytes(g, defn, mesh, pieces, ppm)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def read_glb(data: bytes) -> tuple[dict, bytes]:
    """Lector mínimo: (JSON, bloque binario). Comprueba cabecera, longitudes y que cada vista y accesor cabe."""
    if len(data) < 20:
        raise ValueError("GLB demasiado corto")
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC or version != 2 or total != len(data):
        raise ValueError("No es un GLB 2.0")
    ln, kind = struct.unpack_from("<II", data, 12)
    if kind != CHUNK_JSON or ln % 4:
        raise ValueError("Falta el bloque JSON")
    gl = json.loads(data[20:20 + ln].decode("utf-8"))
    off = 20 + ln
    binary = b""
    if off < len(data):
        bl, bk = struct.unpack_from("<II", data, off)
        if bk != CHUNK_BIN or bl % 4 or off + 8 + bl != len(data):
            raise ValueError("Bloque binario mal formado")
        binary = data[off + 8:off + 8 + bl]
    for v in gl.get("bufferViews", []):
        if v.get("byteOffset", 0) + v["byteLength"] > len(binary):
            raise ValueError("Una vista se sale del bloque binario")
    return gl, binary


def accessor_array(gl: dict, binary: bytes, i: int) -> np.ndarray:
    a = gl["accessors"][i]
    v = gl["bufferViews"][a["bufferView"]]
    dt = {FLOAT: np.float32, U16: np.uint16, U32: np.uint32}[a["componentType"]]
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    need = a["count"] * n * np.dtype(dt).itemsize
    if start + need > v.get("byteOffset", 0) + v["byteLength"]:
        raise ValueError("Un accesor se sale de su vista")
    arr = np.frombuffer(binary, dt, a["count"] * n, start)
    return arr.reshape(-1, n) if n > 1 else arr


# ------------------------------------------------------------------ vídeo girando

TURN_SECONDS = 6.0
TURN_FPS = 30
TURN_SIZE = (1080, 1350)          # 4:5, lo de las redes y las tiendas
TURN_PITCH = 6.0


def turntable_frames(off, g: dict, defn: dict, mesh: dict, pieces: list, size=TURN_SIZE, frames: int = 180,
                     opts: dict | None = None, mannequin: dict | None = None, pitch: float = TURN_PITCH):
    """QImage de cada paso de una vuelta completa (la cámara alrededor de la prenda, de frente a frente)."""
    from PySide6.QtCore import QSize
    import fashion_doc as FD
    import fashion_gl as FGL
    import fashion_shots as SH
    qs = QSize(int(size[0]) // 2 * 2, int(size[1]) // 2 * 2)
    art = SH.art_for(g, pieces, SH.art_ppm(mesh, qs.height()))
    looks = FD.looks(g, defn, mesh)
    lo, hi = mesh["bbox"]
    for k in range(frames):
        cam = FGL.Camera()
        cam.yaw, cam.pitch = 360.0 * k / frames, pitch
        cam.fit((lo, hi))
        cam.dist *= max(1.0, qs.height() / max(qs.width(), 1) * 0.8)
        yield off.render(mesh, looks, mannequin, "front", qs, dict(opts or {}), cam=cam, samples=4, art=art)


def export_turntable(path: str, off, g: dict, defn: dict, mesh: dict, pieces: list, seconds: float = TURN_SECONDS,
                     fps: int = TURN_FPS, size=TURN_SIZE, opts: dict | None = None, mannequin: dict | None = None,
                     progress=None, cancelled=None) -> str:
    """MP4 (mp4v) de una vuelta completa. `progress(hecho, total)`; `cancelled()` True = parar (no queda archivo)."""
    import cv2
    import export_formats as EF
    W, H = int(size[0]) // 2 * 2, int(size[1]) // 2 * 2
    total = max(2, int(round(seconds * fps)))
    tmp = path + ".part.mp4"
    wr = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    if not wr.isOpened():
        raise RuntimeError("Este equipo no puede escribir vídeo MP4")
    ok = False
    try:
        for k, img in enumerate(turntable_frames(off, g, defn, mesh, pieces, (W, H), total, opts, mannequin)):
            if cancelled and cancelled():
                return ""
            a = EF.qimage_to_array(img)[..., :3]
            wr.write(cv2.cvtColor(np.ascontiguousarray(a), cv2.COLOR_RGB2BGR))
            if progress:
                progress(k + 1, total)
        ok = True
    finally:
        wr.release()
        if not ok and os.path.exists(tmp):
            os.remove(tmp)
    os.replace(tmp, path)
    return path
