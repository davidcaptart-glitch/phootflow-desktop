"""UV y tangentes para las mallas comunes (numpy, sin Qt). UV en 0..1 con (0, 0) arriba a la izquierda, como glTF.

- `box`: proyección en cubo — cada triángulo por el eje al que mira —, a escala real: `scale` = mm que mide una
  repetición de la textura. Parte los vértices donde cambia de eje. Lo que toca para madera, tela o metal repetidos.
- `planar`, `cylinder`, `sphere`: toda la malla ajustada a 0..1 (una etiqueta, una botella, una bola). En las dos
  últimas, los triángulos que cruzan la costura se cosen con vértices propios.
- `tangents`: las que pide un mapa de normales. `report`: qué tal son unas UV (sin UV, fuera de 0..1, estiradas).

El despliegue automático en islas (xatlas) no está aquí: necesita una dependencia que decide David.
"""
from __future__ import annotations

import numpy as np


def _split(p: dict, corner_uv: np.ndarray, group: np.ndarray) -> dict:
    """Primitiva nueva con una UV por esquina; las esquinas del mismo vértice, grupo y UV comparten vértice."""
    idx = p["tri"].reshape(-1)
    key = np.column_stack([idx, np.repeat(group, 3), np.round(corner_uv.reshape(-1, 2) * 1e6).astype(np.int64)])
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    src = idx[first]
    out = {**p, "pos": p["pos"][src], "nrm": p["nrm"][src], "uv": corner_uv.reshape(-1, 2)[first],
           "tri": inv.reshape(-1, 3)}
    return out


def _face_normals(p: dict) -> np.ndarray:
    a, b, c = (p["pos"][p["tri"][:, k]] for k in range(3))
    return np.cross(b - a, c - a)


def box(p: dict, scale: float = 100.0, origin=(0.0, 0.0, 0.0)) -> dict:
    n = _face_normals(p)
    axis = np.argmax(np.abs(n), axis=1)
    sign = np.where(np.take_along_axis(n, axis[:, None], 1)[:, 0] < 0, -1.0, 1.0)
    q = (p["pos"][p["tri"]] - np.asarray(origin, float)) / max(float(scale), 1e-9)
    s = sign[:, None]
    u = np.where(axis[:, None] == 0, -s * q[..., 2], np.where(axis[:, None] == 1, q[..., 0], s * q[..., 0]))
    v = np.where(axis[:, None] == 1, s * q[..., 2], -q[..., 1])
    return _split(p, np.stack([u, v], -1), axis * 2 + (sign > 0))


def placed(p: dict, tex: dict, scl=(1.0, 1.0, 1.0)) -> dict:
    """La primitiva con la colocación de la textura (`scene.TEX`) ya escrita en sus UV, para llevarla fuera. `scl`: lo que
    agranda la matriz del objeto. Es lo mismo que hace el sombreador de `render3d.pbr`."""
    from render3d.scene import tex_matrix
    q = {**box({**p, "pos": p["pos"] * np.asarray(scl, float)}, 1.0)} if tex["map"] == "real" else dict(p)
    if tex["map"] == "real":
        q["pos"] = q["pos"] / np.asarray(scl, float)
    q["uv"] = q["uv"] @ tex_matrix(tex).T + tex["offset"]
    return q


def planar(p: dict, axis: str = "z") -> dict:
    """Mirando por el eje, ajustado a 0..1 (el lado que mira a +eje se lee del derecho)."""
    P3 = p["pos"]
    u, v = {"x": (-P3[:, 2], P3[:, 1]), "y": (P3[:, 0], -P3[:, 2]), "z": (P3[:, 0], P3[:, 1])}[axis]
    return {**p, "uv": np.stack([_unit(u), 1 - _unit(v)], -1)}


def _unit(a: np.ndarray) -> np.ndarray:
    lo, hi = (float(a.min()), float(a.max())) if len(a) else (0.0, 1.0)
    return (a - lo) / max(hi - lo, 1e-12)


def _around(p: dict, v: np.ndarray, pole: np.ndarray, c: np.ndarray) -> dict:
    d = p["pos"] - c
    u = np.arctan2(d[:, 0], d[:, 2]) / (2 * np.pi) + 0.5          # el centro de la imagen mira a +Z
    t = p["tri"]
    uu, pp = u[t].copy(), pole[t]
    # el polo no tiene ángulo propio: toma el de los otros dos; y un triángulo que cruza la costura no la rodea
    ref = np.where(pp, np.nan, uu)
    top = np.where(np.isnan(ref), -np.inf, ref).max(axis=1, keepdims=True)
    cross = top - np.where(np.isnan(ref), np.inf, ref).min(axis=1, keepdims=True) > 0.5
    uu = np.where(cross & (uu < 0.5), uu + 1.0, uu)
    good = ~pp
    mean = np.where(good, uu, 0).sum(axis=1, keepdims=True) / np.maximum(good.sum(axis=1, keepdims=True), 1)
    uu = np.where(pp, mean, uu)
    return _split(p, np.stack([uu, v[t]], -1), np.zeros(len(t), np.int64))


def cylinder(p: dict) -> dict:
    """Alrededor del eje Y; las tapas quedan aplastadas (para ellas, `planar`)."""
    c = (p["pos"].min(axis=0) + p["pos"].max(axis=0)) / 2
    d = p["pos"] - c
    r = np.hypot(d[:, 0], d[:, 2])
    return _around(p, 1 - _unit(p["pos"][:, 1]), r < 1e-6 * max(float(r.max()), 1e-9), c)


def sphere(p: dict) -> dict:
    c = (p["pos"].min(axis=0) + p["pos"].max(axis=0)) / 2
    d = p["pos"] - c
    r = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
    v = np.arccos(np.clip(d[:, 1] / r, -1, 1)) / np.pi
    return _around(p, v, np.hypot(d[:, 0], d[:, 2]) < 1e-6 * r, c)


def tangents(p: dict) -> np.ndarray:
    """(n, 4): tangente unitaria perpendicular a la normal y el signo de la bitangente (convenio de glTF)."""
    pos, uv, t, n = p["pos"], p["uv"], p["tri"], p["nrm"]
    if not uv.any():                                       # sin UV no hay dirección que seguir: basta una perpendicular
        alt = np.where(np.abs(n[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 0, 1.0]])
        alt = alt - n * np.sum(n * alt, axis=1, keepdims=True)
        return np.column_stack([alt / np.maximum(np.linalg.norm(alt, axis=1, keepdims=True), 1e-12), np.ones(len(pos))])
    e1, e2 = pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]]
    d1, d2 = uv[t[:, 1]] - uv[t[:, 0]], uv[t[:, 2]] - uv[t[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    f = np.where(np.abs(det) > 1e-14, 1.0 / np.where(np.abs(det) > 1e-14, det, 1.0), 0.0)[:, None]
    tt = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * f
    bb = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * f
    to = t.T.ravel()
    T, B = (np.stack([np.bincount(to, np.tile(x[:, j], 3), len(pos)) for j in range(3)], 1).astype(pos.dtype) for x in (tt, bb))
    T -= n * np.sum(n * T, axis=1, keepdims=True)
    ln = np.linalg.norm(T, axis=1, keepdims=True)
    alt = np.where(np.abs(n[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 0, 1.0]])     # sin UV: cualquiera perpendicular
    alt = alt - n * np.sum(n * alt, axis=1, keepdims=True)
    alt /= np.maximum(np.linalg.norm(alt, axis=1, keepdims=True), 1e-12)
    T = np.where(ln > 1e-9, T / np.maximum(ln, 1e-9), alt)
    # B crece con v, que en glTF va hacia abajo de la imagen: la bitangente (+Y del mapa) es la contraria
    w = np.where(np.sum(np.cross(n, T) * -B, axis=1) < 0, -1.0, 1.0)
    return np.column_stack([T, w])


def report(p: dict) -> dict:
    """{"missing", "outside" (parte de los triángulos con algo fuera de 0..1), "degenerate", "stretch"}.

    `stretch` = cuánto más grande se ve la textura en una zona que en otra (1 = igual en todas; entre los percentiles
    5 y 95 del área, para que un triángulo suelto no mande)."""
    uv, t = p["uv"], p["tri"]
    if not len(t) or not np.ptp(uv, axis=0).any():
        return {"missing": True, "outside": 0.0, "degenerate": 1.0, "stretch": 0.0}
    a3 = np.linalg.norm(_face_normals(p), axis=1)
    d1, d2 = uv[t[:, 1]] - uv[t[:, 0]], uv[t[:, 2]] - uv[t[:, 0]]
    a2 = np.abs(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])
    ok = (a3 > 1e-12) & (a2 > 1e-14)
    out = ((uv[t] < -1e-6) | (uv[t] > 1 + 1e-6)).any(axis=(1, 2))
    st = 0.0
    if ok.any():
        q = np.sqrt(a3[ok] / a2[ok])
        lo, hi = np.percentile(q, [5, 95])
        st = float(hi / max(lo, 1e-12))
    return {"missing": False, "outside": float(out.mean()), "degenerate": float(((a3 > 1e-12) & (a2 <= 1e-14)).mean()),
            "stretch": st}
