"""Sacar el desplegado de una chapa (D-266): a un dibujo de VECTOR con capas técnicas en mm y a DXF. Sin ventana.

VECTOR: una capa técnica por capa del desplegado (CORTE, PLIEGUE_ARRIBA, PLIEGUE_ABAJO) y encima una capa normal con el número,
el ángulo, el sentido y el radio de cada pliegue. El DXF lleva las mismas capas, en mm, sin los textos: van en la lista de pliegues.
"""
from __future__ import annotations

import math
import os

from sketch2d import dxf

from . import sheet as S
from .sheet import num

DIR = {"up": "arriba", "down": "abajo"}
NOTES = "Notas de pliegue"


def bend_text(b: dict) -> str:
    """«1 · 90° arriba · R 2»"""
    return f"{b['n']} · {num(b['angle'])}° {DIR[b['dir']]} · R {num(b['r'])}"


def rows(u: dict) -> list[list[str]]:
    """La lista de pliegues para enseñarla o copiarla, con su cabecera."""
    out = [["Pliegue", "Ángulo", "Sentido", "Radio interior", "Factor K", "Ancho", "Descuento"]]
    for b in u["bends"]:
        out.append([str(b["n"]), num(b["angle"]) + "°", DIR[b["dir"]], num(b["r"]) + " mm", "—" if b["k"] is None else num(b["k"], 3),
                    num(b["width"], 3) + " mm", "—" if b["deduction"] is None else num(b["deduction"], 3) + " mm"])
    return out


def _allowed(u: dict) -> None:
    if not u["ok"]:
        raise ValueError(next(n["text"] for n in u["notes"] if n["stop"]))


def to_vector(u: dict, name: str) -> dict:
    """Documento nuevo de VECTOR. `ValueError` si el desplegado no vale."""
    import vector_model as VM
    import vector_technical as VTE
    import vector_technical_dxf as VTD
    _allowed(u)
    doc = VTD.build_document(u["sketch"], {}, name)
    if u["bends"]:
        # los pliegues, a trazos (hacia arriba) o a trazo y punto (hacia abajo): no se confunden con el corte, tampoco al imprimir
        dash = {S.UP: [12, 6], S.DOWN: [12, 4, 2, 4]}
        for g in doc["root"]["children"]:
            for n in g["children"] if g.get("name") in dash else ():
                n["style"]["dash"] = list(dash[g["name"]])
        tech = doc["root"]["children"][0]
        ox, oy = tech["sketch_meta"]["origin"]
        layer = VM.group([], NOTES, layer=True)
        px = VTE.PX_PER_MM
        size0 = max(2.5, min(6.0, max(u["size"]) / 40)) * px
        for b in u["bends"]:
            for (x0, y0), (x1, y1) in sorted(b["line"], key=lambda s: -math.dist(*s))[:1]:
                size = min(size0, 1.6 * math.dist((x0, y0), (x1, y1)) * px / len(bend_text(b)))      # que quepa en su tramo
                a = math.degrees(math.atan2(y1 - y0, x1 - x0))
                a = a - 180 if a > 90 else a + 180 if a <= -90 else a        # que se lea sin girar la cabeza
                r = -math.radians(a)
                x, y = ox + (x0 + x1) / 2 * px, oy - (y0 + y1) / 2 * px
                up = 0.4 * size
                n = VM.text(bend_text(b), 0, 0, VM.style(fill="#05070F", stroke=None), size=size, align="center")
                n["transform"] = [math.cos(r), math.sin(r), -math.sin(r), math.cos(r), x + up * math.sin(r), y - up * math.cos(r)]
                layer["children"].append(n)
        doc["root"]["children"].append(layer)
    return doc


def save_vector(u: dict, name: str, cfg: str) -> str:
    """Lo guarda en los dibujos de VECTOR sin pisar ninguno y devuelve la ruta."""
    return keep(to_vector(u, name), name, cfg)


def keep(doc: dict, name: str, cfg: str) -> str:
    """Guarda ese dibujo nuevo en los de VECTOR, sin pisar ninguno."""
    import vector_model as VM
    folder = VM.docs_dir(cfg)
    os.makedirs(folder, exist_ok=True)
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip(" .") or "Dibujo"
    path, n = os.path.join(folder, safe + VM.EXT), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{safe} ({n}){VM.EXT}"), n + 1
    if n > 2:                                                    # el segundo desplegado de la pieza se distingue del primero
        doc["name"] = f"{name} ({n - 1})"
    VM.save(doc, path)
    return path


def save_dxf(u: dict, path: str) -> dict:
    """El informe de `sketch2d.dxf.write`."""
    _allowed(u)
    return dxf.write(u["sketch"], path)
