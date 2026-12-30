"""El lienzo de «Probar en 3D»: el visor común de 3D con el tatuaje encima.

Arrastrar el tatuaje lo mueve por la piel; una esquina, el tamaño; el círculo, el giro. Fuera de él, arrastrar gira la vista y la rueda acerca
(D-310). Cuando la piel se acaba bajo el ratón, la vista gira sola y el tatuaje sigue. Girar la vista nunca mueve un tatuaje.

Aquí no se decide nada: cada gesto se avisa y la página (`tattoo.try3d`) contesta con lo que hay que enseñar (`show_result`).
"""
from __future__ import annotations

import copy
import math

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QInputDevice, QLinearGradient, QMouseEvent, QPainter, QPen, QPolygonF

import theme as T
import workspaces.view_kit as VK
from render3d import gl as RG
from render3d import overlay as OV
from render3d import scene as SC
from render3d.viewer import DRAG, SceneViewer
from tattoo import placement as PL
from tattoo import stage as S
from tattoo import tape as TA

NEAR = 18                                    # px para coger un asa; con el dedo, `FINGER`
FINGER = 28
KNOB = 40                                    # px del círculo que gira, por encima del dibujo
SLOW = 0.42                                  # cuánto tiene que mirar la piel hacia aquí para no girar la vista
CLEAR = 18                                   # px libres entre un punto del cuerpo y el tatuaje
EDGE = 13                                    # puntos por lado del marco


class TattooCanvas(SceneViewer):
    moved = Signal(object, bool)             # {"anchor" | "w_mm" | "rot"}, ¿ya se ha soltado?
    chosen = Signal(str)                     # el tatuaje tocado, o "" si se ha tocado fuera
    dropped = Signal()                       # un clic mientras se lleva un dibujo nuevo
    cancelled = Signal()
    tugged = Signal(str, float, bool)        # el contorno del que se tira, los mm que pasaría a medir, ¿ya se ha soltado?
    bent = Signal(object, object, bool)      # el punto agarrado, cuántos px se ha tirado de él (None al empezar), ¿ya se ha soltado?

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 220)
        self.setAccessibleName("El modelo con sus tatuajes")
        self.color = QColor(VK.space_color(VK._ws("tattoo"))).lighter(150)                   # el del espacio, claro: se lee sobre la piel
        for k, v in (("grid", False), ("edges", False), ("bg", T.SURFACE_3)):
            self.set_option(k, v)
        self.stage = None
        self.surface = None                  # la piel en la postura que se ve
        self.layers: list[dict] = []         # de abajo arriba: {"id", "patch", "locked", "size_mm", "rot"}
        self.pick_id = ""
        self.carry = False                   # se lleva un dibujo nuevo con el ratón
        self.red = False
        self.say, self.warn, self.legend = "", "", False
        self.yaw, self.power = 40.0, 0.7     # la luz
        self.joints: list[dict] = []         # los puntos que se agarran para doblar el cuerpo, si está encendido
        self.joint = ""
        self.tapes: list[dict] = []          # la cinta en cada contorno: {"key", "p", "mm", "text", "both"} (D-533)
        self.tape = ""
        self.before: tuple | None = None     # el cuerpo de partida, en discontinua: (puntos, triángulos, aristas)
        self.person = False                  # en una persona, su izquierda es la nuestra al revés
        self.top, self.low, self._finger = 14, 42, False     # dónde van las frases de arriba y de abajo, debajo y encima de lo que flota
        self._own: dict | None = None
        self._frame3: dict | None = None
        self._hot = ""
        self._mouse = (0.0, 0.0)
        self._turn = QTimer(self, interval=33, timeout=self._follow)
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self._drag_now)

    def theme_changed(self) -> None:
        self.set_option("bg", T.SURFACE_3)

    # ------------------------------------------------------------------ lo que se ve
    def show_result(self, sc: dict, surface, layers: list[dict], refit: bool = False, along: bool = False) -> None:
        """`along`: el cuerpo se ha movido y la vista va con el tatuaje."""
        was = self._frame3["p"][-1] if along and self._frame3 is not None and self._frame3["ok"][-1] else None
        self.surface, self.layers = surface, layers
        self._outline()
        if was is not None and self._frame3 is not None and self._frame3["ok"][-1]:
            cam = self.layout3d.cams[self.layout3d.main]
            cam.target = np.asarray(cam.target, float) + self._frame3["p"][-1] - was
        self.set_scene(sc, False)
        if refit:
            self.see_all()

    def choose(self, pid: str) -> None:
        self.pick_id = pid
        self._outline()
        self.update()

    def current(self) -> dict | None:
        return next((x for x in self.layers if x["id"] == self.pick_id), None)

    def _outline(self) -> None:
        """El marco del dibujo elegido, pegado a la piel."""
        self._frame3, la = None, self.current()
        if la is None or self.surface is None or not len(la["patch"].faces):
            return
        w, h = la["patch"].size
        c = np.array([[-w / 2, h / 2], [w / 2, h / 2], [w / 2, -h / 2], [-w / 2, -h / 2]])
        t = np.linspace(0, 1, EDGE)[:, None]
        q = np.concatenate([c[i] + (c[(i + 1) % 4] - c[i]) * t for i in range(4)] + [np.zeros((1, 2))])
        f, bar = la["patch"].find(q)
        s = self.surface
        tri = s.wt[la["patch"].faces[np.maximum(f, 0)]]
        p, n = np.einsum("nk,nkj->nj", bar, s.p[tri]), s.fn[la["patch"].faces[np.maximum(f, 0)]]
        self._frame3 = {"p": p + n * 0.3, "n": n, "ok": f >= 0}

    def _screen(self, p: np.ndarray, n: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """(px en el visor, cuánto mira la piel hacia aquí)."""
        cam = self.layout3d.cams[self.layout3d.main]
        x, y, w, h = self._rect(self.layout3d.main)
        proj, view = cam.matrices(w / max(h, 1))
        q = np.c_[p, np.ones(len(p))] @ (proj @ view).T
        k = np.where(np.abs(q[:, 3:]) < 1e-9, 1e-9, q[:, 3:])
        q = q[:, :2] / k
        out = np.c_[x + (q[:, 0] + 1) / 2 * w, y + (1 - q[:, 1]) / 2 * h]
        if n is None:
            return out, np.ones(len(p))
        d = cam.eye() - p
        return out, np.sum(n * d, axis=1) / np.maximum(np.linalg.norm(d, axis=1), 1e-9)

    def knobs(self) -> dict:
        """{asa: (x, y)} de lo elegido: cuatro esquinas, el círculo y el centro."""
        fr = self._frame3
        la = self.current()
        if fr is None or la is None or la["locked"] or self.carry:
            return {}
        q, see = self._screen(fr["p"], fr["n"])
        ok = fr["ok"] & (see > 0.05)
        out = {}
        for k, i in (("tl", 0), ("tr", EDGE), ("br", 2 * EDGE), ("bl", 3 * EDGE)):
            if ok[i]:
                out[k] = tuple(q[i])
        if fr["ok"][-1]:
            out["center"] = tuple(q[-1])
            m = EDGE // 2
            if ok[m]:
                v = q[m] - q[-1]
                ln = float(np.linalg.norm(v))
                out["rot"] = tuple(q[m] + (v / ln if ln > 1 else np.array([0, -1.0])) * KNOB)
        return out

    # ------------------------------------------------------------------ vistas
    def see_all(self) -> None:
        self.fit()
        if self.tapes:                                                                       # al medir, entero entre los letreros de arriba y los botones de abajo
            cam, h = self.layout3d.cams[self.layout3d.main], self.height()
            a, b = self.top + 34, h - self.low + 26
            if b - a > h / 4:
                cam.dist *= h / (b - a)
                cam.target = cam.target - cam.axes()[1] * (h - a - b) * cam.half / h
                self._fit = False
                self.cameraChanged.emit(self.layout3d.main)
                self.update()

    def step_zoom(self, k: float) -> None:
        self.layout3d.cams[self.layout3d.main].zoom(k)
        self.cameraChanged.emit(self.layout3d.main)
        self.update()

    def look_at_tattoo(self, room: float = 1.8) -> bool:
        """De frente al tatuaje elegido; False si aún no se sabe dónde está. `room`: cuántas veces cabe el tatuaje en lo que se ve."""
        r = self._rect(self.layout3d.main)
        if self._aim(self.layout3d.cams[self.layout3d.main], r[3] / max(r[2], 1), room):
            self._fit = False
            self.cameraChanged.emit(self.layout3d.main)
            self.update()
            return True
        return False

    def _aim(self, cam, tall: float, room: float) -> bool:
        fr, la = self._frame3, self.current()
        if fr is None or not fr["ok"][-1]:
            return False
        n = fr["n"][-1]
        cam.yaw, cam.pitch = math.degrees(math.atan2(n[0], n[2])), max(-80.0, min(80.0, math.degrees(math.asin(np.clip(n[1], -1, 1)))))
        cam.target = fr["p"][-1].copy()
        half = max(la["patch"].size[1], la["patch"].size[0] * tall) / 2 * room
        if room > 2:
            half = min(max(half, 230.0), 420.0)
        cam.dist = half / math.tan(math.radians(cam.fov) / 2)
        self._clear(cam, fr["p"][-1])
        return True

    def _clear(self, cam, p) -> None:
        """Con el brazo doblado, la cabeza u otro miembro puede quedar delante: la cámara se aparta lo justo para ver el tatuaje."""
        from render3d.pick import ray_hit
        s, yaw, pitch = self.surface, cam.yaw, cam.pitch
        if s is None:
            return
        turns = sorted(((a, b) for a in (0, -25, 25, -45, 45, -65, 65) for b in (0, -30, 30)), key=lambda t: math.hypot(*t))
        for a, b in turns:
            y, x = math.radians(yaw + a), math.radians(max(-80.0, min(80.0, pitch + b)))
            d = np.array([math.sin(y) * math.cos(x), math.sin(x), math.cos(y) * math.cos(x)])
            h = ray_hit(s.pos, s.tri, np.asarray(p, float) + d * 3, d)
            if h is None or h[3] > cam.dist:
                cam.yaw, cam.pitch = yaw + a, math.degrees(x)
                return

    def close_up(self, side: int) -> QImage:
        """El tatuaje elegido de cerca, en un cuadro de `side` px, sin mover la vista. Vacío si no se ve."""
        cam = copy.deepcopy(self.layout3d.cams[self.layout3d.main])
        if not self.r.ok or self.sc is None or not self._aim(cam, 1.0, 2.0):
            return QImage()
        keep, main = self.sc.get("lights"), self.layout3d.main
        was, self.layout3d.cams[main] = self.layout3d.cams[main], cam                        # la luz va con quien mira
        self.sc["lights"] = self.lights()
        self.makeCurrent()
        try:
            self._sync()
            return RG.render_to_image(lambda fbo: self.r.draw([(cam, (0, 0, side, side), self.pane_opts.get(main))], side, side, fbo), side, side)
        finally:
            self.doneCurrent()
            self.layout3d.cams[main], self.sc["lights"] = was, keep

    def bbox(self):
        """Lo que se encuadra: el modelo, sin contar los tatuajes."""
        s = self.surface
        return super().bbox() if s is None else (s.p.min(axis=0), s.p.max(axis=0))

    # ------------------------------------------------------------------ luz
    def set_light(self, yaw: float, power: float) -> None:
        self.yaw, self.power = yaw, power
        self.update()

    def lights(self) -> list[dict]:
        """La luz va con quien mira: al girar el modelo, lo que tienes delante sigue iluminado."""
        r, u, b = self.layout3d.cams[self.layout3d.main].axes()
        a = math.radians(self.yaw)
        out = []
        for ang, up, k in ((a, 0.55, 2.6), (a + math.pi * 0.8, 0.2, 0.7)):
            d = -(r * math.sin(ang) + b * math.cos(ang) + u * up)
            out.append(SC.light("sun", id=f"luz{len(out)}", dir=(d / np.linalg.norm(d)).tolist(), intensity=k * self.power, angle=5.0, shadow=not out))
        return out

    def paintGL(self) -> None:
        if self.sc is not None:
            if self._fit:                                    # la luz sale de la cámara, que aún no está en su sitio
                self._fit = False
                self._fit_views()
            self.sc["lights"] = self.lights()
            self.sc["env"] = SC.environment({"kind": "studio", "strength": 0.25 + 0.3 * self.power, "bg": T.SURFACE_3})
        super().paintGL()

    # ------------------------------------------------------------------ ratón
    def under(self, x: float, y: float) -> dict | None:
        """El sitio de la piel bajo el ratón."""
        got = self.layout3d.ray(x, y, self.width(), self.height()) if self.stage is not None and self.surface is not None else None
        return self.stage.hit(got[1], got[2], self.surface) if got else None

    def tattoo_at(self, a: dict | None) -> str:
        """El tatuaje de más arriba en ese sitio (dentro de su marco)."""
        for la in reversed(self.layers) if a else ():
            pa = la["patch"]
            for i in np.nonzero(pa.faces == a["tri"])[0]:
                x, y = np.asarray(a["bary"]) @ pa.at[i]
                if abs(x) <= pa.size[0] / 2 and abs(y) <= pa.size[1] / 2:
                    return la["id"]
        return ""

    def _handle_at(self, x: float, y: float) -> str:
        hs = self.knobs()
        far = [math.hypot(a - hs["center"][0], b - hs["center"][1]) for k, (a, b) in hs.items() if k not in ("center", "rot")] if "center" in hs else []
        near = min(FINGER if self._finger else NEAR, max(9.0, 0.45 * min(far, default=99.0)))    # en uno pequeño queda sitio en medio para moverlo
        best, far = "", near ** 2
        for k, (a, b) in hs.items():
            d = (a - x) ** 2 + (b - y) ** 2
            if k != "center" and d <= far:
                best, far = k, d
        return best

    def see(self) -> np.ndarray:
        """(2, 3): los px de pantalla que se mueve algo por cada mm en cada eje del mundo, a la distancia de lo que se mira."""
        cam = self.layout3d.cams[self.layout3d.main]
        k = self._rect(self.layout3d.main)[3] / 2 / max(cam.half, 1e-9)
        r, u, _b = cam.axes()
        return np.stack([r * k, -u * k])

    def joint_spots(self) -> tuple[np.ndarray, np.ndarray]:
        """(dónde está cada articulación, dónde se pinta y se agarra su punto). El que cae sobre el tatuaje se aparta a un lado, para
        que sus asas queden libres."""
        q, _s = self._screen(np.array([j["at"] for j in self.joints]))
        out, fr = q.copy(), self._frame3
        o = self._own if self._own and self._own["kind"] == "joint" else None
        if fr is None or self.current() is None or not fr["ok"].any():
            return q, out
        f, see = self._screen(fr["p"], fr["n"])
        knobs = [v for k, v in self.knobs().items() if k != "center"]
        busy = np.concatenate([f[fr["ok"] & (see > 0)], np.array(knobs).reshape(-1, 2)])
        if not len(busy):
            return q, out
        hull = cv2.convexHull(busy.astype(np.float32))
        turn = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        ring = np.stack([np.cos(turn), np.sin(turn)], 1)
        for i, j in enumerate(self.joints):
            if o is not None and o["j"]["name"] == j["name"]:                                # mientras se tira de él no salta de lado
                out[i] = q[i] + o["aside"]
                continue
            if cv2.pointPolygonTest(hull, (float(q[i, 0]), float(q[i, 1])), True) < -CLEAR:
                continue
            rest = np.delete(out, i, 0)
            for far in range(24, 900, 8):
                c = q[i] + ring * far
                ok = [CLEAR < x < self.width() - CLEAR and CLEAR < y < self.height() - CLEAR and cv2.pointPolygonTest(hull, (float(x), float(y)), True) < -CLEAR
                      and (not len(rest) or np.hypot(*(rest - (x, y)).T).min() > 2 * CLEAR) for x, y in c]
                if any(ok):
                    out[i] = c[int(np.argmax(ok))]
                    break
        return q, out

    def tape_spots(self) -> list[dict]:
        """Los puntos de los que se tira: en los brazos y las piernas, por fuera; en el torso, por los dos lados. Los que se pisan, solo uno."""
        if not self.tapes or self.surface is None:
            return []
        mid = self._screen(np.array([[0.0, self.surface.p[:, 1].mean(), 0.0]]))[0][0, 0]
        out: list[dict] = []
        for t in sorted(self.tapes, key=lambda t: t["key"] != self.tape):
            q, c = self._screen(t["p"])[0], self._screen(t["p"].mean(axis=0)[None])[0][0]
            for s in ((-1, 1) if t["both"] else (1 if c[0] >= mid else -1,)):
                x, y = q[int(np.argmax(q[:, 0] * s))]
                o = self._own
                if o and o["kind"] == "tape" and o["moved"] and (o["key"], o["side"]) == (t["key"], s):     # el punto va con el ratón; la piel llega detrás
                    x = self._mouse[0]
                if 8 < x < self.width() - 8 and self.top < y < self.height() - 8 and all(math.hypot(x - a["x"], y - a["y"]) > 24 for a in out):
                    out.append({"t": t, "side": s, "x": float(x), "y": float(y), "half": max(abs(float(x - c[0])), 4.0)})
        return out

    def _tape_at(self, x: float, y: float) -> dict | None:
        got = [(math.hypot(s["x"] - x, s["y"] - y), i, s) for i, s in enumerate(self.tape_spots())]
        d = min(got, default=None)
        return d[2] if d and d[0] <= (FINGER if self._finger else 14) else None

    def _joint_at(self, x: float, y: float) -> dict | None:
        if not self.joints:
            return None
        q = self.joint_spots()[1]
        d = np.hypot(q[:, 0] - x, q[:, 1] - y)
        i = int(np.argmin(d))
        return self.joints[i] if d[i] <= (FINGER if self._finger else 14) else None

    def event(self, e) -> bool:
        if e.type() in (QEvent.MouseButtonPress, QEvent.MouseMove):
            self._finger = e.device() is not None and e.device().type() == QInputDevice.DeviceType.TouchScreen
        return super().event(e)

    def _grab(self, _i: int, x: float, y: float) -> bool:
        if self.carry or self.stage is None:
            return False
        j = self._joint_at(x, y)
        if j is not None:
            self.joint = j["name"]
            q, shown = self.joint_spots()
            i = self.joints.index(j)
            self._own = {"kind": "joint", "j": j, "at": (x, y), "aside": shown[i] - q[i], "moved": False}
            self.bent.emit(j, None, False)
            self.update()
            return True
        s = self._tape_at(x, y)
        if s is not None:
            self.tape = s["t"]["key"]
            self._own = {"kind": "tape", **{k: s[k] for k in ("side", "half")}, "key": self.tape, "mm": s["t"]["mm"], "at": (x, y), "moved": False}
            self.update()
            return True
        k, hs = self._handle_at(x, y), self.knobs()
        la = self.current()
        if k:
            c = hs.get("center", (x, y))
            self._own = {"kind": "rot" if k == "rot" else "size", "c": c, "from": math.atan2(y - c[1], x - c[0]),
                         "far": max(8.0, math.hypot(x - c[0], y - c[1])), "w": la["size_mm"][0], "rot": la["rot"], "moved": False}
            return True
        pid = self.tattoo_at(self.under(x, y))
        if not pid:
            return False
        if pid != self.pick_id:
            self.chosen.emit(pid)
        la = self.current()
        if la is None or la["locked"]:
            return False                                     # con candado, arrastrar encima gira la vista
        c = self.knobs().get("center", (x, y))
        self._own = {"kind": "move", "off": (c[0] - x, c[1] - y), "at": (x, y), "moved": False}
        return True

    def mouseMoveEvent(self, e) -> None:
        self._mouse = (e.position().x(), e.position().y())
        o = self._own
        if (o or self._press) and not e.buttons():                                # se soltó sin que llegara el aviso: no sigue pegado al ratón
            b = Qt.LeftButton if o else self._press["button"]
            self.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, e.position(), e.globalPosition(), b, Qt.NoButton, Qt.NoModifier))
            o = self._own
        if o:
            if not o["moved"] and "at" in o and abs(self._mouse[0] - o["at"][0]) + abs(self._mouse[1] - o["at"][1]) < DRAG:
                return
            o["moved"] = True
            self._soon.start()
            if o["kind"] == "move" and not self._turn.isActive():
                self._turn.start()
            return
        super().mouseMoveEvent(e)
        if self.carry and not self._press:
            self._soon.start()
        elif not self._press:
            k = "joint" if self._joint_at(*self._mouse) else "tape" if self._tape_at(*self._mouse) else self._handle_at(*self._mouse)
            if k != self._hot:
                self._hot = k
                self.update()
            if k:
                self.setCursor(Qt.SizeHorCursor if k == "tape" else Qt.OpenHandCursor if k in ("rot", "joint") else Qt.SizeFDiagCursor if k in ("tl", "br") else Qt.SizeBDiagCursor)

    def _drag_now(self) -> None:
        o, (x, y) = self._own, self._mouse
        if self.carry:
            a = self.under(x, y)
            if a:
                self.moved.emit({"anchor": a}, False)
            return
        if not o or not o["moved"]:
            return
        if o["kind"] == "joint":
            self.bent.emit(o["j"], (x - o["at"][0], y - o["at"][1]), False)
            return
        if o["kind"] == "tape":
            self.tugged.emit(o["key"], TA.pulled(o["mm"], o["half"], (x - o["at"][0]) * o["side"]), False)
            return
        if o["kind"] == "move":
            a = self.under(x + o["off"][0], y + o["off"][1])
            if a:
                self.moved.emit({"anchor": a}, False)
            return
        c = o["c"]
        if o["kind"] == "size":
            k = math.hypot(x - c[0], y - c[1]) / o["far"]
            self.moved.emit({"w_mm": round(max(3.0, min(PL.MAX_SIDE, o["w"] * k)), 1)}, False)
        else:
            r = o["rot"] + math.degrees(math.atan2(y - c[1], x - c[0]) - o["from"])
            near = round(r / 45) * 45
            self.moved.emit({"rot": round(near if abs(r - near) < 2 else r, 1) % 360}, False)

    def _follow(self) -> None:
        """La piel se acaba bajo el ratón: la vista gira y el tatuaje la sigue."""
        o, fr = self._own, self._frame3
        if not o or o["kind"] != "move":
            self._turn.stop()
            return
        if not o["moved"] or fr is None or not fr["ok"][-1]:
            return
        q, see = self._screen(fr["p"][-1:], fr["n"][-1:])
        x, y = self._mouse[0] + o["off"][0], self._mouse[1] + o["off"][1]
        dx, dy = x - q[0, 0], y - q[0, 1]
        ln = math.hypot(dx, dy)
        cam = self.layout3d.cams[self.layout3d.main]
        side = fr["n"][-1] @ cam.axes().T                    # hacia dónde se va la piel, visto desde aquí
        if see[0] > SLOW or (ln < 3 and see[0] > 0.25):
            return
        k = 7.0 * min(1.0, (SLOW + 0.15 - see[0]) / SLOW)
        vx, vy = (side[0], -side[1]) if ln < 3 else (dx / ln, dy / ln)
        if vx * side[0] - vy * side[1] <= 0 and ln >= 3:     # se vuelve hacia dentro: no hay que girar
            return
        cam.orbit(-vx * k, -vy * k * 0.6)
        self.cameraChanged.emit(self.layout3d.main)
        self.update()
        self._soon.start()

    def mouseReleaseEvent(self, e) -> None:
        if self._own and e.button() == Qt.LeftButton:
            if self._own["moved"]:
                self._soon.stop()
                self._drag_now()
            o, self._own, self._press = self._own, None, None
            self._turn.stop()
            if o["kind"] == "joint":
                self.bent.emit(o["j"], None, True)
            elif o["kind"] == "tape":
                if o["moved"]:
                    self.tugged.emit(o["key"], 0.0, True)
                self.update()
            elif o["moved"]:
                self.moved.emit({}, True)
            return
        super().mouseReleaseEvent(e)

    def _click(self, x: float, y: float, _add: bool) -> None:
        if self.carry:
            a = self.under(x, y)
            if a:
                self.moved.emit({"anchor": a}, False)
                self.dropped.emit()
            return
        pid = self.tattoo_at(self.under(x, y))
        if pid != self.pick_id:
            self.chosen.emit(pid)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self._own = None
            self._turn.stop()
            self.cancelled.emit()
            return
        e.ignore()

    # ------------------------------------------------------------------ encima
    def paint_under(self, _p: QPainter) -> None:
        self.cube = False                    # lo pinta `paint_over`, con los nombres del cuerpo

    def _cube(self, p: QPainter) -> None:
        """El cubo común. En una persona, «Izquierda» es la suya."""
        self.cube, keep = True, OV.FACES
        if self.person:
            OV.FACES = {**keep, "right": (*keep["right"][:2], "Izquierda"), "left": (*keep["left"][:2], "Derecha")}
        try:
            OV._cube(p, self.layout3d.cams[self.layout3d.main], self.width(), self.height())
        finally:
            OV.FACES = keep

    def _font(self, p: QPainter, px: int, bold: bool = False) -> None:
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setBold(bold)
        p.setFont(f)

    def _pill(self, p: QPainter, x: float, y: float, text: str, line: str = T.EDGE_HOVER, ink: str = T.TEXT_STRONG) -> QRectF:
        r = QRectF(x, y, p.fontMetrics().horizontalAdvance(text) + 22, 28)
        p.setPen(QPen(QColor(line), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor(ink))
        p.drawText(r, Qt.AlignCenter, text)
        return r

    def paint_over(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        self._font(p, 12)
        self._was(p)
        self._marks(p)
        self._tapes(p)
        self._dots(p)
        self._cube(p)
        self._font(p, 12)
        if self.legend:
            self._scale(p)
        elif self.say and self.width() > 340:
            self._pill(p, 14, self.top, p.fontMetrics().elidedText(self.say, Qt.ElideRight, self.width() - 170))
        if self.stage is not None:
            y = self.height() - self.low
            r = self._pill(p, 14, y, "Simulación orientativa")
            if self.warn:
                self._pill(p, r.right() + 8, y, self.warn, T.WARN, T.WARN)

    def _marks(self, p: QPainter) -> None:
        fr, la = self._frame3, self.current()
        if fr is None or la is None:
            return
        q, see = self._screen(fr["p"], fr["n"])
        col = QColor(T.DANGER) if self.red else self.color
        p.setBrush(Qt.NoBrush)
        run = []
        pen = QPen(col, 2)
        if la["locked"]:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        for i in range(len(q) - 1):
            if fr["ok"][i] and see[i] > 0:
                run.append(QPointF(*q[i]))
            else:
                p.drawPolyline(QPolygonF(run))
                run = []
        p.drawPolyline(QPolygonF(run))
        hs = self.knobs()
        c = hs.pop("center", None)
        if "rot" in hs:
            m = q[EDGE // 2]
            p.drawLine(QPointF(*m), QPointF(*hs["rot"]))
        for k, (x, y) in hs.items():
            p.setBrush(QColor(T.WHITE))
            p.setPen(QPen(col, 4 if k == self._hot else 2.5))
            if k == "rot":
                p.drawEllipse(QPointF(x, y), 10, 10)
            else:
                p.drawRoundedRect(QRectF(x - 7, y - 7, 14, 14), 3, 3)
        if c and not la["locked"] and hs:
            on = [v for k, v in hs.items() if k != "rot"] or [c]
            x, y = max(v[0] for v in [*hs.values(), *on]) + 14, min(v[1] for v in on)
            a, b = la["patch"].size
            text = f"{a:.0f} × {b:.0f} mm · {la['rot'] if la['rot'] <= 180 else la['rot'] - 360:.0f}°"
            wide = p.fontMetrics().horizontalAdvance(text) + 22
            self._pill(p, min(x, self.width() - wide - 8), max(8.0, min(y, self.height() - 80)), text)

    def _was(self, p: QPainter) -> None:
        """El perfil del cuerpo de partida, en discontinua."""
        if self.before is None:
            return
        e = TA.outline(*self.before, self.layout3d.cams[self.layout3d.main].eye())
        q = self._screen(e.reshape(-1, 3))[0].reshape(-1, 2, 2)
        m = q.mean(axis=1)
        q = q[(np.floor((m[:, 0] + m[:, 1]) / 6) % 2 == 0) & (m > -20).all(1) & (m[:, 0] < self.width() + 20) & (m[:, 1] < self.height() + 20)]
        p.setPen(QPen(QColor(T.WARN), 1.5))
        p.drawLines([QLineF(*a, *b) for a, b in q.tolist()])

    def _tapes(self, p: QPainter) -> None:
        spots = self.tape_spots()
        eye = self.layout3d.cams[self.layout3d.main].eye()
        for t in {id(s["t"]): s["t"] for s in spots}.values():                               # la cinta, por delante
            c = t["p"].mean(axis=0)
            q, on = self._screen(t["p"])[0], np.sum((t["p"] - c) * (eye - c), axis=1) > 0
            p.setPen(QPen(self.color if t["key"] == self.tape else QColor(T.WHITE), 2))
            for i in range(len(q)):
                j = (i + 1) % len(q)
                if on[i] and on[j]:
                    p.drawLine(QPointF(*q[i]), QPointF(*q[j]))
        taken: list[QRectF] = []
        for s in spots:
            hot, x, y, d = s["t"]["key"] == self.tape, s["x"], s["y"], s["side"]
            p.setBrush(QColor(T.WHITE))
            tip = QPolygonF([QPointF(x + d * 14, y - 5), QPointF(x + d * 19, y), QPointF(x + d * 14, y + 5)])
            dark = QColor(Qt.black)
            dark.setAlpha(150)
            for pen in (QPen(dark, 5.5), QPen(self.color if hot else QColor(T.WHITE), 3)):   # con su borde: también se ven sobre el fondo claro
                p.setPen(pen)
                p.drawEllipse(QPointF(x, y), 8, 8)
                p.drawPolyline(tip)
            if s["t"]["both"] and d > 0:                                                     # su nombre, al otro lado
                continue
            wide = p.fontMetrics().horizontalAdvance(s["t"]["text"]) + 22
            r = QRectF(x + 26 if d > 0 else x - 26 - wide, y - 14, wide, 28)
            r.moveLeft(max(8.0, min(r.x(), self.width() - wide - 8)))
            while any(r.intersects(o) for o in taken):
                r.translate(0, 30)
            taken.append(r)
            self._pill(p, r.x(), r.y(), s["t"]["text"], self.color.name() if hot else T.EDGE_HOVER)

    def _dots(self, p: QPainter) -> None:
        if not self.joints:
            return
        q, shown = self.joint_spots()
        p.setPen(QPen(QColor(T.WHITE), 1.4, Qt.DashLine))
        p.drawPolyline(QPolygonF([QPointF(*v) for v in q]))
        p.setPen(QPen(QColor(T.WHITE), 1.6))
        for a, b in zip(q, shown):
            if np.abs(a - b).max() > 1:
                p.drawLine(QPointF(*a), QPointF(*b))
        taken: list[QRectF] = []
        for j, (x, y) in zip(self.joints, shown):
            on = j["name"] == self.joint
            fill = QColor(T.SURFACE)
            fill.setAlpha(150)
            p.setBrush(fill)
            p.setPen(QPen(self.color if on else QColor(T.WHITE), 2.6))
            p.drawEllipse(QPointF(x, y), 10, 10)
            text = f"{j['name']} · {j['deg']:.0f}°" if on else j["name"]
            r = QRectF(x + 18, y - 14, p.fontMetrics().horizontalAdvance(text) + 22, 28)
            while any(r.intersects(o) for o in taken):                                       # muñeca y dedos caen juntos: el nombre baja un poco
                r.translate(0, 30)
            taken.append(r)
            self._pill(p, r.x(), r.y(), text, self.color.name() if on else T.EDGE_HOVER)

    def _scale(self, p: QPainter) -> None:
        r = QRectF(14, self.top, 290, 50)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 6, 6)
        bar = QRectF(r.x() + 12, r.y() + 10, r.width() - 24, 8)
        g = QLinearGradient(bar.topLeft(), bar.topRight())
        top = S.RAMP[-1][0]
        for k, c in S.RAMP:
            g.setColorAt(k / top, QColor(c))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(bar, 4, 4)
        self._font(p, 11)
        p.setPen(QColor(T.TEXT_STRONG))
        line = QRectF(bar.x(), bar.bottom() + 3, bar.width(), 20)
        p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, "Bien")
        p.drawText(line, Qt.AlignHCenter | Qt.AlignVCenter, f"Un poco · {PL.NOTICE * 100:.0f} %")
        p.drawText(line, Qt.AlignRight | Qt.AlignVCenter, f"Mucho · {PL.STRONG * 100:.0f} %")
