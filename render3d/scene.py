"""La escena común de los módulos 3D (RENDER, FORMS, SCULPT) y de quien les mande algo. Sin Qt.

Un dict normal, en **mm**, con Y arriba y el frente mirando a +Z (como FASHION y SIGNAGE):

    {"units": "mm", "materials": {id: …}, "textures": {id: {"name", "mime", "data": bytes, "wrap"}},
     "meshes": {id: {"name", "prims": [{"pos", "nrm", "uv", "tri", "mat", "face"?}]}},
     "nodes": [{"id", "name", "mesh", "matrix" (4×4 por filas), "parent", "visible"}],
     "lights": [...], "cameras": [...], "env": {"kind", "strength", "rotation", "bg"}}

- **Materiales** PBR metal/rugosidad, los de glTF 2.0: `MATERIAL` son sus valores por defecto. Colores «#RRGGBB» en
  sRGB. Mapas (`maps`): `base` (sRGB), `orm` (G rugosidad, B metal), `normal` (OpenGL, +Y), `occlusion` (R) y
  `emissive` (sRGB). `PRESETS` son puntos de partida.
- **Luces** (`LIGHT`): `sun` en lux; `point` y `spot` en candelas; `area` en candelas de frente, con su tamaño en mm
  (cuanto más grande, más suave). Las de glTF y Blender valen tal cual.
- **UV** en 0..1 con (0, 0) arriba a la izquierda, como glTF (`render3d.uv` las genera).
- `face` (opcional): un número por triángulo con la cara del sólido a la que pertenece (FORMS); sin él, las caras se
  deducen por el ángulo (`render3d.edges`).

La geometría no se modifica en su sitio: mover un objeto es cambiar su `matrix`.
"""
from __future__ import annotations

import copy
import math
import re
import uuid

import numpy as np

MAPS = ("base", "orm", "normal", "occlusion", "emissive")
MATERIAL = {"name": "Material", "color": "#C8C8C8", "opacity": 1.0, "metallic": 0.0, "roughness": 0.5,
            "emissive": "#000000", "emissive_strength": 1.0, "ior": 1.5, "transmission": 0.0, "clearcoat": 0.0,
            "clearcoat_roughness": 0.03, "double_sided": False, "alpha": "opaque", "cutoff": 0.5,
            "normal_scale": 1.0, "maps": {}, "tex": {}}
# Cómo se coloca la textura. `real`: en mm sobre la pieza, esté como esté hecha la malla (`size` = lo que mide una
# repetición). `uv`: con las UV de la malla (`scale` = cuántas veces se repite). Giro en grados; `offset`, en repeticiones.
# `zoom`, solo si se toca: cuántas veces más grande que el real se ve un dibujo en mm.
# Dos claves más, solo si hacen falta: `detail` = otra colocación (con las UV) para el relieve y la oclusión, y así el punto
# de una tela se repite debajo de un estampado que no; `inside` = «#RRGGBB» de la cara de dentro de una tela.
TEX = {"map": "uv", "scale": [1.0, 1.0], "size": [100.0, 100.0], "rotation": 0.0, "offset": [0.0, 0.0]}
_RANGE = {"opacity": (0, 1), "metallic": (0, 1), "roughness": (0, 1), "emissive_strength": (0, 1000), "ior": (1, 3),
          "transmission": (0, 1), "clearcoat": (0, 1), "clearcoat_roughness": (0, 1), "cutoff": (0, 1),
          "normal_scale": (-4, 4)}
PRESETS = {
    "plastic": {"name": "Plástico", "color": "#D8D8D8", "roughness": 0.35},
    "matte": {"name": "Mate", "color": "#CFCFCF", "roughness": 0.9},
    "rubber": {"name": "Goma", "color": "#1E1E1E", "roughness": 0.85},
    "steel": {"name": "Acero", "color": "#C6C7C9", "metallic": 1.0, "roughness": 0.28},
    "chrome": {"name": "Cromo", "color": "#E6E7E8", "metallic": 1.0, "roughness": 0.04},
    "gold": {"name": "Oro", "color": "#F2C063", "metallic": 1.0, "roughness": 0.16},
    "silver": {"name": "Plata", "color": "#F3F1EC", "metallic": 1.0, "roughness": 0.14},
    "copper": {"name": "Cobre", "color": "#E8A080", "metallic": 1.0, "roughness": 0.2},
    "glass": {"name": "Cristal", "color": "#FFFFFF", "roughness": 0.02, "transmission": 1.0, "ior": 1.5},
    "paint": {"name": "Pintura con barniz", "color": "#B71F2A", "roughness": 0.45, "clearcoat": 1.0},
    "ceramic": {"name": "Cerámica", "color": "#F1EEE8", "roughness": 0.18, "clearcoat": 0.6},
    "fabric": {"name": "Tela", "color": "#8A8F99", "roughness": 0.95, "double_sided": True},
}
LIGHT_TYPES = ("sun", "point", "spot", "area")
SKIP = ("light", "shine", "shadow")                    # lo que una luz puede no hacer en una pieza: darle, brillar en ella o sacar su sombra
LIGHT = {"name": "Luz", "type": "sun", "color": "#FFFFFF", "intensity": 3.0, "pos": [0.0, 2000.0, 2000.0],
         "dir": [0.0, -1.0, -1.0], "range": 0.0, "inner": 20.0, "outer": 35.0, "size": [600.0, 600.0],
         "radius": 20.0, "angle": 0.53, "ev": 0.0, "kelvin": 0.0, "gobo": "", "gobo_strength": 0.75, "shadow": True, "on": True}
# `intensity` es la de partida y `ev` lo que se le sube o baja; `radius` (mm: punto y foco), `angle` (grados: sol) y `size`
# (área) dicen lo grande que es la luz, o sea lo suave de su sombra. `kelvin` recuerda de qué temperatura salió `color`.
CAMERA = {"name": "Cámara", "eye": [0.0, 300.0, 2000.0], "target": [0.0, 0.0, 0.0], "up": [0.0, 1.0, 0.0],
          "fov": 30.0, "ortho": 0.0}            # fov vertical en grados; ortho = alto de la vista en mm (0 = perspectiva)
ENV = {"kind": "studio", "strength": 1.0, "rotation": 0.0, "bg": "", "blur": 0.0, "clip": 0.0, "show": True}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _num(v, default: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float(default)
    return v if math.isfinite(v) else float(default)


def _hex(v, default: str) -> str:
    return v.upper() if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else default


def _vec(v, default, n: int) -> list[float]:
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        return list(default)
    return out if len(out) == n and all(map(math.isfinite, out)) else list(default)


def material(preset: str | None = None, **kw) -> dict:
    """Un material completo y con todo dentro de sus límites. Las claves que no conoce se conservan."""
    m = {**copy.deepcopy(MATERIAL), **(PRESETS.get(preset) or {}), **kw}
    for k, (lo, hi) in _RANGE.items():
        m[k] = min(float(hi), max(float(lo), _num(m[k], MATERIAL[k])))
    m["color"], m["emissive"] = _hex(m["color"], MATERIAL["color"]), _hex(m["emissive"], MATERIAL["emissive"])
    m["alpha"] = m["alpha"] if m["alpha"] in ("opaque", "mask", "blend") else "opaque"
    m["double_sided"] = bool(m["double_sided"])
    m["maps"] = {k: v for k, v in (m.get("maps") or {}).items() if k in MAPS and v}
    m["tex"] = placement(m.get("tex"))
    if m.get("detail"):
        m["detail"] = {**placement(m["detail"]), "map": "uv"}
    if m.get("inside"):
        m["inside"] = _hex(m["inside"], m["color"])
    return m


def placement(t=None) -> dict:
    """La colocación de una textura, completa y dentro de sus límites."""
    t = {**copy.deepcopy(TEX), **(t if isinstance(t, dict) else {})}
    t["map"] = "real" if t["map"] == "real" else "uv"
    t["size"] = [min(1e6, max(0.01, v)) for v in _vec(t["size"], TEX["size"], 2)]
    t["scale"] = [v if abs(v) > 1e-6 else 1.0 for v in _vec(t["scale"], TEX["scale"], 2)]
    if "zoom" in t:
        t["zoom"] = min(1e3, max(1e-3, _num(t["zoom"], 1.0)))
    t["offset"], t["rotation"] = _vec(t["offset"], TEX["offset"], 2), _num(t["rotation"], 0.0) % 360.0
    return t


def tex_matrix(t: dict) -> np.ndarray:
    """2×2: de las UV de la malla (o de los mm de la pieza) a las de la textura; luego se suma `offset`."""
    a = math.radians(t["rotation"])
    r = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])       # el convenio de KHR_texture_transform
    return np.diag([1 / (v * t.get("zoom", 1.0)) for v in t["size"]]) @ r if t["map"] == "real" else r @ np.diag(t["scale"])


def light(type: str = "sun", **kw) -> dict:
    li = {**copy.deepcopy(LIGHT), "id": new_id(), **kw, "type": type if type in LIGHT_TYPES else "sun"}
    li["color"] = _hex(li["color"], LIGHT["color"])
    li["intensity"], li["range"] = max(0.0, _num(li["intensity"], 3.0)), max(0.0, _num(li["range"], 0.0))
    li["outer"] = min(89.0, max(1.0, _num(li["outer"], 35.0)))
    li["inner"] = min(li["outer"] - 0.1, max(0.0, _num(li["inner"], 20.0)))
    li["pos"], li["dir"] = _vec(li["pos"], LIGHT["pos"], 3), _vec(li["dir"], LIGHT["dir"], 3)
    li["ev"], li["kelvin"] = min(20.0, max(-20.0, _num(li["ev"], 0.0))), max(0.0, _num(li["kelvin"], 0.0))
    li["radius"], li["angle"] = max(0.0, _num(li["radius"], 20.0)), min(90.0, max(0.0, _num(li["angle"], 0.53)))
    li["gobo"], li["gobo_strength"] = str(li["gobo"] or ""), min(1.0, max(0.0, _num(li["gobo_strength"], 0.75)))
    if li["gobo"] == "image" or li.get("gobo_tex"):                    # la sombra de una imagen propia (`render3d.gobo`)
        li["gobo_size"] = min(10.0, max(0.05, _num(li.get("gobo_size"), 1.0)))
        li["gobo_turn"] = _num(li.get("gobo_turn"), 0.0) % 360.0
        li["gobo_tex"], li["gobo_invert"] = str(li.get("gobo_tex") or ""), bool(li.get("gobo_invert"))
    skip = li.pop("skip", None)                                        # a qué piezas no les da (`lights.keep_off`); sin ninguna, ni se guarda
    skip = {k: list(dict.fromkeys(str(i) for i in skip[k])) for k in SKIP if isinstance(skip.get(k), list) and skip[k]} if isinstance(skip, dict) else {}
    if skip:
        li["skip"] = skip
    if np.linalg.norm(li["dir"]) < 1e-9:
        li["dir"] = [0.0, -1.0, 0.0]
    li["size"] = [max(1.0, s) for s in _vec(li["size"], LIGHT["size"], 2)]
    return li


def kept_off(sc: dict, li: dict, what: str) -> set[str]:
    """Las piezas a las que esa luz no llega (`SKIP`), con lo que llevan dentro los grupos."""
    ids = (li.get("skip") or {}).get(what)
    return children(sc, ids) if ids else set()


def power(li: dict) -> float:
    """Lo que alumbra de verdad: lux el sol, candelas las demás."""
    return li["intensity"] * 2.0 ** li.get("ev", 0.0)


def environment(d=None) -> dict:
    """El entorno: un estudio procedural (`render3d.glsl.ENVIRONMENTS`) o, con `kind` «photo», la foto 360° de `texture`
    (`render3d.hdr`): `show` = se ve detrás, `blur` = lo desenfocada que se ve. `bg` = un color liso en su lugar.
    `grad` (solo si lo hay) = un fondo degradado: detrás de todo o, con el fondo infinito puesto, pintado en él."""
    d = d if isinstance(d, dict) else {}
    e = {**ENV, **d}
    e["kind"] = str(e["kind"])
    e["strength"] = min(1e6, max(0.0, _num(e["strength"], 1.0)))
    e["rotation"] = _num(e["rotation"], 0.0) % 360.0
    e["bg"], e["show"] = _hex(e["bg"], ""), bool(e["show"])
    e["blur"], e["clip"] = min(1.0, max(0.0, _num(e["blur"], 0.0))), max(0.0, _num(e["clip"], 0.0))
    g = gradient(e.pop("grad", None))
    return {**e, "grad": g} if g else e


def gradient(g) -> dict | None:
    """Un fondo degradado: `kind` «up» (`a` arriba, `b` abajo) o «center» (`a` en el centro, `b` en los bordes). None = no hay."""
    if not isinstance(g, dict) or g.get("kind") not in ("up", "center"):
        return None
    return {"kind": g["kind"], "a": _hex(g.get("a"), "#FFFFFF"), "b": _hex(g.get("b"), "#8E9299")}


def camera(**kw) -> dict:
    c = {**copy.deepcopy(CAMERA), "id": new_id(), **kw}
    for k in ("eye", "target", "up"):
        c[k] = _vec(c[k], CAMERA[k], 3)
    c["fov"], c["ortho"] = min(150.0, max(1.0, _num(c["fov"], 30.0))), max(0.0, _num(c["ortho"], 0.0))
    return c


def new_scene() -> dict:
    return {"units": "mm", "materials": {}, "textures": {}, "meshes": {}, "nodes": [], "lights": [], "cameras": [],
            "env": dict(ENV)}


# ------------------------------------------------------------------ geometría
def prim(pos, tri, nrm=None, uv=None, mat: str | None = None, face=None) -> dict:
    """Una primitiva comprobada: índices dentro, normales unitarias (si faltan, las de sus triángulos)."""
    from render3d.loaders import vertex_normals
    pos = np.asarray(pos, float).reshape(-1, 3)
    tri = np.asarray(tri, np.int64).reshape(-1, 3)
    if not np.isfinite(pos).all():
        raise ValueError("La malla tiene puntos que no son números")
    if len(tri) and (tri.min() < 0 or tri.max() >= len(pos)):
        raise ValueError("La malla tiene triángulos con puntos que no existen")
    if nrm is None or len(nrm) != len(pos):
        nrm = vertex_normals(pos, tri)
    else:
        nrm = np.asarray(nrm, float).reshape(-1, 3)
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = np.where(ln > 1e-9, nrm / np.maximum(ln, 1e-9), [0.0, 1.0, 0.0])
    uv = np.zeros((len(pos), 2)) if uv is None else np.asarray(uv, float).reshape(-1, 2)
    if len(uv) != len(pos):
        raise ValueError("Hay un número distinto de puntos y de UV")
    p = {"pos": pos, "nrm": nrm, "uv": uv, "tri": tri, "mat": mat}
    if face is not None:
        p["face"] = np.asarray(face, np.int64).reshape(-1)
        if len(p["face"]) != len(tri):
            raise ValueError("Hace falta un número de cara por triángulo")
    return p


def add_material(sc: dict, mat: dict, mid: str | None = None) -> str:
    mid = mid or new_id()
    sc["materials"][mid] = mat
    return mid


def add_texture(sc: dict, data: bytes, mime: str = "image/png", name: str = "", wrap: str = "repeat") -> str:
    tid = new_id()
    sc["textures"][tid] = {"name": name, "mime": mime, "data": data, "wrap": wrap if wrap == "clamp" else "repeat"}
    return tid


def add_object(sc: dict, prims, name: str = "Objeto", matrix=None, parent: str | None = None, oid: str | None = None) -> str:
    """Una malla nueva con su objeto. `prims`: una o varias de `prim()`. Devuelve el id del objeto."""
    mid = new_id()
    sc["meshes"][mid] = {"name": name, "prims": [prims] if isinstance(prims, dict) else list(prims)}
    return add_node(sc, mid, name, matrix, parent, oid)


def add_node(sc: dict, mesh: str | None, name: str = "Objeto", matrix=None, parent: str | None = None,
             oid: str | None = None) -> str:
    m = np.eye(4) if matrix is None else np.asarray(matrix, float).reshape(4, 4)
    n = {"id": oid or new_id(), "name": name, "mesh": mesh, "matrix": m.tolist(), "parent": parent, "visible": True}
    sc["nodes"].append(n)
    return n["id"]


def node(sc: dict, oid: str) -> dict | None:
    return next((n for n in sc["nodes"] if n["id"] == oid), None)


def children(doc: dict, ids) -> set[str]:
    """Los objetos y todo lo que llevan dentro."""
    out = set(ids)
    while True:
        more = {n["id"] for n in doc["nodes"] if n.get("parent") in out} - out
        if not more:
            return out
        out |= more


def world_matrices(sc: dict) -> dict:
    """{objeto: matriz en el mundo}. Un padre que falta cuenta como ninguno y un ciclo se corta."""
    by, out = {n["id"]: n for n in sc["nodes"]}, {}
    for n in sc["nodes"]:
        chain, cur = [], n
        while cur is not None and cur["id"] not in out and cur not in chain:
            chain.append(cur)
            cur = by.get(cur.get("parent"))
        m = out[cur["id"]] if cur is not None and cur["id"] in out else np.eye(4)
        for c in reversed(chain):
            m = m @ np.asarray(c["matrix"], float)
            out[c["id"]] = m
    return out


def visible_nodes(sc: dict, hidden=()) -> list[dict]:
    """Los objetos que se ven: ni ellos ni ninguno de sus padres están ocultos."""
    by = {n["id"]: n for n in sc["nodes"]}

    def ok(n):
        seen = set()
        while n is not None and n["id"] not in seen:
            if not n.get("visible", True) or n["id"] in hidden:
                return False
            seen.add(n["id"])
            n = by.get(n.get("parent"))
        return True
    return [n for n in sc["nodes"] if ok(n)]


def bbox(sc: dict, only=None) -> tuple[np.ndarray, np.ndarray] | None:
    """Caja en el mundo de lo que se ve (o solo de los objetos `only`), sin el fondo; None si no hay geometría."""
    wm, lo, hi = world_matrices(sc), np.full(3, np.inf), np.full(3, -np.inf)
    for n in visible_nodes(sc):
        if n["mesh"] not in sc["meshes"] or (n.get("role") == "backdrop" if only is None else n["id"] not in only):
            continue
        for p in sc["meshes"][n["mesh"]]["prims"]:
            if len(p["pos"]):
                w = p["pos"] @ wm[n["id"]][:3, :3].T + wm[n["id"]][:3, 3]
                lo, hi = np.minimum(lo, w.min(axis=0)), np.maximum(hi, w.max(axis=0))
    return (lo, hi) if np.isfinite(lo).all() else None


def problems(sc: dict) -> list[str]:
    """Lo que no cuadra dentro de la escena (referencias perdidas); vacío = todo bien."""
    out, ids = [], set()
    for n in sc["nodes"]:
        if n["id"] in ids:
            out.append(f"El objeto «{n['name']}» repite identificador.")
        ids.add(n["id"])
        if n["mesh"] is not None and n["mesh"] not in sc["meshes"]:
            out.append(f"A «{n['name']}» le falta su geometría.")
    for n in sc["nodes"]:
        if n.get("parent") and n["parent"] not in ids:
            out.append(f"«{n['name']}» está dentro de un grupo que no existe.")
    for me in sc["meshes"].values():
        if any(p.get("mat") and p["mat"] not in sc["materials"] for p in me["prims"]):
            out.append(f"A «{me['name']}» le falta un material.")
    for m in sc["materials"].values():
        for k, t in m.get("maps", {}).items():
            if t not in sc["textures"]:
                out.append(f"Al material «{m['name']}» le falta la textura «{k}».")
    return out


def from_pieces(mesh: dict, looks: dict | None = None, name: str = "Modelo", textures: dict | None = None) -> dict:
    """Escena desde una malla por piezas (`render3d.pick`): la prenda de FASHION o el vehículo de SIGNAGE.

    `looks` = {pieza: {"color", "metallic", "roughness"…}}; `textures` = {pieza: (bytes PNG, (x0, y0, x1, y1))} con el
    rectángulo en mm que cubre la imagen (fila 0 = arriba)."""
    shade = {"glass": "glass", "chrome": "chrome", "rubber": "rubber", "plastic": "plastic", "paint": "paint"}
    sc = new_scene()
    root = add_node(sc, None, name)
    for pid, pc in mesh["pieces"].items():
        if not len(pc["tri"]):
            continue
        lk = dict((looks or {}).get(pid) or {})
        kind = shade.get(lk.pop("shading", None) or pc.get("shading"))
        keep = {k: lk[k] for k in MATERIAL if k in lk and k != "maps"}
        if kind == "paint":
            keep.setdefault("color", pc.get("color") or "#F2F2F0")
        if kind is None:                               # tela
            keep = {"roughness": 0.92, "double_sided": True, "color": pc.get("color") or "#FFFFFF", **keep}
        m = material(kind, **{**keep, "name": pc.get("name") or pid})
        uv = np.zeros((len(pc["pos"]), 2))
        if textures and pid in textures:
            data, (x0, y0, x1, y1) = textures[pid]
            q = np.asarray(pc["uv"], float)
            uv = np.stack([(q[:, 0] - x0) / max(x1 - x0, 1e-9), (y1 - q[:, 1]) / max(y1 - y0, 1e-9)], axis=1)
            m["maps"] = {"base": add_texture(sc, data, "image/png", pid, "clamp")}
            m["color"] = "#FFFFFF"
        add_object(sc, prim(pc["pos"], pc["tri"], pc.get("nrm"), uv, add_material(sc, m)), pc.get("name") or pid,
                   parent=root)
    return sc
