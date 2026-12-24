"""El anillo como escena para verlo (sin Qt): metal, piedra y la luz «Joyería» de RENDER. La usan la ventana, las tarjetas y las fotos.

    sc = scene(quick.mesh(ring), ring)                    # la joya, con su piedra
    sc = scene(parts, ring, stone=False, tint={"prongs": "#…"})      # la fundida; o por colores, para los avisos

El anillo tiene Z hacia arriba y la escena común, Y: `up` pasa de una a otra.
"""
from __future__ import annotations

import functools
import json

import numpy as np

from render3d import lights as LT
from render3d import materials as MT
from render3d import scene as SC

from . import metals as ME
from . import rings as R
from . import stones as ST

RECIPE = "jewelry"


def up(p) -> np.ndarray:
    p = np.asarray(p, float)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], axis=-1)


@functools.lru_cache(1)
def _looks() -> dict:
    return json.loads(MT._shipped())


@functools.lru_cache(1)
def _light() -> dict:
    return next(r for r in LT.recipes() if r["id"] == RECIPE)


def metal(mid: str) -> dict:
    """El material de ese metal en la biblioteca de RENDER."""
    m = ME.get(mid)
    return SC.material(name=m["name"], **_looks()[m["look"]]["material"])


def gem(stone: dict) -> dict:
    d = ST.material(stone)
    v = _looks()[d["look"]]["material"] if "look" in d else d["material"]
    if v is None:                                              # sin índice en nuestra tabla: se pinta como un diamante, solo para verla
        v = {**_looks()["pf.diamond"]["material"], "color": ST.gem(stone["gem"])["color"]}
    return SC.material(name=ST.gem(stone["gem"])["name"], **v)


def stone_mesh(ring: dict) -> tuple:
    """La piedra en los ejes del anillo: (puntos, triángulos, normales)."""
    at = R.stone_at(ring)
    pos, tri, nrm = ST.mesh(at["stone"])
    return pos + [0, 0, at["z"]], tri, nrm


def scene(parts: dict, ring: dict, stone: bool = True, tint: dict | None = None, plain: str = "", bg: str = "#12151D", grow: float = 1.0) -> dict:
    """`tint` = {trozo: color} en vez del metal (los avisos); `plain` = todo de un color mate (la cera); `grow` = por cuánto se agranda."""
    r, sc = R.clean(ring), SC.new_scene()
    base = SC.add_material(sc, SC.material(name="Cera", color=plain, roughness=0.55) if plain else metal(r["metal"]), "metal")
    prims = []
    for k, (pos, tri, nrm) in parts.items():
        mat = base
        if tint is not None:
            mat = SC.add_material(sc, SC.material(name=k, color=tint[k], roughness=0.38, metallic=0.0), "tint/" + k)
        prims.append(SC.prim(up(pos) * grow, tri, up(nrm), None, mat))
    SC.add_object(sc, prims, "Anillo", oid="ring")
    if stone and r["stone"]:
        pos, tri, nrm = stone_mesh(r)
        SC.add_object(sc, [SC.prim(up(pos) * grow, tri, up(nrm), None, SC.add_material(sc, gem(r["stone"]), "gem"))], "Piedra", oid="stone")
    rec = _light()
    center, radius, _floor = LT.subject(sc)
    sc["env"].update(kind=rec["env"], strength=rec["strength"])
    sc["env"]["bg"] = bg
    sc["lights"] = [LT.make(x, center, radius) for x in rec["lights"]]
    return sc
