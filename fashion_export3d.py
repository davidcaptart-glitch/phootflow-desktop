"""FASHION: la prenda en 3D fuera de PhootFlow (fase 4 de docs/fashion_arquitectura.md), sin ventanas.

- **GLB** (glTF 2.0 binario) para tiendas en línea y realidad aumentada: la prenda **ya caída** (la malla que tiene el
  visor), una malla por pieza con posiciones en metros (Y arriba, como glTF), normales, UV y su material: color
  (`baseColorFactor`, en lineal) o, si la pieza lleva arte, una textura PNG con el color de la pieza y el arte encima,
  pintada a `ppm` px por mm sobre el rectángulo de la pieza (`fashion_design.piece_rect`, el mismo del visor). Tela
  mate (rugosidad alta, sin metal) y de dos caras. El contenedor lo escribe y lo lee el motor común `render3d.glb`
  (`read_glb` y `accessor_array` son los suyos).
- **Vídeo girando** (MP4 mp4v de OpenCV, como `export_video` de Graphics): una vuelta completa con
  `fashion_gl.OffscreenRenderer`, la cámara alrededor de la prenda.

Lo que no va al GLB: arrugas de detalle del sombreador, el punto de la tela, el lavado y la forma recortada de la
etiqueta (son del visor); la geometría y el arte, sí.
"""
from __future__ import annotations

import math
import os

import numpy as np

from render3d import glb as GLB
from render3d.glb import accessor_array  # noqa: F401  (lo usan las pruebas y quien compruebe un archivo)

GLB_PPM = 4.0                    # px por mm de las texturas (≈100 ppp: de sobra para verla en una pantalla)
MAX_TEX = 4096                   # lado máximo de una textura (lo que admite cualquier visor)
MM = 0.001                       # glTF va en metros

read_glb = GLB.read
_srgb_to_linear, _rgba = GLB.srgb_to_linear, GLB.rgba


# ------------------------------------------------------------------ utilidades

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
    b = GLB.Writer("PhootFlow Fashion", scene=0, scenes=[{"name": name or g.get("name", "Prenda"), "nodes": []}],
                   nodes=[], meshes=[], materials=[], accessors=[], textures=[], images=[], samplers=[])
    gl, accessor = b.gl, b.accessor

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
            b.image(_png(img), "image/png", f"{pid}.png")
            if not gl["samplers"]:
                gl["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
            gl["textures"].append({"sampler": 0, "source": len(gl["images"]) - 1})
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": len(gl["textures"]) - 1}
            st = np.stack([(uv[:, 0] - x0) / max(x1 - x0, 1e-9), (y1 - uv[:, 1]) / max(y1 - y0, 1e-9)], axis=1)
            prim.setdefault("attributes", {})["TEXCOORD_0"] = accessor(st.astype(np.float32), "VEC2", GLB.ARRAY_BUFFER)
        else:
            mat["pbrMetallicRoughness"]["baseColorFactor"] = _rgba(lk.get("color"))
        gl["materials"].append(mat)
        p32 = (pos * MM).astype(np.float32)
        nrm = pc.get("nrm")
        nrm = _normals(p32, tri) if nrm is None or len(nrm) != len(pos) else \
            (np.asarray(nrm, np.float64) / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)) \
            .astype(np.float32)
        attrs = prim.setdefault("attributes", {})
        attrs["POSITION"] = accessor(p32, "VEC3", GLB.ARRAY_BUFFER, minmax=True)
        attrs["NORMAL"] = accessor(nrm, "VEC3", GLB.ARRAY_BUFFER)
        prim["indices"] = b.indices(tri, len(pos))
        prim["material"] = len(gl["materials"]) - 1
        gl["meshes"].append({"name": pc.get("name", pid), "primitives": [prim]})
        gl["nodes"].append({"name": pc.get("name", pid), "mesh": len(gl["meshes"]) - 1})
        gl["scenes"][0]["nodes"].append(len(gl["nodes"]) - 1)
    if not gl["meshes"]:
        raise ValueError("La prenda no tiene malla")
    return b.bytes()


def export_glb(path: str, g: dict, defn: dict, mesh: dict, pieces: list | None = None, ppm: float = GLB_PPM) -> str:
    return GLB.write(path, glb_bytes(g, defn, mesh, pieces, ppm))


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
