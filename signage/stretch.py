"""SIGNAGE STUDIO · Mapa de estiramiento por panel (sin Qt). Dos cuentas distintas, en tanto por uno (0,05 = 5 %):

- **design** — lo que se alarga el dibujo. La lámina es plana y se mira de frente: donde la chapa se inclina, un palmo de lámina ocupa más de un
  palmo de chapa. Es exacto para la malla: el mayor valor singular de «mm de la lámina → mm de la superficie», menos uno.
- **vinyl** — lo que tiene que dar de sí el material, aunque el panel se corte a su medida. Una curva en un solo sentido se cubre sin estirar nada (0);
  una curva doble, no. Se extiende el panel en plano deformándolo lo menos posible (cada triángulo, tan rígido como se pueda: «as rigid as
  possible»; el aplanado conforme de §4 conserva los ángulos a costa del tamaño, y aquí lo que importa es el tamaño) y se mira lo que queda.
  `squeeze` = lo que sobra y haría arrugas.

    r = measure(ficha, carpeta)                 # {"panels": {id: …}, "limits": [frases], "sig"}
    under(r, "left", (u0, v0, u1, v1))          # el estiramiento del dibujo bajo un rectángulo de la lámina
    img, box = picture(r, "left", "design")     # el mapa de una cara, para enseñarlo encima de la lámina

**Límites** (`limits`, siempre con el resultado): solo se mide la forma de la ficha. Los genéricos no tienen nervios, hundidos ni bordes doblados, y ahí es
donde el vinilo de verdad sufre; ni se sabe el material, ni la temperatura, ni la mano de quien lo pone. En algún panel la malla
tiene cortes que no casan vértice con vértice; ahí el valor del vinilo sale algo por debajo. Cuánto aguanta un vinilo lo dice su
fabricante: PhootFlow no pone ningún tope por su cuenta. No sale de aquí ningún archivo para fabricar.
"""
from __future__ import annotations

import numpy as np

from signage import catalog as C
from signage import mesh3d as M3

WELD_MM = 0.1                    # vértices más juntos son el mismo
THIN_MM2 = 1.0                   # triángulos menores no cuentan: son astillas de los cortes
BANDS = (0.02, 0.05, 0.10, 0.20)  # solo para leer el mapa: no son límites de ningún material
COLORS = ("#2E7D5B", "#9BBF4B", "#F2C14E", "#E8833A", "#C8323C")


def _weld(p3: np.ndarray, tri: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    _q, first, inv = np.unique(np.round(p3 / WELD_MM).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    return first, inv.reshape(-1)[tri], inv.reshape(-1)


def _sv(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Valores singulares (mayor, menor) de llevar cada triángulo plano `a` (m, 3, 2) al `b` (m, 3, 2 o 3)."""
    e = np.stack([a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]], -1)
    f = np.stack([b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]], -1)
    det = e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0]
    inv = np.stack([np.stack([e[:, 1, 1], -e[:, 0, 1]], -1), np.stack([-e[:, 1, 0], e[:, 0, 0]], -1)], 1) / det[:, None, None]
    j = f @ inv
    g = np.swapaxes(j, 1, 2) @ j
    t, d = (g[:, 0, 0] + g[:, 1, 1]) / 2, np.sqrt(np.maximum(((g[:, 0, 0] - g[:, 1, 1]) / 2) ** 2 + g[:, 0, 1] ** 2, 0))
    return np.sqrt(np.stack([t + d, np.maximum(t - d, 0)], -1))


def _local(p: np.ndarray) -> np.ndarray:
    """Cada triángulo 3D (m, 3, 3) en su propio plano, sin deformar: (m, 3, 2)."""
    x = p[:, 1] - p[:, 0]
    lx = np.linalg.norm(x, axis=1)
    x = x / lx[:, None]
    w = p[:, 2] - p[:, 0]
    a = (w * x).sum(1)
    out = np.zeros((len(p), 3, 2))
    out[:, 1, 0], out[:, 2, 0] = lx, a
    out[:, 2, 1] = np.linalg.norm(w - a[:, None] * x, axis=1)
    return out


def flatten(p3: np.ndarray, tri: np.ndarray, start: np.ndarray, rounds: int = 60, stop=None) -> np.ndarray:
    """El panel extendido en plano (n, 2), partiendo de su proyección `start` (la malla ya cosida y con los triángulos mirando igual)."""
    n = len(p3)
    loc = _local(p3[tri])
    s = start[tri]
    if ((s[:, 1, 0] - s[:, 0, 0]) * (s[:, 2, 1] - s[:, 0, 1]) - (s[:, 1, 1] - s[:, 0, 1]) * (s[:, 2, 0] - s[:, 0, 0])).sum() < 0:
        loc[..., 1] *= -1
    i, j = tri[:, [1, 2, 0]].reshape(-1), tri[:, [2, 0, 1]].reshape(-1)
    k = np.arange(3)
    e = loc[:, (k + 1) % 3] - loc[:, (k + 2) % 3]                      # el lado de enfrente de cada vértice
    opp = loc[:, (k + 1) % 3] - loc[:, k], loc[:, (k + 2) % 3] - loc[:, k]
    cross = np.abs(opp[0][..., 0] * opp[1][..., 1] - opp[0][..., 1] * opp[1][..., 0])
    w = np.clip((opp[0] * opp[1]).sum(-1) / np.maximum(cross, 1e-9), 0.01, 20.0)      # cotangentes, sin negativas
    ww = w.reshape(-1)
    diag = np.bincount(i, ww, n) + np.bincount(j, ww, n)
    diag[diag == 0] = 1.0

    def lap(x):
        d = ww[:, None] * (x[i] - x[j])
        return np.stack([np.bincount(i, d[:, c], n) - np.bincount(j, d[:, c], n) for c in (0, 1)], -1)
    x, last = start.astype(float).copy(), np.inf
    scale = float((w * (e ** 2).sum(-1)).sum())                      # por debajo de 1e-9 de esto no hay nada que ver
    for _ in range(rounds):
        if stop is not None and stop():
            raise InterruptedError
        d = (x[i] - x[j]).reshape(-1, 3, 2)
        m = (w[..., None, None] * d[..., :, None] * e[..., None, :]).sum(1)              # el giro de cada triángulo que mejor cuadra
        c, sn = m[:, 0, 0] + m[:, 1, 1], m[:, 1, 0] - m[:, 0, 1]
        r = np.maximum(np.hypot(c, sn), 1e-12)
        c, sn = c / r, sn / r
        want = np.stack([c[:, None] * e[..., 0] - sn[:, None] * e[..., 1], sn[:, None] * e[..., 0] + c[:, None] * e[..., 1]], -1)
        off = float((w * ((d - want) ** 2).sum(-1)).sum())
        if np.isfinite(last) and last - off <= max(2e-3 * last, 1e-9 * scale):
            break
        last = off
        q = ww[:, None] * want.reshape(-1, 2)
        b = np.stack([np.bincount(i, q[:, a], n) - np.bincount(j, q[:, a], n) for a in (0, 1)], -1)
        res = b - lap(x)                                                              # gradiente conjugado, desde donde estaba
        z = res / diag[:, None]
        pp, rz, goal = z.copy(), (res * z).sum(0), 1e-9 * np.maximum((b * b / diag[:, None]).sum(0), 1e-12)
        for _k in range(400):
            if (rz <= goal).all():
                break
            ap = lap(pp)
            a = rz / np.maximum((pp * ap).sum(0), 1e-300)
            x += a * pp
            res -= a * ap
            z = res / diag[:, None]
            new = (res * z).sum(0)
            pp = z + new / np.maximum(rz, 1e-300) * pp
            rz = new
    a, b = x - x.mean(0), start - start.mean(0)                       # derecho, como se ve en la lámina
    ang = np.arctan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())
    return a @ np.array([[np.cos(ang), np.sin(ang)], [-np.sin(ang), np.cos(ang)]]) + start.mean(0)


def _stats(x: np.ndarray, area: np.ndarray) -> dict:
    """Por superficie: la mitad del panel está por debajo de `p50`, y el 95 %, de `p95`."""
    o = np.argsort(x)
    c = np.cumsum(area[o]) / area.sum()
    pick = lambda q: float(x[o][min(int(np.searchsorted(c, q)), len(x) - 1)])  # noqa: E731
    return {"p50": pick(.5), "p95": pick(.95), "max": float(x.max())}


def panel(pos, tri, uv, flat: bool = True, stop=None) -> dict | None:
    """Un panel suelto: `pos` en mm, `uv` = mm de su cara. None si no tiene superficie."""
    pos, uv, tri = np.asarray(pos, float), np.asarray(uv, float), np.asarray(tri)
    a3 = np.linalg.norm(np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]]), axis=1) / 2
    e, f = uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
    a2 = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]) / 2
    ok = (a3 > THIN_MM2) & (a2 > THIN_MM2)
    if not ok.any():
        return None
    out = {"uv": uv[tri[ok]], "area": a3[ok], "area_m2": float(a3.sum()) / 1e6, "sheet_m2": float(a2.sum()) / 1e6}
    out["design_t"] = np.maximum(_sv(out["uv"], pos[tri[ok]])[:, 0] - 1, 0)
    out["design"] = _stats(out["design_t"], out["area"])
    if flat:
        first, t, _inv = _weld(pos, tri[ok])
        x = flatten(pos[first], t, uv[first], stop=stop)
        got = _sv(x[t], pos[first][t])
        keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
        got = np.where(keep[:, None] & np.isfinite(got), got, 1.0)
        out["vinyl_t"], out["flat"] = np.maximum(got[:, 0] - 1, 0), x[t]
        out["vinyl"] = {**_stats(out["vinyl_t"], out["area"]), "squeeze": _stats(np.maximum(1 - got[:, 1], 0), out["area"])["p95"]}
        out["flat_mm"] = [float(q) for q in np.ptp(x, axis=0)]
    return out


def limits(v: dict, faces) -> list[str]:
    out = ["Solo se mide la forma de la ficha. Cuánto se puede estirar un vinilo lo dice su fabricante, y manda la prueba en el vehículo."]
    if v.get("origin") == "parametric":
        out.append("Es un genérico: sin nervios, hundidos, molduras ni bordes doblados, que es donde más se estira el vinilo. En el vehículo de verdad será más.")
    if any(not C.production_ready(C.face_precision(v, f)) for f in faces):
        out.append("Las medidas son orientativas: vale para comparar zonas, no para decidir el material ni para cortar.")
    return out


def measure(v: dict, folder: str | None = None, flat: bool = True, progress=None, stop=None) -> dict:
    """Todos los paneles rotulables. `flat=False` = solo lo del dibujo, al momento. `stop()` verdadero lo corta con `InterruptedError`."""
    mesh = M3.vehicle_mesh(v, folder)
    todo = [(k, p) for k, p in mesh["pieces"].items() if p["printable"] and p["face"] in v["faces"]]
    out: dict = {"panels": {}, "sig": v.get("sha256", ""), "vehicle": v.get("id", "")}
    for n, (pid, p) in enumerate(todo):
        if stop is not None and stop():
            raise InterruptedError
        if progress:
            progress(n / len(todo), p["name"])
        if got := panel(p["pos"], p["tri"], p["uv"], flat, stop):
            out["panels"][pid] = {"name": p["name"], "face": p["face"], **got}
    out["limits"] = limits(v, sorted({p["face"] for p in out["panels"].values()})) + list(mesh["warnings"])
    return out


def _in(uv: np.ndarray, r) -> np.ndarray:
    """¿Toca cada triángulo el rectángulo? Por su caja: puede contar uno de más en el borde, nunca uno de menos."""
    lo, hi = uv.min(1), uv.max(1)
    return (hi[:, 0] > r[0]) & (lo[:, 0] < r[2]) & (hi[:, 1] > r[1]) & (lo[:, 1] < r[3])


def under(got: dict, face: str, rect) -> dict | None:
    """{"p95", "max", "panel"} del estiramiento del dibujo bajo un rectángulo (u0, v0, u1, v1) de la cara; None si ahí no hay panel."""
    x, a, best = [], [], (-1.0, "")
    for p in got["panels"].values():
        if p["face"] == face and (k := _in(p["uv"], rect)).any():
            x.append(p["design_t"][k])
            a.append(p["area"][k])
            best = max(best, (float(x[-1].max()), p["name"]))
    if not x:
        return None
    s = _stats(np.concatenate(x), np.concatenate(a))
    return {"p95": s["p95"], "max": s["max"], "panel": best[1]}


def picture(got: dict, face: str, what: str = "design", px_per_mm: float = 0.2) -> tuple[np.ndarray, tuple] | None:
    """(imagen RGBA uint8, (u0, v0, u1, v1) en mm) del mapa de una cara, transparente donde no hay panel. `what` = design | vinyl."""
    import cv2
    ps = [p for p in got["panels"].values() if p["face"] == face and what + "_t" in p]
    if not ps:
        return None
    uv = np.concatenate([p["uv"] for p in ps])
    val = np.concatenate([p[what + "_t"] for p in ps])
    (u0, v0), (u1, v1) = uv.min((0, 1)), uv.max((0, 1))
    img = np.zeros((max(1, round((v1 - v0) * px_per_mm)), max(1, round((u1 - u0) * px_per_mm)), 4), np.uint8)
    q = np.stack([(uv[..., 0] - u0) * px_per_mm, (v1 - uv[..., 1]) * px_per_mm], -1)
    band = np.searchsorted(BANDS, val, side="right")
    for b, c in enumerate(COLORS):
        col = (*(int(c[k:k + 2], 16) for k in (1, 3, 5)), 255)
        for t in np.round(q[band == b] * 16).astype(np.int32):
            cv2.fillConvexPoly(img, t, col, shift=4)
    return img, (float(u0), float(v0), float(u1), float(v1))


def legend() -> list[tuple[str, str]]:
    """[(color, texto)] del mapa."""
    t = [0, *(round(b * 100) for b in BANDS)]
    return [(c, f"{t[k]}–{t[k + 1]} %" if k + 1 < len(t) else f"más del {t[k]} %") for k, c in enumerate(COLORS)]
