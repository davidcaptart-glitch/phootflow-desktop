"""La figura como escena de `render3d`: para pintarla, llevarla a RENDER o exportarla (sin Qt)."""
from __future__ import annotations

import numpy as np

from render3d import scene as SC

from . import mesh as M
from . import skin as SK
from .doc import Model

ROUGHNESS = 0.6


def cut(m: dict, uv, side) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(triángulos que entran, punto de la malla de cada vértice, triángulos en esos vértices, su uv). Con textura propia (`uvc`) un punto
    sale varias veces: una por cada sitio que ocupa en ella."""
    f = np.arange(len(m["tri"])) if side is None else np.nonzero(m["side"] == side)[0]
    t = m["tri"][f]
    if m.get("uvc") is None:
        ids, inv = np.unique(t, return_inverse=True)
        return f, ids, inv.reshape(-1, 3), uv[ids]
    c = np.asarray(m["uvc"][f], float).reshape(-1, 2)
    key = np.column_stack([t.reshape(-1), np.round(c * 65536).astype(np.int64)])
    if key.min() >= 0 and key[:, 1:].max() < 1 << 17 and len(m["pos"]) < 1 << 28:      # en un solo número: diez veces más rápido
        key = key[:, 0] << 34 | key[:, 1] << 17 | key[:, 2]
        _u, first, inv = np.unique(key, return_index=True, return_inverse=True)
    else:
        _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return f, t.reshape(-1)[first], inv.reshape(-1, 3), c[first]


def dressed(model: Model, p: dict) -> tuple[dict, list[tuple], bytes | None]:
    """Cómo se viste una parte: (malla con sus uv, [(cara o None, ¿con textura?)], PNG o None). Lo pintado manda; debajo, el dibujo."""
    m, (sha, _box) = model.mesh(p["id"]), model.paint(p["id"])
    skin = SK.seen(model, p["id"])
    if skin is not None:
        return {**m, "uvc": skin.uvc}, [(None, True)], skin.png()
    if sha is None:
        return m, [(None, False)], None
    whole = p["back_paint"] == "drawing" or not (m["side"] == 1).any()
    return m, [(None, True)] if whole else [(0, True), (1, False)], model.textures[sha]


def _piece(m: dict, nrm, uv, side, mat: str) -> dict:
    _f, ids, t, uv = cut(m, uv, side)
    return SC.prim(m["pos"][ids], t, nrm[ids], uv, mat)


def scene(model: Model, parts=None) -> dict:
    """Un objeto por parte visible (o las de `parts`), con el id de la parte. El dibujo va en el frente; la espalda, con su color."""
    sc = SC.new_scene()
    for p in model.doc["parts"]:
        if not (p["visible"] if parts is None else p["id"] in parts):
            continue
        m, sides, png = dressed(model, p)
        m, of = M.parted(m)
        nrm, uv, mats = M.normals(m["pos"], m["tri"]), model.uv(p["id"])[of], {}
        for _side, drawn in sides:
            if drawn:
                tid = SC.add_texture(sc, png, "image/png", p["name"], "clamp")
                mat = SC.material(name=p["name"] + " · dibujo", color="#FFFFFF", roughness=ROUGHNESS, maps={"base": tid})
            else:
                mat = SC.material(name=p["name"], color=p["color"], roughness=ROUGHNESS)
            mats[drawn] = SC.add_material(sc, mat)
        prims = [_piece(m, nrm, uv, side, mats[drawn]) for side, drawn in sides]
        SC.add_object(sc, prims, p["name"], oid=p["id"])
    return sc
