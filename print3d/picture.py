"""La pieza dibujada, sin tarjeta gráfica ni ventana (numpy + OpenCV): miniaturas, posturas y la pieza cortada por la mitad.

    img = draw(pos, tri, 264, 168, yaw=-28, pitch=20)              # (alto, ancho, 4) RGBA, con el fondo transparente
    img = draw(pos, tri, 300, 400, cut=True, color="#B7EE6A")      # cortada de frente: lo macizo en ese color, y detrás lo de dentro
    img = draw(pos, tri, 300, 260, yaw=-20, pitch=8, bed="#39435C")

La sección se calcula con las capas de `raster` (exacta al punto). Vale en cualquier hilo.
"""
from __future__ import annotations

import cv2
import numpy as np

from sculpt import mesh as M
from sculpt.progress import beat

GREY = "#DDE1EA"
LIGHT = np.array([-0.45, 0.62, -0.64])                    # en la vista: derecha, arriba, hacia dentro
FILL = np.array([0.75, 0.1, -0.6])
PER_DOT = 5                                               # muestras por punto del dibujo
MOST = 5_000_000


def _rgb(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def axes(yaw: float, pitch: float) -> np.ndarray:
    """Filas: derecha, arriba y hacia dentro. A 0° se mira de frente (hacia +Y); el giro lleva la vista alrededor de Z."""
    a, b = np.radians([yaw, pitch])
    f = np.array([-np.sin(a) * np.cos(b), np.cos(a) * np.cos(b), -np.sin(b)])
    r = np.array([np.cos(a), np.sin(a), 0.0])
    return np.stack([r, np.cross(r, f), f])


def _section(p: np.ndarray, t: np.ndarray, y: float, org, k: float, W: int, H: int) -> np.ndarray:
    """Qué puntos (alto, ancho, el de arriba primero) son macizos en el corte y = `y`."""
    from .raster import Stack
    q = np.column_stack([p[:, 0] - org[0], p[:, 2] - org[1], p[:, 1]])
    flip = q[:, 2].min()
    q[:, 2] -= flip
    st = Stack((q, t[:, ::-1]), {"x_mm": W / k, "y_mm": H / k, "z_mm": float(q[:, 2].max()) + 1}, layer_mm=2 * (y - flip), px=(W, H))
    return st.image(0) > 0


def draw(p: np.ndarray, t: np.ndarray, w: int, h: int, yaw: float = -28.0, pitch: float = 20.0, cut: bool = False, color: str = "#B7EE6A",
         bed: str | None = None, tint: str = GREY, fill: float = 0.86) -> np.ndarray:
    p = np.asarray(p, float)
    W, H, n = w * 2, h * 2, M.face_normals(p, t)
    A = np.eye(3)[[0, 2, 1]] if cut else axes(yaw, pitch)
    size = np.linalg.norm(n, axis=1)
    n = n / np.maximum(size[:, None], 1e-300)
    q = p @ A.T
    lo, hi = q[:, :2].min(axis=0), q[:, :2].max(axis=0)
    floor = None
    if bed:
        a, b = p.min(axis=0), p.max(axis=0)
        m = 0.18 * float((b - a)[:2].max()) + 2
        floor = np.array([[a[0] - m, a[1] - m, a[2]], [b[0] + m, a[1] - m, a[2]], [b[0] + m, b[1] + m, a[2]], [a[0] - m, b[1] + m, a[2]]]) @ A.T
        lo, hi = np.minimum(lo, floor[:, :2].min(axis=0)), np.maximum(hi, floor[:, :2].max(axis=0))
    k = float(min(W * fill / max(hi[0] - lo[0], 1e-9), H * fill / max(hi[1] - lo[1], 1e-9)))
    org = (lo + hi) / 2 - np.array([W, H]) / 2 / k         # lo que cae en la esquina de abajo a la izquierda
    y = float((p[:, 1].min() + p[:, 1].max()) / 2) if cut else None
    face = n @ A[2] < -1e-6
    if cut:
        face &= p[t][:, :, 1].max(axis=1) > y
    ids = np.nonzero(face)[0]
    rgb, seen = np.zeros((H, W, 3), np.float32), np.zeros((H, W), bool)
    if floor is not None:
        pts = np.round(np.column_stack([(floor[:, 0] - org[0]) * k, H - (floor[:, 1] - org[1]) * k]) * 16).astype(np.int32)
        m = np.zeros((H, W), np.uint8)
        cv2.fillConvexPoly(m, pts, 255, cv2.LINE_8, 4)
        seen = m > 0
        rgb[seen] = _rgb(bed)
    if len(ids):
        see = size[ids] / 2 * np.abs(n[ids] @ A[2])         # lo que ocupa cada cara en el dibujo
        many = int(np.clip(see.sum() * k * k * PER_DOT, 20_000, MOST))
        rng = np.random.default_rng(3)
        each = np.floor(see / see.sum() * many + rng.random(len(ids))).astype(int)
        f = np.repeat(ids, each)
        u, v = np.sqrt(rng.random(len(f), dtype=np.float32)), rng.random(len(f), dtype=np.float32)
        x = (1 - u, u * (1 - v), u * v)
        vn = np.zeros_like(p)
        for j in range(3):
            for c in range(3):
                vn[:, c] += np.bincount(t[:, j], n[:, c] * size, len(p))
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-300)
        at = sum(q[t[f, j]] * x[j][:, None] for j in range(3))
        nr = np.zeros((len(f), 3), np.float32)
        for j in range(3):                                # liso donde la superficie es lisa, vivo en los cantos
            soft = np.einsum("ij,ij->i", vn[t[ids, j]], n[ids]) > 0.8
            pick = np.zeros((len(t), 3), np.float32)
            pick[ids] = np.where(soft[:, None], vn[t[ids, j]], n[ids])
            nr += pick[f] * x[j][:, None]
        if cut:
            on = at[:, 2] >= y
            at, nr = at[on], nr[on]
        col = np.clip(((at[:, 0] - org[0]) * k).astype(int), 0, W - 1)
        row = np.clip(H - 1 - ((at[:, 1] - org[1]) * k).astype(int), 0, H - 1)
        i, z = row * W + col, at[:, 2].astype(np.float32)
        near = np.full(W * H, np.inf, np.float32)
        np.minimum.at(near, i, z)
        on = z <= near[i] + 3 / k
        i, nr = i[on], nr[on] @ A.T.astype(np.float32)
        got = np.stack([np.bincount(i, nr[:, c], W * H) for c in range(3)], axis=1).reshape(H, W, 3).astype(np.float32)
        hit = (np.bincount(i, minlength=W * H) > 0).reshape(H, W)
        full = cv2.morphologyEx(hit.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0
        around = cv2.blur(got, (3, 3))
        got = np.where(hit[..., None], got, around)
        got /= np.maximum(np.linalg.norm(got, axis=2, keepdims=True), 1e-9)
        a = np.clip(got @ (LIGHT / np.linalg.norm(LIGHT)).astype(np.float32), 0, 1)
        b = np.clip(got @ (FILL / np.linalg.norm(FILL)).astype(np.float32), 0, 1)
        half = LIGHT / np.linalg.norm(LIGHT) + [0, 0, -1]
        s = np.clip(got @ (half / np.linalg.norm(half)).astype(np.float32), 0, 1) ** 40
        lit = 0.30 + 0.62 * a + 0.16 * b
        rgb[full] = np.minimum(_rgb(tint) * lit[..., None] + 45 * s[..., None], 255)[full]
        seen |= full
    if cut:
        m = _section(p, t, y, org, k, W, H)
        rgb[m] = _rgb(color)
        seen |= m
    out = np.dstack([rgb * seen[..., None], seen * np.float32(255)])
    out = cv2.resize(out, (w, h), interpolation=cv2.INTER_AREA)
    out[..., :3] /= np.maximum(out[..., 3:] / 255, 1e-3)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def tray(bodies: list[dict], bed: tuple[float, float], w: int, h: int, colors: dict, yaw: float = -32.0, pitch: float = 28.0, base: str = "#39435C") -> np.ndarray:
    """Una bandeja entera, a puntos: `bodies` como los de `clash`, `colors` = {pieza: color}. No abre la tarjeta y da igual cuántos triángulos lleven."""
    A = axes(yaw, pitch)
    floor = np.array([[0, 0, 0], [bed[0], 0, 0], [bed[0], bed[1], 0], [0, bed[1], 0]], float)
    ends = [floor]
    for b in bodies:
        s = b["solid"]
        c = np.array([[x, y, z] for x in (s.lo[0], s.hi[0]) for y in (s.lo[1], s.hi[1]) for z in (s.lo[2], s.hi[2])])
        ends.append(c @ np.asarray(b["rot"], float).T + b["at"])
    q = np.concatenate(ends) @ A.T
    W, H = w * 2, h * 2
    lo, hi = q[:, :2].min(axis=0), q[:, :2].max(axis=0)
    k = 0.94 * min(W / (hi[0] - lo[0]), H / (hi[1] - lo[1]))
    mid = (lo + hi) / 2

    def px(v):
        return (v[:, 0] - mid[0]) * k + W / 2, H / 2 - (v[:, 1] - mid[1]) * k
    img = np.zeros((H, W, 4), np.uint8)
    x, y = px(floor @ A.T)
    cv2.fillConvexPoly(img, np.column_stack([x, y]).round().astype(np.int32), (*(int(v) for v in _rgb(base)), 255), cv2.LINE_AA)
    deep = np.full((H + 2) * (W + 2), np.inf, np.float32)
    rgb = np.zeros((len(deep), 3), np.uint8)
    light = LIGHT / np.linalg.norm(LIGHT)
    fill = FILL / np.linalg.norm(FILL)
    for b in bodies:
        beat()
        s, R = b["solid"], np.asarray(b["rot"], float)
        p, own, _h = s.cloud(1.1 / k)
        v = (p @ R.T + b["at"]) @ A.T
        n = M.face_normals(s.p, s.t)[own] @ (A @ R).T
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300)
        front = n[:, 2] < 0.1
        v, n = v[front], n[front]
        lit = 0.42 + 0.62 * np.clip(n @ light, 0, 1) + 0.16 * np.clip(n @ fill, 0, 1)
        col = np.clip(_rgb(colors.get(b["key"][0], GREY)) * lit[:, None], 0, 255).astype(np.uint8)
        x, y = px(v)
        x, y = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        for dx in (0, 1):                                                          # cada punto llena dos por dos: sin agujeros
            for dy in (0, 1):
                i = np.clip(y + dy, 0, H + 1) * (W + 2) + np.clip(x + dx, 0, W + 1)
                o = np.argsort(-v[:, 2], kind="stable")
                i, z, c = i[o], v[o, 2].astype(np.float32), col[o]                 # el de delante, el último
                near = z < deep[i]
                deep[i[near]], rgb[i[near]] = z[near], c[near]
    on = np.isfinite(deep).reshape(H + 2, W + 2)[:H, :W]
    img[on, :3] = rgb.reshape(H + 2, W + 2, 3)[:H, :W][on]
    img[on, 3] = 255
    f = img.astype(np.float32)
    f[..., :3] *= f[..., 3:] / 255
    f = f.reshape(h, 2, w, 2, 4).mean(axis=(1, 3))
    f[..., :3] /= np.maximum(f[..., 3:], 1) / 255
    return np.clip(f, 0, 255).astype(np.uint8)
