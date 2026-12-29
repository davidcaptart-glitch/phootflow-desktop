"""La tinta bajo la piel: el tatuaje entra en el color de la piel; los poros, el relieve y el brillo quedan encima (numpy, sin Qt).

    sc2 = tattooed(sc, surface, [(patch, dibujo, opacidad), …], skin("#D9A98C"))      # se pinta con `render3d.pbr`, como cualquiera

No hay otro visor ni otro sombreador: es una escena normal de `render3d.scene`. Los triángulos con tatuaje pasan a una primitiva propia,
en su mismo sitio y con sus mismas normales, con una textura que ya lleva la tinta; lo demás se queda como estaba.

Cómo se ve la tinta (cicatrizada, orientativo y a ojo, no una predicción):
- se ve a través de la epidermis, que la tiñe y la oscurece lo mismo que a la piel (`veil`): en una piel oscura el blanco y los colores
  se apagan;
- un poco de luz vuelve antes de llegar al pigmento (`HAZE`): el negro no es negro del todo y se va al azul;
- la línea se abre unas décimas de milímetro (`SPREAD`).
"""
from __future__ import annotations

import copy

import cv2
import numpy as np

from render3d import scene as SC
from render3d import textures as TX
from sculpt import atlas as A
from tattoo.surface import Surface, SurfaceError

DERMIS = np.array([0.83, 0.62, 0.52])        # lo que devolvería la piel sin melanina, en lineal
HAZE = np.array([0.012, 0.016, 0.021])       # la luz que vuelve sin tocar el pigmento
SPREAD = 0.10                                # mm
SKIN_MM = 8.0                                # lo que mide una repetición de los poros
MAX_SIDE = 8192
TONES = {"1": "#F0D2BE", "2": "#E2B79C", "3": "#CB9574", "4": "#A87250", "5": "#7C4D34", "6": "#4E3024"}


def lin(c) -> np.ndarray:
    c = np.asarray(c, np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c) -> np.ndarray:
    c = np.clip(np.asarray(c, np.float32), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def _rgb(hexc: str) -> np.ndarray:
    return np.array([int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def under(skin_lin: np.ndarray, ink_lin: np.ndarray, k: np.ndarray) -> np.ndarray:
    """El color de la piel con tinta dentro (lineal). `k`: cuánta tinta hay, 0..1."""
    veil = np.clip(skin_lin / DERMIS, 0, 1)
    seen = HAZE * np.sqrt(veil) + (1 - HAZE) * veil * ink_lin
    return skin_lin * (1 - k) + seen * k


def pores() -> dict[str, bytes]:
    """{mapa: PNG} del relieve de la piel, sin costura; una repetición mide `SKIN_MM`."""
    rng = np.random.default_rng(11)
    a, b = TX._worley(rng, 26)                                                               # las plaquitas de la piel y los surcos entre ellas
    line = np.clip((b - a) / 0.22, 0, 1)
    c, _d = TX._worley(rng, 9)
    pore = np.clip(1 - c / 0.16, 0, 1)
    h = 0.55 * line + 0.18 * TX._fbm(rng, 16, 16, 4) - 0.9 * pore
    r = 0.50 + 0.10 * (1 - line) + 0.05 * TX._noise(rng, 12, 12) + 0.12 * pore
    return {"normal": TX._normal(h, 0.85), "orm": TX._orm(r)}


def skin(color: str = TONES["3"], **kw) -> dict:
    """El material de la piel, sin sus texturas (`add_skin` las pone)."""
    return SC.material(name="Piel", color=color, **{"roughness": 1.0, "ior": 1.4, "normal_scale": 0.55, **kw})


def add_skin(sc: dict, mat: dict) -> str:
    """La piel en la escena, con sus poros a tamaño real sobre cualquier malla."""
    p = pores()
    mat = {**copy.deepcopy(mat), "maps": {**{k: SC.add_texture(sc, d, name="Piel") for k, d in p.items()}, **mat.get("maps", {})}}
    mat["tex"] = SC.placement({"map": "real", "size": [SKIN_MM, SKIN_MM]})
    return SC.add_material(sc, mat)


# ------------------------------------------------------------------ hornear
def _spread(a: np.ndarray, ppmm: float) -> np.ndarray:
    """El dibujo con la línea abierta, premultiplicado y en lineal."""
    f = a.astype(np.float32) / 255
    f = np.dstack([lin(f[..., :3]) * f[..., 3:], f[..., 3]]).astype(np.float32)
    wide = max(SPREAD * ppmm, 0.3)
    m = int(np.ceil(4 * wide)) + 2                                                           # hasta donde llega la línea abierta: el último píxel, sin tinta
    f = cv2.copyMakeBorder(f, m, m, m, m, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    f = cv2.GaussianBlur(f, (0, 0), wide, borderType=cv2.BORDER_CONSTANT)
    f[[0, -1]] = f[:, [0, -1]] = 0                                                           # de ahí en adelante se repite el borde: con algo de tinta, una mancha
    return f


def inked(surface: Surface, layers, f: np.ndarray, at: np.ndarray, bar: np.ndarray, base: np.ndarray) -> np.ndarray:
    """El color (lineal) de esos puntos de la piel con todas las capas, de abajo arriba. f: triángulo de cada punto, y `bar` su sitio."""
    out = base
    for patch, img, ppmm, op in layers:
        order = np.argsort(patch.faces, kind="stable")
        ids = patch.faces[order]
        for turn in range(8):                                                                # un triángulo puede llevar dos trozos del dibujo
            i = np.searchsorted(ids, f) + turn
            ok = i < len(ids)
            ok[ok] = ids[i[ok]] == f[ok]
            if not ok.any():
                break
            q = np.einsum("nj,njk->nk", bar[ok], patch.at[order[i[ok]]])
            w, h = patch.size
            m = (img.shape[1] - w * ppmm[0]) / 2                                             # el margen de `_spread`
            x, y = (q[:, 0] + w / 2) * ppmm[0] + m - 0.5, (h / 2 - q[:, 1]) * ppmm[1] + m - 0.5
            s = A.sample(img, np.clip(x, 0, img.shape[1] - 1), np.clip(y, 0, img.shape[0] - 1)).astype(float)
            k = np.clip(s[:, 3:], 0, 1)
            out = out.copy()
            out[ok] = under(out[ok], np.clip(s[:, :3] / np.maximum(k, 1e-4), 0, 1), k * op)
    return out


def tattooed(sc: dict, surface: Surface, layers, ppmm: float = 10.0) -> dict:
    """La escena con los tatuajes. `layers`: [(patch, dibujo RGBA de `placement.art`, opacidad)], de abajo arriba; `ppmm`, los píxeles
    por milímetro de piel. La escena de partida no se toca: las mallas y texturas que no cambian se comparten."""
    layers = [(p, _spread(a, a.shape[1] / p.size[0]), (a.shape[1] / p.size[0], a.shape[0] / p.size[1]), op) for p, a, op in layers if op > 0]
    faces = np.unique(np.concatenate([p.faces for p, *_ in layers])) if layers else np.zeros(0, np.int64)
    out = {**sc, "materials": dict(sc["materials"]), "textures": dict(sc["textures"]), "meshes": dict(sc["meshes"]), "nodes": copy.deepcopy(sc["nodes"])}
    for part in surface.parts:
        mine = faces[(faces >= part["t0"]) & (faces < part["t0"] + part["nt"])]
        if not len(mine):
            continue
        nd = SC.node(out, part["node"])
        me = out["meshes"][nd["mesh"]]
        if me is sc["meshes"].get(nd["mesh"]):
            nd["mesh"], me = SC.new_id(), {**me, "prims": list(me["prims"])}
            out["meshes"][nd["mesh"]] = me
        p = sc["meshes"][SC.node(sc, part["node"])["mesh"]]["prims"][part["prim"]]
        own = mine - part["t0"]
        rest = np.ones(len(p["tri"]), bool)
        rest[own] = False
        new = _bake(out, surface, layers, p, own, mine, ppmm)
        me["prims"][part["prim"]] = {**p, "tri": p["tri"][rest], **({"face": p["face"][rest]} if "face" in p else {})}
        me["prims"].append(new)
    return out


def _bake(sc: dict, surface: Surface, layers, p: dict, own: np.ndarray, mine: np.ndarray, ppmm: float) -> dict:
    """La primitiva de la piel tatuada, con su material y su textura."""
    ids, vt = np.unique(surface.wt[mine], return_inverse=True)                               # unidos, para que las costuras no partan la textura
    while True:
        c, w, h = A.unfold(surface.p[ids], vt.reshape(-1, 3), ppmm)
        if max(w, h) <= MAX_SIDE:
            break
        ppmm *= 0.95 * MAX_SIDE / max(w, h)
        if ppmm < 0.5:
            raise SurfaceError("El tatuaje es demasiado grande para verlo en detalle.")
    mat = sc["materials"].get(p.get("mat")) or SC.material()
    tint = lin(_rgb(mat["color"]))
    src = _base_of(sc, mat)
    page, hit = np.zeros((h * w, 3), np.float32), np.zeros(h * w, np.uint8)
    uvs = p["uv"][p["tri"][own]] if src is not None else None
    for f, at, bar in A.pixels(c, w):
        base = np.repeat(tint[None], len(f), axis=0).astype(float)
        if src is not None:
            q = np.einsum("nj,njk->nk", bar, uvs[f]) @ SC.tex_matrix(mat["tex"]).T + mat["tex"]["offset"]
            q = np.mod(q, 1.0) * src.shape[1::-1] - 0.5
            base = base * lin(A.sample(src, np.clip(q[:, 0], 0, None), np.clip(q[:, 1], 0, None)) / 255)
        page[at] = inked(surface, layers, mine[f], at, bar, base)
        hit[at] = 1
    img = (srgb(page).reshape(h, w, 3) * 255 + 0.5).astype(np.uint8)
    _d, near = cv2.distanceTransformWithLabels(1 - hit.reshape(h, w), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    of = np.zeros(int(near.max()) + 1, np.int64)                                            # fuera de cada trozo, el color de al lado
    of[near.reshape(-1)[hit > 0]] = np.nonzero(hit)[0]
    img = img.reshape(-1, 3)[of[near.reshape(-1)]].reshape(h, w, 3)
    data = cv2.imencode(".png", img[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 3])[1].tobytes()

    m = copy.deepcopy(mat)
    m["name"], m["color"] = f"{mat['name']} con tatuaje", "#FFFFFF"
    m["maps"]["base"] = SC.add_texture(sc, data, name="Tatuaje", wrap="clamp")
    m["maps"].pop("orm", None)
    m["roughness"] = mat["roughness"] if "orm" not in mat["maps"] else mat["roughness"] * _mean_rough(sc, mat)
    m["tex"] = SC.placement()
    uv = c / [w, h]
    keep = src is None and mat["tex"]["map"] == "real"
    if keep:                                                                                 # los poros, a su mismo tamaño: la textura ya va en mm
        k = [w / ppmm / mat["tex"]["size"][0], h / ppmm / mat["tex"]["size"][1]]
        m["detail"] = SC.placement({"scale": k})
    else:
        for k in ("normal", "occlusion"):
            m["maps"].pop(k, None)
    mid = SC.add_material(sc, SC.material(**m))
    nrm = p["nrm"][p["tri"][own]].reshape(-1, 3)
    pos = p["pos"][p["tri"][own]].reshape(-1, 3)
    return SC.prim(pos, np.arange(len(pos)).reshape(-1, 3), nrm, uv.reshape(-1, 2), mid)


def _base_of(sc: dict, mat: dict):
    t = sc["textures"].get(mat["maps"].get("base", ""))
    if t is None:
        return None
    im = cv2.imdecode(np.frombuffer(t["data"], np.uint8), cv2.IMREAD_COLOR)
    return None if im is None else im[..., ::-1].copy()


def _mean_rough(sc: dict, mat: dict) -> float:
    im = _base_of(sc, {"maps": {"base": mat["maps"]["orm"]}})
    return 1.0 if im is None else float(im[..., 1].mean() / 255)
