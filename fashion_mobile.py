"""FASHION · prendas para el móvil (fase 6): el escritorio exporta cada prenda ya caída a un archivo ligero
`.pfgarment` que PhootFlow Pro (móvil, `../PhootFlow-Mobile`, `packages/core/src/fashion`) pinta con WebGL2, y luego
trae de vuelta lo que se cambió allí. En el móvil no hay Python: la caída, el patrón y el arte no se recalculan,
viajan hechos (docs/fashion_referencias.md §4).

Contenedor (como un GLB, sin zip para que el móvil lo lea sin librerías):

    MAGIC (b"PFGARMENT1\\n") · uint32 LE = largo de la cabecera · cabecera JSON UTF-8 · bloque binario

La cabecera dice dónde está cada cosa del bloque: `[desplazamiento, bytes]`. Por pieza: `pos` y `base` (float32 ×3,
mm, Y arriba; `pos` = con las arrugas guardadas en `wrinkles`), `wr` (float32, altura de arruga a nivel 1 sobre la
normal de `base`; con otro nivel, `base + normal·wr·wrinkle_levels[nivel]`), `levels` (solo bolsillos y etiquetas,
que siguen a su pieza: `pos` ya hecho para cada nivel), `uv` (float32 ×2, mm del patrón), `edge` (uint8 ×2: mm a la costura y al pespunte, 0..255), `ao`
(uint8 ×2: oclusión fuera/dentro) y `tri` (uint16 o uint32 ×3). Cada capa de arte va como PNG **en su propio marco**
(sin girar ni recortar a la pieza) con `box` = su caja en mm locales alrededor del centro (x a la derecha, y hacia
abajo): el móvil la coloca con x, y, w, rot igual que aquí, así que mover una capa allí es cambiar esos números.
Los ribetes van pegados a su borde: se exportan ya en su sitio (`fixed`).

Lo que el móvil cambia vuelve en `state` (colores, lavado, forro, arrugas, postura no; x/y/w/rot/visible de las
capas) y `added` (imágenes nuevas con su PNG/JPEG en el bloque). `apply_changes` lo pone en la prenda sin tocar lo
demás y dice qué cambió. Una combinación de color elegida en el móvil (`colorway`) se aplica entera aquí (también a
los colores del arte, que el móvil no puede volver a pintar).
"""
from __future__ import annotations

import io
import json
import math
import os
import struct
import tempfile

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter

import fashion_design as DZ
import fashion_doc as FD
import fashion_pattern as P
import fashion_sim as FS

MAGIC = b"PFGARMENT1\n"
FORMAT = "phootflow-garment"
VERSION = 1
EXT = ".pfgarment"
ART_PPM = 3.0            # px por mm del arte (≈76 ppp: nítido en un móvil, ligero)
ART_MAX_PX = 2048
EDGE_MAX_MM = 63.75      # edge en uint8 a 0,25 mm
STATE_KEYS = ("color", "pieces", "wash", "lining", "wrinkles", "layers")


# ------------------------------------------------------------------ contenedor

class _Blob:
    def __init__(self):
        self.buf = io.BytesIO()

    def add(self, data: bytes) -> list:
        while self.buf.tell() % 4:          # alineado a 4 para que el móvil cree Float32Array sin copiar
            self.buf.write(b"\0")
        off = self.buf.tell()
        self.buf.write(data)
        return [off, len(data)]


def pack(header: dict, blob: bytes) -> bytes:
    h = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    h += b" " * (-(len(MAGIC) + 4 + len(h)) % 4)      # el bloque empieza alineado a 4
    return MAGIC + struct.pack("<I", len(h)) + h + blob


def unpack(data: bytes) -> tuple[dict, bytes]:
    if not data.startswith(MAGIC) or len(data) < len(MAGIC) + 4:
        raise ValueError("No es una prenda de PhootFlow (.pfgarment).")
    n = struct.unpack_from("<I", data, len(MAGIC))[0]
    start = len(MAGIC) + 4
    if start + n > len(data):
        raise ValueError("El archivo de la prenda está cortado.")
    header = json.loads(data[start:start + n].decode("utf-8"))
    if header.get("format") != FORMAT:
        raise ValueError("No es una prenda de PhootFlow (.pfgarment).")
    if int(header.get("version", 0)) > VERSION:
        raise ValueError("Esta prenda viene de una versión más nueva de PhootFlow. Actualiza para abrirla.")
    return header, data[start + n:]


def chunk(blob: bytes, ref) -> bytes:
    off, n = int(ref[0]), int(ref[1])
    if off < 0 or n < 0 or off + n > len(blob):
        raise ValueError("Referencia fuera del archivo de la prenda.")
    return blob[off:off + n]


# ------------------------------------------------------------------ arte

def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def _render(layer: dict, piece: dict, box: tuple, ppm: float) -> QImage:
    """La capa pintada sola en `box` (mm del patrón: x0, y0, x1, y1) a `ppm`, sin recortar a la pieza."""
    x0, y0, x1, y1 = box
    ppm = min(ppm, ART_MAX_PX / max(x1 - x0, y1 - y0, 1e-3))
    W, H = max(1, int(math.ceil((x1 - x0) * ppm))), max(1, int(math.ceil((y1 - y0) * ppm)))
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    D = np.array([[ppm, 0, -x0 * ppm], [0, -ppm, y1 * ppm], [0, 0, 1.0]])
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    DZ.paint_layers(p, [dict(layer, opacity=1.0, visible=True)], D, ppm, piece=piece)
    p.end()
    return img


def bake_layer(layer: dict, piece: dict, ppm: float = ART_PPM) -> tuple[bytes, dict]:
    """PNG de la capa y cómo colocarla. Las que se mueven, en su marco (sin giro, centro en 0); los ribetes, en su
    sitio de la pieza."""
    if not DZ.movable(layer) or layer["type"] == "trim":
        c = DZ.corners(layer, piece)
        x0, y0 = c.min(axis=0) - 1
        x1, y1 = c.max(axis=0) + 1
        return _png(_render(layer, piece, (x0, y0, x1, y1), ppm)), {"fixed": True, "rect": [x0, y0, x1, y1]}
    flat = dict(layer, x=0.0, y=0.0, rot=0.0)
    c = DZ.corners(flat, piece)
    x0, y0 = c.min(axis=0)
    x1, y1 = c.max(axis=0)
    pad = 1.0 if layer["type"] == "text" else 0.0                 # el contorno del texto sale un poco
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    img = _render(flat, piece, (x0, y0, x1, y1), ppm)
    # en mm locales (y hacia abajo, como la imagen): la fila 0 del PNG es y1 del patrón
    return _png(img), {"fixed": False, "box": [x0, -y1, x1, -y0]}


# ------------------------------------------------------------------ exportar

def state_of(g: dict) -> dict:
    vw = g.get("view") or {}
    return {"color": g["material"].get("color"),
            "pieces": {pid: v["color"] for pid, v in (g.get("pieces") or {}).items() if v.get("color")},
            "wash": dict(g.get("wash") or {"id": "none", "amount": 0.6}),
            "lining": g.get("lining"),
            "wrinkles": vw.get("wrinkles", FS.WRINKLE_DEFAULT),
            "layers": {L["id"]: {"x": L["x"], "y": L["y"], "w": L["w"], "rot": L.get("rot", 0.0),
                                 "visible": bool(L.get("visible", True))} for L in DZ.layers(g)}}


def export_garment(doc: dict, g: dict, defn: dict, mesh: dict | None = None, cache_dir: str | None = None) -> bytes:
    """El archivo `.pfgarment` de la prenda (bytes). `mesh` = la ya caída que tiene la vista; si no, se calcula
    (de la caché si existe)."""
    vw = g.get("view") or {}
    level = vw.get("wrinkles", FS.WRINKLE_DEFAULT)
    if mesh is None:
        mesh = FS.drape(defn, g["size"], cache_dir=cache_dir, pose=vw.get("pose", FS.POSE_DEFAULT),
                        wrinkles_level=level)
    looks = FD.looks(g, defn, mesh)
    # bolsillos y etiquetas van pegados a su pieza (fashion_sim._place_patches): su sitio con cada nivel de arrugas
    patch_pos = {}
    if any(pc.get("draft") == "patch" for pc in mesh["pieces"].values()):
        cur = mesh.get("wrinkles", level)
        for lv in FS.WRINKLE:
            FS.apply_wrinkles(mesh, lv)
            for pid, pc in mesh["pieces"].items():
                if pc.get("draft") == "patch":
                    patch_pos.setdefault(pid, {})[lv] = pc["pos"].astype(np.float32).copy()
        FS.apply_wrinkles(mesh, cur)
    blob = _Blob()
    pieces = []
    shaped = {p["id"]: p for p in FD.garment_pieces(g, defn, [pc["piece"] for pc in mesh["pieces"].values()
                                                               if pc.get("piece")])}
    for pid, pc in mesh["pieces"].items():
        n = len(pc["pos"])
        base = pc.get("base", pc["pos"])
        wr = pc.get("wr")
        wr = np.zeros(n) if wr is None or pc.get("draft") == "patch" else wr
        edge = pc.get("edge_d")
        edge = np.full((n, 2), 255, np.uint8) if edge is None else \
            np.clip(np.round(np.asarray(edge) * 4), 0, 255).astype(np.uint8)
        ao = pc.get("ao")
        ao = np.full((n, 2), 255, np.uint8) if ao is None else \
            np.clip(np.round(np.asarray(ao) * 255), 0, 255).astype(np.uint8)
        tri = np.asarray(pc["tri"])
        idx = tri.astype(np.uint16 if n < 65536 else np.uint32)
        lk = looks[pid]
        piece = pc.get("piece") or {}
        pieces.append({
            "id": pid, "name": pc.get("name", pid), "role": pc.get("role"), "draft": pc.get("draft"),
            "inside": bool(pc.get("inside")),
            "outline": np.round(np.asarray(P.outline(shaped[pid]) if pid in shaped and shaped[pid] is not pc.get("piece")
                                           else pc["outline"], float), 2).tolist(),
            "look": {"color": lk["color"], "material": lk.get("material"), "visual": lk.get("visual", {})},
            "count": n, "tris": len(tri), "index": "u16" if idx.dtype == np.uint16 else "u32",
            "pos": blob.add(np.ascontiguousarray(pc["pos"], np.float32).tobytes()),
            "base": blob.add(np.ascontiguousarray(base, np.float32).tobytes()),
            "wr": blob.add(np.ascontiguousarray(wr, np.float32).tobytes()),
            "uv": blob.add(np.ascontiguousarray(pc["uv"], np.float32).tobytes()),
            "edge": blob.add(np.ascontiguousarray(edge).tobytes()),
            "ao": blob.add(np.ascontiguousarray(ao).tobytes()),
            "tri": blob.add(np.ascontiguousarray(idx).tobytes()),
            "levels": {lv: blob.add(a.tobytes()) for lv, a in patch_pos.get(pid, {}).items()},
            "has_piece": bool(piece)})
    by_id = {pid: shaped.get(pid) or pc.get("piece") for pid, pc in mesh["pieces"].items()}
    layers = []
    for L in DZ.layers(g):
        piece = by_id.get(L["piece"])
        if not piece:
            continue
        png, place = bake_layer(L, piece)
        layers.append(dict(place, id=L["id"], piece=L["piece"], name=L.get("name", ""), type=L["type"],
                           x=L["x"], y=L["y"], w=L["w"], h=DZ.height_mm(L) if L["type"] != "trim" else 0.0,
                           rot=L.get("rot", 0.0), flip=bool(L.get("flip_h")), opacity=float(L.get("opacity", 1.0)),
                           visible=bool(L.get("visible", True)), png=blob.add(png)))
    lo, hi = mesh["bbox"]
    header = {
        "format": FORMAT, "version": VERSION,
        "project": {"id": doc.get("id"), "name": doc.get("name", "")},
        "garment": {"id": g["id"], "name": g["name"], "model": g["garment"], "size": g["size"],
                    "material": g["material"].get("id"), "pose": vw.get("pose", FS.POSE_DEFAULT)},
        "bbox": [np.round(lo, 2).tolist(), np.round(hi, 2).tolist()],
        "wrinkle_levels": dict(FS.WRINKLE), "washes": [[w[0], w[1]] for w in FD.WASHES],
        "pieces": pieces, "layers": layers,
        "colorways": [{"id": c["id"], "name": c["name"], "swatches": FD.colorway_swatches(c, g=g),
                       "data": {k: c["data"].get(k) for k in ("base", "pieces", "lining")}}
                      for c in g.get("colorways", [])],
        "state": state_of(g),
        "added": [], "colorway": None,
    }
    return pack(header, blob.buf.getvalue())


def export_file(path: str, doc: dict, g: dict, defn: dict, mesh: dict | None = None,
                cache_dir: str | None = None) -> str:
    data = export_garment(doc, g, defn, mesh, cache_dir)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------ traer cambios del móvil

def _hex(c) -> str | None:
    return c.upper() if isinstance(c, str) and len(c) == 7 and c.startswith("#") else None


def find_garment(doc: dict, header: dict) -> dict | None:
    gid = (header.get("garment") or {}).get("id")
    return next((g for g in doc.get("garments", []) if g["id"] == gid), None)


def apply_changes(cfg_dir: str, doc: dict, data: bytes) -> tuple[dict, list[str]]:
    """Pone en la prenda del proyecto lo que se cambió en el móvil. Devuelve (prenda, qué cambió en texto).
    No borra nada: una capa que ya no está en el proyecto se ignora; las imágenes nuevas se copian a los recursos."""
    header, blob = unpack(data)
    g = find_garment(doc, header)
    if g is None:
        raise ValueError("Esta prenda no es de este proyecto (o se eliminó). Abre el proyecto del que salió.")
    st = header.get("state") or {}
    before = state_of(g)
    done = []
    cw = header.get("colorway")
    if cw and FD.apply_colorway(g, cw):
        name = next((c["name"] for c in g.get("colorways", []) if c["id"] == cw), cw)
        done.append(f"Combinación «{name}»")
    if _hex(st.get("color")) and _hex(st["color"]) != before["color"]:
        FD.set_color(g, _hex(st["color"]))
        done.append("Color de la prenda")
    pcs = st.get("pieces") if isinstance(st.get("pieces"), dict) else None
    if pcs is not None and {k: _hex(v) for k, v in pcs.items()} != before["pieces"]:
        for pid, v in (g.get("pieces") or {}).items():
            if pid not in pcs:
                v.pop("color", None)
        for pid, c in pcs.items():
            if _hex(c):
                FD.set_color(g, _hex(c), pid)
        done.append("Colores por pieza")
    w = st.get("wash")
    if isinstance(w, dict) and w.get("id") in FD.WASH_ID and w != before["wash"]:
        FD.set_wash(g, w["id"], w.get("amount"))
        done.append("Lavado")
    if "lining" in st and st["lining"] != before["lining"] and (st["lining"] is None or _hex(st["lining"])):
        FD.set_lining(g, _hex(st["lining"]))
        done.append("Forro")
    if st.get("wrinkles") in FS.WRINKLE and st["wrinkles"] != before["wrinkles"]:
        FD.set_view(g, wrinkles=st["wrinkles"])
        done.append("Arrugas")
    moved = 0
    by_id = {L["id"]: L for L in DZ.layers(g)}
    for lid, v in (st.get("layers") or {}).items():
        L = by_id.get(lid)
        if L is None or not isinstance(v, dict):
            continue
        ch = False
        if DZ.movable(L):
            for k in ("x", "y", "rot"):
                if isinstance(v.get(k), (int, float)) and abs(float(v[k]) - float(L.get(k, 0.0))) > 1e-3:
                    L[k] = float(v[k])
                    ch = True
            if isinstance(v.get("w"), (int, float)) and v["w"] > 0 and abs(float(v["w"]) - L["w"]) > 1e-3:
                DZ.set_width(L, float(v["w"]))
                ch = True
        if isinstance(v.get("visible"), bool) and v["visible"] != bool(L.get("visible", True)):
            L["visible"] = v["visible"]
            ch = True
        moved += ch
    if moved:
        done.append(f"{moved} capa{'s' if moved > 1 else ''} de arte")
    added = 0
    for a in header.get("added") or []:
        try:
            raw = chunk(blob, a["img"])
        except (KeyError, ValueError, TypeError):
            continue
        ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else None
        if ext is None or not isinstance(a.get("piece"), str):
            continue
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
            f.write(raw)
            tmp = f.name
        try:
            fields = DZ.import_asset(cfg_dir, tmp)
        finally:
            os.unlink(tmp)
        fields["orig"] = ""                                         # no hay original en este equipo
        L = DZ.new_layer("image", a["piece"], name=str(a.get("name") or "Imagen del móvil")[:80], **fields)
        for k in ("x", "y", "rot"):
            if isinstance(a.get(k), (int, float)):
                L[k] = float(a[k])
        if isinstance(a.get("w"), (int, float)) and a["w"] > 0:
            L["w"] = float(a["w"])
        DZ.add_layer(g, L)
        added += 1
    if added:
        done.append(f"{added} imagen{'es' if added > 1 else ''} nueva{'s' if added > 1 else ''}")
    return g, done
