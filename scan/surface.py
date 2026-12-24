"""Del volumen a la malla (numpy, sin Qt): «surface nets», quedarse con la pieza grande y alisar sin que encoja."""
from __future__ import annotations

import itertools

import numpy as np


def untie(V: np.ndarray) -> np.ndarray:
    """Sin dos trozos que se toquen solo por una arista: la malla compartiría un lado entre cuatro caras y SCULPT o una impresora la darían por
    abierta. En cada cuadro del volumen con dos puntos de dentro en diagonal, sale el que menos dentro está (como mucho, una casilla)."""
    V = V.copy()
    while True:
        ins, drop = V > 0, []
        for k in range(3):
            u, v = np.eye(3, dtype=int)[(k + 1) % 3], np.eye(3, dtype=int)[(k + 2) % 3]
            at = [tuple(slice(o[i], V.shape[i] - 1 + o[i]) if i != k else slice(None) for i in range(3)) for o in (0 * u, u, u + v, v)]
            a, b, c, d = (ins[s] for s in at)
            for w, s, t in ((np.argwhere(a & c & ~b & ~d), 0 * u, u + v), (np.argwhere(b & d & ~a & ~c), u, v)):
                if len(w):
                    s, t = w + s, w + t
                    drop.append(np.where((V[tuple(s.T)] <= V[tuple(t.T)])[:, None], s, t))
        if not drop:
            return V
        w = tuple(np.concatenate(drop).T)
        V[w] = -np.maximum(np.abs(V[w]), 1e-6)


def nets(V: np.ndarray, ax) -> tuple[np.ndarray, np.ndarray]:
    """La superficie V = 0 (dentro, V > 0) en cuadriláteros que miran hacia fuera. El borde del volumen tiene que estar fuera."""
    if min(V.shape) < 3:
        return np.zeros((0, 3)), np.zeros((0, 4), np.int64)
    ins, S = V > 0, np.array(V.shape)
    corners = list(itertools.product((0, 1), repeat=3))
    c = sum(ins[a:S[0] - 1 + a, b:S[1] - 1 + b, d:S[2] - 1 + d].astype(np.int8) for a, b, d in corners)
    cell = (c > 0) & (c < 8)
    W = np.argwhere(cell)
    idx = np.full(cell.shape, -1, np.int64)
    idx[tuple(W.T)] = np.arange(len(W))
    acc, n = np.zeros((len(W), 3)), np.zeros(len(W))
    for p in corners:
        for k in range(3):
            if p[k]:
                continue
            q = tuple(1 if i == k else v for i, v in enumerate(p))
            A, B = V[tuple((W + p).T)].astype(float), V[tuple((W + q).T)].astype(float)
            s = (A > 0) != (B > 0)
            acc[s] += p
            acc[s, k] += A[s] / (A[s] - B[s])
            n[s] += 1
    X = W + acc / np.maximum(n, 1)[:, None]
    X = np.stack([np.interp(X[:, k], np.arange(S[k]), ax[k]) for k in range(3)], 1)
    Q = []
    for k in range(3):
        u, v = (k + 1) % 3, (k + 2) % 3
        lo = np.moveaxis(ins, k, 0)
        w = np.argwhere(lo[:-1] != lo[1:])
        o = [k] + [j for j in range(3) if j != k]
        e = np.zeros_like(w)
        for j in range(3):
            e[:, o[j]] = w[:, j]
        e = e[(e[:, u] > 0) & (e[:, v] > 0) & (e[:, u] < S[u] - 1) & (e[:, v] < S[v] - 1)]
        eu, ev = np.eye(3, dtype=int)[u], np.eye(3, dtype=int)[v]
        q = np.stack([idx[tuple((e - a * eu - b * ev).T)] for a, b in ((1, 1), (0, 1), (0, 0), (1, 0))], 1)
        out = ins[tuple(e.T)]                                                                # dentro abajo: la cara mira a +k
        q[~out] = q[~out][:, ::-1]
        Q.append(q)
    return X, np.concatenate(Q)


def triangles(Q: np.ndarray) -> np.ndarray:
    return np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]])


def volume(P: np.ndarray, Q: np.ndarray) -> float:
    a, b, c = (P[triangles(Q)[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)


def pieces(n: int, Q: np.ndarray) -> np.ndarray:
    """A qué pieza suelta pertenece cada punto."""
    E = np.concatenate([Q[:, [k, (k + 1) % 4]] for k in range(4)])
    lab = np.arange(n)
    while True:
        new = lab.copy()
        m = np.minimum(lab[E[:, 0]], lab[E[:, 1]])
        np.minimum.at(new, E[:, 0], m)
        np.minimum.at(new, E[:, 1], m)
        new = new[new]
        if (new == lab).all():
            return lab
        lab = new


def biggest(P: np.ndarray, Q: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """Solo la pieza con más volumen, y cuántas se han dejado."""
    lab = pieces(len(P), Q)
    names = np.unique(lab[Q[:, 0]])
    if len(names) < 2:
        return P, Q, 0
    of = lab[Q[:, 0]]
    top = names[int(np.argmax([volume(P, Q[of == k]) for k in names]))]
    Q = Q[of == top]
    used = np.unique(Q)
    new = np.full(len(P), -1)
    new[used] = np.arange(len(used))
    return P[used], new[Q], len(names) - 1


def smooth(P: np.ndarray, Q: np.ndarray, times: int = 12, lam: float = 0.5, mu: float = -0.53) -> np.ndarray:
    """Alisado de Taubin: quita los escalones del volumen sin encoger la pieza."""
    E = np.concatenate([Q[:, [k, (k + 1) % 4]] for k in range(4)])
    a, b = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]]
    n = np.maximum(np.bincount(a, minlength=len(P)), 1)
    for _ in range(times):
        for f in (lam, mu):
            m = np.stack([np.bincount(a, P[b, k], len(P)) for k in range(3)], 1) / n[:, None]
            P = P + f * (m - P)
    return P


def normals(P: np.ndarray, Q: np.ndarray) -> np.ndarray:
    n = np.cross(P[Q[:, 2]] - P[Q[:, 0]], P[Q[:, 3]] - P[Q[:, 1]])
    N = np.stack([np.bincount(Q.ravel(), np.repeat(n[:, k], 4), len(P)) for k in range(3)], 1)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
