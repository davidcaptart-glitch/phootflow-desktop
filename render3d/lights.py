"""Luces como en un estudio (sin Qt): potencia en EV, color en kelvin, suavidad, recetas y fondo infinito.

- **Color:** 5600 K es blanco, como una cámara en luz de día; por debajo, cálida; por encima, fría.
- **Suavidad** 0..1: lo grande que se ve la luz desde el sujeto. Es lo que cambia su tamaño (o el ángulo del sol).
- **Recetas** (`assets/render3d/luces.json`): los sitios y tamaños van en radios del sujeto y la fuerza en lux sobre él, así
  que valen igual para un anillo que para una furgoneta. Aplicar una sustituye las luces, el entorno y el fondo.
- **Fondo infinito:** suelo y pared unidos por una curva; un objeto con `role` «backdrop», que no cuenta al encuadrar ni
  tapa las luces.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

import wb_abs as WB
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d.glb import hexcolor

RECIPES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "render3d", "luces.json")
DAYLIGHT = 5600.0
KELVIN = (1800.0, 15000.0)
TYPE_NAMES = {"sun": "Sol", "point": "Bombilla", "spot": "Foco", "area": "Área"}
SOFT = (0.01, 1.6)                       # lado de la luz ÷ distancia, de dura a envolvente


def kelvin_color(k: float) -> str:
    c = WB.white_rgb(k) / WB.white_rgb(DAYLIGHT)
    return hexcolor((c / c.max()).tolist())


def set_kelvin(li: dict, k: float) -> None:
    li["kelvin"] = min(KELVIN[1], max(KELVIN[0], SC._num(k, DAYLIGHT)))
    li["color"] = kelvin_color(li["kelvin"])


def direction(yaw: float, pitch: float) -> np.ndarray:
    """Desde el sujeto hacia la luz: yaw 0 = delante, 90 = a su derecha en la imagen (+X); pitch hacia arriba."""
    a, b = math.radians(yaw), math.radians(pitch)
    return np.array([math.sin(a) * math.cos(b), math.sin(b), math.cos(a) * math.cos(b)])


def place(li: dict, target, yaw: float, pitch: float, dist: float) -> None:
    """Pone la luz alrededor de un punto, mirándolo."""
    d = direction(yaw, pitch)
    li["pos"], li["dir"] = (np.asarray(target, float) + d * dist).tolist(), (-d).tolist()


def aim(li: dict, target) -> None:
    """La apunta a un sitio sin moverla."""
    d = np.asarray(target, float) - li["pos"]
    if np.linalg.norm(d) > 1e-6:
        li["dir"] = (d / np.linalg.norm(d)).tolist()


def _reach(li: dict, target) -> float:
    return max(float(np.linalg.norm(np.asarray(target, float) - li["pos"])), 1.0)


def softness(li: dict, target) -> float:
    lo, hi = map(math.log, SOFT)
    side = {"sun": 2 * math.tan(math.radians(li["angle"]) / 2), "area": math.sqrt(li["size"][0] * li["size"][1]) / _reach(li, target)
            }.get(li["type"], 2 * li["radius"] / _reach(li, target))
    return min(1.0, max(0.0, (math.log(max(side, 1e-9)) - lo) / (hi - lo)))


def set_softness(li: dict, s: float, target) -> None:
    """Más suave = más grande, con la misma luz sobre el sujeto y la misma forma."""
    lo, hi = map(math.log, SOFT)
    side = math.exp(lo + (hi - lo) * min(1.0, max(0.0, s)))
    if li["type"] == "sun":
        li["angle"] = math.degrees(2 * math.atan(side / 2))
    elif li["type"] == "area":
        lux = lux_at(li, target)
        k = side * _reach(li, target) / math.sqrt(li["size"][0] * li["size"][1])
        li["size"] = [li["size"][0] * k, li["size"][1] * k]
        set_lux(li, target, lux)
    else:
        li["radius"] = side * _reach(li, target) / 2


def _gather(li: dict, target) -> float:
    """De candelas a lux en un sitio de frente: la misma cuenta que el sombreador."""
    if li["type"] == "sun":
        return 1.0
    r2 = li["size"][0] * li["size"][1] / math.pi if li["type"] == "area" else 0.0
    return 1.0 / ((_reach(li, target) ** 2 + r2) * 1e-6)


def lux_at(li: dict, target) -> float:
    return SC.power(li) * _gather(li, target)


def set_lux(li: dict, target, lux: float) -> None:
    """Ajusta la fuerza de partida para que lleguen esos lux, sin tocar los EV."""
    li["intensity"] = lux / _gather(li, target) / 2.0 ** li["ev"]


# ------------------------------------------------------------------ recetas y fondo
def recipes() -> list[dict]:
    with open(RECIPES, encoding="utf-8") as f:
        return json.load(f)


def subject(sc: dict) -> tuple[np.ndarray, float, float]:
    """(centro, radio, suelo) de lo que se fotografía."""
    lo, hi = SC.bbox(sc) or (np.array([-100.0, 0.0, -100.0]), np.array([100.0, 200.0, 100.0]))
    return (lo + hi) / 2, max(float(np.linalg.norm(hi - lo)) / 2, 1.0), float(lo[1])


def make(spec: dict, center, radius: float) -> dict:
    """Una luz a partir de una línea de receta."""
    keep = {k: spec[k] for k in ("name", "gobo", "outer", "inner", "angle", "shadow") if k in spec}
    li = SC.light(spec["type"], **keep, size=[v * radius for v in spec.get("size", (1, 1))], radius=spec.get("radius", 0.05) * radius)
    place(li, center, spec["yaw"], spec["pitch"], spec.get("dist", 4.0) * radius)
    set_kelvin(li, spec.get("kelvin", DAYLIGHT))
    set_lux(li, center, spec["lux"])
    return li


def add(doc: dict, sc: dict, kind: str) -> str:
    """Una luz nueva de un tipo, delante a la derecha y mirando al sujeto."""
    c, r, _y = subject(sc)
    li = make({"name": TYPE_NAMES[kind], "type": kind, "yaw": 35, "pitch": 40, "lux": 4.0}, c, r)
    doc["lights"].append(li)
    return li["id"]


def apply(doc: dict, sc: dict, blobs: SD.Blobs, recipe_id: str) -> None:
    """Pone una receta: sus luces, su entorno y su fondo en lugar de los que haya. `sc` = la escena resuelta."""
    r = next(x for x in recipes() if x["id"] == recipe_id)
    c, rad, _y = subject(sc)
    doc["lights"] = [make(s, c, rad) for s in r["lights"]]
    doc["textures"].pop(doc["env"].get("texture"), None)
    doc["env"] = SC.environment({"kind": r["env"], "strength": r["strength"]})
    remove_backdrop(doc)
    if r["backdrop"]:
        set_backdrop(doc, sc, blobs, r["backdrop"])


WIDTH = 14.0                             # ancho del fondo infinito, en radios de lo que se fotografía


def backdrop_prim(radius: float, width: float = WIDTH, front: float = 7.0, back: float = 2.6, high: float = 6.0, bend: float = 1.6) -> dict:
    """Suelo, curva y pared en una sola superficie lisa, con el suelo en y = 0 (medidas en radios)."""
    a = np.linspace(0, math.pi / 2, 25)
    prof = np.concatenate([[[front, 0.0, 0.0, 1.0]],
                           np.column_stack([-back + bend - bend * np.sin(a), bend - bend * np.cos(a), np.sin(a), np.cos(a)]),
                           [[-back, high, 1.0, 0.0]]])          # z, y, normal z, normal y
    n = len(prof)
    x = np.repeat([-width / 2, width / 2], n)
    p2 = np.tile(prof, (2, 1))
    i = np.arange(n - 1)
    tri = np.concatenate([np.column_stack([i, i + n, i + n + 1]), np.column_stack([i, i + n + 1, i + 1])])
    return SC.prim(np.column_stack([x, p2[:, 1], p2[:, 0]]) * radius, tri, np.column_stack([np.zeros(2 * n), p2[:, 3], p2[:, 2]]))


GRADIENTS = (("grey", "Gris de estudio", "center", "#F2F2F0", "#8E9299"), ("white", "Blanco suave", "up", "#FFFFFF", "#D3D6DA"),
             ("sand", "Arena", "center", "#F4E7D3", "#B99770"), ("sky", "Cielo", "up", "#6F9CC4", "#E6EEF3"),
             ("night", "Azul noche", "center", "#3C5684", "#0A1020"), ("coal", "Carbón", "center", "#4A4D55", "#0D0E11"))
# (clave, nombre, forma, arriba o centro, abajo o bordes)


def backdrop(doc: dict) -> dict | None:
    return next((n for n in doc["nodes"] if n.get("role") == "backdrop"), None)


def remove_backdrop(doc: dict) -> None:
    ids = [n["id"] for n in doc["nodes"] if n.get("role") == "backdrop"]
    if ids:
        SD.remove_nodes(doc, ids)


def backdrop_short(sc: dict) -> bool:
    """¿El fondo infinito se ha quedado pequeño para lo que hay ahora en la escena?"""
    b = backdrop(sc)
    if b is None:
        return False
    p = sc["meshes"][b["mesh"]]["prims"][0]["pos"] @ SC.world_matrices(sc)[b["id"]][:3, :3].T
    return float(np.ptp(p[:, 0])) < 0.98 * WIDTH * subject(sc)[1]


def set_backdrop(doc: dict, sc: dict, blobs: SD.Blobs, color: str | None = None) -> str:
    """El fondo infinito a la medida de la escena. Si ya hay uno, conserva su material."""
    old = backdrop(doc)
    mat = doc["materials"].get(doc["meshes"][old["mesh"]]["prims"][0]["mat"]) if old else None
    m = SC.material(**{**(mat or {"name": "Fondo", "roughness": 0.95, "double_sided": True}), **({"color": color} if color else {})})
    remove_backdrop(doc)
    c, r, floor = subject(sc)
    tmp = SC.new_scene()
    p = backdrop_prim(r)
    p["mat"] = SC.add_material(tmp, m)
    t = np.eye(4)
    t[:3, 3] = c[0], floor - r * 1e-4, c[2]
    SC.add_object(tmp, p, "Fondo infinito", t)
    tmp["textures"] = SD.resolve(doc, blobs)[0]["textures"] if m["maps"] else {}
    nid = SD.add_scene(doc, tmp, blobs)[0]
    SC.node(doc, nid)["role"] = "backdrop"
    return nid
