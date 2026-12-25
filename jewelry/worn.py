"""«Verla puesta» (sin ventana, lámina 27 de Joyeria5, D-383): la joya a su tamaño real sobre un maniquí gris con camiseta. No es una persona.

    sc = scene(ring, parts, "navy", "warm")      # el maniquí (el cuerpo común, `body3d`), la joya en su sitio y su luz
    s = shot(sc, ring, "main", (1600, 1600))     # `VIEWS`: puesta, de cerca y de lado

- **Colgante**: la cadena se apoya en el cuello con su largo de verdad y el colgante descansa en el pecho. La cadena solo acompaña: no es parte de la joya.
- **Pendiente**: uno, en el lóbulo. El de palillo sigue la oreja; el de gancho y el aro cuelgan a plomo.
- **Pulsera**: el brazo se agranda o se achica hasta la muñeca que dice la joya, que es la que no cambia, y la pulsera cae hasta apoyarse.

Los ejes de aquí son los de la escena: Y arriba, Z hacia delante y X hacia la izquierda de quien la lleva. `L.up` deja la joya así.
"""
from __future__ import annotations

import functools
import math

import cv2
import numpy as np

from body3d import figure as F
from body3d import pose as BP
from body3d import source as BS
from body3d import wear as BW
from render3d import lights as LT
from render3d import scene as SC
from render3d import shots as SH

from . import checks_pieces as CP
from . import look as L
from . import pieces as PC
from . import rings as R

WHERE = {"pendant": "Cuello", "earrings": "Oreja", "bracelet": "Muñeca"}
SHIRTS = {"navy": ("Azul oscuro", "#2E3A4C"), "black": ("Negro", "#1C1E23"), "grey": ("Gris", "#7F848C"), "white": ("Blanco", "#E9E7E2")}
VIEWS = {"main": "Puesta", "near": "De cerca", "side": "De lado"}
CHAINS = (400, 450, 500, 600)
GREY = "#A9A6A2"
SPEC = {"sex": "female"}
POSE = {"neck": {"arm_out.": 14, "elbow.": 8}, "wrist": {"arm_out.L": 72, "arm_forward.L": 10, "elbow.L": 18, "fingers.L": 14, "forearm_turn.L": 0}}
#      desde dónde se mira: (giro, altura, mm que entran de alto)
CAMS = {"pendant": {"main": (14, 4, 330), "near": (10, 4, 100), "side": (58, 4, 260)},
        "earrings": {"main": (62, 4, 210), "near": (72, 2, 64), "side": (22, 2, 230)},
        "bracelet": {"main": (12, 38, 250), "near": (0, 48, 120), "side": (62, 24, 230)}}
LOBE = 4.2                                                      # mm del borde de abajo del lóbulo a su agujero
THICK = 3.6                                                     # y su grosor


def ready() -> bool:
    return BS.ready()


def possible(ring: dict) -> bool:
    return PC.ours(ring)


# ------------------------------------------------------------------ el maniquí
@functools.lru_cache(2)
def _body(pose: str) -> dict:
    """La piel, la prenda y las articulaciones de la izquierda, en mm."""
    f = F.figure(SPEC)
    m = BW.model(f, POSE[pose])
    at = lambda b: m["v"][f.base.bones[b]["head"]].mean(axis=0)  # noqa: E731
    return {**{k: (m[k]["pos"], m[k]["tri"], m[k]["nrm"]) for k in ("skin", "wear")}, "elbow": at("lowerarm01.L"), "wrist": at("wrist.L"), "hand": at("finger3-1.L")}


def _box(mesh: tuple, c, r: float) -> tuple:
    """Solo lo que queda a menos de `r` mm de `c`: lo demás no sale en la foto."""
    p, t, n = mesh
    t = t[(np.abs(p[t].mean(axis=1) - c) < r).all(axis=1)]
    used, inv = np.unique(t, return_inverse=True)
    return p[used], inv.reshape(-1, 3), n[used]


def _keep(mesh: tuple, f) -> tuple:
    """La parte con f > 0, cortada justo por la línea."""
    p, t, n = mesh
    d = f(p)
    t, q, k = BW._cut(t[(d[t] > 0).any(axis=1)], d)
    mix = lambda x: x[q[:, 0]] * (1 - k[:, None]) + x[q[:, 1]] * k[:, None]  # noqa: E731
    return mix(p), t, mix(n)


@functools.lru_cache(1)
def _neck() -> dict:
    """El busto con su camiseta de escote redondo: {"skin", "shirt": [mallas], "all": (puntos, normales) de lo que toca la cadena}."""
    b = _body("neck")
    c = np.array([0.0, 1400, 20])
    skin = _box(b["skin"], c, 480)

    def collar(p):
        x, y, z = p.T
        low = np.where(z > -10, 1.0, 0.55)
        return np.where(y > 1462, -1.0, np.sqrt((x / 112) ** 2 + ((y - 1425) / (118 * low)) ** 2) - 1)
    p, t, n = _keep(skin, collar)
    wear = _box(b["wear"], c, 480)
    shirt = [(p + n * 1.6, t, n), (wear[0] + wear[2] * 0.2, wear[1], wear[2])]
    pos = np.concatenate([skin[0], *(x[0] for x in shirt)])
    nrm = np.concatenate([skin[2], *(x[2] for x in shirt)])
    return {"skin": skin, "shirt": shirt, "all": (pos, nrm)}


def _near(q: np.ndarray, p: np.ndarray) -> np.ndarray:
    """El punto de `p` más cercano a cada uno de `q`."""
    out = []
    for x in np.array_split(q, max(1, len(q) // 200)):
        out.append((np.sum(x * x, 1)[:, None] - 2 * x @ p.T + np.sum(p * p, 1)).argmin(axis=1))
    return np.concatenate(out)


def _hull(p: np.ndarray, o: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    q = np.column_stack([(p - o) @ a, (p - o) @ b]).astype(np.float32)
    return cv2.convexHull(q)[:, 0].astype(float)


def _cut(mesh: tuple, o, n) -> np.ndarray:
    """Los puntos donde esa malla cruza el plano que pasa por `o`."""
    p, t, _n = mesh
    d = (p - o) @ n
    a, b = t.reshape(-1), np.roll(t, -1, axis=1).reshape(-1)
    k = (d[a] < 0) != (d[b] < 0)
    a, b = a[k], b[k]
    return p[a] + (p[b] - p[a]) * (d[a] / (d[a] - d[b]))[:, None]


def _even(c: np.ndarray, n: int) -> np.ndarray:
    """Una línea cerrada, con sus puntos a la misma distancia."""
    c = np.vstack([c, c[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    u = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(u, s, c[:, k]) for k in range(c.shape[1])], axis=1)


def _long(c: np.ndarray) -> float:
    return float(np.linalg.norm(c - np.roll(c, 1, axis=0), axis=1).sum())


def _smooth(c: np.ndarray, s: float) -> np.ndarray:
    """Media móvil (gaussiana) de una línea cerrada."""
    w = int(3 * s)
    k = np.exp(-0.5 * (np.arange(-w, w + 1) / s) ** 2)
    k /= k.sum()
    big = np.concatenate([c[-w:], c, c[:w]])
    return np.stack([np.convolve(big[:, j], k, "valid") for j in range(3)], axis=1)


@functools.lru_cache(16)
def _drape(long: float, lift: float) -> np.ndarray:
    """Por dónde va una cadena de ese largo: se suelta alrededor del cuello y cae por su peso, resbalando sobre la piel y la camiseta, a `lift` mm de ellas.
    No se estira. El punto 0 es el más bajo, de donde cuelga la joya."""
    n = _neck()
    pos, nrm = n["all"]
    near = cv2.flann.Index(pos.astype(np.float32), {"algorithm": 1, "trees": 1})
    back = _cut(n["skin"], np.array([0, 1412.0, 0]), np.array([0, 1.0, 0]))
    back = back[np.abs(back[:, 0]) < 90]
    ring = _hull(back, np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
    c = _even(ring, 64)
    c = (c - c.mean(axis=0)) * 1.08 + c.mean(axis=0)            # suelta, justo por fuera del cuello
    x = np.column_stack([c[:, 0], np.full(64, 1416.0), c[:, 1]])
    x = np.roll(x, -int(x[:, 2].argmax()), axis=0)
    for turn, steps in enumerate((1600, 220, 120)):
        if turn:
            x = _even(x, 2 * len(x))
        k = len(x)
        rest, vel = long / k, np.zeros_like(x)
        fall = np.full(k, 0.06 / 2 ** turn)
        fall[0] *= 5                                           # lo que pesa el colgante
        for step in range(steps):
            was = x
            x = x + vel * 0.92
            x[:, 1] -= fall
            for _ in range(24):
                for odd in (0, 1):                             # los tramos pares y los impares, por turnos
                    a, b = np.arange(odd, k, 2), (np.arange(odd, k, 2) + 1) % k
                    d = x[b] - x[a]
                    m = np.linalg.norm(d, axis=1, keepdims=True)
                    d *= 0.5 * (m - rest) / np.maximum(m, 1e-9)
                    x[a] += d
                    x[b] -= d
            i, _d = near.knnSearch(x.astype(np.float32), 3, params={"checks": 48})
            q, e = pos[i].mean(axis=1), nrm[i].mean(axis=1)
            e /= np.linalg.norm(e, axis=1, keepdims=True)
            x = x + e * np.clip(lift - np.einsum("ij,ij->i", x - q, e), 0, 6)[:, None]
            x = (x + np.roll(x[::-1], 1, axis=0) * [-1, 1, 1]) / 2           # igual por los dos lados
            vel = np.clip(x - was, -1.5, 1.5)
            if step % 50 == 49 and np.abs(vel).max() < 0.02:
                break                                          # ya no se mueve
    if _long(x) > 1.04 * long:
        raise ValueError(f"Una cadena de {long / 10:g} cm no da la vuelta al cuello del maniquí")
    return _even(x, 900)


def _tube(line: np.ndarray, side: np.ndarray, r: float, n: int = 7) -> tuple:
    """Un hilo redondo por una línea cerrada y plana; `side` = lo perpendicular a su plano."""
    t = np.roll(line, -1, axis=0) - np.roll(line, 1, axis=0)
    out = np.cross(t / np.linalg.norm(t, axis=1, keepdims=True), side)
    a = np.arange(n) * 2 * math.pi / n
    nrm = (out[:, None] * np.cos(a)[None, :, None] + side * np.sin(a)[None, :, None]).reshape(-1, 3)
    m, i = len(line), np.arange(len(line) * n).reshape(-1, n)
    j, k = np.roll(i, -1, axis=0), np.roll(i, -1, axis=1)
    q = np.roll(j, -1, axis=1)
    tri = np.concatenate([np.stack([i, k, j], -1).reshape(-1, 3), np.stack([k, q, j], -1).reshape(-1, 3)])
    return np.repeat(line, n, axis=0) + nrm * r, tri, nrm, m


def chain(path: np.ndarray, thick: float) -> tuple:
    """Eslabones de una cadena fina de `thick` mm a lo largo de `path`."""
    wire, wide = 0.13 * thick, thick
    long = 1.45 * wide
    pitch = long - 4 * wire
    count = max(8, round(_long(path) / pitch))
    c = _even(path, 2 * count)
    mid, d = c[::2], np.roll(c, -1, axis=0)[::2] - np.roll(c, 1, axis=0)[::2]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    e = np.cross(d, [0.0, 0, 1])
    e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-9)
    f = np.cross(d, e)
    a = np.arange(14) * 2 * math.pi / 14
    r = wide / 2 - wire
    flat = np.column_stack([np.cos(a) * r + np.sign(np.round(np.cos(a), 6)) * (long - wide) / 2, np.sin(a) * r, np.zeros(14)])
    p, t, n, _m = _tube(flat, np.array([0, 0, 1.0]), wire)
    roll = math.radians(45) * np.where(np.arange(count) % 2, 1, -1)
    y = e * np.cos(roll)[:, None] + f * np.sin(roll)[:, None]
    m = np.stack([d, y, np.cross(d, y)], axis=1)                # (eslabón, eje, xyz)
    put = lambda q: np.einsum("pk,nkj->npj", q, m)  # noqa: E731
    return (put(p) + mid[:, None]).reshape(-1, 3), (t[None] + np.arange(count)[:, None, None] * len(p)).reshape(-1, 3), put(n).reshape(-1, 3)


# ------------------------------------------------------------------ la joya en su sitio
def _own(ring: dict, parts: dict) -> tuple[list, list]:
    """La joya en sus propios ejes (Y arriba, Z hacia quien mira): (metal, piedras). De un par, solo uno."""
    metal = [(L.up(p), t, L.up(n)) for p, t, n in parts.values() if len(t)]
    gems = [(g, (L.up(p), t, L.up(n))) for g, p, t, n in L.stone_meshes(ring)]
    if ring["kind"] == "earrings" and ring["fit"]["pair"] == "mirror":
        far = PC.width(ring) / 2 + 4.0
        metal = [_half(x, far) for x in metal]
        gems = [(g, _half(x, far)) for g, x in gems if x[0][:, 0].mean() > 0]
    return metal, gems


def _half(mesh: tuple, far: float) -> tuple:
    p, t, n = mesh
    t = t[p[t][:, :, 0].mean(axis=1) > 0]
    used, inv = np.unique(t, return_inverse=True)
    return p[used] - [far, 0, 0], inv.reshape(-1, 3), n[used]


def _frame(z, up) -> np.ndarray:
    """Filas: a dónde van los ejes X, Y y Z de la joya."""
    z = np.asarray(z, float) / np.linalg.norm(z)
    y = np.asarray(up, float) - z * (np.asarray(up, float) @ z)
    y /= np.linalg.norm(y)
    return np.stack([np.cross(y, z), y, z])


def _on_neck(r: dict, metal: list) -> dict:
    if r["size"] > 1000:
        raise ValueError("Con más de 100 cm de cadena la joya queda fuera del maniquí")
    n = _neck()
    thick = r["fit"]["chain"] or 1.2
    path = _drape(float(r["size"]), thick / 2 + 0.1)
    pos, nrm = n["all"]
    low = path[0]
    y, z = CP.pivot(r)
    # se apoya en el pecho: se inclina con él y sale lo justo para no meterse
    at = low + [0, -PC.hole(r) / 2 + thick / 2, 0]
    drop = low[1] + min(float(m[0][:, 1].min()) for m in metal) - y
    chest = pos[(np.abs(pos[:, 0]) < 10) & (pos[:, 2] > 0) & (pos[:, 1] < low[1] + 4) & (pos[:, 1] > drop - 12)]
    a, _b = np.polyfit(chest[:, 1], chest[:, 2], 1) if len(chest) > 3 else (0.0, 0.0)
    m = _frame([0, -a, 1], [0, 1, a])
    pts = np.concatenate([x[0] for x in metal])
    pts = (pts[:: max(1, len(pts) // 1500)] - [0, y, z]) @ m + at
    q = _near(pts, pos)
    in_ = float(np.max(0.15 - np.einsum("ij,ij->i", pts - pos[q], nrm[q])))
    at = at + m[2] * max(0.0, in_)
    return {"skin": n["skin"], "shirt": n["shirt"], "m": m, "from": np.array([0, y, z]), "at": at, "chain": chain(path, thick), "look": at + [0, -8, 0], "size": 120.0}


@functools.lru_cache(1)
def _ear() -> tuple:
    """El agujero del lóbulo izquierdo: (punto, hacia fuera)."""
    p, _t, n = _body("neck")["skin"]
    k = (p[:, 0] > 66) & (p[:, 1] > 1490) & (p[:, 1] < 1590) & (n[:, 0] > 0.6)
    q, m = p[k], n[k]
    low = q[:, 1].argsort()[:12]
    c = q[low].mean(axis=0)
    i = np.linalg.norm(q - (c + [0, LOBE - 2, 0]), axis=1).argsort()[:8]
    out = m[i].mean(axis=0)
    return q[i].mean(axis=0), out / np.linalg.norm(out)


def _on_ear(r: dict, metal: list) -> dict:
    b, (hole, out) = _body("neck"), _ear()
    how, v = r["fit"]["type"], PC.values(r)
    flat = np.array([out[0], 0, out[2]]) / math.hypot(out[0], out[2])
    if how == "post":
        from forms import params as PA
        m, frm, at = _frame(out, [0, 1, 0]), np.array([0, PA.number(PC.post_y(r), v), 0]), hole + out * 0.2
    else:                                                      # cuelgan a plomo del agujero
        pts = np.concatenate([x[0] for x in metal])
        top = pts[pts[:, 1] > pts[:, 1].max() - 0.05]
        wire = r["fit"]["wire"]
        # el aro atraviesa el lóbulo de lado a lado: se ve entero de frente
        z = np.cross(flat, [0, 1.0, 0]) if how == "hoop" else flat
        m, frm, at = _frame(z if how != "hoop" or z[2] > 0 else -z, [0, 1, 0]), np.array([0, top[:, 1].max() - wire / 2, 0.0 if how == "hoop" else top[:, 2].mean()]), hole - out * THICK / 2
    c = np.array([60.0, 1530, 20])
    n = _neck()
    return {"skin": _box(b["skin"], c, 260), "shirt": n["shirt"], "m": m, "from": frm, "at": at, "look": hole + [0, 12, 0], "size": 110.0}


def _rim(q: np.ndarray, how, bins: int = 72) -> np.ndarray:
    """Hasta dónde llega una nube de puntos en cada dirección desde (0, 0); nan donde no hay."""
    a = ((np.arctan2(q[:, 1], q[:, 0]) / (2 * math.pi) + 1) % 1 * bins).astype(int) % bins
    d, out = np.hypot(q[:, 0], q[:, 1]), np.full(bins, np.nan)
    for i in np.unique(a):
        out[i] = how(d[a == i])
    return out


def _on_wrist(r: dict, metal: list) -> dict:
    b = _body("wrist")
    ax = b["wrist"] - b["elbow"]
    ax /= np.linalg.norm(ax)
    o = b["wrist"] - ax * 16
    arm = _box(b["skin"], o, 330)
    p = arm[0][(np.linalg.norm(arm[0] - o, axis=1) < 70)]
    cut = p[np.abs((p - o) @ ax) < 4]
    o = o + (cut.mean(axis=0) - o) - ax * ((cut.mean(axis=0) - o) @ ax)
    back = np.cross(ax, np.cross([0, 1.0, 0], ax))              # hacia arriba, sin salirse del corte
    back /= np.linalg.norm(back)
    e = np.cross(back, ax)
    h = _hull(cut, o, e, back)
    # el lado ancho de la muñeca, el que quede más tumbado
    c = _even(h, 400)
    _u, _s, vt = np.linalg.svd(c - c.mean(axis=0), full_matrices=False)
    wide = vt[0] * (1 if vt[0][0] > 0 else -1)
    x = e * wide[0] + back * wide[1]
    z = np.cross(x, ax)
    if z @ back < 0:
        x, z = -x, -z
    o = o + e * c.mean(axis=0)[0] + back * c.mean(axis=0)[1]
    m = np.stack([x, np.cross(z, x), z])
    k = r["size"] / _long(c)
    c = np.column_stack([(c - c.mean(axis=0)) @ wide, (c - c.mean(axis=0)) @ [-wide[1], wide[0]]])
    if (e * -wide[1] + back * wide[0]) @ z < 0:
        c[:, 1] *= -1
    pts = np.concatenate([q[0] for q in metal])[:, [0, 2]]
    down = -np.array([x[1], z[1]])
    down /= max(np.linalg.norm(down), 1e-9)

    def room(t, k):
        """Lo que queda libre entre la muñeca y la pulsera con ella `t` mm más abajo."""
        return float(np.nanmin(_rim(pts + down * t, np.min) - _rim(_even(c * k, 720), np.max)))
    for _ in range(12):                                         # una muñeca de verdad no es el óvalo de la receta
        if room(0.0, k) > 0.1:
            break
        k *= 0.99
    t = 0.0
    while t < 25 and room(t + 0.25, k) > 0.1:
        t += 0.25
    skin = (o + (arm[0] - o) * k, arm[1], arm[2])
    return {"skin": skin, "shirt": [], "m": m, "from": np.zeros(3), "at": o + x * down[0] * t + z * down[1] * t, "look": o + ax * 22, "size": 110.0}


ON = {"pendant": _on_neck, "earrings": _on_ear, "bracelet": _on_wrist}


def scene(ring: dict, parts: dict, shirt: str = "navy", bg: str = "#EDE9E2") -> dict:
    """`parts` = los trozos de la joya terminada, montada (`view.parts` o `quick.mesh`). `ValueError` si esa joya no va en el maniquí."""
    r = R.clean(ring)
    if not possible(r):
        raise ValueError("Un anillo aún no se puede ver puesto")
    metal, gems = _own(r, parts)
    w = ON[r["kind"]](r, metal)
    sc = SC.new_scene()
    grey = SC.add_material(sc, SC.material("matte", name="Maniquí", color=GREY, roughness=0.62), "body")
    cloth = SC.add_material(sc, SC.material("fabric", name="Camiseta", color=SHIRTS[shirt][1], opacity=1.0, alpha="opaque"), "shirt")
    gold = SC.add_material(sc, L.metal(r["metal"]), "metal")
    prim = lambda x, mat: SC.prim(x[0], x[1], x[2], None, mat)  # noqa: E731
    put = lambda x: ((x[0] - w["from"]) @ w["m"] + w["at"], x[1], x[2] @ w["m"])  # noqa: E731
    SC.add_object(sc, prim(w["skin"], grey), "Maniquí", oid="body")
    if w["shirt"]:
        SC.add_object(sc, [prim(x, cloth) for x in w["shirt"]], "Camiseta", oid="shirt")
    if "chain" in w:
        SC.add_object(sc, prim(w["chain"], gold), "Cadena", oid="chain")
    SC.add_object(sc, [prim(put(x), gold) for x in metal], "Joya", oid="ring")
    for i, (g, x) in enumerate(gems):
        mat = SC.add_material(sc, L.gem(g["stone"]), "gem" + ("/" + g["stone"]["gem"] if g["id"] else ""))
        SC.add_object(sc, prim(put(x), mat), "Piedra", oid=f"stone{i or ''}")
    rec = L._light()
    sc["env"].update(kind="showroom", strength=0.9, bg=bg)
    sc["lights"] = [LT.make(s, np.array(w["look"], float), w["size"]) for s in rec["lights"]]
    sc["look"] = [float(q) for q in w["look"]]
    return sc


def shot(sc: dict, ring: dict, view: str = "main", size=(1600, 1600), light: float = 0.0) -> dict:
    s = SH.new(sc, "", size, focal=100.0)
    s["exposure"] = light
    c = SH.camera(s)
    yaw, pitch, tall = CAMS[ring["kind"]][view]
    if ring["base"] == "hoop":
        yaw = {"main": 34, "near": 26, "side": 74}[view]
    c.yaw, c.pitch = yaw, pitch
    c.target = np.array(sc["look"], float)
    if view == "near":
        lo, hi = SC.bbox(sc, {"ring"})
        c.target = (lo + hi) / 2
        tall = max(tall, 1.5 * float((hi - lo).max()))
    c.dist = tall / 2 / math.tan(math.radians(c.fov) / 2)
    s["view"] = c.state()
    return s


def said(ring: dict, view: str = "main") -> str:
    """Lo que se lee debajo de la foto."""
    r, where = ring, WHERE[ring["kind"]]
    more = PC.sized(r).lower() if r["kind"] != "earrings" else PC.BASES["earrings"][r["base"]].lower()
    if r["kind"] == "bracelet":
        more = more.replace("muñeca de", "de")
        return (f"{where} {more}") if view == "main" else VIEWS[view]
    return f"{where} · {more}" if view == "main" else VIEWS[view]
