"""En qué postura imprimirla: hasta tres propuestas, cada una con su razón (numpy, sin Qt).

    got = propose(pos, tri, printer, show=(0, -1, 0))
    # [{"why": ["menos soportes"], "turn": matriz de 3 × 3, "facts": {height, support_mm2, support_cm3, base_mm2, marked_mm2, ...}}]

- «menos soportes»: la que deja menos aire que rellenar entre lo que cuelga y la cama.
- «más rápida»: la más baja. Con resina manda la altura; con filamento, casi siempre.
- «mejor cara a la vista»: la que menos soportes apoya en el lado que dices (`show`, en la pieza como está). Sin `show`, no se propone.

Son propuestas, no la mejor posible: se comparan unas `LOOKS` posturas. Si dos razones llevan a la misma, sale una vez con las dos.
Si son varios cuerpos metidos uno en otro, únelos antes (`check.repair(one_skin=True)`): sus caras de dentro también cuentan como voladizo.
Los soportes se cuentan desde `overhang_deg` de la ficha; si no está, a 45° **solo para comparar** (`guessed`).
"""
from __future__ import annotations

import cv2
import numpy as np

from sculpt import mesh as M
from sculpt.progress import tick

from . import layers as L
from . import piece as P

LOOKS = 220
FLATS = 24
FACES = 60_000
ALIKE = 0.99                                 # coseno: dos posturas a menos de 8° y de igual altura (2 %) son una


def _dirs(n: np.ndarray, size: np.ndarray) -> np.ndarray:
    """Hacia dónde queda el suelo en cada prueba: los ejes, las caras planas más grandes y un reparto parejo."""
    k = np.arange(LOOKS) + 0.5
    z, a = 1 - 2 * k / LOOKS, np.pi * (1 + 5 ** 0.5) * k
    even = np.column_stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z])
    key, inv = np.unique(np.round(n * 50).astype(int), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    w = np.bincount(inv, size, len(key))
    top = np.argsort(-w)[:FLATS]
    flat = np.stack([np.bincount(inv, n[:, j] * size, len(key))[top] for j in range(3)], axis=1)
    flat /= np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-300)
    return np.vstack([np.vstack([-np.eye(3)[::-1], np.eye(3)]), flat, even])


def turn_to(down) -> np.ndarray:
    """El giro que lleva `down` hacia el suelo, por el camino más corto."""
    d = np.asarray(down, float) / np.linalg.norm(down)
    w = np.array([0, 0, -1.0])
    c = float(d @ w)
    if c > 1 - 1e-12:
        return np.eye(3)
    if c < -1 + 1e-12:
        return np.diag([1.0, -1.0, -1.0])
    v = np.cross(d, w)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def _yaw(p: np.ndarray) -> np.ndarray:
    """Girada sobre la cama para que ocupe el menor rectángulo, con el lado largo a lo ancho."""
    hull = cv2.convexHull(p[:, :2].astype(np.float32))
    (_c, (w, h), a) = cv2.minAreaRect(hull)
    a = np.radians(-a if w >= h else 90 - a)
    c, s = np.cos(a), np.sin(a)
    turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    return turn if np.prod(np.ptp(p[:, :2] @ turn[:2, :2].T, axis=0)) < np.prod(np.ptp(p[:, :2], axis=0)) * 0.999 else np.eye(3)


def fits(size, pr: dict) -> bool:
    """Si cabe en la impresora, también girada un cuarto de vuelta. Sin medidas en la ficha no se descarta nada."""
    if not all(pr.get(k) for k in ("x_mm", "y_mm", "z_mm")):
        return True
    m = 2 * (pr.get("margin_mm") or 0)
    bed = sorted((pr["x_mm"] - m, pr["y_mm"] - m))
    return size[2] <= pr["z_mm"] + 1e-6 and all(a <= b + 1e-6 for a, b in zip(sorted(size[:2]), bed))


def _settled(p: np.ndarray, turn: np.ndarray, pr: dict) -> np.ndarray | None:
    """Con su giro sobre la cama: el que menos ocupa, o como venía si solo así cabe. None = no cabe."""
    for x in (_yaw(p @ turn.T) @ turn, turn):
        if fits(np.ptp(p @ x.T, axis=0), pr):
            return x
    return None


def propose(p: np.ndarray, t: np.ndarray, printer: dict | None = None, show=None, detail: float | None = None) -> list[dict]:
    pr, p = printer or {}, np.asarray(p, float)
    n = M.face_normals(p, t)
    size = np.linalg.norm(n, axis=1) / 2
    ok = size > 1e-12
    n, size, mid = n[ok] / (2 * size[ok, None]), size[ok], p[t[ok]].mean(axis=1)
    if len(size) > FACES:                                  # al azar por superficie: cada una pesa lo mismo
        k = np.random.default_rng(1).choice(len(size), FACES, p=size / size.sum())
        n, mid, size = n[k], mid[k], np.full(FACES, size.sum() / FACES)
    limit = np.sin(np.radians(pr["overhang_deg"] if pr.get("overhang_deg") is not None else 45.0))
    seen = np.zeros(len(n)) if show is None else np.clip(n @ (np.asarray(show, float) / np.linalg.norm(show)), 0, None)
    dirs, rows = _dirs(n, size), []
    low = np.array([(p @ d).max() for d in dirs])          # hasta dónde baja la pieza en cada una
    tall = low - np.array([(p @ d).min() for d in dirs])
    for d, z, h in zip(dirs, low, tall):
        gap = z - mid @ d                                  # mm hasta la cama
        c = n @ d                                          # 1 = mira al suelo
        on = gap < 0.02 + 1e-4 * h
        hang = (c > limit * (1 + 1e-9)) & ~on
        flat = size * c
        rows.append((float(h), float((flat * gap)[hang].sum()), float(size[hang].sum()), float(flat[on & (c > 0.99)].sum()), float((size * seen)[hang].sum())))
    tick(0.5)
    h, air, area, base, mark = np.array(rows).T
    turns = [_settled(p, turn_to(d), pr) for d in dirs]
    room = np.array([x is not None for x in turns])
    if not room.any():
        return []
    if pr.get("kind") != "resin" and (ok := room & (base >= 0.05 * base[room].max())).any():
        room = ok                                          # de canto no se sostiene, aunque no pida soportes
    # a igualdad (1 %), la que mejor apoya; así no gana una postura rara por una décima
    small = 0.01 * max(float(np.prod(np.ptp(p, axis=0))), 1e-9)
    foot = base / max(base.max(), 1e-9)

    def best(cost, tie):
        c = np.where(room, cost, np.inf)
        k = np.nonzero(c <= c.min() + tie)[0]
        return int(k[np.lexsort((h[k], air[k].round(3), -foot[k].round(3)))[0]])
    picks = [("menos soportes", best(air, small)), ("más rápida", best(h, 0.01 * h.max()))]
    if show is not None:
        picks.append(("mejor cara a la vista", best(mark, 0.002 * size.sum())))
    out = []
    for why, k in picks:
        # casi la misma: para quien elige es una sola
        same = next((x for x in out if x["look"] == k or dirs[x["look"]] @ dirs[k] > ALIKE and abs(h[x["look"]] - h[k]) <= 0.02 * h[k]), None)
        if same:
            same["why"].append(why)
            continue
        turn = turns[k]
        q = P.drop(p, turn)
        facts = {"height": float(h[k]), "size": np.ptp(q, axis=0).tolist(), "support_mm2": area[k], "support_cm3": air[k] / 1000, "base_mm2": base[k],
                 "guessed": pr.get("overhang_deg") is None, "tried": len(dirs)}
        if show is not None:
            facts["marked_mm2"] = mark[k]
        if pr.get("kind") == "resin":
            g = L.grid(q, t, L.pitch(q, detail or max(float(np.ptp(q, axis=0).max()) / 150, 0.1), 8_000_000))
            see = L.look(g)
            facts.update(islands=len(see["islands"]), cups=len(see["cups"]), most_mm2=float(g["in"].sum(axis=(0, 1)).max() * g["v"] ** 2))
        out.append({"why": [why], "turn": turn, "facts": {a: float(b) if isinstance(b, np.floating) else b for a, b in facts.items()}, "look": k})
        tick(0.5 + 0.16 * len(out))
    for x in out:
        del x["look"]
    return out
