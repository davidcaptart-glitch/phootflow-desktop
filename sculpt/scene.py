"""La figura como escena de `render3d`: para pintarla, llevarla a RENDER o exportarla (sin Qt)."""
from __future__ import annotations

import numpy as np

from render3d import scene as SC

from . import mesh as M
from .doc import Model

ROUGHNESS = 0.6


def _piece(m: dict, nrm, uv, side, mat: str) -> dict:
    t = m["tri"] if side is None else m["tri"][m["side"] == side]
    ids, inv = np.unique(t, return_inverse=True)
    return SC.prim(m["pos"][ids], inv.reshape(-1, 3), nrm[ids], uv[ids], mat)


def scene(model: Model, parts=None) -> dict:
    """Un objeto por parte visible (o las de `parts`), con el id de la parte. El dibujo va en el frente; la espalda, con su color."""
    sc = SC.new_scene()
    for p in model.doc["parts"]:
        if not (p["visible"] if parts is None else p["id"] in parts):
            continue
        m = model.mesh(p["id"])
        nrm, uv = M.normals(m["pos"], m["tri"]), model.uv(p["id"])
        sha, _box = model.paint(p["id"])
        plain = SC.add_material(sc, SC.material(name=p["name"], color=p["color"], roughness=ROUGHNESS))
        if sha is None:
            prims = [_piece(m, nrm, uv, None, plain)]
        else:
            tid = SC.add_texture(sc, model.textures[sha], "image/png", p["name"], "clamp")
            drawn = SC.add_material(sc, SC.material(name=p["name"] + " · dibujo", color="#FFFFFF", roughness=ROUGHNESS, maps={"base": tid}))
            if p["back_paint"] == "drawing":
                del sc["materials"][plain]
                prims = [_piece(m, nrm, uv, None, drawn)]
            else:
                prims = [_piece(m, nrm, uv, 0, drawn), _piece(m, nrm, uv, 1, plain)]
        SC.add_object(sc, prims, p["name"], oid=p["id"])
    return sc
