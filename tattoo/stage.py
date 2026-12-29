"""El modelo abierto en «Probar en 3D»: sitio, tinta, deformación en colores y zonas sin datos, para el visor común (sin Qt).

    st = open_stage(m)                                  # el cuerpo, un escaneo, un personaje o un objeto
    a = st.hit(origen, dirección, piel)                 # el sitio bajo el ratón, o None
    lk = look(dibujo, patch.size, color de la piel)     # la tinta, lista para la tarjeta gráfica
    sc = st.scene([(patch, lk)], postura, tono)         # se pinta con `render3d`, como cualquiera

Aquí el tatuaje es una calcomanía pegada a los triángulos de la piel, con el mismo color que `ink.under`: cambiar el dibujo es cambiar una
textura, y doblar el brazo es mover puntos. Por eso se ve al momento. `ink.tattooed`, que lo hornea en la piel, queda para sacar el
modelo fuera.
"""
from __future__ import annotations

import functools
import os

import cv2
import numpy as np

from render3d import scene as SC
from tattoo import ink as I
from tattoo import placement as PL
from tattoo.surface import Patch, Surface, SurfaceError, from_scene

INK = "tinta"                                # el objeto de la escena que lleva los tatuajes
NO_DATA = "Sin datos"                        # el material con el que un escaneo marca lo que no vio
UNITS = {"mm": "Milímetros", "cm": "Centímetros", "m": "Metros", "in": "Pulgadas"}
LIFT = 0.06                                  # mm que la tinta queda por encima de la piel, para que la tarjeta no dude
SIDE, DRAFT = 2048, 768                      # px del dibujo: el bueno y el de mientras se trabaja
RAMP = ((0.0, "#22C55E"), (0.04, "#22C55E"), (PL.NOTICE, "#F0C020"), (0.14, "#F08A24"), (PL.STRONG, "#E5282D"), (0.26, "#E5282D"))
STRIPE = 9.0                                 # mm de cada raya de «Sin datos»
MAX_BYTES = 400 * 1024 * 1024
_LIN = I.lin(np.arange(256) / 255).astype(np.float32)


# ------------------------------------------------------------------ abrir
def read_model(path: str, units: str | None = None) -> tuple[dict, dict]:
    """(escena en mm, ficha de `library.models3d`). `units`: las que ha dicho la persona si el archivo no las trae."""
    from library import models3d as M3
    from tattoo import store as TS
    try:
        if os.path.getsize(path) > MAX_BYTES:
            raise SurfaceError("Ese modelo pesa demasiado para probar tatuajes en él.")
    except OSError as e:
        raise SurfaceError(TS.ELSEWHERE if path.endswith(TS.SEALED) else "No se encuentra el archivo del modelo.") from e
    with TS.readable(path) as p:                                                             # un escaneo va cifrado
        m, sc = M3.read(p, want_scene=True)
    if m["error"] or sc is None:
        raise SurfaceError(_why(m["error"]))
    if not m["units"]:
        k = M3.UNITS_MM.get(units or "", 1.0)
        m["asked"] = True
        for n in sc["nodes"]:
            if n["parent"] is None:
                n["matrix"] = (np.diag([k, k, k, 1.0]) @ np.asarray(n["matrix"], float)).tolist()
    if m["format"] in M3.Z_UP:
        turn = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])
        for n in sc["nodes"]:
            if n["parent"] is None:
                n["matrix"] = (turn @ np.asarray(n["matrix"], float)).tolist()
    sc["lights"], sc["cameras"] = [], []
    return sc, m


def _why(error: str) -> str:
    """Lo que dice el lector del archivo, para quien no sabe qué es un bloque ni un JSON."""
    if not error:
        return "Ese archivo no tiene una superficie que se pueda usar aquí."
    if any(x in error.lower() for x in ("mal formad", "json", "bloque", "longitud", "ni binario", "gltf")):
        return f"Ese archivo está dañado, incompleto o no es un modelo 3D. Vuelve a exportarlo o a copiarlo.\n\nDetalle: {error}"
    return error


def size_mm(sc: dict) -> list[float]:
    box = SC.bbox(sc)
    return [0.0, 0.0, 0.0] if box is None else [float(v) for v in box[1] - box[0]]


def open_stage(m: dict):
    """El modelo del proyecto, listo. Comprueba que es de una persona adulta."""
    PL.usable(m)
    return BodyStage(m) if isinstance(m.get("body"), dict) else FileStage(m)


class _Stage:
    moves = False                            # si se le pueden doblar las articulaciones

    def posed(self, pose=None) -> Surface:
        return self.surface

    def _normals(self, pose, faces) -> np.ndarray:
        s = self.posed(pose)
        return s.n[s.wt[faces]]

    def allowed(self, tri: int) -> bool:
        return True

    def hit(self, origin, direction, posed: Surface | None = None) -> dict | None:
        """El sitio de la piel bajo un rayo, derecho según el modelo de pie. None fuera del modelo, sobre la ropa o donde no hay datos.
        `posed`: la piel en la postura que se está viendo."""
        from render3d.pick import ray_hit
        d = np.asarray(direction, float)
        s = posed or self.surface
        h = ray_hit(s.pos, s.tri, np.asarray(origin, float), d / max(np.linalg.norm(d), 1e-30))
        if h is None or not self.allowed(int(h[0])):
            return None
        try:
            return self.surface.anchor(h[0], (1 - h[1] - h[2], h[1], h[2]))
        except SurfaceError:
            return None

    def lay(self, p: dict, quick: bool = False) -> Patch:
        return PL.lay(self.surface, p, quick)

    def report(self, patch, picture=None, pose=None) -> dict:
        return PL.report(patch, picture)

    def scene(self, layers=(), pose=None, tone: str = "3") -> dict:
        """`layers`: [(patch, `look` o `strain`)], de abajo arriba."""
        sc = self._base(pose, tone)
        if not layers:
            return sc
        sc = {**sc, "materials": dict(sc["materials"]), "textures": dict(sc["textures"]), "meshes": dict(sc["meshes"]), "nodes": list(sc["nodes"])}
        s = self.posed(pose)
        lo, hi = s.p.min(axis=0), s.p.max(axis=0)
        prims = []
        for i, (patch, lk) in enumerate(layers):
            if not len(patch.faces):
                continue
            mid = f"tinta-{i}"
            sc["textures"][mid] = lk["texture"]
            mat = SC.material(name="Tatuaje", color="#FFFFFF", roughness=self.rough, ior=1.4, alpha="blend", maps={"base": mid}, normal_scale=0.55)
            if self.pores:
                mat["maps"]["normal"] = self.pores
                mat["detail"] = SC.placement({"scale": [patch.size[0] / I.SKIN_MM, patch.size[1] / I.SKIN_MM]})
            sc["materials"][mid] = mat
            prims.append(_decal(s, self._normals(pose, patch.faces), patch, lk["pad"], LIFT * (1 + 0.5 * i), lo, hi, mid))
        if prims:
            sc["meshes"]["tinta"] = {"name": "Tatuajes", "prims": prims}
            SC.add_node(sc, "tinta", "Tatuajes", oid=INK)
        return sc


def _decal(s: Surface, nrm, patch: Patch, pad, lift: float, lo, hi, mat: str) -> dict:
    """Los triángulos del dibujo, un pelo por encima. Los dos puntos sueltos del final hacen que todas las capas tengan el mismo centro:
    el visor pinta lo transparente por distancia, y así conserva el orden en que se le dan."""
    pos = s.pos[s.tri[patch.faces]] + nrm * lift
    w, h = patch.size
    u = (patch.at * [1, -1] + [w / 2, h / 2]) / [w, h]
    u = u * (1 - 2 * np.asarray(pad)) + pad
    n = 3 * len(pos)
    tri = np.concatenate([np.arange(n).reshape(-1, 3), [[n, n, n], [n + 1, n + 1, n + 1]]])
    return SC.prim(np.concatenate([pos.reshape(-1, 3), [lo, hi]]), tri, np.concatenate([nrm.reshape(-1, 3), [[0, 1.0, 0]] * 2]),
                   np.concatenate([np.clip(u, -1, 2).reshape(-1, 2), [[-1, -1]] * 2]), mat)


@functools.lru_cache(maxsize=1)
def _pores() -> dict:
    return I.pores()


class BodyStage(_Stage):
    """El cuerpo común de PhootFlow: se articula."""
    moves = True
    rough = 0.55

    def __init__(self, m: dict):
        from tattoo.body import Body
        self.map, self.body = m, Body(m)
        self.surface = self.body.surface
        self._covered = self.body._model(None)["covered"]
        self._posed: tuple = (None, None)
        self._bases: dict = {}
        self._pores = {k: {"data": d, "mime": "image/png", "name": "Piel", "wrap": "repeat"} for k, d in _pores().items()}
        self.pores = "piel-normal"

    def tint(self, _patch, tone: str) -> np.ndarray:
        return I.lin(I._rgb(I.TONES[tone]))

    def posed(self, pose=None) -> Surface:
        from body3d import pose as BP
        k = BP.clean(pose or {})
        if not k:
            return self.surface
        if self._posed[0] != k:
            self._posed = (k, self.body.posed(k))
        return self._posed[1]

    def _normals(self, pose, faces):
        d = self.body._model(pose or None)["skin"]
        return d["nrm"][d["tri"][faces]]

    def allowed(self, tri: int) -> bool:
        return not self._covered[tri]

    def lay(self, p, quick=False):
        return self.body.lay(p, quick)

    def report(self, patch, picture=None, pose=None):
        return self.body.report(patch, picture, pose or None)

    def _base(self, pose, tone):
        from body3d import pose as BP
        k = BP.clean(pose or {})
        if self._bases.get("k") != k:                                                        # la misma malla mientras no cambie la postura: no se vuelve a subir
            sc = self.body.scene((), k or None, I.skin())
            n = next(x for x in sc["nodes"] if x["name"] == "Piel")
            self._bases.update(k=k, sc=sc, mat=sc["meshes"][n["mesh"]]["prims"][0]["mat"])
        sc, mid = self._bases["sc"], self._bases["mat"]
        mat = I.skin(I.TONES[tone])
        mat["maps"] = {x: f"piel-{x}" for x in self._pores}
        mat["tex"] = SC.placement({"map": "real", "size": [I.SKIN_MM, I.SKIN_MM]})
        return {**sc, "materials": {**sc["materials"], mid: mat}, "textures": {**sc["textures"], **{f"piel-{x}": t for x, t in self._pores.items()}}}


class FileStage(_Stage):
    """Un archivo: la forma es la que es. Lo que el escaneo no vio va rayado."""
    rough, pores = 0.55, None

    def __init__(self, m: dict):
        self.map = m
        sc, self.info = read_model(m["path"], m.get("units"))
        self.sc = sc
        bad = {mid for mid, x in sc["materials"].items() if x["name"].strip().lower() == NO_DATA.lower()}
        no = {(n["id"], k): np.ones(len(p["tri"]), bool) for n in sc["nodes"] if n["mesh"] in sc["meshes"]
              for k, p in enumerate(sc["meshes"][n["mesh"]]["prims"]) if p["mat"] in bad}
        self.surface = from_scene(sc, no)
        self.has_gaps = bool(no)
        if bad:
            t = SC.add_texture(sc, _stripes(), name=NO_DATA)
            for mid in bad:
                sc["materials"][mid] = SC.material(name=NO_DATA, color="#FFFFFF", roughness=0.9, maps={"base": t},
                                                   tex=SC.placement({"map": "real", "size": [STRIPE * 2, STRIPE * 2]}))
        self.photo = any(x["maps"].get("base") for mid, x in sc["materials"].items() if mid not in bad)
        self._bad, self._means = bad, {}
        self._nrm = self._all_normals()

    def _all_normals(self) -> np.ndarray:
        wm, out = SC.world_matrices(self.sc), []
        for part in self.surface.parts:
            p = self.sc["meshes"][SC.node(self.sc, part["node"])["mesh"]]["prims"][part["prim"]]
            n = p["nrm"] @ np.linalg.inv(wm[part["node"]][:3, :3])
            out.append(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))
        return np.concatenate(out)

    def _normals(self, pose, faces):
        return self._nrm[self.surface.tri[faces]]

    def tint(self, patch, tone):
        """El color de la piel ahí: el tono elegido o, en un escaneo con su color, el de la foto."""
        if not self.photo or patch is None or not len(patch.faces):
            return I.lin(I._rgb(I.TONES[tone]))
        s, got = self.surface, []
        for part in s.parts:
            f = patch.faces[(patch.faces >= part["t0"]) & (patch.faces < part["t0"] + part["nt"])] - part["t0"]
            p = self.sc["meshes"][SC.node(self.sc, part["node"])["mesh"]]["prims"][part["prim"]]
            mat = self.sc["materials"].get(p["mat"])
            if not len(f) or mat is None:
                continue
            base = I.lin(I._rgb(mat["color"]))
            key = mat["maps"].get("base")
            if key and key not in self._means:
                self._means[key] = I._base_of(self.sc, mat)
            src = self._means.get(key) if key else None
            if src is not None:
                q = p["uv"][p["tri"][f]].mean(axis=1) % 1.0 * [src.shape[1] - 1, src.shape[0] - 1]
                c = src[q[:, 1].astype(int), q[:, 0].astype(int)]
                got.append((len(f), base * np.median(_LIN[c], axis=0)))
            else:
                got.append((len(f), base))
        if not got:
            return I.lin(I._rgb(I.TONES[tone]))
        k = np.array([g[0] for g in got], float)
        return (np.array([g[1] for g in got]) * k[:, None]).sum(axis=0) / k.sum()

    def _base(self, pose, tone):
        sc = self.sc
        if self.photo:
            return sc
        mats = {k: (v if k in self._bad else SC.material(name=v["name"], color=I.TONES[tone], roughness=0.55, ior=1.4, double_sided=v["double_sided"]))
                for k, v in sc["materials"].items()}
        mats[""] = SC.material(name="Piel", color=I.TONES[tone], roughness=0.55, ior=1.4)
        me = {k: {**x, "prims": [p if p["mat"] in mats else self._plain(p) for p in x["prims"]]} for k, x in sc["meshes"].items()}
        return {**sc, "materials": mats, "meshes": me}

    def _plain(self, p: dict) -> dict:
        """La misma primitiva con el material de la piel: siempre el mismo objeto, para no volver a subirla."""
        got = self._means.get(id(p))
        if got is None or got[0] is not p:
            got = self._means[id(p)] = (p, {**p, "mat": ""})
        return got[1]


def _stripes() -> bytes:
    y, x = np.mgrid[:64, :64]
    k = ((x + y) % 64 < 32)[..., None]
    im = np.where(k, np.array([92, 86, 80]), np.array([66, 60, 55])).astype(np.uint8)
    return cv2.imencode(".png", im)[1].tobytes()


# ------------------------------------------------------------------ lo que se pega
def _texture(rgba: np.ndarray) -> dict:
    data = cv2.imencode(".png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()
    return {"data": data, "mime": "image/png", "name": "Tatuaje", "wrap": "clamp"}


def _margin(w: int, h: int, wide: float = 0.0) -> int:
    """Píxeles sin tinta alrededor del dibujo. Fuera de la textura se repite su borde: tiene que estar limpio también en las copias
    reducidas con las que se ve de lejos, o la tinta que llega al borde sale como una mancha."""
    return max(int(np.ceil(4 * wide)) + 2, int(np.ceil(max(w, h) / 16)))


def ppmm(size, side: int = SIDE) -> float:
    """Los píxeles por milímetro con los que se pinta un dibujo de ese tamaño."""
    return min(side / max(size), 24.0)


def look(picture: np.ndarray, size, tint: np.ndarray, opacity: float = 1.0, wrong: bool = False) -> dict:
    """La tinta cicatrizada en esa piel, como textura con transparencia. `wrong`: en rojo, donde no se puede colocar."""
    h, w = picture.shape[:2]
    k = picture[..., 3:].astype(np.float32) / 255
    if wrong:
        c = np.broadcast_to(np.float32([0.75, 0.02, 0.03]), (h, w, 3)) * k
    else:
        c = _LIN[picture[..., :3]] * k
    wide = max(I.SPREAD * w / size[0], 0.3)
    m = _margin(w, h, wide)
    f = cv2.copyMakeBorder(np.dstack([c, k]), m, m, m, m, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    f = cv2.GaussianBlur(f, (0, 0), wide, borderType=cv2.BORDER_CONSTANT)
    a = f[..., 3:]
    far = cv2.blur(cv2.resize(f, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA) if min(h, w) > 64 else f, (9, 9))
    far = cv2.resize(far, f.shape[1::-1], interpolation=cv2.INTER_LINEAR)                    # el color de la tinta sigue fuera de la línea: sin halo al alejarse
    c = np.where(a > 0.02, f[..., :3] / np.maximum(a, 0.02), far[..., :3] / np.maximum(far[..., 3:], 1e-4))
    if not wrong:
        veil = np.clip(np.asarray(tint, np.float32) / I.DERMIS, 0, 1).astype(np.float32)
        c = np.float32(I.HAZE * np.sqrt(veil)) + np.float32((1 - I.HAZE) * veil) * np.clip(c, 0, 1)
    rgb = _SRGB[(np.clip(c, 0, 1) * 4095 + 0.5).astype(np.int32)]
    out = np.dstack([rgb, (np.clip(a, 0, 1) * 255 * opacity + 0.5).astype(np.uint8)])
    return {"texture": _texture(out), "pad": (m / (w + 2 * m), m / (h + 2 * m))}


_SRGB = (I.srgb(np.arange(4096) / 4095) * 255 + 0.5).astype(np.uint8)


def strain(patch: Patch, picture: np.ndarray | None = None, posed: Surface | None = None, wide: int = 384) -> dict:
    """Cuánto cambia el dibujo en cada sitio, en colores (`RAMP`): verde, bien; amarillo, un poco; rojo, mucho. `posed`: la piel doblada."""
    w, h = patch.size
    f = patch.raster(max(w, h) / wide)
    s = patch.stretch(posed)
    v = np.maximum(s[:, 0], 1 / np.maximum(s[:, 1], 1e-6)) - 1
    v = np.clip(v, 0, RAMP[-1][0])
    on = (f >= 0).astype(np.float32)
    im = np.where(f >= 0, v[f], 0).astype(np.float32) if len(v) else on
    sig = wide / 60
    im = cv2.GaussianBlur(im, (0, 0), sig) / np.maximum(cv2.GaussianBlur(on, (0, 0), sig), 1e-3)
    keys = np.array([k for k, _c in RAMP])
    cols = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for _k, c in RAMP], float)
    rgb = np.stack([np.interp(im, keys, cols[:, i]) for i in range(3)], -1).round().astype(np.uint8)
    a = on
    if picture is not None:                                                                  # solo por donde va el dibujo, con lo que encierra
        k = cv2.resize(picture[..., 3], f.shape[::-1], interpolation=cv2.INTER_AREA)
        r = max(1, round(2.0 * wide / max(w, h))) * 2 + 1
        ink = cv2.dilate((k > 8).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r, r)))
        out = cv2.copyMakeBorder(ink, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
        cv2.floodFill(out, None, (0, 0), 2)
        a = a * cv2.GaussianBlur((out[1:-1, 1:-1] != 2).astype(np.float32), (0, 0), 1.2)
    m = _margin(a.shape[1], a.shape[0])
    im = cv2.copyMakeBorder(np.dstack([rgb, (a * 205).astype(np.uint8)]), m, m, m, m, cv2.BORDER_REPLICATE)
    im[:m, :, 3] = im[-m:, :, 3] = 0
    im[:, :m, 3] = im[:, -m:, 3] = 0
    return {"texture": _texture(im), "pad": (m / im.shape[1], m / im.shape[0])}
