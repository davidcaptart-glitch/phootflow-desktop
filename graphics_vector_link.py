"""Dibujos de VECTOR enlazados en Graphics (§4.2 de docs/hoja_de_ruta/enlace_modulos.md; QtGui sin ventanas).

Un `.pfvector` se coloca **enlazado**, no copiado: el elemento lleva `el["link"]` = {kind «vector», orig = la ruta del
.pfvector, board = la mesa, sha = `vector_sig` (lo que se ve de esa mesa: guardar sin cambiarla, mover la vista o
abrirlo no avisa)}. Se pinta como vector editable de Graphics si el SVG de la mesa se deja convertir
(`graphics_online.svg_to_vector`), si no como PNG nítido en `diseños\\vectores_enlazados`. `changed` avisa de que
el original cambió y `refresh` lo vuelve a traer en su sitio y a su tamaño (la caja de la mesa se ajusta dentro).
Mismo modelo que los diseños de Graphics en Fashion (`fashion_design.original_changed`/`update_from_original`).
"""
from __future__ import annotations

import copy
import hashlib
import os
from textos import claro

EXT = ".pfvector"
LINK_DIR = "vectores_enlazados"
PNG_LONG = 2400          # lado largo del PNG cuando no se puede convertir a vector


class LinkError(Exception):
    pass


def is_vector_file(path: str) -> bool:
    return isinstance(path, str) and path.lower().endswith(EXT)


def _board(doc: dict, board: int) -> dict:
    boards = doc.get("artboards") or []
    if not boards:
        raise LinkError("El dibujo no tiene mesas de trabajo.")
    return boards[max(0, min(board, len(boards) - 1))]


def _load(path: str) -> dict:
    import vector_model as VM
    try:
        return VM.load(path)
    except Exception as e:  # noqa: BLE001
        raise LinkError(f"No se pudo abrir el dibujo: {claro(e)}") from e


def _svg(doc: dict, board: int, path: str) -> str:
    import vector_svg as VS
    return VS.to_svg(doc, board, True, os.path.dirname(path), False, True)


def vector_sig(path: str, board: int = 0) -> str:
    """Huella de lo que se ve de la mesa `board` (el SVG en contornos). '' si no se puede leer."""
    try:
        return hashlib.sha256(_svg(_load(path), board, path).encode("utf-8")).hexdigest()
    except Exception:  # noqa: BLE001
        return ""


def _content(svg: str, ddir: str, sig: str, size: tuple[float, float]) -> dict:
    """{"vec": …} o {"png": ruta}: lo que pinta el elemento."""
    import graphics_online as O
    try:
        return {"vec": O.svg_to_vector(svg, "#05070F")}
    except Exception:  # noqa: BLE001  (degradados en el trazo, imágenes, efectos…: PNG nítido)
        folder = os.path.join(ddir, LINK_DIR)
        os.makedirs(folder, exist_ok=True)
        png = os.path.join(folder, sig[:16] + ".png")
        if not os.path.isfile(png):
            O.render_svg_png(svg, png, PNG_LONG)
        return {"png": png}


def make_element(d: dict, ddir: str, path: str, board: int = 0, side: float | None = None) -> dict:
    """Elemento de Graphics enlazado al .pfvector (centrado en la página; `side` = lado largo, por defecto 40 % de la
    página). Lanza LinkError si no se puede leer."""
    import graphics_engine as G
    doc = _load(path)
    ab = _board(doc, board)
    svg = _svg(doc, board, path)
    sig = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    bw, bh = float(ab["w"]), float(ab["h"])
    side = side or min(d["w"], d["h"]) * 0.4
    k = side / max(bw, bh, 1e-6)
    w, h = bw * k, bh * k
    x, y = (d["w"] - w) / 2, (d["h"] - h) / 2
    c = _content(svg, ddir, sig, (bw, bh))
    if "vec" in c:
        el = G.vector_el(c["vec"], x, y, w, h)
    else:
        el = G.image_el(d, c["png"], bw / max(bh, 1e-6), w=w, h=h)
        el["x"], el["y"] = x, y
    el["name"] = os.path.splitext(os.path.basename(path))[0]
    el["link"] = {"kind": "vector", "orig": os.path.abspath(path), "board": int(board), "sha": sig,
                  "board_name": ab.get("name", "")}
    return el


def link_of(el: dict) -> dict | None:
    lk = el.get("link") if isinstance(el, dict) else None
    return lk if isinstance(lk, dict) and lk.get("kind") == "vector" and lk.get("orig") else None


def state(el: dict) -> str:
    """«ok», «changed» o «missing» (el .pfvector ya no está); '' si el elemento no está enlazado."""
    lk = link_of(el)
    if lk is None:
        return ""
    if not os.path.isfile(lk["orig"]):
        return "missing"
    return "changed" if vector_sig(lk["orig"], lk.get("board", 0)) not in ("", lk.get("sha")) else "ok"


def changed(el: dict) -> bool:
    return state(el) == "changed"


def linked(d: dict) -> list[dict]:
    """Los elementos enlazados a un .pfvector en todas las páginas del diseño."""
    out = []
    for pg in d.get("pages") or [d]:
        for el in pg.get("elements", []):
            if link_of(el):
                out.append(el)
    return out


def outdated(d: dict) -> list[dict]:
    return [el for el in linked(d) if state(el) == "changed"]


def refresh(el: dict, d: dict, ddir: str) -> dict:
    """Vuelve a traer el dibujo: devuelve el elemento nuevo con el mismo id, sitio, giro, opacidad y nombre; la mesa
    se encaja dentro de la caja de antes sin deformarse. Lanza LinkError si el original no se puede leer."""
    lk = link_of(el)
    if lk is None:
        raise LinkError("El elemento no está enlazado a un dibujo de VECTOR.")
    new = make_element(d, ddir, lk["orig"], lk.get("board", 0))
    aspect = new["w"] / max(new["h"], 1e-6)
    w, h = el["w"], el["w"] / aspect
    if h > el["h"]:
        h, w = el["h"], el["h"] * aspect
    new["x"], new["y"] = el["x"] + (el["w"] - w) / 2, el["y"] + (el["h"] - h) / 2
    new["w"], new["h"] = w, h
    if new["type"] == "image":
        new.update(zoom=1.0, fx=0.5, fy=0.5)
    for k in ("id", "rot", "opacity", "name", "locked", "hidden", "anim", "flip_x", "flip_y"):
        if k in el:
            new[k] = copy.deepcopy(el[k])
    return new


def summary(d: dict) -> str:
    n = len(outdated(d))
    if not n:
        return ""
    return (f"{n} dibujo de VECTOR ha cambiado" if n == 1 else f"{n} dibujos de VECTOR han cambiado") + \
        ": elígelos y usa «Actualizar desde VECTOR»."

