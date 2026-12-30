"""El estudio de resistencia de una pieza del proyecto (D-552): de la escena a la pieza, sus caras, el encargo, el resultado guardado y lo que se dice de él. Sin Qt.

El caso va en el proyecto (`doc["studies"]` = {objeto: caso}, `doc["study_on"]` = cuál). Una cara se guarda como un punto y hacia dónde mira, en mm de la pieza: sigue
valiendo si la malla cambia, y si la cara ya no está se dice. El resultado no va en el proyecto: se guarda aparte con la huella de todo lo que lo decide, así que solo
aparece si nada ha cambiado (y vuelve al deshacer)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import uuid
from dataclasses import dataclass

import numpy as np

import engineering.case as C
import engineering.mesher as MS
import engineering.strength as ST
import engineering.trust as TR
from cinematics.model import CinemaError
from render3d import scene as SC

VERSION, KEEP = 1, 30                                   # resultados que se conservan en el equipo
G = 9.80665
FAR = .02                                              # cuánto puede haberse movido una cara y seguir siendo la misma, por el tamaño de la pieza
DIRS = {"down": ("Hacia abajo", (0, -1, 0)), "up": ("Hacia arriba", (0, 1, 0)), "push": ("Empuja la cara", None), "pull": ("Tira de la cara", None),
        "left": ("Hacia la izquierda", (-1, 0, 0)), "right": ("Hacia la derecha", (1, 0, 0)), "front": ("Hacia delante", (0, 0, 1)), "back": ("Hacia atrás", (0, 0, -1))}
STRESS = ("#2B4C9B", "#2F7FC1", "#35AEBB", "#4DBE86", "#8CCB4E", "#D9D13C", "#F2AE2E", "#EC7426", "#D7322C")
PIECE, HELD, LOADED = "#AEB6C4", "#2F7FC1", "#E8A93A"
OPEN = "Esta pieza no está cerrada del todo, y sin un volumen no se puede calcular. Repásala en Forms."
CURVED = "Una cara curva mira a todos lados: elige hacia dónde va la fuerza."


def num(v: float, digits: int = 3) -> str:
    """Una cifra con las que importan, con coma y los miles separados."""
    if v is None or not np.isfinite(v):
        return "–"
    if v == 0:
        return "0"
    d = max(0, digits - 1 - int(np.floor(np.log10(abs(v)))))
    s = f"{v:,.{min(d, 6)}f}".replace(",", " ").replace(".", ",")
    return s.rstrip("0").rstrip(",") if "," in s else s


# ------------------------------------------------------------------ la pieza
@dataclass
class Piece:
    """`pos`/`tri` cosidas, con los ejes y las medidas de la escena pero sin su sitio (`off`); `back` lleva un punto de la escena a los mm de la pieza."""
    id: str
    name: str
    pos: np.ndarray
    tri: np.ndarray
    off: np.ndarray
    turn: np.ndarray

    @property
    def size(self) -> float:
        return float(np.ptp(self.pos, axis=0).max())

    def local(self, p) -> list:
        return (np.linalg.inv(self.turn) @ (np.asarray(p, float) - self.off)).tolist()

    def local_way(self, n) -> list:
        v = self.turn.T @ np.asarray(n, float)
        return (v / (np.linalg.norm(v) or 1)).tolist()


def solids(sc: dict) -> list[tuple[str, str]]:
    """[(objeto, nombre)] de lo que tiene forma propia, sin el fondo."""
    by = {n["id"]: n for n in sc["nodes"]}
    out = []
    for n in sc["nodes"]:
        top = n
        while top.get("parent") in by:
            top = by[top["parent"]]
        if n.get("mesh") and top.get("role") != "backdrop":
            out.append((n["id"], n["name"]))
    return out


def piece(sc: dict, nid: str) -> Piece | None:
    n = SC.node(sc, nid)
    if n is None or not n.get("mesh"):
        return None
    m = np.asarray(SC.world_matrices(sc)[nid], float)
    ps, ts, at = [], [], 0
    for p in sc["meshes"][n["mesh"]]["prims"]:
        ps.append(np.asarray(p["pos"], float))
        ts.append(np.asarray(p["tri"], np.int64) + at)
        at += len(ps[-1])
    turn = m[:3, :3]
    pos, tri = MS.weld(np.vstack(ps) @ turn.T, np.vstack(ts))
    if np.linalg.det(turn) < 0:
        tri = tri[:, [0, 2, 1]]
    return Piece(nid, n["name"], pos, tri, m[:3, 3].copy(), turn)


# ------------------------------------------------------------------ las caras
def spot(pc: Piece, point, normal) -> dict:
    """Lo que se guarda de una cara tocada en la escena."""
    return {"id": uuid.uuid4().hex[:8], "at": pc.local(point), "n": pc.local_way(normal)}


def seed(pc: Piece, s: dict) -> int | None:
    """Un triángulo de esa cara, o None si ya no está."""
    try:
        at = pc.turn @ np.asarray(s["at"], float)
        n = np.linalg.inv(pc.turn).T @ np.asarray(s["n"], float)
        n /= np.linalg.norm(n)
    except (KeyError, TypeError, ValueError):
        return None
    nn, _a = MS.normals(pc.pos, pc.tri)
    ok = np.flatnonzero(nn @ n > .7)
    if not len(ok):
        return None
    d, k = MS._distance(at[None], *(pc.pos[pc.tri[ok, i]] for i in range(3)))
    return int(ok[k[0]]) if d[0] <= FAR * pc.size else None


def face_of(pc: Piece, s: dict) -> np.ndarray:
    k = seed(pc, s)
    return np.zeros(0, int) if k is None else MS.face(pc.pos, pc.tri, k)


def about(pc: Piece, tris) -> tuple[np.ndarray, np.ndarray, float]:
    """(su centro, hacia dónde mira de media, su área)."""
    n, a = MS.normals(pc.pos, pc.tri[tris])
    c = pc.pos[pc.tri[tris]].mean(1)
    return (c * a[:, None]).sum(0) / a.sum(), (n * a[:, None]).sum(0) / a.sum(), float(a.sum())


def vector(pc: Piece, f: dict) -> np.ndarray:
    """La fuerza en N, en los ejes de la escena."""
    way = DIRS.get(f.get("dir"), DIRS["down"])[1]
    if way is None:
        t = face_of(pc, f)
        n = about(pc, t)[1] if len(t) else np.zeros(3)
        if np.linalg.norm(n) < .5:
            raise CinemaError(CURVED)
        way = n / np.linalg.norm(n) * (-1 if f["dir"] == "push" else 1)
    return np.asarray(way, float) * float(f["newtons"])


def touch(c: dict, pc: Piece, kind: str, point, normal) -> dict:
    """Otro caso con esa cara añadida, o quitada si ya estaba. `kind`: «holds» o «forces»."""
    c = C.clean(c)
    s = spot(pc, point, normal)
    mine = seed(pc, s)
    for other in ("holds", "forces"):
        for x in list(c[other]):
            if mine is not None and mine in face_of(pc, x):
                if other != kind:
                    raise CinemaError("Esa cara ya está sujeta: ahí la fuerza no haría nada." if other == "holds" else "Esa cara ya lleva una fuerza. Quítala antes para sujetarla.")
                c[kind].remove(x)
                return c
    c[kind].append(s if kind == "holds" else {**s, "newtons": None, "dir": "down"})
    return c


# ------------------------------------------------------------------ el encargo
def missing(c: dict, pc: Piece | None) -> list[str]:
    """Lo que falta para calcular, en palabras."""
    out = C.missing({**c, "part": pc.id if pc else ""})
    if any(not (C._number(f.get("newtons")) or 0) > 0 for f in c["forces"]):
        out.append("cuánta fuerza")
    if pc is not None and any(seed(pc, s) is None for s in (*c["holds"], *c["forces"])):
        out.append("volver a elegir una cara que ya no está")
    return out


def level(c: dict) -> str:
    return c.get("level") if c.get("level") in ST.LEVELS else "normal"


def order(c: dict, pc: Piece) -> dict:
    """Lo que recibe `strength.Job`."""
    if not MS.closed(pc.tri):
        raise CinemaError(OPEN)
    return dict(material={k: C.value(c, "material", k) for k in C.NEEDED}, holds=[{"seed": seed(pc, h)} for h in c["holds"]],
                forces=[{"seed": seed(pc, f), "force": vector(pc, f).tolist()} for f in c["forces"]], level=level(c))


def key(c: dict, pc: Piece | None) -> str:
    """La huella de todo lo que decide el resultado; vacía si falta algo."""
    if pc is None or missing(c, pc):
        return ""
    try:
        o = order(c, pc)
    except CinemaError:
        return ""
    h = hashlib.sha256(json.dumps([VERSION, ST.version(), o], sort_keys=True).encode())
    h.update(np.round(pc.pos, 6).tobytes())
    h.update(pc.tri.tobytes())
    return h.hexdigest()[:24]


# ------------------------------------------------------------------ los resultados, en el equipo
def _folder(cfg: str) -> str:
    return os.path.join(cfg, "engineering", "resultados")


def save(cfg: str, k: str, r: dict, info: dict) -> None:
    d = _folder(cfg)
    os.makedirs(d, exist_ok=True)
    small = {**{x: v for x, v in r.items() if x not in ST.BIG}, "info": {**info, "when": time.time()}}
    for name, put in ((k + ".npz", lambda f: np.savez_compressed(f, **{x: np.asarray(r[x], np.float32) if x in ("moves", "mises") else r[x] for x in ST.BIG})),
                      (k + ".json", lambda f: f.write(json.dumps(small).encode()))):
        tmp = os.path.join(d, name + ".tmp")
        with open(tmp, "wb") as f:
            put(f)
        os.replace(tmp, os.path.join(d, name))
    old = sorted((f for f in os.listdir(d) if f.endswith(".json")), key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)[KEEP:]
    for f in old:                                      # se pueden volver a calcular
        for g in (f, f[:-5] + ".npz"):
            try:
                os.remove(os.path.join(d, g))
            except OSError:
                pass


def load(cfg: str, k: str) -> dict | None:
    p = os.path.join(_folder(cfg), k or "-")
    try:
        with open(p + ".json", encoding="utf-8") as f:
            r = json.load(f)
        with np.load(p + ".npz") as z:
            return {**r, **{x: z[x] for x in ST.BIG}}
    except (OSError, ValueError, KeyError):
        return None


def before(cfg: str, project: str, part: str) -> list[dict]:
    """Los cálculos de esa pieza, el último primero, sin sus mallas."""
    d, out = _folder(cfg), []
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if f.endswith(".json"):
            try:
                with open(os.path.join(d, f), encoding="utf-8") as h:
                    r = json.load(h)
                if (r["info"]["project"], r["info"]["part"]) == (project, part):
                    out.append({**r, "key": f[:-5]})
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return sorted(out, key=lambda r: -r["info"]["when"])


# ------------------------------------------------------------------ lo que se dice
def load_text(c: dict) -> str:
    fs = [f for f in c["forces"] if C._number(f.get("newtons"))]
    if not fs:
        return "–"
    return "; ".join(f"{num(f['newtons'], 4)} N {DIRS.get(f.get('dir'), DIRS['down'])[0].lower()} (unos {num(f['newtons'] / G, 2 if f['newtons'] < 980 else 3)} kg)" for f in fs)


def weight(c: dict, r: dict) -> float | None:
    """En gramos, si la densidad está confirmada."""
    d = C.value(c, "material", "density")
    return None if d is None else r["volume"] / 1000 * d


def say(c: dict, r: dict) -> dict:
    """{kind ok|warn|error, head, more, margin, peak, near, why}: qué se puede decir del resultado. `peak` es la cifra que vale; `near`, si solo vale lejos de donde se
    sujeta y se carga. El margen solo sale si el resultado se da por bueno."""
    limit, whole, rest = C.value(c, "material", "limit"), r["verdict"], r["rest"]
    top, calm = r["peaks"][-1], r["calm"][-1]
    if whole["ok"]:
        return dict(kind="ok", head="No llega a ceder", more=f"Lo más cargado llega a {num(top)} MPa y este material cede a {num(limit)} MPa.", margin=whole["margin"], peak=top, near=False,
                    why=[f"Con la última malla, más fina, cambia un {num(whole['change'] * 100, 2)} %."])
    bad = r["spots"]                                       # donde la cifra no significa nada, tampoco dice que se rompa
    for v, p, series, near, no in ((whole, top, r["peaks"], False, bad["top"]), (rest, calm, r["calm"], True, bad["calm"])):
        if limit and not no and TR.settles(series)[0] and p > limit:
            return dict(kind="error", head="Pasa de lo que aguanta", more=f"Llega a {num(p)} MPa y este material cede a {num(limit)} MPa: se quedaría deformada. "
                        "A partir de ahí las cifras ya no valen.", margin=None, peak=p, near=near, why=list(v["why"]))
    if limit and not bad["calm"] and min(r["calm"]) > 1.2 * limit:            # aunque la cifra no se asiente, se pasa de sobra con las tres mallas
        return dict(kind="error", head="Pasa de lo que aguanta", more=f"Lejos de la sujeción pasa de sobra, con las tres mallas, de los {num(limit)} MPa a los que cede este material: "
                    "se quedaría deformada. Las cifras exactas no valen.", margin=None, peak=None, near=True, why=list(dict.fromkeys((*rest["why"], *whole["why"]))))
    if rest["ok"]:
        far = num(ST.AROUND * float(np.ptp(r["pos"], axis=0).max()), 2)
        return dict(kind="warn", head="Fuera de la sujeción no llega a ceder",
                    more=f"A más de {far} mm de donde se sujeta y se carga, lo más cargado llega a {num(calm)} MPa y este material cede a {num(limit)} MPa.", margin=rest["margin"], peak=calm,
                    near=True, why=[f"Ahí, con la última malla, cambia un {num(rest['change'] * 100, 2)} %.",
                                    f"Justo en el borde de la sujeción o de la fuerza sale {num(top)} MPa, pero ahí la cifra depende de la malla y no dice nada. Mira ese sitio aparte."])
    coarse = not bad["calm"] and not TR.settles(r["calm"])[0] and level(c) != "fine"
    return dict(kind="warn", head="Este resultado no se puede dar por bueno", more="Ni la tensión ni el margen valen. " + (
        "Prueba con una malla más fina y vuelve a calcular." if coarse else "Mira por qué, cámbialo y vuelve a calcular."), margin=None, peak=None,
                near=False, why=list(dict.fromkeys((*rest["why"], *whole["why"]))))


# ------------------------------------------------------------------ lo que se ve
def values(c: dict, r: dict, what: str) -> tuple[np.ndarray, float, str, bool]:
    """(valor de cada punto, lo que vale el rojo, unidad, si por encima hay más). `what`: «mises», «move» o «margin»."""
    if what == "move":
        v = np.linalg.norm(r["moves"], axis=1)
        return v, float(v.max()) or 1.0, "mm", False
    s = say(c, r)
    top = s["peak"] or r["calm"][-1]
    top = top if np.isfinite(top) and top > 0 else float(r["mises"].max()) or 1.0
    if what == "margin" and s["margin"]:
        return C.value(c, "material", "limit") / np.maximum(r["mises"], 1e-9), 1.0, "veces", False
    return r["mises"], top, "MPa", bool(r["mises"].max() > top * 1.02)


def shade(v: np.ndarray, top: float, what: str) -> np.ndarray:
    """0..1 en la escala de color. El margen va al revés: 1 vez = rojo, 5 o más = azul."""
    return np.clip((5 - v) / 4 if what == "margin" else v / top, 0, 1)


def exaggerate(r: dict) -> float:
    """Cuánto hay que exagerar para que lo que se dobla se vea: un número redondo."""
    top, size = float(r["move"]), float(np.ptp(r["pos"], axis=0).max())
    if top <= 0:
        return 1.0
    k = .06 * size / top
    if k <= 1:
        return 1.0
    e = 10 ** np.floor(np.log10(k))
    return float(max(x for x in (1, 2, 5) if x * e <= k) * e)


_SCALE = None


def _png() -> bytes:
    """La escala de color como dibujo, a franjas."""
    global _SCALE
    if _SCALE is None:
        from PIL import Image
        im = Image.new("RGB", (64 * len(STRESS), 8))
        for i, h in enumerate(STRESS):
            im.paste(tuple(int(h[k:k + 2], 16) for k in (1, 3, 5)), (64 * i, 0, 64 * i + 64, 8))
        b = io.BytesIO()
        im.save(b, "PNG")
        _SCALE = b.getvalue()
    return _SCALE


def _alone(sc: dict, pc: Piece, prims: list, materials: dict, textures: dict | None = None) -> dict:
    m = np.eye(4)
    m[:3, 3] = pc.off
    out = {**sc, "nodes": [], "meshes": {}, "materials": materials, "textures": textures or {}}
    SC.add_object(out, prims, pc.name, m, None, pc.id)
    return out


def setup_scene(sc: dict, pc: Piece, c: dict) -> dict:
    """La pieza sola, con lo sujeto en azul y lo que lleva fuerza en ámbar."""
    mats = {k: SC.material(name=k, color=col, roughness=.65) for k, col in (("pieza", PIECE), ("sujeta", HELD), ("fuerza", LOADED))}
    kind = np.zeros(len(pc.tri), int)
    for i, group in ((1, c["holds"]), (2, c["forces"])):
        for s in group:
            kind[face_of(pc, s)] = i
    n, _a = MS.normals(pc.pos, pc.tri)
    prims = []
    for i, name in enumerate(mats):
        t = pc.tri[kind == i]
        if len(t):
            prims.append(SC.prim(pc.pos[t].reshape(-1, 3), np.arange(len(t) * 3).reshape(-1, 3), np.repeat(n[kind == i], 3, axis=0), None, name))
    return _alone(sc, pc, prims, mats)


def result_scene(sc: dict, pc: Piece, c: dict, r: dict, what: str, times: float) -> dict:
    """La pieza doblada, con su color."""
    v, top, _u, _more = values(c, r, what)
    s = shade(v, top, what) * (1 - 2e-3) + 1e-3
    # el dibujo es el de las franjas; la v no importa
    p = SC.prim(r["pos"] + r["moves"] * times, r["tri"], None, np.stack([s, np.full(len(s), .5)], 1), "color")
    tex: dict = {"textures": {}}
    tid = SC.add_texture(tex, _png(), name="Escala", wrap="clamp")
    return _alone(sc, pc, [p], {"color": SC.material(name="Resultado", color="#FFFFFF", roughness=.9, double_sided=True, maps={"base": tid})}, tex["textures"])


def edges(pc: Piece) -> np.ndarray:
    """(k, 2, 3): las aristas vivas de la pieza, para dibujar cómo era."""
    n, _a = MS.normals(pc.pos, pc.tri)
    e = np.vstack([pc.tri[:, [0, 1]], pc.tri[:, [1, 2]], pc.tri[:, [2, 0]]])
    who = np.tile(np.arange(len(pc.tri)), 3)
    e.sort(axis=1)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, who = e[o], who[o]
    twin = np.flatnonzero((e[:-1] == e[1:]).all(1))
    sharp = twin[np.einsum("ij,ij->i", n[who[twin]], n[who[twin + 1]]) < MS.SMOOTH]
    return pc.pos[e[sharp]] + pc.off
