"""Mover, girar y escalar objetos con un asa, con imán y con la medida escrita (sin Qt).

    hs = handles(cam, w, h, pivot, ejes, "move")           # lo que se dibuja y se agarra, en px de la vista
    d = Drag(sc, ids, "move", "x", cam, w, h, x, y, ejes)   # al agarrar
    d.to(x, y, snap=True); d.typed("125,5"); d.cancel()     # cambia la `matrix` de los objetos en la escena
    d.result()                                              # antes y después, para el historial del módulo

- **Imán:** al mover, los lados y centros se pegan a los de otros objetos y al suelo; si no hay nada cerca, a saltos de `step`
  mm. Al girar, de 15 en 15 grados. Al escalar, de 5 en 5 %.
- **Escrito:** al mover, mm (con signo); al girar, grados; al escalar, los mm que debe medir, o «150%» o «x1,5». Exacto: sin
  imán y sin pasar por píxeles.
- Un objeto dentro de otro también elegido se mueve una sola vez, con su grupo.
"""
from __future__ import annotations

import math
import re

import numpy as np

from render3d import scene as SC

AXES = "xyz"
SIZE = 84                                    # px que mide un brazo del asa
GRAB = 8
TURN, SCALE = 15.0, 0.05                     # saltos del imán
NEAR = 8                                     # px a los que el imán agarra un lado de otro objeto
TOOLS = {"move": "Mover", "rotate": "Girar", "scale": "Escalar"}


# ------------------------------------------------------------------ de la vista a la escena
def state(cam) -> tuple:
    """Dónde está la cámara, para saber si ha cambiado algo."""
    return tuple(v.tobytes() if isinstance(v, np.ndarray) else v for k, v in vars(cam).items() if k != "_whole")


def whole(cam, aspect: float) -> np.ndarray:
    """Proyección y vista en una matriz. Se guarda mientras la cámara no se mueva: lo que se pinta encima la pide una vez por línea."""
    key = (aspect, state(cam))
    if getattr(cam, "_whole", (None,))[0] != key:
        proj, view = cam.matrices(aspect)
        cam._whole = (key, proj @ view)
    return cam._whole[1]


def project(cam, w: int, h: int, pts) -> tuple[np.ndarray, np.ndarray]:
    """(px de cada punto, ¿está delante?)."""
    m = whole(cam, w / max(h, 1))
    c = np.atleast_2d(np.asarray(pts, float)) @ m[:, :3].T + m[:, 3]
    ok = c[:, 3] > 1e-9
    q = c[:, :2] / np.where(ok, c[:, 3], 1.0)[:, None]
    return np.column_stack([(q[:, 0] + 1) / 2 * w, (1 - q[:, 1]) / 2 * h]), ok


def mm_per_px(cam, h: int, at) -> float:
    """Lo que mide un píxel a la altura de un punto."""
    k = 2 * cam.half / max(h, 1)
    if getattr(cam, "ortho", False):
        return k
    depth = float((cam.eye() - np.asarray(at, float)) @ cam.axes()[2])
    return k * max(depth, cam.dist * 1e-3) / cam.dist


def pivot(sc: dict, ids) -> np.ndarray | None:
    """El centro de la caja de lo elegido."""
    box = SC.bbox(sc, SC.children(sc, ids)) if ids else None
    return None if box is None else (box[0] + box[1]) / 2


def basis(sc: dict, ids, local: bool = False) -> np.ndarray:
    """Columnas = ejes del asa: los del mundo o los del último objeto elegido."""
    if local and ids:
        m = SC.world_matrices(sc).get(list(ids)[-1])
        if m is not None:
            a = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-12)
            if abs(np.linalg.det(a)) > 0.5:
                return a
    return np.eye(3)


def handles(cam, w: int, h: int, at, ax: np.ndarray, tool: str) -> list[dict]:
    """[{"id", "kind" line|quad|ring|dot, "pts" (px)}], de lo que está detrás a lo que está delante."""
    at = np.asarray(at, float)
    px, ok = project(cam, w, h, at)
    if not ok[0]:
        return []
    s, out = mm_per_px(cam, h, at) * SIZE, []
    back = cam.axes()[2] if getattr(cam, "ortho", False) else (cam.eye() - at) / max(np.linalg.norm(cam.eye() - at), 1e-9)
    if tool == "rotate":
        t = np.linspace(0, 2 * math.pi, 65)
        for i in range(3):
            u, v = ax[:, (i + 1) % 3], ax[:, (i + 2) % 3]
            d = np.outer(np.cos(t), u) + np.outer(np.sin(t), v)
            q, _ = project(cam, w, h, at + d * s)
            front = d @ back > -0.05                          # solo la mitad que mira hacia aquí
            if abs(ax[:, i] @ back) > 0.98:
                front[:] = True
            out.append({"id": AXES[i], "kind": "ring", "pts": q, "front": front, "z": 0.0})
        return out
    for i in range(3):
        d = ax[:, i] * s
        q, _ = project(cam, w, h, [at + d * 0.12, at + d])
        if np.linalg.norm(q[1] - q[0]) > 14:                  # el que apunta a la cámara no se puede agarrar
            out.append({"id": AXES[i], "kind": "line", "pts": q, "z": float(ax[:, i] @ back)})
    if tool == "move":
        for i in range(3):
            u, v = ax[:, (i + 1) % 3] * s, ax[:, (i + 2) % 3] * s
            if abs(ax[:, i] @ back) > 0.2:
                q, _ = project(cam, w, h, [at + u * a + v * b for a, b in ((0.25, 0.25), (0.45, 0.25), (0.45, 0.45), (0.25, 0.45))])
                out.append({"id": "".join(sorted(AXES[(i + 1) % 3] + AXES[(i + 2) % 3])), "kind": "quad", "pts": q, "z": 0.0})
    out.append({"id": "all", "kind": "dot", "pts": px, "z": 9.0})
    return sorted(out, key=lambda o: o["z"])


def _seg(p, a, b) -> float:
    ab = b - a
    t = np.clip((p - a) @ ab / max(float(ab @ ab), 1e-9), 0, 1)
    return float(np.linalg.norm(p - a - ab * t))


def hit(hs: list[dict], x: float, y: float) -> str | None:
    """El asa bajo el cursor."""
    p, best = np.array([x, y], float), (GRAB, None)
    for o in hs:
        q = o["pts"]
        if o["kind"] == "dot":
            if np.linalg.norm(p - q[0]) < 9:
                return "all"
            continue
        if o["kind"] == "quad":
            e = np.roll(q, -1, 0) - q
            c = e[:, 0] * (p[1] - q[:, 1]) - e[:, 1] * (p[0] - q[:, 0])
            if (c > 0).all() or (c < 0).all():
                return o["id"]
            continue
        segs = [(q[i], q[i + 1]) for i in range(len(q) - 1) if o["kind"] == "line" or (o["front"][i] and o["front"][i + 1])]
        d = min((_seg(p, a, b) for a, b in segs), default=1e9)
        if d < best[0]:
            best = (d, o["id"])
    return best[1]


# ------------------------------------------------------------------ medidas escritas
def number(text: str) -> float | None:
    """«12,5», «-3» o «1.250,5» → número; None si no lo es."""
    t = text.strip().replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t) if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", t) else None


def show(v: float, unit: str = "mm") -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{'0' if s in ('-0', '') else s} {unit}".strip()


# ------------------------------------------------------------------ arrastrar
class Drag:
    def __init__(self, sc: dict, ids, tool: str, handle: str, cam, w: int, h: int, x: float, y: float, ax=None, step: float = 0.0, at=None):
        self.sc, self.tool, self.handle, self.cam, self.w, self.h = sc, tool, handle, cam, w, h
        by, ids = {n["id"]: n for n in sc["nodes"]}, set(ids)

        def inside(n):
            seen, p = set(), n.get("parent")
            while p in by and p not in seen:
                if p in ids:
                    return True
                seen.add(p)
                p = by[p].get("parent")
            return False
        self.ids = [i for i in by if i in ids and not inside(by[i])]
        self.nodes = [by[i] for i in self.ids]
        self.before = {i: [list(r) for r in by[i]["matrix"]] for i in self.ids}
        wm = SC.world_matrices(sc)
        self.world = {i: wm[i] for i in self.ids}
        self.up = {i: wm.get(by[i].get("parent"), np.eye(4)) for i in self.ids}
        self.ax = np.eye(3) if ax is None else np.asarray(ax, float)
        moving = SC.children(sc, self.ids)
        self.box = SC.bbox(sc, moving) or (np.zeros(3), np.zeros(3))
        self.at = (self.box[0] + self.box[1]) / 2 if at is None else np.asarray(at, float)      # por donde pasa el eje al girar
        self.step = step
        self.mm = mm_per_px(cam, h, self.at)
        self.guides: list[tuple[int, float]] = []              # (eje, posición) a lo que se ha pegado
        self.live_first = True                                 # todavía no se ha avisado de este cambio
        self.start = self._where(x, y)
        self.amount = np.ones(3) if tool == "scale" else np.zeros(3) if tool == "move" else 0.0
        self._others = [b for b in (SC.bbox(sc, {n["id"]}) for n in SC.visible_nodes(sc)
                                    if n["id"] not in moving and n["mesh"] and n.get("role") != "backdrop") if b] if tool == "move" else []

    @property
    def axes(self) -> list[int]:
        return [0, 1, 2] if self.handle == "all" else [AXES.index(c) for c in self.handle]

    def _ray(self, x, y):
        o, d = self.cam.ray(x, y, self.w, self.h)
        return np.asarray(o, float), np.asarray(d, float) / np.linalg.norm(d)

    def _plane(self, x, y, n) -> np.ndarray | None:
        o, d = self._ray(x, y)
        k = float(d @ n)
        return None if abs(k) < 1e-4 else o + d * float((self.at - o) @ n) / k

    def _where(self, x, y):
        """Dónde está el cursor en lo que mide esta asa: mm sobre el eje, punto del plano o ángulo."""
        axs, back = self.axes, self.cam.axes()[2]
        if self.tool == "rotate":
            n = self.ax[:, axs[0]]
            p = self._plane(x, y, n) if abs(n @ back) > 0.12 else None
            if p is None:                                      # de canto: se gira arrastrando a lo ancho
                return (x + y) * 0.5
            u, v = self.ax[:, (axs[0] + 1) % 3], self.ax[:, (axs[0] + 2) % 3]
            return math.degrees(math.atan2((p - self.at) @ v, (p - self.at) @ u))
        if self.handle == "all" and self.tool == "scale":
            return x - y
        if len(axs) == 1:                                      # el punto del eje más cercano al rayo
            o, d = self._ray(x, y)
            a = self.ax[:, axs[0]]
            b, r = float(a @ d), self.at - o
            k = 1 - b * b
            return 0.0 if k < 1e-6 else float((b * (d @ r) - a @ r) / k)
        p = self._plane(x, y, back if self.handle == "all" else self.ax[:, 3 - sum(axs)])
        return None if p is None else self.ax.T @ (p - self.at)

    # --- mover el ratón
    def to(self, x: float, y: float, snap: bool = True) -> None:
        now = self._where(x, y)
        self.guides = []
        if now is None or self.start is None:
            return
        if self.tool == "rotate":
            a = (now - self.start + 180) % 360 - 180
            self.amount = round(a / TURN) * TURN if snap else a
        elif self.tool == "scale":
            k = math.exp((now - self.start) / 160) if self.handle == "all" else now / self.start if abs(self.start) > 1e-6 else 1.0
            k = max(k, 0.01)
            k = max(round(k / SCALE) * SCALE, SCALE) if snap else k
            self.amount = np.ones(3)
            self.amount[self.axes] = k
        else:
            v = np.zeros(3)
            if len(self.axes) == 1:
                v[self.axes[0]] = now - self.start
            else:
                v[self.axes] = (now - self.start)[self.axes]
            self.amount = self._snap(v) if snap else v
        self._apply()

    def _snap(self, v: np.ndarray) -> np.ndarray:
        world = np.allclose(np.sort(np.abs(self.ax), axis=0), [[0] * 3, [0] * 3, [1] * 3], atol=1e-6)      # los del mundo, en el orden y sentido que sean
        out = v.copy()
        for i in self.axes:
            def span(b, a=self.ax[:, i]):
                return sorted((float(a @ b[0]), float(a @ b[1])))
            lo, hi = span(self.box)
            best = (NEAR * self.mm, None)
            if world:
                own = (lo, hi, (lo + hi) / 2)
                for t in [q for b in map(span, self._others) for q in (*b, (b[0] + b[1]) / 2)] + ([0.0] if abs(self.ax[1, i]) > 0.5 else []):
                    for o in own:
                        d = float(t) - o - v[i]
                        if abs(d) < best[0]:
                            best = (abs(d), v[i] + d, float(t))
            if best[1] is not None:
                out[i] = best[1]
                self.guides.append((i, best[2]))
            elif self.step > 0:
                out[i] = round(v[i] / self.step) * self.step
        return out

    # --- escribir la medida
    def typed(self, text: str) -> bool:
        """Pone la medida escrita. False si no se entiende (y no cambia nada)."""
        t = text.strip().lower().replace("×", "x")
        self.guides = []
        if self.tool == "scale":
            factor = number(t[1:]) if t.startswith("x") else number(t[:-1]) if t.endswith("%") else None
            if factor is not None:
                factor = factor / 100 if t.endswith("%") else factor
            else:
                mm = number(t)
                size = float(np.ptp(self._own_box(), axis=0)[self.axes].max())
                factor = mm / size if mm is not None and size > 1e-9 else None
            if factor is None or factor <= 0:
                return False
            self.amount = np.ones(3)
            self.amount[self.axes] = factor
        else:
            v = number(t)
            if v is None or (self.tool == "move" and len(self.axes) != 1):
                return False
            if self.tool == "rotate":
                self.amount = v
            else:
                self.amount = np.zeros(3)
                self.amount[self.axes[0]] = v
        self._apply()
        return True

    def _own_box(self) -> np.ndarray:
        """La caja de lo elegido sobre los ejes del asa, como estaba al empezar."""
        if np.allclose(self.ax, np.eye(3), atol=1e-6):
            return np.array(self.box)
        pts, wm = [], SC.world_matrices(self.sc)
        for i in self.ids:
            back = self.world[i] @ np.linalg.inv(wm[i])        # deshace lo que lleve movido
            for n in self.sc["nodes"]:
                if n["mesh"] in self.sc["meshes"] and n["id"] in SC.children(self.sc, [i]):
                    m = back @ wm[n["id"]]
                    pts += [(p["pos"] @ m[:3, :3].T + m[:3, 3]) @ self.ax for p in self.sc["meshes"][n["mesh"]]["prims"] if len(p["pos"])]
        a = np.concatenate(pts)
        return np.array([a.min(axis=0), a.max(axis=0)])

    # --- aplicar
    def delta(self) -> np.ndarray:
        """El movimiento, como matriz del mundo."""
        d = np.eye(4)
        if self.tool == "move":
            d[:3, 3] = self.ax @ self.amount
            return d
        if self.tool == "scale":
            r = self.ax @ np.diag(self.amount) @ np.linalg.inv(self.ax)
        else:
            a, n = math.radians(self.amount), self.ax[:, self.axes[0]]
            k = np.array([[0, -n[2], n[1]], [n[2], 0, -n[0]], [-n[1], n[0], 0]])
            r = np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k
        d[:3, :3], d[:3, 3] = r, self.at - r @ self.at
        return d

    def _apply(self) -> None:
        d = self.delta()
        for n in self.nodes:
            m = np.linalg.inv(self.up[n["id"]]) @ d @ self.world[n["id"]]
            m[3] = 0, 0, 0, 1
            n["matrix"] = m.tolist()

    def cancel(self) -> None:
        for n in self.nodes:
            n["matrix"] = [list(r) for r in self.before[n["id"]]]
        self.amount = np.ones(3) if self.tool == "scale" else np.zeros(3) if self.tool == "move" else 0.0

    @property
    def changed(self) -> bool:
        return any(n["matrix"] != self.before[n["id"]] for n in self.nodes)

    def text(self) -> str:
        """La medida, para enseñarla junto al cursor."""
        if self.tool == "rotate":
            return show(self.amount, "°").replace(" °", "°")
        if self.tool == "scale":
            k = self.amount[self.axes[0]]
            return f"{show(k * 100, '')} % · {show(k * float(np.ptp(np.array(self.box), axis=0)[self.axes].max()))}"
        if len(self.axes) == 1:
            return show(self.amount[self.axes[0]])
        return " · ".join(f"{AXES[i].upper()} {show(self.amount[i], '')}" for i in self.axes) + " mm"

    def result(self) -> dict:
        return {"tool": self.tool, "label": TOOLS[self.tool], "ids": self.ids, "before": self.before,
                "after": {n["id"]: [list(r) for r in n["matrix"]] for n in self.nodes}, "text": self.text()}


def nearest_vertex(sc: dict, h: dict, cam, w: int, hh: int, x: float, y: float, px: float = 12) -> np.ndarray | None:
    """La esquina del triángulo tocado que está cerca del cursor, para medir de punta a punta."""
    nd = SC.node(sc, h["node"])
    p, m = sc["meshes"][nd["mesh"]]["prims"][h["prim"]], SC.world_matrices(sc)[h["node"]]
    v = p["pos"][p["tri"][h["tri"]]] @ m[:3, :3].T + m[:3, 3]
    q, ok = project(cam, w, hh, v)
    cut = (sc.get("away") or {}).get(h["node"])                # lo que un corte ha quitado no se mide
    if cut is not None:
        ok = ok & (v @ cut[:3] + cut[3] <= 1e-6)
    d = np.where(ok, np.linalg.norm(q - [x, y], axis=1), 1e9)
    return v[int(np.argmin(d))] if d.min() < px else None


def isolate(sc: dict, ids) -> set[str]:
    """Lo que hay que ocultar para que solo se vean esos objetos, con lo que llevan dentro."""
    keep, by = SC.children(sc, ids), {n["id"]: n for n in sc["nodes"]}
    for i in list(keep):
        p = by[i].get("parent") if i in by else None
        while p in by and p not in keep:
            keep.add(p)
            p = by[p].get("parent")
    return set(by) - keep
