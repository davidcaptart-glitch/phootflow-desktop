"""El personaje dibujado y el cuerpo 3D común (`body3d`): los mismos nombres, las mismas medidas y las mismas posturas (D-380). Sin Qt.

    f = fit(char["pose"])                 # {"yaw", "pose" (mandos de `body3d.pose`), "off": {miembro: grados que se separa}}
    m = match(char)                       # qué casa y qué no, medido, con sus textos
    BONES["E"]                            # «lowerarm01.»: el hueso que empieza en el codo

El dibujo es plano y el cuerpo no: una postura dibujada vale para muchas en 3D. `fit` busca la que, vista desde su lado, lleva cada brazo
y cada pierna por donde van en el dibujo sin pasarse de lo que dobla una persona, y dice lo que se separa. 0 y 1 (izquierda y derecha de
la imagen) son la derecha y la izquierda de la persona cuando mira hacia ti. El cuerpo común es solo de personas adultas."""
from __future__ import annotations

import functools
import json
import math
import os

import numpy as np

from illustration import anatomy as AN

SIDES = ("R", "L")                                                # el lado de la persona de 0 y de 1
# punto del dibujo → hueso del cuerpo común que empieza ahí («.» = lleva lado)
BONES = {"hip": "spine05", "neck": "neck01", "C": "head", "S": "upperarm01.", "E": "lowerarm01.", "W": "wrist.",
         "H": "upperleg01.", "K": "lowerleg01.", "A": "foot."}
ARM, LEG = ("arm_out.", "arm_forward.", "arm_turn.", "elbow."), ("leg_out.", "leg_forward.", "knee.")
_LIMB = {"arm": (ARM, ("S", "E", "W"), ("ua", "fa")), "leg": (LEG, ("H", "K", "A"), ("th", "sh"))}
_STARTS = {"arm": ((12, 0, 0, 12), (60, 10, 0, 40), (12, 60, 0, 60), (12, -30, 0, 60), (80, 10, 60, 70), (80, 10, -60, 70), (140, 10, 0, 20)),
           "leg": ((4, 0, 4), (4, 60, 60), (4, -15, 60), (30, 40, 60))}
NAMES = {"arm": "Brazo", "leg": "Pierna"}
DOLL_LEGS = .4                                                    # ni con las piernas más cortas que esto, en partes de su altura
DOLL_HEADS = 4.4                                                  # con menos es un muñeco, no una persona dibujada con la cabeza grande
OFF = 12.0                                                        # grados que se separan sin que se note al calcar


def bone(key: str) -> str:
    """«E1» → «lowerarm01.L»."""
    b = BONES[key.rstrip("01") if key[-1] in "01" and key != "0" else key]
    return b + SIDES[int(key[-1])] if b.endswith(".") else b


# ---------------------------------------------------------------- mover solo lo que hace falta
class _Chain:
    """Un miembro del cuerpo de partida: dónde quedan sus tres puntos con unos mandos."""

    def __init__(self, f, pts):
        self.f = f
        up, b = [], pts[-1]
        while b:
            up.append(b)
            b = f.base.bones[b]["parent"]
        self.up = up[::-1]
        self.at = {b: f.joint(b) for b in self.up}
        self.pts = pts

    def __call__(self, pose: dict) -> np.ndarray:
        from body3d import pose as BP
        t = BP.turns(self.f, pose)
        r, q, out = np.eye(3), np.zeros(3), {}
        for b in self.up:
            h = self.at[b]
            if b in t:
                r, q = r @ t[b], q + r @ (h - t[b] @ h)
            out[b] = r @ h + q
        return np.array([out[b] for b in self.pts])


def _see(yaw: float) -> np.ndarray:
    """Del cuerpo al papel mirando desde `yaw`: (2, 3), x a la derecha e y hacia arriba."""
    a = math.radians(yaw)
    return np.array([[math.cos(a), 0, -math.sin(a)], [0, 1.0, 0]])


def _dir(a: float) -> np.ndarray:
    return np.array([math.sin(math.radians(a)), -math.cos(math.radians(a))])


def _solve(ch: _Chain, limb: str, s: str, trunk: dict, yaw: float, want, short: float) -> tuple[dict, float, float]:
    """Los mandos de un miembro: (mandos, lo que falla, grados que se separa)."""
    from body3d import pose as BP
    stems = _LIMB[limb][0]
    lim = np.array([BP.CONTROLS[k][1:] for k in stems], float)
    rest = np.array([12, 0, 0, 12] if limb == "arm" else [4, 0, 4], float)
    if limb == "arm":
        lim[0, 1] = 120.0                                          # más arriba, la axila de este cuerpo se abre de más (como en TATTOO)
    see, wanted = _see(yaw), np.stack([want[0] * short, want[1]])

    def miss(x):
        p = ch({**trunk, **{k + s: v for k, v in zip(stems, x)}})
        d = np.diff(p, axis=0)
        d = (d / np.linalg.norm(d, axis=1, keepdims=True)) @ see.T
        return np.concatenate([(d - wanted).ravel(), (x - rest) * .0012]), d
    best = None
    for x in _STARTS[limb]:
        x = np.clip(np.array(x, float), *lim.T)
        r, _d = miss(x)
        lam = 1e-3
        for _ in range(14):
            jac = np.stack([(miss(np.clip(x + e, *lim.T))[0] - r) / 1.5 for e in np.eye(len(x)) * 1.5], 1)
            free = ~(((x <= lim[:, 0] + 1e-6) & (jac.T @ r > 0)) | ((x >= lim[:, 1] - 1e-6) & (jac.T @ r < 0)))
            j = jac * free
            step = np.linalg.solve(j.T @ j + lam * 1e-3 * np.eye(len(x)), -j.T @ r)
            y = np.clip(x + np.clip(step, -40, 40), *lim.T)
            q, _d = miss(y)
            if q @ q < r @ r - 1e-9:
                done = r @ r - q @ q < 1e-6
                x, r, lam = y, q, lam / 4
                if done:
                    break
            else:
                lam *= 8
                if lam > 1e5:
                    break
        if best is None or r @ r < best[1] - 1e-4:
            best = x, float(r @ r)
            if best[1] < .004:
                break
    x, bad = best
    d = miss(x)[1]
    off = max(abs(AN.wrap(math.degrees(math.atan2(*a) - math.atan2(*b)))) if np.linalg.norm(a) > .25 else 0.0 for a, b in zip(d, want))
    return {k + s: round(float(v), 1) for k, v in zip(stems, x)}, bad, off


@functools.lru_cache(maxsize=64)
def _fit(key: str, folder: str | None) -> dict:
    from body3d import figure as F, pose as BP
    d = json.loads(key)
    f = F.figure({}, folder)
    chains = {(m, s): _Chain(f, [BONES[k] + s for k in _LIMB[m][1]]) for m in _LIMB for s in SIDES}
    yaws = {0: (0.0,), 1: (-62.0, -40.0, -85.0), -1: (62.0, 40.0, 85.0)}[d["side"]]
    best = None
    for yaw in yaws:
        if best and best[0] < .06:                                 # ya casa: no se busca más
            break
        a = math.radians(yaw)
        trunk = {"side": -d["ln"] * math.cos(a), "bend": d["ln"] * -math.sin(a), "nod": -d["ht"] * math.sin(a)}
        trunk = BP.clean({k: v for k, v in trunk.items() if abs(v) > .05})
        pose, off, total = dict(trunk), {}, .02 * abs(abs(yaw) - 62) / 30
        for (m, s), ch in chains.items():
            i, (one, two) = SIDES.index(s), _LIMB[m][2]
            want = [_dir(d[one][i]), _dir(d[two][i])]
            got, bad, o = _solve(ch, m, s, trunk, yaw, want, d["fs"] if m == "leg" else 1.0)
            pose.update(got)
            off[f"{m}{i}"] = round(o, 1)
            total += bad
        if best is None or total < best[0]:
            best = total, {"yaw": yaw, "pose": {k: round(v, 1) for k, v in BP.clean(pose).items()}, "off": off}
    return best[1]


@functools.lru_cache(maxsize=1)
def _known() -> dict:
    """Las posturas de la casa y sus espejos, ya calculadas (`tools/crear_posturas_ilustracion.py`)."""
    try:
        with open(os.path.join(AN.ASSETS, "posturas_3d.json"), encoding="utf-8") as f:
            return json.load(f)["posturas"]
    except (OSError, ValueError, KeyError):
        return {}


def key_of(pose: dict) -> str:
    p = AN.clean_pose(pose)
    return json.dumps({k: p[k] for k in ("ln", "ht", "ua", "fa", "th", "sh", "fs", "side")}, sort_keys=True)


def quick(pose: dict) -> bool:
    """¿Se sabe ya? Si no, `fit` tarda un par de segundos: en un hilo."""
    return key_of(pose) in _known()


def fit(pose: dict, face: dict | None = None, folder: str | None = None) -> dict:
    """La postura del dibujo en los mandos del cuerpo común, vista desde `yaw`. `off`: lo que se separa cada miembro, en grados."""
    from body3d import pose as BP
    k = key_of(pose)
    r = _known().get(k) or _fit(k, folder)
    out, f = dict(r["pose"]), face or {}
    out["look"], out["nod"] = float(f.get("yaw", 0)), out.get("nod", 0.0) - float(f.get("pitch", 0))
    return {"yaw": r["yaw"], "pose": {k: v for k, v in BP.clean(out).items() if v or k not in ("look", "nod")}, "off": dict(r["off"])}


# ---------------------------------------------------------------- medidas
def can_be_3d(char: dict) -> str:
    """"" si el cuerpo común puede ser este personaje; si no, por qué."""
    c = AN.clean_character(char)
    if c["look"]["kind"] != "persona":
        return "El cuerpo común es el de una persona: un robot o un animal necesita su propia figura."
    if c["age"] != "adulto":
        return "El cuerpo común es solo de personas adultas: este personaje es un niño."
    m = AN.measures(c["body"], 1.0)
    if c["body"]["heads"] < DOLL_HEADS or m["leg"] + m["foot"] < DOLL_LEGS:
        return "El cuerpo común es el de una persona adulta: este personaje tiene medidas de muñeco."
    return ""


def spec_of(char: dict, sex: str = "female", folder: str | None = None) -> dict:
    """La ficha del cuerpo común con las proporciones del personaje (D-387)."""
    from body3d import figure as F
    b = AN.clean_character(char)["body"]
    return like(F.clean({"sex": sex, "weight": round(max(0.0, min(1.0, .5 + (b["wide"] - 1) * 1.2)), 3)}), char, folder)


@functools.lru_cache(maxsize=32)
def _person(key: str, folder: str | None) -> dict:
    """Las medidas de ese cuerpo con proporciones de persona, en partes de su altura."""
    from body3d import figure as F
    f = F.figure(json.loads(key), folder)
    m, h = _measure(f), f.spec["height_mm"]
    m["neck"] = float(np.linalg.norm(f.joint("head") - f.joint("neck01"))) / h
    m["skull"] = (float(f.body[:, 1].max()) - f.joint("head")[1]) / h           # de la articulación a la coronilla
    m["ankle"] = f.joint("foot.L")[1] / h
    return m


def like(spec: dict, char: dict, folder: str | None = None) -> dict:
    """Ese cuerpo con las proporciones del dibujo: cabeza, cuello, hombros, caderas, tronco, brazos y piernas miden lo que en él."""
    from body3d import figure as F
    spec = {k: v for k, v in F.clean(spec).items() if k != "toon"}
    a, b = lengths(char), _person(json.dumps(spec, sort_keys=True), folder)
    t = {k: a[k] / b[k] for k in ("shoulders", "hips", "trunk", "upper_arm", "forearm", "thigh", "calf")}
    t["head"] = a["head"] / b["head"]
    t["neck"] = (a["ysh"] - b["skull"] * t["head"]) / b["neck"]
    t["hand"] = 1 + .55 * (t["head"] - 1)
    t["foot"] = 1 + .35 * (t["head"] - 1)
    legs = b["thigh"] + b["calf"]
    t["leg_thick"] = 1 - .45 * max(0.0, 1 - (a["thigh"] + a["calf"]) / legs) - .08 * max(0.0, t["head"] - 1) / .4
    # el tobillo del dibujo va más bajo que el de un pie de verdad: lo que falta se reparte por las piernas, que quedan un poco más cortas
    k = max(.8, 1 - (b["ankle"] * t["foot"] - a["ankle"]) / (a["thigh"] + a["calf"]))
    t["thigh"], t["calf"] = t["thigh"] * k, t["calf"] * k
    return F.clean({**spec, "toon": t})


def lengths(char: dict) -> dict:
    """Las medidas del dibujo en partes de su altura."""
    m = AN.measures(AN.clean_character(char)["body"], 1.0)
    return {"head": m["u"], "upper_arm": m["ua"], "forearm": m["fa"], "thigh": m["th"], "calf": m["sh"], "trunk": m["T"],
            "shoulders": 2 * m["sw"], "hips": 2 * m["hw"], "ysh": m["ysh"], "ankle": m["foot"]}


def lengths_3d(spec: dict, folder: str | None = None) -> dict:
    """Las mismas, medidas en el cuerpo común."""
    from body3d import figure as F
    return _measure(F.figure(spec, folder))


def _measure(f) -> dict:
    h = f.spec["height_mm"]

    def d(a, b):
        return float(np.linalg.norm(f.joint(a) - f.joint(b))) / h
    chin = f.joint("jaw", "tail")[1] if "jaw" in f.base.bones else f.joint("head")[1]
    return {"head": (h - chin) / h, "upper_arm": d("upperarm01.L", "lowerarm01.L"), "forearm": d("lowerarm01.L", "wrist.L"),
            "thigh": d("upperleg01.L", "lowerleg01.L"), "calf": d("lowerleg01.L", "foot.L"), "trunk": d("neck01", "spine05"),
            "shoulders": d("upperarm01.L", "upperarm01.R"), "hips": d("upperleg01.L", "upperleg01.R")}


def match(char: dict, sex: str = "female", folder: str | None = None) -> dict:
    """Qué casa hoy entre el personaje y el cuerpo común: {"why" ("" si puede), "spec", "yaw", "pose", "off", "same": {medida: 3D ÷ dibujo},
    "notes": [texto]}."""
    c = AN.clean_character(char)
    why = can_be_3d(c)
    f = fit(c["pose"], c["face"], folder)
    out = {"why": why, "spec": None, **f, "same": {}, "notes": [why] if why else []}
    if not why:
        out["spec"] = spec_of(c, sex, folder)
        a, b = lengths(c), lengths_3d(out["spec"], folder)
        out["same"] = {k: round(b[k] / a[k], 3) for k in b}
    for k, v in f["off"].items():
        if v > OFF:
            out["notes"].append(f"{NAMES[k[:3]]} {'izquierd' if k[3] == '0' else 'derech'}{'a' if k[:3] == 'leg' else 'o'}: una persona no llega; "
                                f"en 3D queda a {v:.0f}° del dibujo.")
    if c["pose"]["up"] > 0:
        out["notes"].append("El salto no pasa: el cuerpo común apoya siempre los pies.")
    if c["pose"]["len"]:
        out["notes"].append("Los brazos o las piernas que has estirado, en 3D van con su largo.")
    return out
