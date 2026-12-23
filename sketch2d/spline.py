"""Curva que pasa por unos puntos (sin Qt ni nada de VECTOR: también la usa el proceso del motor de FORMS)."""
from __future__ import annotations

import math

MIN_MM = 1e-6


def spline_through(pts) -> dict:
    """B-spline cúbica (o de menor grado con pocos puntos) que pasa por los puntos: interpolación con parámetros por
    la distancia entre puntos (cuerda) y nudos de promedios, resuelta exacta (sistema lineal)."""
    P = []
    for p in pts:                                    # sin puntos repetidos (el cursor encima del último)
        q = (float(p[0]), float(p[1]))
        if not P or math.dist(q, P[-1]) >= MIN_MM:
            P.append(q)
    n = len(P)
    if n < 2:
        raise ValueError("una curva necesita al menos dos puntos distintos")
    if n == 2:
        return {"type": "bspline", "degree": 1, "poles": [list(P[0]), list(P[1])], "knots": [0, 0, 1, 1],
                "weights": None}
    p = min(3, n - 1)
    d = [0.0] + [math.dist(P[i], P[i - 1]) for i in range(1, n)]
    tot = sum(d) or 1.0
    u = [0.0]
    for i in range(1, n):
        u.append(u[-1] + d[i] / tot)
    u[-1] = 1.0
    knots = [0.0] * (p + 1) + [sum(u[j:j + p]) / p for j in range(1, n - p)] + [1.0] * (p + 1)
    N = [[_basis(knots, p, j, u[i]) for j in range(n)] for i in range(n)]
    X = _solve(N, [q[0] for q in P])
    Y = _solve(N, [q[1] for q in P])
    return {"type": "bspline", "degree": p, "poles": [[x, y] for x, y in zip(X, Y)], "knots": knots,
            "weights": None}


def _basis(U, p, i, t):
    """N_{i,p}(t) (Cox–de Boor), con el último nudo cerrado."""
    if p == 0:
        if U[i] <= t < U[i + 1] or (t == U[-1] and U[i] < U[i + 1] == U[-1]):
            return 1.0
        return 0.0
    a = 0.0 if U[i + p] == U[i] else (t - U[i]) / (U[i + p] - U[i]) * _basis(U, p - 1, i, t)
    b = 0.0 if U[i + p + 1] == U[i + 1] else (U[i + p + 1] - t) / (U[i + p + 1] - U[i + 1]) * _basis(U, p - 1, i + 1, t)
    return a + b


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-15:
            raise ValueError("puntos repetidos")
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                if f:
                    M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]
