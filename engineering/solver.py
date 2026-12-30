"""El cálculo de resistencia: elasticidad lineal con tetraedros de segundo orden (D-552). Sin Qt; scikit-fem, SciPy y pyamg solo se cargan aquí, en su proceso.

N, mm y MPa. `solve` no sabe de piezas ni de materiales con nombre: malla, rigidez, sujeciones y cargas. Lo que se puede dar por bueno lo decide `trust`."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DIRECT = 6000                  # hasta aquí, solución directa; con más incógnitas, por aproximaciones
ACCURACY = 1e-8
VERSION = "1"


class Loose(ValueError):
    """La pieza no está sujeta del todo."""


@dataclass
class Solved:
    mesh: object               # skfem.MeshTet1
    move: np.ndarray           # (puntos, 3), en los puntos de la malla
    mids: np.ndarray           # (3, aristas), lo que se mueve la mitad de cada lado
    stress: np.ndarray         # (puntos, 6): xx yy zz xy yz zx, media de los tetraedros que se tocan
    loads: np.ndarray
    reactions: np.ndarray
    applied: float             # suma del tamaño de las fuerzas
    unknowns: int

    @property
    def mises(self) -> np.ndarray:
        return mises(self.stress)


def mises(s: np.ndarray) -> np.ndarray:
    x, y, z, xy, yz, zx = np.moveaxis(s, -1, 0)
    return np.sqrt(np.maximum(0, ((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2 + 3 * (xy ** 2 + yz ** 2 + zx ** 2)))


def make_mesh(p, t):
    from skfem import MeshTet1
    return MeshTet1(np.ascontiguousarray(np.asarray(p, float).T), np.ascontiguousarray(np.asarray(t, np.int64).T))


def outer(mesh) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(qué caras son de fuera, su centro, hacia dónde miran, su área)."""
    f = mesh.boundary_facets()
    q = mesh.p[:, mesh.facets[:, f]]                                  # (3, 3, caras)
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0], axis=0)
    c = q.mean(1)
    inside = mesh.p[:, mesh.t[:, mesh.f2t[0, f]]].mean(1)
    n = n * np.sign(np.einsum("ij,ij->j", n, c - inside))
    a = np.linalg.norm(n, axis=0)
    return f, c.T, (n / a).T, a / 2


def solve(mesh, young: float, poisson: float, fixed, loads, tell=lambda v: None, line=None) -> Solved:
    """`fixed`: [(caras, ejes, cuánto)] — `cuánto` = 0 o función(x) → (3, …) con el movimiento impuesto. `loads`: [(caras, función(x, n) → (3, …) en MPa)].
    `line` = (caras, eje, altura, margen): en esas caras, a esa altura (z), quieto en ese eje; solo lo usa un caso de comprobación."""
    import scipy.sparse.linalg as L
    from skfem import Basis, ElementTetP2, ElementVector, FacetBasis, LinearForm
    lam, mu = young * poisson / ((1 + poisson) * (1 - 2 * poisson)), young / (2 * (1 + poisson))
    el = ElementVector(ElementTetP2())
    basis = Basis(mesh, el, intorder=2)

    k = _stiffness(basis, lam, mu)
    tell(.35)
    f, applied = np.zeros(basis.N), 0.0
    for facets, fn in loads:
        fb = FacetBasis(mesh, el, facets=np.asarray(facets), intorder=6)
        q = np.asarray(fn(np.asarray(fb.global_coordinates()), np.asarray(fb.normals)), float)
        f += LinearForm(lambda v, w: q[0] * v[0] + q[1] * v[1] + q[2] * v[2]).assemble(fb)
        applied += float((np.linalg.norm(q, axis=0) * fb.dx).sum())
    where, u = np.zeros((3, basis.N)), np.zeros(basis.N)              # dónde está cada incógnita y en qué eje empuja
    where[:] = basis.doflocs
    axis = _axes(basis)
    held = np.zeros(basis.N, bool)
    for facets, axes, how in fixed:
        d = basis.get_dofs(facets=np.asarray(facets)).all()
        d = d[np.isin(axis[d], list(axes))]
        held[d] = True
        if callable(how):
            u[d] = np.asarray(how(where[:, d]))[axis[d], np.arange(len(d))]
    if line:
        d = basis.get_dofs(facets=np.asarray(line[0])).all()
        held[d[(axis[d] == line[1]) & (np.abs(where[2, d] - line[2]) < line[3])]] = True
    modes = _rigid(where, axis)
    if held.sum() < 6 or np.linalg.matrix_rank(modes[held] / np.maximum(np.abs(modes).max(0), 1e-30), tol=1e-6) < 6:
        raise Loose("La pieza no está sujeta del todo: podría moverse entera.")
    free = np.flatnonzero(~held)
    kff, rhs = k[free][:, free].tocsr(), f[free] - k[free][:, held] @ u[held]
    if len(free) <= DIRECT:
        u[free] = L.spsolve(kff.tocsc(), rhs)
    else:
        blocks = len(free) % 3 == 0 and (free.reshape(-1, 3) == free[::3, None] + np.arange(3)).all() and (free[::3] % 3 == 0).all()
        u[free] = _iterate(kff.tobsr((3, 3)) if blocks else kff, rhs, modes[free], tell)      # por puntos enteros va bastante más rápido
    if not np.isfinite(u).all():
        raise Loose("El cálculo no ha dado un resultado. Mira si la pieza está bien sujeta.")
    tell(.9)
    r = k @ u - f
    react = np.array([r[held & (axis == a)].sum() for a in range(3)])
    total = np.array([f[axis == a].sum() for a in range(3)])
    move = u[basis.nodal_dofs].T
    return Solved(mesh, move, u[basis.edge_dofs], _stress(mesh, basis, u, lam, mu), total, react, applied, len(free))


def _stiffness(basis, lam, mu):
    """La rigidez entera, de una vez por tandas de tetraedros (con las funciones y los sitios de medir de scikit-fem)."""
    import scipy.sparse as SP
    g = np.stack([np.asarray(basis.basis[3 * i][0].grad)[0] for i in range(10)])      # (10, 3, tetraedros, sitios): la pendiente de cada función
    dx, dofs = np.asarray(basis.dx), basis.element_dofs.T                             # el orden de skfem: función 0 en x, y, z; función 1 en x, y, z…
    rows, cols, vals = [], [], []
    for a in range(0, dofs.shape[0], 8000):
        p = g[:, :, a:a + 8000].transpose(2, 3, 0, 1).reshape(-1, dx.shape[1], 30)
        m = np.matmul((p * dx[a:a + 8000, :, None]).transpose(0, 2, 1), p).reshape(-1, 10, 3, 10, 3)
        ke = lam * m + mu * m.transpose(0, 1, 4, 3, 2)
        same = mu * np.einsum("tiajb,ab->tij", m, np.eye(3))
        for c in range(3):
            ke[:, :, c, :, c] += same
        d = dofs[a:a + 8000]
        rows.append(np.repeat(d, 30, axis=1).ravel().astype(np.int32))
        cols.append(np.tile(d, 30).ravel().astype(np.int32))
        vals.append(ke.reshape(-1))
    k = SP.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(basis.N, basis.N)).tocsr()
    k.eliminate_zeros()
    return k


def _axes(basis) -> np.ndarray:
    a = np.zeros(basis.N, int)
    for table in (basis.nodal_dofs, basis.edge_dofs):
        for i in range(3):
            a[table[i]] = i
    return a


def _rigid(where, axis) -> np.ndarray:
    """Los seis movimientos de la pieza entera."""
    c = where - where.mean(1, keepdims=True)
    size = np.abs(c).max()
    b, i = np.zeros((where.shape[1], 6)), np.arange(where.shape[1])
    b[i, axis] = 1
    x, y, z = c / size
    b[:, 3] = np.choose(axis, [-y, x, 0 * x])
    b[:, 4] = np.choose(axis, [0 * x, -z, y])
    b[:, 5] = np.choose(axis, [z, 0 * x, -x])
    return b


def _iterate(k, rhs, modes, tell) -> np.ndarray:
    import pyamg
    import scipy.sparse.linalg as L
    if not rhs.any():
        return np.zeros(len(rhs))
    way = "block_gauss_seidel" if k.format == "bsr" else "gauss_seidel"
    ml = pyamg.smoothed_aggregation_solver(k, B=modes, strength=("symmetric", {"theta": .0}), smooth="jacobi", max_coarse=200, coarse_solver="splu",
                                           presmoother=(way, {"sweep": "symmetric"}), postsmoother=(way, {"sweep": "symmetric"}))
    n = [0]

    def step(_x):
        n[0] += 1
        tell(.4 + .5 * min(1.0, n[0] / 80))
    x, bad = L.cg(k, rhs, rtol=ACCURACY, maxiter=2000, M=ml.aspreconditioner(cycle="V"), callback=step)
    if bad:
        raise RuntimeError("El cálculo no acaba de cuadrar con esta malla.")
    return x


def _stress(mesh, basis, u, lam, mu) -> np.ndarray:
    """La tensión en cada punto: se mide dentro de cada tetraedro, donde es más exacta, se lleva a sus esquinas y se hace la media pesada por volumen."""
    a, b = .5854101966249685, .1381966011250105
    q = np.full((3, 4), b)
    q[[0, 1, 2], [1, 2, 3]] = a                                       # el primero, junto a la esquina del origen
    from skfem import Basis
    at = Basis(mesh, basis.elem, quadrature=(q, np.full(4, 1 / 24)))
    g = np.asarray(at.interpolate(u).grad)                            # (3, 3, tetraedros, 4)
    e = (g + g.transpose(1, 0, 2, 3)) / 2
    tr = lam * np.trace(e)
    s = np.stack([2 * mu * e[0, 0] + tr, 2 * mu * e[1, 1] + tr, 2 * mu * e[2, 2] + tr, 2 * mu * e[0, 1], 2 * mu * e[1, 2], 2 * mu * e[2, 0]])      # (6, tet, 4)
    near = 1 / (a - b)                                                # una función recta por los cuatro sitios, llevada a las esquinas
    s = s * near - (s.sum(2, keepdims=True) * b) * near
    vol = np.abs(np.asarray(at.dx)).sum(1)
    out, weight = np.zeros((6, mesh.p.shape[1])), np.zeros(mesh.p.shape[1])
    for c in range(4):
        np.add.at(weight, mesh.t[c], vol)
        for i in range(6):
            np.add.at(out[i], mesh.t[c], s[i, :, c] * vol)
    return (out / np.maximum(weight, 1e-30)).T


def at_points(done: Solved, points) -> np.ndarray:
    """La tensión en unos sitios de la pieza: la del punto de la malla que haya justo ahí o, si no, la que sale entre los cuatro del tetraedro."""
    p, t = done.mesh.p.T, done.mesh.t.T
    out = []
    for x in np.atleast_2d(np.asarray(points, float)):
        near = np.argsort(((p[t].mean(1) - x) ** 2).sum(1))[:400]
        m = np.concatenate([p[t[near]].transpose(0, 2, 1), np.ones((len(near), 1, 4))], axis=1)
        w = np.linalg.solve(m, np.broadcast_to(np.r_[x, 1.0][:, None], (len(near), 4, 1)))[..., 0]
        k = w.min(1).argmax()
        w = np.clip(w[k], 0, 1)
        out.append((done.stress[t[near[k]]] * (w / w.sum())[:, None]).sum(0))
    return np.array(out)
