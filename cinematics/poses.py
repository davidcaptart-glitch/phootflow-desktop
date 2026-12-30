"""Las posturas y los movimientos ya hechos de Animate, sin Qt.

    postura = {id, name, pose: {hueso: [adelante, hacia fuera, girar], "move": [x, y, z]}}

Se guardan respecto a `STRAIGHT`, una figura de pie con los brazos caídos, y `carry` las lleva a la que toque: una postura hecha en una figura con los brazos en
cruz vale para otra que los tiene bajados. `move` (lo que se desplaza la cadera) va en partes del largo de la pierna.
Los movimientos (`cycle`) son una vuelta de posturas que se repite (`anim`, `until`). Los pies los coloca `rig.pull`: el que apoya va a la velocidad del paso y no patina."""
from __future__ import annotations

import json
import math
import os
import uuid

import numpy as np

import cinematics.rig as R

STRAIGHT = {"joints": {"hips": [0, 90, 0], "waist": [0, 102, 0], "chest": [0, 120, 0], "neck": [0, 145, 0], "head": [0, 153, 0], "top": [0, 175, 0]} | {
    k + s: [x * f, y, z] for s, f in (("_l", 1), ("_r", -1)) for k, (x, y, z) in {"shoulder": (18, 140, 0), "elbow": (18, 112, 0), "wrist": (18, 86, 0), "hand": (18, 74, 0), "hip": (9, 88, 0),
                                                                                  "knee": (9, 48, 0), "ankle": (9, 8, 0), "toe": (9, 1, 18)}.items()}}
LIMBS = ("arm", "forearm", "thigh", "shin")
READY = {
    "stand": ("De pie", {"forearm_l": [-12, 0, 0], "forearm_r": [-12, 0, 0], "arm_l": [0, 6, 0], "arm_r": [0, -6, 0]}),
    "walk": ("Andar", {"thigh_l": [-28, 0, 0], "shin_l": [8, 0, 0], "foot_l": [6, 0, 0], "thigh_r": [20, 0, 0], "shin_r": [22, 0, 0], "foot_r": [-10, 0, 0], "arm_l": [26, 5, 0],
                       "forearm_l": [-14, 0, 0], "arm_r": [-26, -5, 0], "forearm_r": [-34, 0, 0], "chest": [2, 0, 6], "move": [0, -.03, 0]}),
    "jump": ("Saltar", {"thigh_l": [-34, 14, 0], "shin_l": [62, 0, 0], "foot_l": [26, 0, 0], "thigh_r": [6, -14, 0], "shin_r": [48, 0, 0], "foot_r": [30, 0, 0], "arm_l": [0, 138, 0],
                        "arm_r": [0, -138, 0], "forearm_l": [-16, 0, 0], "forearm_r": [-16, 0, 0], "head": [-8, 0, 0], "move": [0, .28, 0]}),
    "wave": ("Saludar", {"arm_r": [-6, -112, 0], "forearm_r": [0, -62, 0], "arm_l": [0, 6, 0], "forearm_l": [-10, 0, 0], "head": [0, -6, -8]}),
    "sit": ("Sentarse", {"thigh_l": [-86, 6, 0], "thigh_r": [-86, -6, 0], "shin_l": [84, 0, 0], "shin_r": [84, 0, 0], "arm_l": [-30, 4, 0], "arm_r": [-30, -4, 0], "forearm_l": [-52, 0, 0],
                         "forearm_r": [-52, 0, 0], "move": [0, -.5, 0]}),
    "point": ("Señalar", {"arm_r": [-84, -8, 0], "forearm_r": [-4, 0, 0], "arm_l": [0, 6, 0], "forearm_l": [-12, 0, 0], "chest": [0, 0, 10], "head": [0, 0, -4]}),
}
CYCLES = {"walk": ("Andar", 1.1, (.6, 2.4)), "jump": ("Saltar", 1.3, (.8, 3.0)), "wave": ("Saludar", .8, (.4, 2.0)), "breathe": ("Respirar", 3.6, (2.0, 8.0))}
STEPS = 8


def leg(rig: dict) -> float:
    j = {k: np.asarray(v, float) for k, v in rig["joints"].items()}
    return float(np.linalg.norm(j["hip_l"] - j["knee_l"]) + np.linalg.norm(j["knee_l"] - j["ankle_l"]))


def _way(rig: dict, b: str) -> np.ndarray:
    a, z = (np.asarray(rig["joints"][k], float) for k in R.BONES[b][1:])
    return z - a


def carry(pose: dict, a: dict, b: dict) -> dict:
    """Una postura de la figura `a`, en la `b`: los brazos y las piernas apuntan adonde apuntaban."""
    ga, gb, out = R.solve(a, {k: v for k, v in pose.items() if k != "move"}), {}, {}
    fix = {}
    for bone in R.ORDER:
        kind, side = bone[:-2], bone[-2:]
        if kind in LIMBS:
            fix[bone] = R._between(_way(b, bone), _way(a, bone))
        gb[bone] = ga[bone][:3, :3] @ fix.get("forearm" + side if kind == "hand" else bone, np.eye(3))
        up = R.UP[bone]
        out[bone] = [round(v, 4) + 0.0 for v in R.turns(gb[bone] if up is None else gb[up].T @ gb[bone])]
    if any(pose.get("move") or ()):
        k = leg(b) / leg(a)
        out["move"] = [float(v) * k for v in pose["move"]]
    return out


def to_rig(pose: dict, rig: dict) -> dict:
    """Una postura guardada, en esta figura."""
    k = leg(STRAIGHT)
    return carry({**pose, **({"move": [v * k for v in pose["move"]]} if pose.get("move") else {})}, STRAIGHT, rig)


def from_rig(pose: dict, rig: dict) -> dict:
    out = carry(pose, rig, STRAIGHT)
    if out.get("move"):
        out["move"] = [v / leg(STRAIGHT) for v in out["move"]]
    return out


# ------------------------------------------------------------------ movimientos que se repiten
def _legs(rig: dict, pose: dict, feet: dict) -> dict:
    """Los tobillos en su sitio y los pies con su inclinación: feet = {lado: (tobillo, grados que baja la punta)}."""
    for s, (at, pitch) in feet.items():
        pose = R.pull(rig, pose, "foot" + s, at)
        up = R.solve(rig, pose)["shin" + s][:3, :3]
        pose["foot" + s] = R.turns(up.T @ R.rotation([pitch, 0, 0]))
    return pose


def _walk(rig: dict, much: float):
    n, (j, size) = STEPS, (rig["joints"], leg(rig))
    stride = .62 * size * much
    drop = size - math.sqrt((.985 * size) ** 2 - (stride / 2) ** 2)
    foot = float(np.linalg.norm(_way(rig, "foot_l")))
    for i in range(n + 1):
        f = i / n
        c = math.cos(2 * math.pi * f)
        arms = {"arm_l": [24 * much * c, 5, 0], "arm_r": [-24 * much * c, -5, 0], "forearm_l": [-22 + 10 * c, 0, 0], "forearm_r": [-22 - 10 * c, 0, 0],
                "hips": [0, 0, -5 * much * c], "chest": [2, 0, 9 * much * c], "head": [0, 0, -4 * much * c]}
        pose = to_rig(arms, rig)
        pose["move"] = [0.0, -drop + .9 * drop * (1 - math.cos(4 * math.pi * f)) / 2, 0.0]
        feet = {}
        for s, ph in (("_l", f % 1), ("_r", (f + .5) % 1)):
            if ph < .5:
                z, lift = stride * (.5 - 2 * ph), 0.0
                pitch = -14 * (1 - ph / .125) if ph < .125 else 26 * (ph - .25) / .25 if ph > .25 else 0.0
            else:
                u = (ph - .5) * 2
                z, lift = -stride / 2 * math.cos(math.pi * u), .07 * size * math.sin(math.pi * u)
                pitch = 26 * (1 - u) - 14 * u
            up = foot * .75 * math.sin(math.radians(max(0.0, pitch)))
            feet[s] = (np.asarray(j["ankle" + s], float) + [0, lift + up, z]), pitch
        yield f, _legs(rig, pose, feet)


def _jump(rig: dict, much: float):
    size, j = leg(rig), rig["joints"]
    rows = ((0, 0, 0, 8, -10, 0), (.24, -.26, 0, 58, -28, 16), (.40, -.01, 0, -60, -20, 0), (.52, .24, .20, -150, -16, -6), (.62, .30, .26, -160, -14, -8), (.74, .10, .07, -96, -18, 0),
            (.84, -.20, 0, 20, -30, 14), (1, 0, 0, 8, -10, 0))
    for f, up, feet, arm, fore, bow in rows:
        pose = to_rig({"arm_l": [arm, 7, 0], "arm_r": [arm, -7, 0], "forearm_l": [fore, 0, 0], "forearm_r": [fore, 0, 0], "waist": [bow, 0, 0], "chest": [bow * .6, 0, 0], "head": [-bow, 0, 0]}, rig)
        pose["move"] = [0.0, up * size * much, -abs(bow) / 16 * .06 * size]
        yield f, _legs(rig, pose, {s: (np.asarray(j["ankle" + s], float) + [0, feet * size * much, 0], 30.0 if feet else 0.0) for s in ("_l", "_r")})


def _wave(rig: dict, much: float):
    for i in range(5):
        f = i / 4
        yield f, to_rig({**READY["wave"][1], "forearm_r": [0, -50 - 26 * much * math.sin(2 * math.pi * f), 0]}, rig)


def _breathe(rig: dict, much: float):
    for i in range(5):
        f = i / 4
        a = (1 - math.cos(2 * math.pi * f)) / 2 * much
        yield f, to_rig({**READY["stand"][1], "chest": [-2.2 * a, 0, 0], "arm_l": [0, 6 + 2.5 * a, 0], "arm_r": [0, -6 - 2.5 * a, 0], "head": [1.4 * a, 0, 0]}, rig)


def cycle(rig: dict, kind: str, much: float = 1.0) -> list[tuple]:
    """[(parte de la vuelta 0..1, postura)]; la última es la primera. `much`: lo grande que es el gesto."""
    rows = list({"walk": _walk, "jump": _jump, "wave": _wave, "breathe": _breathe}[kind](rig, much))
    return rows[:-1] + [(1.0, rows[0][1])]


def pace(rig: dict, much: float = 1.0) -> float:
    """Lo que avanza la figura en una vuelta de andar, en los ejes de ella."""
    return 2 * .62 * leg(rig) * much


# ------------------------------------------------------------------ las tuyas
def folder(cfg: str) -> str:
    return os.path.join(cfg, "cinematics", "posturas")


def _clean(d) -> dict | None:
    if not isinstance(d, dict) or not isinstance(d.get("pose"), dict):
        return None
    pose = {b: [float(x) for x in v] for b, v in d["pose"].items()
            if b in (*R.ORDER, "move") and isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)}
    return {**d, "id": str(d.get("id") or ""), "name": str(d.get("name") or "Postura")[:60], "pose": pose}


def every(cfg: str) -> list[dict]:
    """Las de fábrica y, detrás, las tuyas por orden de llegada."""
    mine = []
    try:
        files = [os.path.join(folder(cfg), f) for f in os.listdir(folder(cfg)) if f.endswith(".json")]
    except OSError:
        files = []
    for p in files:
        try:
            with open(p, encoding="utf-8") as f:
                d = _clean(json.load(f))
        except (OSError, ValueError):
            continue
        if d:
            mine.append({**d, "id": os.path.basename(p)[:-5], "mine": True})
    return [{"id": k, "name": n, "pose": p, "mine": False} for k, (n, p) in READY.items()] + sorted(mine, key=lambda d: (d.get("made") or 0, d["id"]))


def save(cfg: str, name: str, pose: dict, rig: dict, when: float) -> dict:
    d = {"name": name.strip()[:60] or "Postura", "pose": from_rig(pose, rig), "made": when}
    os.makedirs(folder(cfg), exist_ok=True)
    pid = "post_" + uuid.uuid4().hex[:10]
    path = os.path.join(folder(cfg), pid + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    return {**d, "id": pid, "mine": True}


def drop(cfg: str, pid: str) -> None:
    """Quita una de las tuyas: a `quitadas`, no se borra."""
    away = os.path.join(folder(cfg), "quitadas")
    os.makedirs(away, exist_ok=True)
    os.replace(os.path.join(folder(cfg), pid + ".json"), os.path.join(away, pid + ".json"))
