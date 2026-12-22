"""FASHION · Simulación de tela: la prenda cosida cae sobre un cuerpo (sin Qt).

Es lo que hacen los programas de patronaje 3D: las piezas del patrón, cosidas por sus costuras, se sueltan sobre un
cuerpo con gravedad y la tela busca su sitio. Aquí:

- `BodyShape`: cuerpo de colisión por talla (secciones elípticas del torso con hombros, cuello y brazos en cápsula
  con el ángulo de la prenda). Sirve también de maniquí visible (`body_mesh`).
- `simulate`: dinámica basada en posiciones (PBD, Jacobi vectorizado con numpy) sobre la malla gruesa de la prenda:
  estiramiento con el largo del **patrón** (no el de la malla inicial), flexión, costuras punto-segmento entre piezas,
  gravedad, colisión con el cuerpo y rozamiento.
- `drape`: simula a ~14 mm, pasa la caída a la malla fina (cada vértice fino, por su punto del patrón, cae dentro de
  un triángulo grueso de su pieza), vuelve a pegar bolsillos y etiquetas sobre su pieza y termina normales, costuras
  y oclusión. Se guarda en caché por prenda, talla y versión: la primera vez tarda unos segundos.

Las mallas que salen siguen guardando el punto del patrón de cada vértice: el diseño 2D se pinta igual en 3D.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import zlib

import cv2
import numpy as np

import fashion_garments as FG
import fashion_mesh as FM

SIM_VERSION = 4
SIM_SPACING = 14.0
GRAVITY = 9810.0          # mm/s²
THICK = 3.0               # holgura de la tela sobre el cuerpo (mm)
GROW_PART = 0.35          # parte del tiempo en que el cuerpo crece dentro de la prenda
SETTLE_FROM = 0.65        # parte de la caída a partir de la que se frena para quedarse quieta
FALL_FACTOR = 2           # pasos más finos al caer
SELF_RADIUS = 5.5         # radio de cada partícula en el choque de la tela consigo misma (malla a 14 mm)

# rigidez a la flexión por material (la felpa se dobla menos que el punto fino)
BEND = {"fleece": 0.16, "cotton_heavy": 0.11, "cotton": 0.07, "organic_cotton": 0.07, "blend_cvc": 0.06,
        "pique": 0.08, "polyester": 0.045, "sport_knit": 0.045, "sport_mesh": 0.04, "technical": 0.05,
        "rib": 0.12, "sport_rib": 0.1, "label": 0.3}


# ------------------------------------------------------------------ cuerpo

def _ellipse_a(circ: float, r: float) -> float:
    """Semieje a de una elipse de perímetro `circ` con b = r·a (Ramanujan)."""
    return circ / (math.pi * (3 * (1 + r) - math.sqrt((3 + r) * (1 + 3 * r))))


class BodyShape:
    """Cuerpo de colisión. Y arriba, Z hacia delante, X = izquierda de quien lo lleva; el punto alto del hombro
    (HPS) queda a la altura `hps` (el largo de la prenda, cuyo bajo está en y = 0)."""

    def __init__(self, size: str, hps: float, arm_angle: float):
        sizes = list(FG.SIZES)
        k = sizes.index(size) - sizes.index("M") if size in sizes else 0
        self.hps = float(hps)
        self.neck_r = 58.0 + 1.5 * k
        self.sh_half = 220.0 + 7.0 * k                        # medio ancho de hombros (acromion)
        self.drop = 52.0                                      # caída del hombro desde el cuello
        chest, waist, hip = 960 + 40 * k, 820 + 44 * k, 980 + 40 * k
        H = self.hps
        rows = [  # (y, a, b, c)
            (H - 30, self.sh_half - 18, 92.0, -8.0),
            (H - 110, self.sh_half - 30, 108.0, -2.0),
            (H - 190, _ellipse_a(chest * 0.99, 0.66), _ellipse_a(chest * 0.99, 0.66) * 0.66, 6.0),
            (H - 280, _ellipse_a(chest, 0.70), _ellipse_a(chest, 0.70) * 0.70, 10.0),
            (H - 450, _ellipse_a(waist, 0.74), _ellipse_a(waist, 0.74) * 0.74, 4.0),
            (H - 620, _ellipse_a(hip * 0.97, 0.70), _ellipse_a(hip * 0.97, 0.70) * 0.70, -2.0),
            (H - 720, _ellipse_a(hip, 0.68), _ellipse_a(hip, 0.68) * 0.68, -4.0),
            (H - 1100, _ellipse_a(hip, 0.68), _ellipse_a(hip, 0.68) * 0.68, -4.0),
        ]
        self.rows = np.array(rows[::-1], float)               # de abajo arriba para np.interp
        al = math.radians(arm_angle)
        self.arm_r0, self.arm_r1, self.arm_len = 54.0 + 1.5 * k, 31.0 + 0.8 * k, 700.0
        self.arms = []
        for s in (1.0, -1.0):
            J = np.array([s * (self.sh_half - 46.0), H - self.drop - 44.0, -6.0])
            d = np.array([s * math.cos(al), -math.sin(al), 0.0])
            self.arms.append((J, d))
        self.neck_c = np.array([0.0, 0.0, -12.0])
        self.head_c = np.array([0.0, H + 150.0, 4.0])
        self.head_r = np.array([78.0, 112.0, 96.0])          # semiejes (ancho, alto, fondo)

    def fit_arms(self, mesh: dict) -> None:
        """Brazos por el eje de cada manga: del hombro al centro del final de la manga (o del puño), y un poco más
        largos (sin muñeca dentro el puño se aplasta, y la manga resbala hacia abajo al caer)."""
        arms = []
        for J, d in self.arms:
            ends = []
            for pc in mesh["pieces"].values():
                if pc["draft"] not in ("sleeve", "band") or pc.get("role") not in ("cuff", "left", "right"):
                    continue
                p = pc["pos"]
                side = np.sign(p[:, 0]) == np.sign(d[0])
                if side.sum() < 10:
                    continue
                s = (p[side] - J) @ d
                ends.append(p[side][s > np.percentile(s, 96)])
            if not ends:
                arms.append((J, d))
                continue
            e = np.concatenate(ends)
            tip = e.mean(axis=0)
            nd = FM._unit(tip - J)
            self.arm_len = max(self.arm_len, float(np.linalg.norm(tip - J)) + 90.0)
            arms.append((J, nd))
        self.arms = arms

    # --- forma
    def section(self, y):
        r = self.rows
        return (np.interp(y, r[:, 0], r[:, 1]), np.interp(y, r[:, 0], r[:, 2]), np.interp(y, r[:, 0], r[:, 3]))

    def top(self, x, z):
        """Altura de la superficie de arriba (hombros) en (x, z)."""
        ax = np.abs(x)
        t = np.clip((ax - self.neck_r) / (self.sh_half - self.neck_r), 0.0, 1.4)
        y = self.hps - self.drop * t ** 1.25
        return y - 34.0 * np.clip((z + 6.0) / 100.0, -1.2, 1.2) ** 2

    def arm_radius(self, s):
        return self.arm_r0 + (self.arm_r1 - self.arm_r0) * np.clip(s / self.arm_len, 0.0, 1.0)

    # --- colisión: devuelve posiciones corregidas y quién tocó
    def project(self, p: np.ndarray, thick: float = THICK, grow: float = 1.0,
                prev: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """`grow` < 1 encoge el cuerpo (al vestirlo crece dentro de la prenda, sin choques al empezar)."""
        p = p.copy()
        hit = np.zeros(len(p), bool)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        a, b, c = self.section(y)
        a, b = a * grow + thick, b * grow + thick
        rr = np.sqrt((x / a) ** 2 + ((z - c) / b) ** 2)
        yt = self.top(x, z) - (1.0 - grow) * 120.0 + thick
        ins = (rr < 1.0) & (y < yt)
        if ins.any():
            i = np.nonzero(ins)[0]
            s = 1.0 / np.maximum(rr[i], 1e-6)
            px, pz = x[i] * s, c[i] + (z[i] - c[i]) * s
            d_rad = np.hypot(px - x[i], pz - z[i])
            d_up = yt[i] - y[i]
            up = d_up < d_rad
            p[i[up], 1] = yt[i[up]]
            j = i[~up]
            p[j, 0], p[j, 2] = px[~up], pz[~up]
            hit[i] = True
        # cuello
        nx, nz = p[:, 0] - self.neck_c[0], p[:, 2] - self.neck_c[2]
        dn = np.hypot(nx, nz)
        rn = self.neck_r * grow + thick
        inn = (dn < rn) & (p[:, 1] > self.hps - 90) & (p[:, 1] < self.hps + 160)
        if inn.any():
            s = rn / np.maximum(dn[inn], 1e-6)
            p[inn, 0] = self.neck_c[0] + nx[inn] * s
            p[inn, 2] = self.neck_c[2] + nz[inn] * s
            hit |= inn
        # cabeza (elipsoide): sostiene la capucha
        hr = self.head_r * grow + thick
        u = (p - self.head_c) / hr
        du = np.sqrt(np.einsum("ij,ij->i", u, u))
        inh = du < 1.0
        if inh.any():
            p[inh] = self.head_c + u[inh] / np.maximum(du[inh], 1e-6)[:, None] * hr
            hit |= inh
        # brazos
        for J, d in self.arms:
            v = p - J
            s = np.clip(v @ d, 0.0, self.arm_len)
            q = J + np.outer(s, d)
            w = p - q
            dist = np.linalg.norm(w, axis=1)
            rad = self.arm_radius(s) * grow + thick
            ina = dist < rad
            if ina.any():
                p[ina] = q[ina] + w[ina] / np.maximum(dist[ina], 1e-6)[:, None] * rad[ina][:, None]
                hit |= ina
        return p, hit

    # --- maniquí visible
    def mesh(self, y_bottom: float) -> dict:
        parts = []
        nth, nyy = 56, 40
        th = np.linspace(0, 2 * math.pi, nth)
        ys = np.linspace(y_bottom, self.hps + 4, nyy)
        tt, yy = np.meshgrid(th, ys)
        a, b, c = self.section(yy)
        x = a * np.sin(tt)
        z = c + b * np.cos(tt)
        y = np.minimum(yy, self.top(x, z) - 2.0)
        parts.append((np.stack([x.ravel(), y.ravel(), z.ravel()], 1), FM._grid(nth, nyy)))
        # cuello
        ys = np.linspace(self.hps - 80, self.hps + 110, 6)
        tt, yy = np.meshgrid(th, ys)
        r = self.neck_r - 3
        parts.append((np.stack([r * np.sin(tt).ravel(), yy.ravel(), self.neck_c[2] + r * np.cos(tt).ravel()], 1),
                      FM._grid(nth, 6)))
        # brazos
        for J, d in self.arms:
            e1 = FM._unit(np.cross(d, [0, 0, 1.0]))
            e2 = np.cross(d, e1)
            ss = np.linspace(0, self.arm_len * 0.42, 12)
            tt, sv = np.meshgrid(th, ss)
            rad = self.arm_radius(sv) - 3
            pos = (J + sv.ravel()[:, None] * d + (rad * np.cos(tt)).ravel()[:, None] * e1
                   + (rad * np.sin(tt)).ravel()[:, None] * e2)
            parts.append((pos, FM._grid(nth, 12)))
            end = J + d * self.arm_len * 0.42
            rr = self.arm_radius(self.arm_len * 0.42) - 3
            ring = end + (rr * np.cos(th[:-1]))[:, None] * e1 + (rr * np.sin(th[:-1]))[:, None] * e2
            parts.append((np.concatenate([end[None], ring]),
                          np.array([[0, 1 + i, 1 + (i + 1) % (nth - 1)] for i in range(nth - 1)])))
        pos_all, tri_all, off = [], [], 0
        for pos, tri in parts:
            pos_all.append(pos)
            tri_all.append(tri + off)
            off += len(pos)
        pos = np.concatenate(pos_all)
        tri = np.concatenate(tri_all)
        # que las normales miren hacia fuera
        cen = pos[tri].mean(axis=1)
        n = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
        axis = np.stack([np.zeros(len(cen)), cen[:, 1], np.full(len(cen), -6.0)], 1)
        if np.mean(np.sum(n * (cen - axis), axis=1) > 0) < 0.5:
            tri = tri[:, ::-1]
        return {"pos": pos, "tri": tri, "nrm": FM.vertex_normals(pos, tri)}


POSES = [("worn", "Puesta"), ("relaxed", "Brazos bajados"), ("hanging", "Colgada en percha")]
POSE_ARM = {"relaxed": 72.0, "hanging": 76.0}      # ángulo de los brazos bajo la horizontal en cada postura
POSE_DEFAULT = "worn"


class HangerShape:
    """Percha para la postura «colgada»: barra curva de hombro a hombro (cápsulas) dentro de la prenda, con el gancho
    por el escote. Misma interfaz que `BodyShape` (sin cuerpo: delantero y espalda se juntan y las mangas caen)."""

    def __init__(self, size: str, hps: float, shoulder_half: float):
        self.hps = float(hps)
        self.half = max(120.0, shoulder_half - 28.0)
        self.r = 11.0
        xs = np.linspace(-self.half, self.half, 25)
        t = np.abs(xs) / self.half
        ys = self.hps - 14.0 - 62.0 * t ** 1.6
        self.pts = np.stack([xs, ys, np.zeros_like(xs)], 1)
        self.arms = []
        self.arm_len = 0.0

    def fit_arms(self, mesh: dict) -> None:
        pass

    def project(self, p: np.ndarray, thick: float = THICK, grow: float = 1.0,
                prev: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Con `prev` (posición del paso anterior), lo que entra en la barra sale por el lado del que venía: la barra
        es fina y un empujón de las costuras podría hacerla atravesar."""
        p = p.copy()
        hit = np.zeros(len(p), bool)
        rad = self.r + thick
        a, b = self.pts[:-1], self.pts[1:]
        ab = b - a
        L2 = np.sum(ab * ab, axis=1)
        cand = (np.abs(p[:, 0]) < self.half + rad + 5) & (p[:, 1] > self.pts[:, 1].min() - rad - 5) \
            & (p[:, 1] < self.hps + rad) & (np.abs(p[:, 2]) < rad + 5)
        idx = np.nonzero(cand)[0]
        if len(idx):
            q = p[idx]
            t = np.clip(np.einsum("qsk,sk->qs", q[:, None, :] - a[None], ab) / L2[None], 0, 1)
            c = a[None] + ab[None] * t[..., None]
            d = np.linalg.norm(q[:, None, :] - c, axis=2)
            j = np.argmin(d, axis=1)
            dj = d[np.arange(len(j)), j]
            ins = dj < rad
            if ins.any():
                cj = c[np.arange(len(j)), j][ins]
                w = q[ins] - cj
                if prev is not None:
                    wp = prev[idx[ins]] - cj
                    use = np.einsum("ij,ij->i", wp, wp) > 1.0
                    w[use] = wp[use]
                n = w / np.maximum(np.linalg.norm(w, axis=1), 1e-6)[:, None]
                n[np.linalg.norm(w, axis=1) < 1e-6] = (0, 1, 0)
                p[idx[ins]] = cj + n * rad
                hit[idx[ins]] = True
        return p, hit

    def mesh(self, y_bottom: float) -> dict:
        """Percha visible: barra y gancho."""
        parts = []
        th = np.linspace(0, 2 * math.pi, 18)
        for line, r in ((self.pts, self.r - 1.5), (self._hook(), 3.2)):
            tan = np.gradient(line, axis=0)
            tan /= np.linalg.norm(tan, axis=1, keepdims=True)
            e1 = np.cross(tan, [0, 0, 1.0])
            bad = np.linalg.norm(e1, axis=1) < 1e-6
            e1[bad] = np.cross(tan[bad], [1.0, 0, 0])
            e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
            e2 = np.cross(tan, e1)
            pos = (line[:, None, :] + r * (np.cos(th)[None, :, None] * e1[:, None, :]
                                            + np.sin(th)[None, :, None] * e2[:, None, :])).reshape(-1, 3)
            parts.append((pos, FM._grid(len(th), len(line))))
        pos_all, tri_all, off = [], [], 0
        for pos, tri in parts:
            pos_all.append(pos)
            tri_all.append(tri + off)
            off += len(pos)
        pos = np.concatenate(pos_all)
        tri = np.concatenate(tri_all)
        nrm = FM.vertex_normals(pos, tri)
        return {"pos": pos, "tri": tri, "nrm": nrm, "hanger": True}

    def _hook(self) -> np.ndarray:
        y0 = self.hps - 14.0
        a = np.linspace(0, 1.35 * math.pi, 30)
        stem = np.stack([np.zeros(8), np.linspace(y0, y0 + 70, 8), np.zeros(8)], 1)
        c = np.array([0.0, y0 + 70 + 26, 0.0])
        arc = c + np.stack([26 * np.sin(a), -26 * np.cos(a), np.zeros_like(a)], 1)
        return np.concatenate([stem, arc[1:]])


# ------------------------------------------------------------------ restricciones

def _edges(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(aristas únicas E×2, pares de vértices opuestos de triángulos vecinos B×2)."""
    e = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    opp = np.concatenate([tri[:, 2], tri[:, 0], tri[:, 1]])
    key = np.sort(e, axis=1)
    k = key[:, 0].astype(np.int64) * 10_000_000 + key[:, 1]
    order = np.argsort(k, kind="stable")
    ks = k[order]
    uniq, first = np.unique(ks, return_index=True)
    edges = key[order][first]
    # aristas compartidas por dos triángulos → flexión entre sus vértices opuestos
    dup = np.nonzero(ks[1:] == ks[:-1])[0]
    bend = np.stack([opp[order][dup], opp[order][dup + 1]], 1)
    return edges, bend


def _sewing(starts, nbs, pos, pids, skip) -> np.ndarray:
    """Costuras: cada vértice del borde de una pieza que cae sobre el borde de otra queda atado a ese segmento.
    Devuelve filas (vértice, s0, s1, t)."""
    bv, segs = [], []
    for k, (st, nb) in enumerate(zip(starts, nbs)):
        if pids[k] in skip:
            continue
        idx = st + np.arange(nb)
        bv.append(np.stack([idx, np.full(nb, k)], 1))
        segs.append(np.stack([idx, st + (np.arange(nb) + 1) % nb, np.full(nb, k)], 1))
    bv = np.concatenate(bv)
    segs = np.concatenate(segs)
    a, b = pos[segs[:, 0]], pos[segs[:, 1]]
    ab = b - a
    L2 = np.maximum(np.sum(ab * ab, axis=1), 1e-12)
    out = []
    for i in range(0, len(bv), 512):
        q = pos[bv[i:i + 512, 0]]
        t = np.clip(np.einsum("qsk,sk->qs", q[:, None, :] - a[None], ab) / L2[None], 0, 1)
        d = np.linalg.norm(q[:, None, :] - (a[None] + ab[None] * t[..., None]), axis=2)
        # con su propia pieza solo lejos en el contorno (bajo brazo, cierre de puños), nunca con sus vecinos
        same = bv[i:i + 512, 1][:, None] == segs[None, :, 2]
        k = bv[i:i + 512, 1]
        nbk = np.asarray(nbs)[k][:, None]
        pos_v = bv[i:i + 512, 0][:, None] - np.asarray(starts)[k][:, None]
        pos_s = segs[None, :, 0] - np.asarray(starts)[segs[None, :, 2]]
        cyc = np.abs(pos_v - pos_s)
        cyc = np.minimum(cyc, nbk - cyc)
        d[same & (cyc < 4)] = np.inf
        j = np.argmin(d, axis=1)
        ok = d[np.arange(len(j)), j] < 0.8
        for r in np.nonzero(ok)[0]:
            out.append((bv[i + r, 0], segs[j[r], 0], segs[j[r], 1], t[r, j[r]]))
    return np.array(out, float).reshape(-1, 4)


def _scatter(n: int, idx: np.ndarray, vals: np.ndarray) -> np.ndarray:
    return np.stack([np.bincount(idx, weights=vals[:, k], minlength=n) for k in range(3)], 1)


# ------------------------------------------------------------------ simulación

_OFFS = np.array([(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
                  if (dx, dy, dz) > (0, 0, 0)])


def _close_pairs(x: np.ndarray, R: float) -> np.ndarray:
    """Pares (i < j) a menos de R, con una rejilla de celdas de lado R (sin scipy)."""
    c = np.floor(x / R).astype(np.int64)
    c -= c.min(axis=0)
    dims = c.max(axis=0) + 2
    key = (c[:, 0] * dims[1] + c[:, 1]) * dims[2] + c[:, 2]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    out = []
    # misma celda
    uniq, start, cnt = np.unique(ks, return_index=True, return_counts=True)
    for off in [None] + list(_OFFS):
        if off is None:
            q_key, q_start, q_cnt = uniq, start, cnt
            a_start, a_cnt = start, cnt
        else:
            nk = uniq + (off[0] * dims[1] + off[1]) * dims[2] + off[2]
            lo = np.searchsorted(ks, nk, "left")
            hi = np.searchsorted(ks, nk, "right")
            ok = hi > lo
            a_start, a_cnt = start[ok], cnt[ok]
            q_start, q_cnt = lo[ok], (hi - lo)[ok]
        if not len(a_start):
            continue
        # todos los pares entre la celda A y la celda Q
        n_pairs = a_cnt * q_cnt
        tot = int(n_pairs.sum())
        if tot == 0:
            continue
        cell = np.repeat(np.arange(len(a_start)), n_pairs)
        k = np.arange(tot) - np.repeat(np.cumsum(n_pairs) - n_pairs, n_pairs)
        ia = a_start[cell] + k // q_cnt[cell]
        iq = q_start[cell] + k % q_cnt[cell]
        i, j = order[ia], order[iq]
        m = i < j if off is None else np.ones(len(i), bool)
        i, j = i[m], j[m]
        d = x[i] - x[j]
        near = np.einsum("ij,ij->i", d, d) < R * R
        out.append(np.stack([i[near], j[near]], 1))
    if not out:
        return np.zeros((0, 2), np.int64)
    p = np.concatenate(out)
    return np.stack([p.min(axis=1), p.max(axis=1)], 1)


def _colors(verts: list[np.ndarray]) -> np.ndarray:
    """Color de cada restricción (filas de vértices) tal que dos del mismo color no comparten vértice."""
    n = len(verts[0])
    used: dict[int, int] = {}                    # vértice → máscara de colores usados
    col = np.empty(n, np.int32)
    rows = np.stack(verts, 1).tolist()
    for r, vs in enumerate(rows):
        m = 0
        for v in vs:
            m |= used.get(v, 0)
        c = 0
        while m >> c & 1:
            c += 1
        col[r] = c
        bit = 1 << c
        for v in vs:
            used[v] = used.get(v, 0) | bit
    return col


def simulate(mesh: dict, defn: dict, body: BodyShape, seconds: float = 2.0, substeps_per_s: int = 450,
             iters: int = 1, progress=None, report: dict | None = None, self_collide: bool = True,
             hanging: bool = False) -> dict:
    """Deja caer la malla (gruesa) sobre el cuerpo. Devuelve {pieza: posiciones}.

    Gauss-Seidel por colores: las restricciones de un mismo color no comparten vértice y se resuelven juntas, sin
    promediar (converge mucho más rápido que Jacobi y la tela no se estira como goma)."""
    pids = [pid for pid, pc in mesh["pieces"].items() if _simulated(pc)]
    starts, nbs, X = [], [], []
    off = 0
    E_all, Er_all, Ek_all, Ec_all = [], [], [], []
    for pid in pids:
        pc = mesh["pieces"][pid]
        starts.append(off)
        nbs.append(_nb(pc))
        X.append(pc["pos"])
        e, b = _edges(pc["tri"])
        rest_e = np.linalg.norm(pc["uv"][e[:, 0]] - pc["uv"][e[:, 1]], axis=1)
        if pc["draft"] == "band":                 # el canalé se cose estirado: su reposo es como queda puesto
            rest_e = np.maximum(rest_e, 0.97 * np.linalg.norm(pc["pos"][e[:, 0]] - pc["pos"][e[:, 1]], axis=1))
        mat = pc.get("default_material") or defn.get("default_material", "cotton")
        kb = BEND.get(mat, 0.07)
        rest_b = np.linalg.norm(pc["uv"][b[:, 0]] - pc["uv"][b[:, 1]], axis=1)
        ks = 0.6 if mat in ("rib", "sport_rib") else 1.0     # el canalé cede
        E_all += [e + off, b + off]
        Er_all += [rest_e, rest_b]
        Ek_all += [np.full(len(e), ks), np.full(len(b), kb)]
        Ec_all += [np.full(len(e), 0.3), np.full(len(b), 0.15)]   # encoger (arrugarse) cuesta menos
        off += len(pc["pos"])
    N = off
    x = np.concatenate(X).astype(float)
    E = np.concatenate(E_all)
    rest = np.concatenate(Er_all)
    kk = np.concatenate(Ek_all)
    kc = np.concatenate(Ec_all) * kk
    sew = _sewing(starts, nbs, x, pids, set())
    sv = sew[:, 0].astype(int)
    s0, s1, st = sew[:, 1].astype(int), sew[:, 2].astype(int), sew[:, 3]
    # grupos por color
    ce = _colors([E[:, 0], E[:, 1]])
    groups_e = [np.nonzero(ce == c)[0] for c in range(ce.max() + 1)]
    cs_ = _colors([sv, s0, s1])
    groups_s = [np.nonzero(cs_ == c)[0] for c in range(cs_.max() + 1)]
    # choque de la tela consigo misma: partículas de radio ~ medio paso de malla; no se repelen los vecinos en el
    # patrón (misma pieza) ni lo que empieza junto (costuras, o lo que ya se tocaba al construir)
    uv_all = np.concatenate([mesh["pieces"][pid]["uv"] for pid in pids])
    piece_of = np.concatenate([np.full(len(mesh["pieces"][pid]["pos"]), k) for k, pid in enumerate(pids)])
    dmin = SELF_RADIUS * 2
    x0 = x.copy()
    pairs = np.zeros((0, 2), np.int64)
    # colgada: la capucha se deja caer hacia atrás (como al colgarla a mano) y todo se amortigua más para quedarse quieto
    push = np.zeros_like(x)
    if hanging:
        for k, pid in enumerate(pids):
            if mesh["pieces"][pid]["draft"] == "hood":
                push[starts[k]:starts[k] + len(mesh["pieces"][pid]["pos"]), 2] = -0.5 * GRAVITY
    damp = 0.96 if hanging else 0.98
    xp = x.copy()
    v = np.zeros_like(x)
    # el cuerpo crece dentro de la prenda (sin gravedad, pasos normales); luego entra la gravedad con pasos más
    # finos: con 1 iteración por paso, la tela solo resiste su peso sin estirarse de más si el paso es pequeño
    grow_steps = max(10, int(seconds * GROW_PART * substeps_per_s))
    fall_steps = max(10, int(seconds * (1 - GROW_PART) * substeps_per_s * FALL_FACTOR))
    nsub = grow_steps + fall_steps
    ramp = max(1, int(fall_steps * 0.15))
    g0 = 0.55
    _, hit0 = body.project(x, 0.0, 1.0)
    for gg in np.linspace(0.3, 1.0, 50):                     # el cuerpo más pequeño que aún no toca la tela
        if not body.project(x, THICK, gg)[1].any():
            g0 = gg
        else:
            break
    hit = hit0
    for step in range(nsub):
        fall = step >= grow_steps
        dt = 1.0 / (substeps_per_s * (FALL_FACTOR if fall else 1))
        vmax = 1500.0 * dt
        grow = g0 + (1.0 - g0) * min(1.0, step / grow_steps)
        gf = min(1.0, (step - grow_steps) / ramp) if fall else 0.0
        g = np.array([0.0, -GRAVITY, 0.0]) * dt * dt
        xp[:] = x
        x = x + v * dt + g * gf
        if hanging and fall and step - grow_steps < fall_steps * 0.5:
            x += push * (dt * dt * gf)
        for _ in range(iters):
            for idx in groups_e:
                i, j = E[idx, 0], E[idx, 1]
                d = x[j] - x[i]
                L = np.sqrt(np.einsum("ij,ij->i", d, d))
                C = L - rest[idx]
                k = np.where(C > 0, kk[idx], kc[idx])
                corr = (0.5 * k * C / np.maximum(L, 1e-9))[:, None] * d
                x[i] += corr
                x[j] -= corr
            for idx in groups_s:
                a, b0, b1, t = sv[idx], s0[idx], s1[idx], st[idx]
                q = x[b0] * (1 - t)[:, None] + x[b1] * t[:, None]
                cs = (x[a] - q) / (1.0 + (1 - t) ** 2 + t ** 2)[:, None]
                x[a] -= cs
                x[b0] += cs * (1 - t)[:, None]
                x[b1] += cs * t[:, None]
        if self_collide:
            if step % 6 == 0:
                pr = _close_pairs(x, dmin + 8.0)
                i, j = pr[:, 0], pr[:, 1]
                same = piece_of[i] == piece_of[j]
                keep = np.where(same, np.linalg.norm(uv_all[i] - uv_all[j], axis=1) > dmin * 1.6,
                                np.linalg.norm(x0[i] - x0[j], axis=1) > dmin * 2.0)
                pairs = pr[keep]
            if len(pairs):
                i, j = pairs[:, 0], pairs[:, 1]
                d = x[i] - x[j]
                L = np.sqrt(np.einsum("ij,ij->i", d, d))
                pen = dmin - L
                m = pen > 0
                if m.any():
                    i, j, d, L, pen = i[m], j[m], d[m], L[m], pen[m]
                    corr = (0.5 * pen / np.maximum(L, 1e-6))[:, None] * d
                    cnt = np.bincount(i, minlength=N) + np.bincount(j, minlength=N)
                    acc = _scatter(N, i, corr) - _scatter(N, j, corr)
                    x += acc / np.maximum(cnt, 1)[:, None]
                    # rozamiento entre capas: se frena el deslizamiento relativo
                    rel = (x[i] - xp[i]) - (x[j] - xp[j])
                    nn = d / np.maximum(L, 1e-6)[:, None]
                    tang = rel - np.einsum("ij,ij->i", rel, nn)[:, None] * nn
                    fr = 0.25 * tang
                    x += (_scatter(N, j, fr) - _scatter(N, i, fr)) * 0.5 / np.maximum(cnt, 1)[:, None]
        x, hit = body.project(x, THICK, grow, prev=xp)
        dx = x - xp
        sp = np.linalg.norm(dx, axis=1)
        fast = sp > vmax
        if fast.any():
            dx[fast] *= (vmax / sp[fast])[:, None]
        v = dx / dt
        # al final se frena mucho: la tela baja despacio a su reposo en vez de quedarse a medio vaivén
        settle = fall and step - grow_steps > fall_steps * SETTLE_FROM
        v *= (0.85 if settle else damp) ** (dt * 450.0)      # amortiguación por segundo, no por paso
        v[hit] *= 0.2                                       # rozamiento con el cuerpo
        if progress and step % 10 == 0:
            progress(step / nsub)
    if report is not None:
        q = x[s0] * (1 - st)[:, None] + x[s1] * st[:, None]
        gap = np.linalg.norm(x[sv] - q, axis=1)
        report.update(start_inside=float(hit0.mean()), grow0=float(g0), seam_max=float(gap.max()),
                      seam_p95=float(np.percentile(gap, 95)), body_hits=float(hit.mean()),
                      colors=(len(groups_e), len(groups_s)))
    out = {}
    for k_, pid in enumerate(pids):
        out[pid] = x[starts[k_]:starts[k_] + len(mesh["pieces"][pid]["pos"])]
    return out


def _simulated(pc: dict) -> bool:
    """Bolsillos y etiquetas van pegados a su pieza; el cuello polo (doblado) sigue al escote sin simularse."""
    return pc["draft"] != "patch" and pc.get("role") != "collar"


def _nb(pc: dict) -> int:
    """Cuántos vértices del principio son el contorno (triangulate los pone primero y en orden)."""
    ids = set()
    for v in pc["edge_idx"].values():
        ids.update(v)
    return max(ids) + 1


# ------------------------------------------------------------------ de la malla gruesa a la fina

def _locate(uv_c: np.ndarray, tri_c: np.ndarray, uv_f: np.ndarray, px: float = 1.0):
    """Para cada punto fino: (triángulo grueso, coordenadas baricéntricas), con una trama de ids."""
    lo = np.minimum(uv_c.min(axis=0), uv_f.min(axis=0)) - 4
    hi = np.maximum(uv_c.max(axis=0), uv_f.max(axis=0)) + 4
    w, h = (np.ceil((hi - lo) / px).astype(int) + 1)
    ids = np.full((h, w), -1, np.int32)
    q = np.round((uv_c - lo) / px * 16).astype(np.int32)
    for t, (a, b, c) in enumerate(tri_c):
        cv2.fillConvexPoly(ids, q[[a, b, c]], int(t), cv2.LINE_8, 4)
    mask = (ids < 0).astype(np.uint8)
    if mask.any():
        _, lab = cv2.distanceTransformWithLabels(mask, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        zy, zx = np.nonzero(mask == 0)
        src = np.zeros(lab.max() + 1, np.int32)
        src[lab[zy, zx]] = ids[zy, zx]
        ids = np.where(ids < 0, src[lab], ids)
    ij = np.clip(np.round((uv_f - lo) / px).astype(int), 0, [w - 1, h - 1])
    t = ids[ij[:, 1], ij[:, 0]]
    A, B, C = uv_c[tri_c[t, 0]], uv_c[tri_c[t, 1]], uv_c[tri_c[t, 2]]
    v0, v1, v2 = B - A, C - A, uv_f - A
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    l1 = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
    l2 = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    bc = np.clip(np.stack([1 - l1 - l2, l1, l2], 1), 0.0, None)   # fuera del triángulo: al punto más cercano
    bc /= np.maximum(bc.sum(axis=1, keepdims=True), 1e-9)
    return t, bc


def _interp(pos_c, tri_c, t, bc):
    return np.einsum("nk,nkd->nd", bc, pos_c[tri_c[t]])


WRINKLE = {"none": 0.0, "soft": 1.2, "strong": 2.6}       # niveles de arrugas (Ninguna / Suaves / Fuertes)
WRINKLE_DEFAULT = "soft"
COMP_START, COMP_FULL = 0.025, 0.07                        # compresión a la que empiezan y llegan al máximo
# onda (mm) y altura máxima (mm) de las arrugas por material
WAVE = {"fleece": 38.0, "cotton_heavy": 30.0, "cotton": 26.0, "organic_cotton": 26.0, "blend_cvc": 24.0,
        "pique": 28.0, "polyester": 20.0, "sport_knit": 20.0, "sport_mesh": 20.0, "technical": 22.0}
AMP = {"fleece": 6.0, "cotton_heavy": 5.0, "cotton": 4.2, "organic_cotton": 4.2, "blend_cvc": 4.0, "pique": 4.0,
       "polyester": 3.4, "sport_knit": 3.4, "sport_mesh": 3.2, "technical": 3.4}


def strain(uv: np.ndarray, tri: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Tensor de deformación (Cauchy-Green, 2×2 en el plano del patrón) por vértice: C = FᵀF, con F la aplicación
    patrón → 3D de cada triángulo, promediado por área. Autovalores < 1 = tela comprimida en esa dirección."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    Du = np.stack([uv[b] - uv[a], uv[c] - uv[a]], 2)            # T×2×2 (columnas = aristas)
    Dx = np.stack([pos[b] - pos[a], pos[c] - pos[a]], 2)        # T×3×2
    det = Du[:, 0, 0] * Du[:, 1, 1] - Du[:, 0, 1] * Du[:, 1, 0]
    ok = np.abs(det) > 1e-9
    inv = np.zeros_like(Du)
    inv[:, 0, 0], inv[:, 1, 1] = Du[:, 1, 1], Du[:, 0, 0]
    inv[:, 0, 1], inv[:, 1, 0] = -Du[:, 0, 1], -Du[:, 1, 0]
    inv /= np.where(ok, det, 1.0)[:, None, None]
    F = Dx @ inv                                                # T×3×2
    C = np.transpose(F, (0, 2, 1)) @ F                          # T×2×2
    C[~ok] = np.eye(2)
    area = 0.5 * np.abs(det)
    out = np.zeros((len(uv), 2, 2))
    w = np.zeros(len(uv))
    for k in range(3):
        np.add.at(out, tri[:, k], C * area[:, None, None])
        np.add.at(w, tri[:, k], area)
    out /= np.maximum(w, 1e-12)[:, None, None]
    out[w == 0] = np.eye(2)
    return out


def _value_noise(uv: np.ndarray, cell: float, seed: int) -> np.ndarray:
    """Ruido suave en [-1, 1] (interpolación bicúbica de una rejilla aleatoria)."""
    rng = np.random.default_rng(seed)
    g = rng.uniform(-1, 1, (64, 64))
    q = uv / cell + 20.0
    i = np.floor(q).astype(int)
    f = q - i
    f = f * f * (3 - 2 * f)
    i0, j0 = i[:, 0] % 64, i[:, 1] % 64
    i1, j1 = (i0 + 1) % 64, (j0 + 1) % 64
    return ((g[i0, j0] * (1 - f[:, 0]) + g[i1, j0] * f[:, 0]) * (1 - f[:, 1])
            + (g[i0, j1] * (1 - f[:, 0]) + g[i1, j1] * f[:, 0]) * f[:, 1])


def wrinkle_height(uv: np.ndarray, Ct: np.ndarray, mat: str, seed: int) -> np.ndarray:
    """Altura de las arrugas (mm, por la normal) donde la tela quedó comprimida: crestas perpendiculares a la
    dirección de compresión, con la onda y la altura del material. Ondas fijas en 8 orientaciones mezcladas según la
    dirección local: así la arruga gira con suavidad y no se rompe en dibujo de ruido."""
    a, b, d = Ct[:, 0, 0], Ct[:, 0, 1], Ct[:, 1, 1]
    tr, df = (a + d) / 2, np.sqrt(((a - d) / 2) ** 2 + b * b)
    lmin = np.maximum(tr - df, 1e-6)
    lmax = tr + df
    # dirección del autovalor pequeño
    vx, vy = b, lmin - a
    bad = np.hypot(vx, vy) < 1e-9
    vx, vy = np.where(bad, lmin - d, vx), np.where(bad, b, vy)
    bad = np.hypot(vx, vy) < 1e-9
    vx, vy = np.where(bad, 1.0, vx), np.where(bad, 0.0, vy)
    ang = np.arctan2(vy, vx)
    comp = np.clip(1.0 - np.sqrt(lmin), 0.0, None)              # cuánto encogió (0 = nada)
    stretch = np.clip(np.sqrt(lmax) - 1.0, 0.0, None)            # estirada a la vez: arruga tensa, más marcada
    amt = np.clip((comp - COMP_START) / COMP_FULL, 0.0, 1.0) ** 0.8 * (1.0 + np.clip(stretch / 0.08, 0, 1) * 0.3)
    wave = WAVE.get(mat, 26.0)
    rng = np.random.default_rng(seed)
    warp = np.stack([_value_noise(uv, 90.0, seed + 1), _value_noise(uv, 90.0, seed + 2)], 1) * wave * 0.6
    q = uv + warp
    h = np.zeros(len(uv))
    wsum = np.zeros(len(uv))
    for k in range(8):
        th = math.pi * k / 8
        n = np.array([math.cos(th), math.sin(th)])
        w = np.abs(np.cos(ang - th)) ** 10
        lam = wave * rng.uniform(0.85, 1.15)
        wav = np.sin(2 * math.pi * (q @ n) / lam + rng.uniform(0, 2 * math.pi))
        wav = np.sign(wav) * np.abs(wav) ** 0.7                    # crestas algo más redondas que un seno
        h += w * wav
        wsum += w
    h /= np.maximum(wsum, 1e-9)
    # las arrugas se cortan y empiezan: rompen en tramos según un ruido lento
    breakup = np.clip(0.55 + 0.7 * _value_noise(uv, wave * 3.0, seed + 3), 0.0, 1.0)
    return h * amt * breakup * AMP.get(mat, 4.2)


def wrinkles(coarse: dict, fine: dict, draped: dict, defn: dict) -> None:
    """Guarda en cada pieza fina `wr` = altura de las arrugas (de la compresión de la simulación + un poco del dibujo
    de pliegues de `fashion_mesh`), apagada junto a las costuras. Se aplica con `apply_wrinkles`."""
    m = fine["measures"]
    stiff_mat = defn.get("default_material", "cotton")
    stiff = FM.STIFFNESS.get(stiff_mat, 1.0)
    for pid, f in fine["pieces"].items():
        f["wr"] = np.zeros(len(f["pos"]))
        p = f["piece"]
        if pid not in draped or p["draft"] not in ("bodice", "sleeve", "hood"):
            continue
        c = coarse["pieces"][pid]
        mat = p.get("default_material") or stiff_mat
        Cc = strain(c["uv"], c["tri"], draped[pid])
        t, bc = _locate(c["uv"], c["tri"], f["uv"])
        Cf = np.einsum("nk,nkab->nab", bc, Cc[c["tri"][t]])
        seed = zlib.crc32((defn["id"] + pid).encode())
        h = wrinkle_height(f["uv"], Cf, mat, seed)
        uv = f["uv"]
        if p["draft"] == "bodice":
            base = FM._folds_bodice(uv, m, seed, p.get("role") == "front")
        elif p["draft"] == "sleeve":
            base = 0.55 * FM._folds_sleeve(uv, p, seed, long=p["sleeve_len"] > 380)
        else:
            base = FM._folds_hood(uv, p, seed)
        h = h + 0.3 * base * stiff
        sewn = [FM.P.edge(p, n) for n in f["sewn_edges"]]
        if sewn:
            tt = np.clip(FM._edge_dist(uv, sewn) / 30.0, 0, 1)
            h = h * tt * tt * (3 - 2 * tt)
        f["wr"] = h


def _collar_outside(mesh: dict, gap: float = 2.5) -> None:
    """La vuelta del cuello polo descansa sobre hombros y espalda: nunca por dentro de la tela del cuerpo."""
    hosts = [pc for pc in mesh["pieces"].values() if pc["draft"] == "bodice"]
    if not hosts:
        return
    hp = np.concatenate([pc["pos"] for pc in hosts])
    hn = np.concatenate([FM.vertex_normals(pc["pos"], pc["tri"]) for pc in hosts])
    for pc in mesh["pieces"].values():
        if pc.get("role") != "collar":
            continue
        p = pc["pos"]
        fall = pc["uv"][:, 1] > 0.42 * pc["piece"]["h"]
        if not fall.any():
            continue
        q = p[fall]
        near = np.min(np.linalg.norm(hp[None, ::5] - q[:, None], axis=2), axis=1) < 80
        if not near.any():
            continue
        idx = np.nonzero(fall)[0][near]
        d = np.linalg.norm(hp[None] - p[idx][:, None], axis=2)
        j = np.argmin(d, axis=1)
        s = np.einsum("ij,ij->i", p[idx] - hp[j], hn[j])
        push = np.clip(gap - s, 0, None)
        p[idx] += hn[j] * push[:, None]


def _place_patches(mesh: dict) -> None:
    for pid, f in mesh["pieces"].items():
        if f["draft"] != "patch":
            continue
        host = mesh["pieces"][f["host"]]
        hn = FM.vertex_normals(host["pos"], host["tri"])
        t, bc = _locate(host["uv"], host["tri"], f["uv"])
        p = _interp(host["pos"], host["tri"], t, bc)
        n = FM._unit(_interp(hn, host["tri"], t, bc))
        f["pos"] = p + n * f["offset"]


def apply_wrinkles(mesh: dict, level: str | float = WRINKLE_DEFAULT) -> None:
    """Pone las arrugas sobre la caída base (`base`) con el nivel pedido; bolsillos y etiquetas siguen a su pieza."""
    k = WRINKLE.get(level, WRINKLE[WRINKLE_DEFAULT]) if isinstance(level, str) else float(level)
    for f in mesh["pieces"].values():
        if "base" not in f:
            f["base"] = f["pos"].copy()
        if f["draft"] == "patch":
            continue
        wr = f.get("wr")
        if wr is None or k == 0 or not np.any(wr):
            f["pos"] = f["base"].copy()
            continue
        n = FM.vertex_normals(f["base"], f["tri"])
        f["pos"] = f["base"] + n * (wr * k)[:, None]
    _place_patches(mesh)
    mesh["wrinkles"] = level


def transfer(coarse: dict, fine: dict, draped: dict, defn: dict | None = None) -> None:
    """Lleva la caída de la malla gruesa a la fina; el cuello polo sigue al escote y bolsillos y etiquetas vuelven a
    su pieza. Si se da `defn`, calcula también las arrugas (`wr`), sin aplicarlas."""
    init = {pid: f["pos"].copy() for pid, f in fine["pieces"].items()}
    for pid, pos_c in draped.items():
        c, f = coarse["pieces"][pid], fine["pieces"][pid]
        t, bc = _locate(c["uv"], c["tri"], f["uv"])
        f["pos"] = _interp(pos_c, c["tri"], t, bc)
    if defn is not None:
        wrinkles(coarse, fine, draped, defn)
    for pid, f in fine["pieces"].items():
        if f.get("role") != "collar":
            continue
        a0 = np.concatenate([init[q] for q in draped])
        a1 = np.concatenate([fine["pieces"][q]["pos"] for q in draped])
        near = np.min(np.linalg.norm(a0[:, None, :] - init[pid][None, ::7, :], axis=2), axis=1) < 60.0
        a0, a1 = a0[near], a1[near]
        d = np.linalg.norm(init[pid][:, None, :] - a0[None], axis=2)
        k = np.argsort(d, axis=1)[:, :10]
        w = 1.0 / np.maximum(np.take_along_axis(d, k, 1), 1.0) ** 2
        disp = np.einsum("nk,nkd->nd", w, (a1 - a0)[k]) / w.sum(axis=1, keepdims=True)
        f["pos"] = init[pid] + disp
    _collar_outside(fine)
    _place_patches(fine)


# ------------------------------------------------------------------ todo junto, con caché

def cache_key(defn: dict, size: str, spacing: float, pose: str = POSE_DEFAULT) -> str:
    raw = json.dumps([defn, size, spacing, SIM_VERSION, SIM_SPACING], sort_keys=True, default=str)
    tag = "" if pose == POSE_DEFAULT else f"-{pose}"
    return f"{defn['id']}-{size}{tag}-" + hashlib.sha1(raw.encode()).hexdigest()[:12]


WELD_FADE = 32.0          # mm: lo que se mueve un borde al coserse se reparte por la tela hasta aquí
RIB_SMOOTH = 24.0         # mm: el canalé es elástico, su borde libre no hace dientes más cortos que esto
NECK_SMOOTH = 20.0        # mm: la curva del escote
OVERLAP = 0.6             # mm: las dos telas de una costura montan un poco, como cosidas (sin rendijas entre muestreos)


def _retarget_seams(fine: dict, init: dict, snap: bool = True) -> None:
    """Las costuras guardan el borde con el que casan como puntos 3D: tras la caída se buscan esos puntos (el vértice
    de otra pieza que estaba allí) en su nueva posición. Con `snap`, además se cosen: cada punto del borde va al punto
    del otro con el que casaba al construir (no al más cercano: junto a una esquina podía saltar a otro sitio), en
    orden y sobre lo ya cosido."""
    who = []
    for _name, (pid, edge), target in fine["seams"]:
        tgt = np.asarray(target, float)
        best_d = np.full(len(tgt), np.inf)
        best = [("", 0)] * len(tgt)
        for q, pos0 in init.items():
            d = np.linalg.norm(tgt[:, None, :] - pos0[None], axis=2)
            if q == pid:                       # costura que cierra la pieza: nunca contra su propio borde
                d[:, fine["pieces"][pid]["edge_idx"][edge]] = np.inf
            j = np.argmin(d, axis=1)
            dj = d[np.arange(len(j)), j]
            for k in np.nonzero(dj < best_d)[0]:
                best_d[k], best[k] = dj[k], (q, int(j[k]))
        who.append(best)

    def now(best) -> np.ndarray:
        return np.array([fine["pieces"][q]["pos"][j] for q, j in best])

    old = fine["seams"]
    fine["seams"] = [(name, at, now(b)) for (name, at, _t), b in zip(old, who)]
    # separación real que dejó la simulación; luego se cierra llevando cada borde a su pareja
    fine["sim_seam_gap"] = max((g for _, g in FM.seam_report(fine)), default=0.0)
    if not snap:                              # de la caché: ya está cerrada
        return
    _smooth_neck(fine)                   # antes de coser: hombros y cuello van después a esta curva
    for (_name, (pid, edge), target), b in zip(old, who):
        pc = fine["pieces"][pid]
        ix = np.asarray(pc["edge_idx"][edge])
        seg, t = _on_polyline(init[pid][ix], np.asarray(target, float))
        line = now(b)
        move = line[seg] * (1 - t)[:, None] + line[seg + 1] * t[:, None] - pc["pos"][ix]
        if pc["draft"] == "band" and edge in ("top", "bottom"):
            tips = []                                       # dónde cae en la tira cada esquina del patrón (cuello de pico)
            for q in {q for q, _j in b} - {pid}:
                for e in fine["pieces"][q]["edge_idx"].values():
                    tips += [n for n, at in enumerate(b) if at in {(q, e[i]) for i in np.nonzero(_corners(fine["pieces"][q]["uv"][e]))[0]}]
            tip_u = [float(pc["uv"][ix[np.argmin(np.linalg.norm(init[pid][ix] - np.asarray(target, float)[n], axis=1))], 0]) for n in tips]
            _sew_band(pc, ix, move, tip_u)
            # la tira tiene menos puntos que la tela fruncida: los de la tela van también a su línea
            seg, t = _on_polyline(np.asarray(target, float), init[pid][ix])
            back = pc["pos"][ix][seg] * (1 - t)[:, None] + pc["pos"][ix][seg + 1] * t[:, None] - line
            for q in {q for q, _j in b}:
                es = fine["pieces"][q]["edge_idx"].values()
                ends = {e[0] for e in es} | {e[-1] for e in es}       # las esquinas ya están cosidas a tres
                k = {j: n for n, (p_, j) in enumerate(b) if p_ == q and j not in ends}
                _pull(fine["pieces"][q], np.array(list(k)), back[list(k.values())])
        elif pc["draft"] != "band":
            _pull(pc, ix, move)
    for pid, edge in {at for _n, at, _t in old if fine["pieces"][at[0]].get("role") != "collar"}:
        _overlap(fine["pieces"][pid], np.asarray(fine["pieces"][pid]["edge_idx"][edge]))
    fine["seams"] = [(name, at, now(b)) for (name, at, _t), b in zip(old, who)]


def _corners(line: np.ndarray) -> np.ndarray:
    """¿El patrón hace esquina en este punto del borde?"""
    e = FM._unit(np.diff(line, axis=0))
    return np.r_[False, np.sum(e[1:] * e[:-1], axis=1) < math.cos(math.radians(30)), False]


def _smooth_neck(fine: dict) -> None:
    """El escote es una curva, sin las esquinas que deja la malla de simular (más gruesa). Las del patrón, como la punta
    del cuello de pico, se respetan."""
    parts = [(p, np.asarray(fine["pieces"][p]["edge_idx"]["neck"])) for p in ("front", "back")]
    pos = np.concatenate([fine["pieces"][p]["pos"][ix] for p, ix in parts])
    corner = np.nonzero(np.concatenate([_corners(fine["pieces"][p]["uv"][ix]) for p, ix in parts]))[0]
    uv_len = [np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(fine["pieces"][p]["uv"][ix], axis=0), axis=1))] for p, ix in parts]
    s_ = np.concatenate([uv_len[0], uv_len[0][-1] + uv_len[1]])     # el final de uno y el principio del otro, el mismo punto
    ds = s_[:, None] - s_[None]
    ds -= s_[-1] * np.round(ds / s_[-1])
    k = np.exp(-0.5 * (ds / NECK_SMOOTH) ** 2)
    k /= k.sum(axis=1, keepdims=True)
    once = k @ pos
    delta = once + k @ (pos - once) - pos                    # dos pasadas: alisa sin encoger el aro
    if len(corner):
        delta *= np.clip(np.abs(ds[:, corner]).min(axis=1) / (2 * NECK_SMOOTH), 0, 1)[:, None]
    a = 0
    for p, ix in parts:
        _pull(fine["pieces"][p], ix, delta[a:a + len(ix)], borders=True)
        a += len(ix)


def _on_polyline(p: np.ndarray, line: np.ndarray):
    """(tramo, fracción) del punto de la línea más cercano a cada punto."""
    a, ab = line[:-1], line[1:] - line[:-1]
    L2 = np.maximum(np.sum(ab * ab, axis=1), 1e-12)
    t = np.clip((np.einsum("pk,sk->ps", p, ab) - np.sum(a * ab, axis=1)[None]) / L2[None], 0, 1)
    d = np.linalg.norm(p[:, None, :] - (a[None] + ab[None] * t[..., None]), axis=2)
    seg = np.argmin(d, axis=1)
    return seg, t[np.arange(len(p)), seg]


def _pull(pc: dict, ix: np.ndarray, move: np.ndarray, borders: bool = False) -> None:
    """Mueve un borde y la tela de al lado con él, cada vez menos: si solo se moviera el borde, haría un pliegue."""
    uv = pc["uv"]
    d = np.linalg.norm(uv[:, None, :] - uv[ix][None], axis=2)
    w = 1.0 / np.maximum(d, 1e-3) ** 3
    near = d.min(axis=1)
    k = np.clip(1.0 - near / WELD_FADE, 0, 1)
    k = k * k * (3 - 2 * k)
    if not borders:
        k[:_nb(pc)] = 0.0                                    # los demás bordes tienen su propia costura
    k[ix] = 1.0
    pc["pos"] += (w @ move / w.sum(axis=1, keepdims=True)) * k[:, None]


def _sew_band(pc: dict, ix: np.ndarray, move: np.ndarray, tips: list) -> None:
    """Cose una tira de canalé y la deja lisa: cada columna sale de su costura, y su caída se suaviza a lo largo (la
    tira es un aro: el final sigue en el principio)."""
    uv, (w, h) = pc["uv"], (pc["piece"]["w"], pc["piece"]["h"])
    pc["pos"][ix] += move
    o = np.argsort(uv[ix, 0])
    seam = np.stack([np.interp(uv[:, 0], uv[ix[o], 0], pc["pos"][ix[o], c]) for c in range(3)], axis=1)
    v = np.abs(uv[:, 1] - uv[ix[0], 1])
    free = v > 1e-6

    def lap(a, b):
        d = a[:, None] - b[None]
        return d - w * np.round(d / w)
    # el fruncido de la costura se apaga hacia el borde libre, que es un aro limpio
    kn = np.linspace(0, w, max(24, int(w / 6)), endpoint=False)
    ring = np.stack([np.interp(kn, uv[ix[o], 0], pc["pos"][ix[o], c]) for c in range(3)], axis=1)
    gk = np.exp(-0.5 * (lap(kn, kn) / RIB_SMOOTH) ** 2)
    gk /= gk.sum(axis=1, keepdims=True)
    calm = gk @ ring
    calm += gk @ (ring - calm)
    if tips:
        calm += (ring - calm) * (1 - np.clip(np.abs(lap(kn, np.array(tips))).min(axis=1) / (2 * RIB_SMOOTH), 0, 1))[:, None]
    gu = np.exp(-0.5 * (lap(uv[:, 0], kn) / 3.0) ** 2)
    calm = gu @ calm / gu.sum(axis=1, keepdims=True)
    fall = (pc["pos"][free] - calm[free]) / v[free, None]     # por mm de alto
    du = lap(uv[free, 0], uv[free, 0])
    dv = v[free][:, None] - v[free][None]
    k = np.exp(-0.5 * (du / RIB_SMOOTH) ** 2 - 0.5 * (dv / max(h * 0.3, 4.0)) ** 2)
    fade = np.clip(1.0 - v[free] / h, 0, 1)[:, None] ** 2
    pc["pos"][free] = calm[free] + (seam - calm)[free] * fade + (k @ fall / k.sum(axis=1, keepdims=True)) * v[free, None]


def _overlap(pc: dict, ix: np.ndarray) -> None:
    """Alarga el borde `OVERLAP` mm por su propia superficie."""
    tri, pos, uv = pc["tri"], pc["pos"], pc["uv"]
    on = np.zeros(len(pos), bool)
    on[ix] = True
    out, cnt = np.zeros((len(pos), 3)), np.zeros(len(pos))
    for a, b in ((0, 1), (1, 2), (2, 0), (1, 0), (2, 1), (0, 2)):
        i, j = tri[:, a], tri[:, b]
        m = on[i] & ~on[j]
        e = pos[i[m]] - pos[j[m]]
        np.add.at(out, i[m], e / np.maximum(np.linalg.norm(e, axis=1), 1e-6)[:, None])
        np.add.at(cnt, i[m], 1)
    got = cnt > 0
    pos[got] += FM._unit(out[got]) * OVERLAP


def mannequin(mesh: dict) -> dict:
    """Maniquí visible: el cuerpo de la simulación, hasta un poco por debajo del bajo."""
    y0 = float(mesh["bbox"][0][1]) - 160.0
    man = mesh["body"].mesh(y0)
    man["floor"] = y0
    return man


_DRAPING: dict[str, threading.Lock] = {}      # una por caída guardada: la misma prenda no se simula dos veces a la vez
_DRAPING_GUARD = threading.Lock()


def drape(defn: dict, size: str | None = None, spacing: float = FM.SPACING, cache_dir: str | None = None,
          progress=None, wrinkles_level: str = WRINKLE_DEFAULT, pose: str = POSE_DEFAULT) -> dict:
    """La caída (ver `_drape`). Si otro hilo ya está con esta misma (FASHION la enseña y RENDER la pide), se espera a
    que acabe y se lee de la caché."""
    if not cache_dir:
        return _drape(defn, size, spacing, None, progress, wrinkles_level, pose)
    key = os.path.join(os.path.normcase(os.path.abspath(cache_dir)), cache_key(defn, size or defn.get("base", "M"), spacing, pose))
    with _DRAPING_GUARD:
        lock = _DRAPING.setdefault(key, threading.Lock())
    with lock:
        return _drape(defn, size, spacing, cache_dir, progress, wrinkles_level, pose)


def _drape(defn: dict, size: str | None = None, spacing: float = FM.SPACING, cache_dir: str | None = None,
           progress=None, wrinkles_level: str = WRINKLE_DEFAULT, pose: str = POSE_DEFAULT) -> dict:
    """Malla fina de la prenda puesta sobre el cuerpo (con `mesh["body"]` para el maniquí). Las arrugas (`wr`) se
    guardan aparte de la caída (`base`): `apply_wrinkles` cambia su nivel sin volver a simular."""
    size = size or defn.get("base", "M")
    key_defn = defn
    if pose in POSE_ARM:
        # las mangas ya salen con los brazos de la postura: bajarlos en la simulación costaría segundos de caída
        view = dict(defn.get("view") or {})
        view["arm_angle"] = max(float(view.get("arm_angle", 45)), POSE_ARM[pose])
        defn = dict(defn, view=view)
    fine = FM.build(defn, size, spacing, folds=False, finish=False)
    init = {pid: pc["pos"].copy() for pid, pc in fine["pieces"].items()}
    fine["draped"] = True
    arm = float(defn.get("view", {}).get("arm_angle", 45))
    body = BodyShape(size, fine["measures"]["length"], arm)
    body.fit_arms(fine)
    if pose == "hanging":
        body = HangerShape(size, fine["measures"]["length"], body.sh_half)
    fine["pose"] = pose
    path = os.path.join(cache_dir, cache_key(key_defn, size, spacing, pose) + ".npz") if cache_dir else None
    if path and os.path.exists(path):
        try:
            z = np.load(path)
            for pid, pc in fine["pieces"].items():
                pc["pos"] = z["pos_" + pid].astype(float)
                pc["wr"] = z["wr_" + pid].astype(float)
                pc["ao"] = z["ao_" + pid]
            _retarget_seams(fine, init, snap=False)
            fine["sim_seam_gap"] = float(z["seam_gap"])
            apply_wrinkles(fine, wrinkles_level)
            FM.finalize(fine, ao=wrinkles_level != str(z["ao_level"]))
            fine["body"] = body
            return fine
        except (OSError, KeyError, ValueError):
            pass
    coarse = FM.build(defn, size, SIM_SPACING, folds=False, finish=False)
    draped = simulate(coarse, defn, body, progress=progress, hanging=pose == "hanging",
                      seconds=2.6 if pose == "hanging" else 2.0)
    transfer(coarse, fine, draped, defn)
    _retarget_seams(fine, init)
    _place_patches(fine)
    for pc in fine["pieces"].values():
        pc["base"] = pc["pos"].copy()
    apply_wrinkles(fine, wrinkles_level)
    FM.finalize(fine)
    fine["body"] = body
    if path:
        os.makedirs(cache_dir, exist_ok=True)
        data = {"seam_gap": np.float32(fine["sim_seam_gap"]), "ao_level": np.array(str(wrinkles_level))}
        for pid, pc in fine["pieces"].items():
            data["pos_" + pid] = pc["base"].astype(np.float32)
            data["wr_" + pid] = pc["wr"].astype(np.float32)
            data["ao_" + pid] = pc["ao"].astype(np.float32)
        tmp = path + ".tmp.npz"
        np.savez_compressed(tmp, **data)
        os.replace(tmp, path)
    return fine


def rewrinkle(mesh: dict, level: str) -> None:
    """Cambia el nivel de arrugas de una prenda ya caída (normales y oclusión de nuevo)."""
    apply_wrinkles(mesh, level)
    FM.finalize(mesh)
