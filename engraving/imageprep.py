"""Foto → grabado en ENGRAVING STUDIO (sin Qt): los ajustes de tramado de cada imagen del diseño.

Las fotos siguen en el diseño de Vector tal cual (la copia de `recursos/`, nunca el original del usuario); lo que
se guarda en el trabajo es **cómo tramarlas**, por id de nodo de Vector:

    doc["images"] = [{"node": id del nodo image, "name": nombre, "prep": dither.clean(...)}]

El tramado se calcula al pedirlo (vista previa, PNG o al exportar el SVG) a partir de la imagen y su **tamaño real
en la pieza** (la caja del nodo por su matriz en el mundo), con el motor común `dither`. Una entrada cuyo nodo ya
no está en el diseño se conserva (deshacer en Vector la recupera) pero no se usa.
"""
from __future__ import annotations

import copy
import math
import os
import shutil
import tempfile

import dither as DT
from engraving import model as EM
from engraving import products as PR

PREVIEW_PX = 1_600_000


def image_nodes(vd: dict) -> list[dict]:
    """Las imágenes del diseño (sin la guía de la pieza), en orden de pintado, con su tamaño real en mm.
    → [{"id", "name", "href", "size_mm", "rotated", "flipped", "exists"}]"""
    import vector_geom as VG
    import vector_model as VM
    out = []
    for lay in vd["root"].get("children", []):
        if PR.is_guide(lay):
            continue
        for n, _, _ in VM.walk(lay):
            if n.get("type") != "image":
                continue
            a, b, c, d, _, _ = VG.world_matrix(vd, n["id"])
            sx, sy = math.hypot(a, b), math.hypot(c, d)
            href = n.get("href", "")
            out.append({"id": n["id"], "name": n.get("name") or os.path.basename(href) or "Imagen", "href": href,
                        "size_mm": (n["w"] * sx / EM.MM_PX, n["h"] * sy / EM.MM_PX),
                        "rotated": abs(b) > 1e-6 or abs(c) > 1e-6, "flipped": a * d - b * c < 0,
                        "exists": href.startswith("data:") or os.path.isfile(href)})
    return out


def entry(doc: dict, node_id: str) -> dict | None:
    return next((e for e in doc["images"] if e.get("node") == node_id), None)


def prep_of(doc: dict, node_id: str) -> dict:
    """Ajustes de la imagen (los de por defecto si aún no tiene)."""
    e = entry(doc, node_id)
    return DT.clean(e.get("prep") if e else DT.DEFAULTS)


def set_prep(doc: dict, node_id: str, prep: dict, name: str = "") -> dict:
    e = entry(doc, node_id)
    if e is None:
        e = {"node": node_id, "name": name or "Imagen"}
        doc["images"].append(e)
    elif name:
        e["name"] = name
    e["prep"] = DT.clean(prep)
    return e


def forget(doc: dict, node_id: str) -> bool:
    """Quita los ajustes de una imagen: vuelve a exportarse sin tramar."""
    n = len(doc["images"])
    doc["images"] = [e for e in doc["images"] if e.get("node") != node_id]
    return len(doc["images"]) != n


def _source(node: dict):
    href = node["href"]
    if href.startswith("data:"):
        import base64
        import io
        from PIL import Image
        import numpy as np
        raw = base64.b64decode(href.split(",", 1)[1])
        with Image.open(io.BytesIO(raw)) as im:
            return np.asarray(im.convert("RGBA")).copy()
    if not os.path.isfile(href):
        raise ValueError(f"No se encuentra la imagen: {href}")
    return DT.load(href)


def render(doc: dict, node: dict, prep: dict | None = None, max_px: int | None = None, src=None) -> DT.Result:
    """Tramado de una imagen del diseño (`node` de `image_nodes`) a su tamaño real."""
    return DT.process(_source(node) if src is None else src, prep if prep is not None else prep_of(doc, node["id"]),
                      node["size_mm"], max_px=max_px)


def export_png(doc: dict, node: dict, path: str) -> DT.Result:
    res = render(doc, node)
    DT.save_png(res, path)
    return res


def configured(doc: dict, vd: dict) -> list[dict]:
    """Imágenes del diseño que tienen ajustes de tramado."""
    ids = {e.get("node") for e in doc["images"]}
    return [n for n in image_nodes(vd) if n["id"] in ids]


def processed_design(doc: dict, vd: dict, folder: str) -> tuple[dict, list[dict]]:
    """Copia del diseño con cada imagen configurada sustituida por su tramado (PNG en `folder`).
    → (diseño, [{"name", "px", "dpi", "coverage"}])."""
    import vector_model as VM
    out = copy.deepcopy(vd)
    done = []
    for node in configured(doc, vd):
        res = render(doc, node)
        p = os.path.join(folder, f"{node['id']}.png")
        DT.save_png(res, p)
        n, _, _ = VM.find(out, node["id"])
        n["href"] = p
        done.append({"name": node["name"], "px": list(res.px), "dpi": round(res.dpi, 2),
                     "coverage": round(res.coverage, 4)})
    return out, done


def export_svg_processed(doc: dict, vd: dict, path: str, outline_text: bool) -> list[dict]:
    """Escribe el SVG (sin guía, en mm) con las imágenes ya tramadas e incrustadas."""
    import vector_svg as VS
    tmp = tempfile.mkdtemp(prefix="pfengrave_")
    try:
        out, done = processed_design(doc, vd, tmp)
        VS.export_svg(out, path, 0, embed_images=True, background=False, outline_text=outline_text, units="mm")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return done


def warnings(node: dict, res: DT.Result | None = None) -> list[str]:
    """Avisos de una imagen para el usuario (no bloquean: el preflight llega en su fase)."""
    out = []
    if not node.get("exists", True):
        out.append("No se encuentra el archivo de la imagen.")
    if node.get("rotated"):
        out.append("La imagen está girada en el diseño: el tramado se calcula derecho y la máquina lo graba "
                   "girado, con líneas en diagonal. Mejor girar la foto antes de importarla.")
    if node.get("flipped"):
        out.append("La imagen está reflejada en el diseño (se grabará reflejada).")
    if res is not None:
        if res.binary and res.coverage > 0.85:
            out.append(f"Se graba el {res.coverage:.0%} de la imagen: quedará casi negra. Prueba a aclararla o "
                       "a invertirla si el material se aclara al grabar.")
        if res.binary and res.coverage < 0.03:
            out.append("Apenas se graba nada: oscurece la imagen o baja el umbral.")
    return out
