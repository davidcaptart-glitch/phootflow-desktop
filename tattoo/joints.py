"""Mover el cuerpo en «Probar en 3D» (D-311, D-318): qué puntos se agarran, cómo se doblan al tirar de ellos y qué se cuenta (sin Qt).

    pts = places(body, pose, "arm", "L")               # [{"name", "at" (mm), "controls"}]
    pose = pull(body, pose, pts[1], "L", ver, dpx)     # tirar del codo: la mano va hacia donde va el ratón

Tirar de un punto dobla esa articulación: lo que va detrás de ella (la mano, si es el codo) sigue al ratón.
"""
from __future__ import annotations

import numpy as np

from body3d import pose as BP
from tattoo.body import PLACE

# parte: (nombre, si hay izquierda y derecha, mandos, [(punto, hueso, mandos que mueve, hueso que sigue al ratón, extremo)])
PARTS = {
    "arm": ("Brazo", True, ("arm_out.", "arm_forward.", "arm_turn.", "elbow.", "forearm_turn.", "wrist.", "fingers."),
            (("Hombro", "upperarm01.", ("arm_out.", "arm_forward."), "lowerarm01.", "head"), ("Codo", "lowerarm01.", ("elbow.",), "wrist.", "head"),
             ("Muñeca", "wrist.", ("wrist.",), "finger3-1.", "head"), ("Dedos", "finger3-1.", ("fingers.",), "finger3-3.", "tail"))),
    "leg": ("Pierna", True, ("leg_out.", "leg_forward.", "knee.", "ankle."),
            (("Cadera", "upperleg01.", ("leg_out.", "leg_forward."), "lowerleg01.", "head"), ("Rodilla", "lowerleg01.", ("knee.",), "foot.", "head"),
             ("Tobillo", "foot.", ("ankle.",), "toe1-1.", "head"))),
    "torso": ("Torso", False, ("bend", "side", "turn"), (("Cintura", "spine05", ("bend", "side"), "neck01", "head"),)),
    "head": ("Cabeza", False, ("nod", "look"), (("Cuello", "neck01", ("nod", "look"), "head", "tail"),)),
}
SHORT = {"arm_out.": "Hacia fuera", "arm_forward.": "Hacia delante", "arm_turn.": "Giro del brazo", "elbow.": "Codo", "forearm_turn.": "Giro antebrazo",
         "wrist.": "Muñeca", "fingers.": "Dedos", "leg_out.": "Hacia fuera", "leg_forward.": "Hacia delante", "knee.": "Rodilla", "ankle.": "Tobillo",
         "bend": "Hacia delante", "side": "De lado", "turn": "Giro", "nod": "Hacia delante", "look": "Giro"}
WHO = {"arm": "el brazo", "leg": "la pierna", "torso": "el torso", "head": "la cabeza"}
LIMIT = {"arm_out.": 120}                    # más arriba, la axila de este cuerpo se abre de más: aún no se enseña
# posturas rápidas por parte: (clave de su imagen, nombre, mandos)
QUICK = {
    "arm": (("relajado", "Relajado", {}), ("doblado", "Brazo doblado", {"arm_out.": 35, "arm_forward.": 55, "elbow.": 90}),
            ("levantado", "Brazo levantado", {"arm_out.": 110}), ("mano", "Mano abierta", {"arm_forward.": 40, "elbow.": 60, "fingers.": 0, "wrist.": -15}),
            ("puno", "Puño", {"arm_forward.": 40, "elbow.": 60, "fingers.": 85})),
    "leg": (("relajado", "Relajado", {}), ("sentado", "Sentado", {"leg_forward.": 85, "knee.": 90})),
    "torso": (("relajado", "Relajado", {}),), "head": (("relajado", "Relajado", {}),),
}


def limits(stem: str) -> tuple[float, float]:
    _n, lo, hi = BP.CONTROLS[stem]
    return lo, LIMIT.get(stem, hi)


def key(stem: str, side: str) -> str:
    return stem + side if stem.endswith(".") else stem


def value(pose: dict, k: str) -> float:
    stem = k[:-1] if k.endswith((".L", ".R")) else k
    return float({**BP.clean(PLACE), **pose}.get(k, 0.0 if limits(stem)[0] <= 0 else limits(stem)[0]))


def put(pose: dict, k: str, deg: float) -> dict:
    lo, hi = limits(k[:-1] if k.endswith((".L", ".R")) else k)
    return {**pose, k: min(max(float(deg), lo), hi)}


def quick(pose: dict, part: str, side: str, values: dict) -> dict:
    """La postura con esa parte tal como dice `values`; lo demás no se toca."""
    own = {key(s, side) for s in PARTS[part][2]}
    return {**{k: v for k, v in pose.items() if k not in own}, **{key(s, side): float(v) for s, v in values.items()}}


def same(a: dict, b: dict) -> bool:
    return all(abs(value(a, k) - value(b, k)) < 0.05 for k in {*BP.clean(a), *BP.clean(b)})


def is_normal(pose: dict) -> bool:
    return same(pose, {})


def kept(pose) -> dict:
    """La postura guardada con el proyecto, dentro de los topes; lo que no se entienda, fuera."""
    out: dict = {}
    for k, v in BP.clean(pose if isinstance(pose, dict) else {}).items():
        if (k[:-1] if k.endswith((".L", ".R")) else k) in SHORT:
            out = put(out, k, v)
    return {} if is_normal(out) else out


def places(body, pose: dict, part: str, side: str) -> list[dict]:
    return [{"name": n, "bone": key(b, side), "controls": [key(c, side) for c in cs], "tip": key(t, side), "end": e, "at": body.joint(key(b, side), "head", pose)}
            for n, b, cs, t, e in PARTS[part][3]]


def _arm(body, pose: dict, pt: dict) -> np.ndarray:
    """Del punto a lo que va detrás, en esa postura (mm)."""
    f = body.figure
    names, r, t = BP.bones(f, {**PLACE, **pose})
    i, j = names.index(pt["tip"]), names.index(pt["bone"])
    return r[i] @ f.joint(pt["tip"], pt["end"]) + t[i] - r[j] @ f.joint(pt["bone"]) - t[j]


def pull(body, pose: dict, pt: dict, see: np.ndarray, delta) -> dict:
    """La postura al tirar `delta` px de un punto desde `pose`. `see`: (2, 3), los px de pantalla por mm de cada eje del mundo."""
    ks = pt["controls"]
    start = np.array([value(pose, k) for k in ks])
    want = see @ _arm(body, pose, pt) + np.asarray(delta, float)
    x = start.copy()

    def at(v):
        p = dict(pose)
        for k, a in zip(ks, v):
            p = put(p, k, a)
        return p
    for _ in range(6):
        got = see @ _arm(body, at(x), pt)
        step = 2.0
        jac = np.stack([(see @ _arm(body, at(x + step * e), pt) - see @ _arm(body, at(x - step * e), pt)) / (2 * step) for e in np.eye(len(ks))], 1)
        damp = (0.15 * np.linalg.norm(see @ _arm(body, at(x), pt)) / 57 + 0.05) ** 2
        move = np.linalg.solve(jac.T @ jac + damp * np.eye(len(ks)), jac.T @ (want - got))
        x = x + np.clip(move, -25, 25)
        x = np.array([value(put(pose, k, a), k) for k, a in zip(ks, x)])
        if np.abs(move).max() < 0.2:
            break
    return at(np.round(x, 1))


def tell(pose: dict, r: dict) -> list[str]:
    """[lo que se estira, dónde está el tope de lo que se sabe], para el recuadro de «Mover el cuerpo»."""
    base = BP.clean(PLACE)
    far = sorted(((abs(v - base.get(k, 0.0)), k, v) for k, v in BP.clean(pose).items()), reverse=True)
    if not far or far[0][0] < 1:
        return []
    k, v = far[0][1:]
    stem = k[:-1] if k.endswith((".L", ".R")) else k
    who = {"elbow.": "el codo", "knee.": "la rodilla", "wrist.": "la muñeca", "fingers.": "los dedos", "ankle.": "el tobillo",
           "arm_out.": "el brazo", "arm_forward.": "el brazo", "arm_turn.": "el brazo", "forearm_turn.": "el antebrazo",
           "leg_out.": "la pierna", "leg_forward.": "la pierna"}.get(stem, "el torso" if stem in PARTS["torso"][2] else "la cabeza")
    out = [f"Con {who} a {v:.0f}°, la piel se estira hasta un {r['longer'] * 100:.0f} %" if r["longer"] >= 0.01 else f"Con {who} a {v:.0f}°, ahí la piel casi no se estira"]
    if r["creased_mm2"] > 1:
        out.append("Parte del dibujo queda dentro del pliegue, como en una persona.")
    return out
