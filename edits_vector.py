"""Soltar un dibujo de VECTOR (.pfvector) o un SVG en Edits: entra como capa de imagen enlazada (fase 5; QtGui).

El dibujo se pinta con el pintor de VECTOR (`vector_render.render_image`: la primera mesa de un .pfvector, sin su
fondo; todo lo dibujado de un SVG) a PNG con transparencia, de lado largo `SIDE`, en `edits/capas/`. Un SVG se lee
**siempre** con `vector_svg.parse_svg(untrusted=True)`: sin DOCTYPE ni entidades, sin leer el disco, con límites.

La capa es un objeto inteligente (`edits_smart`): `lay["link"]` = el archivo (huella, tamaño, fecha) y
`lay["vector"]` = {kind pfvector|svg, board}. Si el dibujo cambia, «Actualizar desde el original» lo vuelve a pintar
(`edits_smart.update` llama a `render`) sin mover la capa; un .pfvector se edita en VECTOR (`edit_in_vector`, con
vuelta a Edits por la puerta del Shell).
"""
from __future__ import annotations

import hashlib
import os

import edits_engine as EE

EXT = (".pfvector", ".svg")
SIDE = 2400


def kind_of(path: str) -> str:
    return {".pfvector": "pfvector", ".svg": "svg"}.get(os.path.splitext(path)[1].lower(), "")


def _svg_doc(path: str) -> dict:
    import vector_model as VM
    import vector_svg as VS
    with open(path, "rb") as f:
        data = f.read()
    grp, rep = VS.parse_svg(data, untrusted=True)
    w, h = float(rep.width or 100.0), float(rep.height or 100.0)
    doc = VM.new_document(float(w), float(h), os.path.basename(path))
    doc["root"]["children"][0]["children"] = [grp]
    return doc


def render(folder: str, path: str, kind: str | None = None, board: int = 0) -> str:
    """Pinta el dibujo a PNG en `edits/capas/` (mismo contenido = mismo archivo) y devuelve su ruta."""
    import vector_model as VM
    import vector_render as VR
    kind = kind or kind_of(path)
    if kind == "pfvector":
        doc = VM.load(path)
        if not doc.get("artboards"):
            raise ValueError("El dibujo no tiene mesas de trabajo")
        board = max(0, min(int(board), len(doc["artboards"]) - 1))
        ab = doc["artboards"][board]
        w, h = float(ab["w"]), float(ab["h"])
    elif kind == "svg":
        doc, board = _svg_doc(path), 0
        ab = doc["artboards"][0]
        w, h = float(ab["w"]), float(ab["h"])
    else:
        raise ValueError("Solo dibujos de VECTOR (.pfvector) y SVG")
    img = VR.render_image(doc, board, SIDE / max(w, h, 1e-6), transparent=True)
    d = os.path.join(EE.edits_dir(folder), "capas")
    os.makedirs(d, exist_ok=True)
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    data = bytes(ba.data())
    stem = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(d, f"vector_{stem}_{hashlib.sha256(data).hexdigest()[:10]}.png")
    if not os.path.isfile(out):
        with open(out + ".tmp", "wb") as f:
            f.write(data)
        os.replace(out + ".tmp", out)
    return out


def make_layer(doc: dict, folder: str, path: str, above: str | None = None, at=None) -> dict:
    """Capa de imagen enlazada al dibujo. Lanza ValueError/OSError si no se puede leer."""
    import edits_smart as ES
    kind = kind_of(path)
    png = render(folder, path, kind)
    kw = {"path": png}
    if at:
        kw.update(x=round(min(1.0, max(0.0, at[0])), 4), y=round(min(1.0, max(0.0, at[1])), 4), anchor="mm")
    lay = EE.add_layer(doc, "image", above=above, **kw)
    lay["name"] = ("Dibujo: " if kind == "pfvector" else "SVG: ") + os.path.splitext(os.path.basename(path))[0]
    ES.make_smart(lay, path)
    lay["vector"] = {"kind": kind, "board": 0}
    return lay


def is_vector(lay: dict) -> bool:
    return isinstance(lay.get("vector"), dict) and bool(lay.get("link"))


def edit_in_vector(shell, lay: dict) -> bool:
    """Abre el .pfvector en VECTOR con vuelta a Edits (la puerta del Shell). False si no se puede."""
    if not shell or not is_vector(lay) or lay["vector"].get("kind") != "pfvector":
        return False
    orig = lay["link"].get("orig", "")
    if not os.path.isfile(orig):
        return False
    return bool(shell.open_in("vector", orig, "edits", True))
