"""El modelo 3D para calcar (D-365, D-374): el cuerpo común de PhootFlow, con su luz, puesto debajo del papel.

    m = clean({"spec": {"sex": "male"}, "pose": {"elbow.L": 90}, "yaw": -40})
    v = View(m)                       # dónde cae cada punto del cuerpo en el papel
    img = Painter().picture(m, 1200)  # QImage del papel entero, sin fondo (necesita OpenGL)

**Siempre vestido**: el cuerpo sale de `body3d.wear.model` con su prenda base opaca; aquí no hay manera de pedirlo sin ella. Solo personas
adultas (`body3d.figure.clean`). El modelo es una ayuda: va en una capa con candado que ningún exportador escribe
(`vector_model.SCREEN_ONLY`). Mide lo mismo que el personaje: los pies en `scene.FLOOR` y su altura es `scene.HEIGHT`."""
from __future__ import annotations

import copy
import functools
import math

import numpy as np

from illustration import scene as SC

ROLE = "ilu_model"
SKIN, WEAR = "#D8D0C4", "#5C6474"                                   # un maniquí, no la piel de nadie
# de dónde viene la luz: (nombre, para qué, giro y altura de la luz alrededor del modelo)
LIGHTS = {"arriba": ("Desde arriba", "Como el sol: se entiende bien el cuerpo", 32, 52),
          "lado": ("De lado", "Media figura en sombra, más volumen", -78, 18),
          "atras": ("Desde atrás", "La figura queda en sombra", 148, 32),
          "abajo": ("Desde abajo", "Da misterio", 12, -48)}
LOOKS = {"calcar": "Calcar", "entero": "Modelo entero", "lineas": "Solo líneas"}
BODIES = {"slim": ("Fino", "Fina"), "muscular": ("Atlético", "Atlética"), "heavy": ("Grueso", "Gruesa")}
PITCH = (-35.0, 60.0)
STATE = {"on": True, "spec": {}, "like": True, "pose": {}, "from": "", "yaw": 0.0, "pitch": 4.0, "light": [32.0, 52.0], "power": .6, "hard": .75, "rest": .35,
         "look": "calcar", "opacity": .4}


def _num(v, lo, hi, d):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if math.isfinite(v) else d


def clean(m: dict | None) -> dict:
    """El modelo completo y sano. Un cuerpo que no es de adulto no se guarda: vuelve al de partida."""
    from body3d import figure as F, pose as BP
    s = {**copy.deepcopy(STATE), **(m if isinstance(m, dict) else {})}
    try:
        s["spec"] = F.clean(s["spec"] if isinstance(s["spec"], dict) else {})
    except F.BodyError:
        s["spec"] = F.clean({"sex": s["spec"].get("sex")})
    s["pose"] = {k: round(v, 1) for k, v in BP.clean(s["pose"] if isinstance(s["pose"], dict) else {}).items()}
    s["on"], s["like"], s["from"] = bool(s["on"]), bool(s["like"]), str(s["from"] or "")[:48]
    s["yaw"], s["pitch"] = (_num(s["yaw"], -1e6, 1e6, 0.0) + 180) % 360 - 180, _num(s["pitch"], *PITCH, 4.0)
    li = s["light"] if isinstance(s["light"], (list, tuple)) and len(s["light"]) == 2 else STATE["light"]
    s["light"] = [round((_num(li[0], -1e6, 1e6, 32.0) + 180) % 360 - 180, 1), round(_num(li[1], -89, 89, 52.0), 1)]
    for k in ("power", "hard", "rest"):
        s[k] = _num(s[k], 0, 1, STATE[k])
    s["opacity"] = _num(s["opacity"], .05, 1, .4)
    s["look"] = s["look"] if s["look"] in LOOKS else "calcar"
    return {k: s[k] for k in STATE}


def start(char: dict | None = None, sex: str = "female", folder: str | None = None) -> dict:
    """El modelo de partida: en la postura del personaje, si la hay."""
    from body3d import bodies as BB
    m = {"spec": BB.start(sex)}
    if char:
        m.update(posed(char["pose"], char["face"], folder))
    else:
        m["pose"] = BB_STAND
    return clean(m)


BB_STAND = {"arm_out.": 14, "arm_forward.": 0, "elbow.": 14, "leg_out.": 3}


def posed(pose: dict, face: dict | None = None, folder: str | None = None) -> dict:
    """{"pose", "yaw", "from"} de una postura del dibujo."""
    from illustration import body as BO
    f = BO.fit(pose, face, folder)
    return {"pose": f["pose"], "yaw": f["yaw"], "from": str(pose.get("id") or "")}


def light_of(m: dict) -> str:
    """Cuál de las cuatro luces es, o ""."""
    return next((k for k, v in LIGHTS.items() if abs(v[2] - m["light"][0]) < 1 and abs(v[3] - m["light"][1]) < 1), "")


# ---------------------------------------------------------------- el cuerpo en el papel
@functools.lru_cache(maxsize=3)
def _figure(key: str, folder: str | None):
    import json
    from body3d import figure as F
    spec = json.loads(key)
    try:
        return F.figure(spec, folder)
    except F.BodyError:                                            # unas proporciones que no son de adulto: el cuerpo de una persona
        if not spec.pop("toon", None):
            raise
        return F.figure(spec, folder)


def follow(m: dict, char: dict | None, folder: str | None = None) -> dict:
    """La ficha del cuerpo de ese modelo, con las proporciones del personaje si las sigue (`like`) y puede; si no, las de una persona."""
    from body3d import figure as F
    from illustration import body as BO
    if m["like"] and char and not BO.can_be_3d(char):
        return BO.like(m["spec"], char, folder)
    return F.clean({k: v for k, v in m["spec"].items() if k != "toon"})


def figure(m: dict, folder: str | None = None):
    import json
    return _figure(json.dumps(m["spec"], sort_keys=True), folder)


HANDLES = {"hombro": ("Hombro", "upperarm01.", ("arm_out.", "arm_forward."), "lowerarm01."), "codo": ("Codo", "lowerarm01.", ("elbow.",), "wrist."),
           "muneca": ("Muñeca", "wrist.", ("wrist.",), "finger3-1."), "cadera": ("Cadera", "upperleg01.", ("leg_out.", "leg_forward."), "lowerleg01."),
           "rodilla": ("Rodilla", "lowerleg01.", ("knee.",), "foot."), "tobillo": ("Tobillo", "foot.", ("ankle.",), "toe1-1."),
           "cintura": ("Cintura", "spine05", ("bend", "side"), "neck01"), "cuello": ("Cuello", "neck01", ("nod", "look"), "head")}
LINKS = (("upperarm01.", "lowerarm01."), ("lowerarm01.", "wrist."), ("wrist.", "finger3-1."), ("upperleg01.", "lowerleg01."), ("lowerleg01.", "foot."),
         ("foot.", "toe1-1."))
LIMIT = {"arm_out.": 120.0}                                        # como en TATTOO: más arriba, la axila de este cuerpo se abre de más


def _k(stem: str, s: str) -> str:
    return stem + s if stem.endswith(".") else stem


def limits(k: str) -> tuple[float, float]:
    from body3d import pose as BP
    stem = k[:-1] if k.endswith((".L", ".R")) else k
    lo, hi = BP.CONTROLS[stem][1:]
    return float(lo), min(float(hi), LIMIT.get(stem, 1e9))


class View:
    """El cuerpo en esa postura visto desde ahí. `joints`: {hueso: punto en mm}; `at(p)`: su sitio en el papel."""

    def __init__(self, m: dict, folder: str | None = None, floor: float | None = None):
        from body3d import pose as BP
        self.m, self.f = m, figure(m, folder)
        self.names, r, t = BP.bones(self.f, m["pose"])
        self.r, self.t, self.i = r, t, {b: k for k, b in enumerate(self.names)}
        self.joints = {b: r[k] @ self.f.joint(b) + t[k] for b, k in self.i.items()}
        self.height = self.f.spec["height_mm"]
        self.half = SC.SIDE / 2 / SC.HEIGHT * self.height          # medio papel, en mm
        # la malla se apoya en y = 0; los huesos, no: lo que hay que bajarlos. Sin la malla (`floor`), por el pie que queda más bajo
        self.floor = floor if floor is not None else min(self.joints[_k(b, s)][1] - self.f.joint(_k(b, s))[1] for b in ("foot.", "toe1-1.") for s in "LR")
        hip = (self.joints["upperleg01.L"] + self.joints["upperleg01.R"]) / 2
        self.center = np.array([hip[0], 0.0, hip[2]])
        from render3d.camera import look_at
        a, b = math.radians(self.m["yaw"]), math.radians(self.m["pitch"])
        self.dist = 5.0 * self.height
        self.target = self.center + [0, (SC.FLOOR - SC.SIDE / 2) / SC.HEIGHT * self.height + self.floor, 0]
        self.eye = self.target + self.dist * np.array([math.cos(b) * math.sin(a), math.sin(b), math.cos(b) * math.cos(a)])
        self.see = look_at(self.eye, self.target)

    def at(self, p) -> tuple[float, float]:
        q = self.see @ np.append(np.asarray(p, float), 1.0)
        k = self.dist / max(1.0, -q[2]) / self.half * SC.SIDE / 2
        return SC.SIDE / 2 + q[0] * k, SC.SIDE / 2 - q[1] * k

    def point(self, bone: str) -> tuple[float, float]:
        return self.at(self.joints[bone])

    def handles(self) -> dict[str, tuple[float, float]]:
        out = {}
        for h, (_n, b, _c, _t) in HANDLES.items():
            for s in ("L", "R") if b.endswith(".") else ("",):
                out[h + ("." + s if s else "")] = self.point(_k(b, s))
        return out

    def links(self) -> list[tuple]:
        out = [(self.point("spine05"), self.point("neck01")), (self.point("neck01"), self.point("head"))]
        out += [(self.point("neck01"), self.point("upperarm01." + s)) for s in "LR"] + [(self.point("spine05"), self.point("upperleg01." + s)) for s in "LR"]
        return out + [(self.point(a + s), self.point(b + s)) for a, b in LINKS for s in "LR"]


def controls_of(handle: str) -> tuple[str, ...]:
    h, _d, s = handle.partition(".")
    return tuple(_k(c, s) for c in HANDLES[h][2])


def say(handle: str) -> str:
    """«Codo derecho»: los lados, los de la persona."""
    h, _d, s = handle.partition(".")
    n = HANDLES[h][0]
    end = "a" if n[-1] == "a" else "o"
    return n + {"L": " izquierd" + end, "R": " derech" + end, "": ""}[s]


def value(m: dict, k: str, folder: str | None = None) -> float:
    """Los grados de un mando ahora; si no se ha tocado, los que tiene la figura de partida."""
    if k in m["pose"]:
        return m["pose"][k]
    from body3d import pose as BP
    f, s = figure(m, folder), k[-1]
    if k[:-1] in ("elbow.", "knee."):
        return round(BP.flexion(f, f.v, s)["elbow" if k[0] == "e" else "knee"], 1)
    if k[:-1] == "arm_out.":
        d = f.joint("lowerarm01." + s) - f.joint("upperarm01." + s)
        return round(math.degrees(math.atan2(abs(d[0]), math.hypot(d[1], d[2]))), 1)
    return 0.0


def put(m: dict, k: str, deg: float) -> dict:
    """La postura con ese mando en esos grados, dentro de su tope. Deja de ser «la de» nadie."""
    lo, hi = limits(k)
    return {"pose": {**m["pose"], k: round(min(hi, max(lo, float(deg))), 1)}, "from": ""}


def pull(m: dict, handle: str, xy: tuple[float, float], folder: str | None = None) -> dict:
    """La postura al llevar lo que hay detrás de esa articulación hacia `xy` (papel): tirar del codo lleva la mano."""
    h, _d, s = handle.partition(".")
    ks, tip, b = controls_of(handle), _k(HANDLES[h][3], s), _k(HANDLES[h][1], s)
    x = np.array([value(m, k, folder) for k in ks])

    def miss(v):
        q = dict(m)
        for k, a in zip(ks, v):
            q = {**q, **put(q, k, a)}
        w = View(q, folder)
        a, z = np.array(w.point(b)), np.array(w.point(tip))
        d, want = z - a, np.asarray(xy, float) - a
        n = max(np.linalg.norm(want), 1e-6)
        full = np.linalg.norm(w.joints[tip] - w.joints[b]) / w.half * SC.SIDE / 2
        return (d - want / n * min(n, full)) / full, q
    r, best = miss(x)
    for _ in range(8):
        jac = np.stack([(miss(x + e)[0] - r) / 2 for e in np.eye(len(x)) * 2], 1)
        step = np.linalg.solve(jac.T @ jac + 2e-6 * np.eye(len(x)), -jac.T @ r)
        lo, hi = np.array([limits(k) for k in ks]).T
        for part in (1, .5, .2):
            y = np.clip(x + np.clip(step, -40, 40) * part, lo, hi)
            q, d = miss(y)
            if q @ q < r @ r - 1e-8:
                x, r, best = y, q, d
                break
        else:
            break
    return {"pose": best["pose"], "from": ""}


def pull_tip(m: dict, handle: str, delta: tuple[float, float], folder: str | None = None) -> dict:
    """Tirar de un punto `delta` px de papel desde esta postura."""
    h, _d, s = handle.partition(".")
    z = View(m, folder).point(_k(HANDLES[h][3], s))
    return pull(m, handle, (z[0] + delta[0], z[1] + delta[1]), folder)


# ---------------------------------------------------------------- pintarlo
def _sun(yaw: float, pitch: float, lux: float, angle: float, color: str = "") -> dict:
    from render3d import lights as LI, scene as RS
    li = RS.light("sun", angle=angle, intensity=lux, **({"color": color} if color else {}))
    LI.place(li, (0, 0, 0), yaw, pitch, 1000.0)
    return li


class Painter:
    """Pinta el modelo sin ventana. `ok` es False sin OpenGL 3.3 (`why` lo dice). Va en el hilo de la ventana."""

    def __init__(self, folder: str | None = None):
        from render3d.pbr import SceneOffscreen
        self.folder, self.off = folder, SceneOffscreen()
        self.ok = self.off.ok
        self.why = "" if self.ok else "Este equipo no puede pintar en 3D: hace falta una tarjeta gráfica con OpenGL 3.3."
        self._model: tuple = ("", None)

    def body(self, m: dict) -> dict:
        import json
        from body3d import wear as W
        k = json.dumps([m["spec"], m["pose"]], sort_keys=True)
        if self._model[0] != k:
            self._model = (k, W.model(figure(m, self.folder), m["pose"]))
        return self._model[1]

    def view(self, m: dict) -> View:
        """Dónde cae cada punto, con el suelo exacto."""
        f, v = figure(m, self.folder), self.body(m)["v"]
        w = View(m, self.folder)
        return View(m, self.folder, float(w.joints["head"][1] - v[f.base.bones["head"]["head"]].mean(axis=0)[1]))

    def scene(self, m: dict, lines: bool = False) -> dict:
        from body3d import wear as W
        from render3d import scene as RS
        d = self.body(m)
        flat = lines and "#FFFFFF"
        sc = W.scene(d, RS.material("matte", name=W.SKIN, color=flat or SKIN, roughness=.9 if lines else .62), "#8C8C8C" if lines else WEAR)
        if lines:                                                  # la luz, desde el ojo: lo que se pone de canto se oscurece y sale la línea
            sc["lights"] = [_sun(m["yaw"], m["pitch"], 3.0, .5)]
            sc["env"] = RS.environment({**sc["env"], "strength": 0.0})
            return sc
        yaw, pitch = m["light"]
        behind = max(0.0, -math.cos(math.radians(yaw)) * math.cos(math.radians(pitch)))           # a contraluz solo se ve el filo: más fuerte
        sc["lights"] = [_sun(m["yaw"] + yaw, pitch, (.6 + 4.4 * m["power"]) * (1 + 1.6 * behind), 1.0 + 60 * (1 - m["hard"]) ** 2, "#FFF1DE")]
        sc["env"] = RS.environment({**sc["env"], "kind": "studio", "strength": .06 + 1.5 * m["rest"]})
        return sc

    def picture(self, m: dict, side: int = 1200, samples: int = 24, lines: bool | None = None):
        """El papel entero en `side` × `side`, transparente alrededor del modelo."""
        lines = m["look"] == "lineas" if lines is None else lines
        img = self._still(m, side, 4 if lines and samples < 8 else samples, lines)
        return outline(img) if lines else img

    def crop(self, m: dict, w: int, h: int, samples: int = 12):
        """El modelo encuadrado para una miniatura."""
        v = self.view(m)
        q = self.body(m)["v"][:v.f.base.nb] + [0, v.floor, 0]
        q = np.array([v.at(q[i]) for i in {int(g(q @ e)) for e in np.vstack([np.eye(3), v.see[0, :3], v.see[1, :3]]) for g in (np.argmin, np.argmax)}])
        (x0, y0), (x1, y1) = q.min(axis=0) - 70, q.max(axis=0) + 70
        k = min(w / (x1 - x0), h / max(1500.0, y1 - y0))           # quien se agacha no sale más grande que quien está de pie
        img = self._still(m, max(8, round(SC.SIDE * k)), samples, False)
        return img.copy(round((x0 + x1) / 2 * k - w / 2), round(y1 * k - h), w, h)

    def _still(self, m: dict, side: int, samples: int, lines: bool):
        from render3d import shots as SH, still as ST
        v = self.view(m)
        fov = 2 * math.atan(v.half / v.dist)
        shot = SH.clean({"size": [side, side], "focal": SH.SENSOR / 2 / math.tan(fov / 2), "auto": False, "transparent": True,
                         "view": {"view": "persp", "target": (v.target - [0, v.floor, 0]).tolist(), "yaw": m["yaw"], "pitch": m["pitch"], "dist": v.dist,
                                  "fov": math.degrees(fov), "radius": v.height, "ortho": False}})
        return ST.render(self.off, self.scene(m, lines), shot, samples)

    def close(self) -> None:
        self.off.close()


def outline(img):
    """Las líneas del modelo: el contorno, donde el cuerpo se pone de canto y el borde de la ropa."""
    import cv2
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    h, w = img.height(), img.width()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w].astype(np.float32)
    k = w / 1200
    lum, al = a[..., 1], a[..., 3] / 255
    lum = np.where(al > .5, lum, 255)
    ref = cv2.GaussianBlur(lum, (0, 0), 7 * k)                    # más oscuro que lo de su alrededor = un canto o un pliegue
    fold = np.clip((ref - lum - 14) / 26, 0, 1) * (al > .5)
    edge = cv2.morphologyEx(al, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, int(4 * k) | 1),) * 2))
    ink = cv2.GaussianBlur(np.maximum(np.clip(edge, 0, 1), fold), (0, 0), .7 * k)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = (43, 52, 74)
    out[..., 3] = np.clip(ink * 255, 0, 255)
    return QImage(out.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
