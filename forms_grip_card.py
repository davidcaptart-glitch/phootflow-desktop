"""Tirar de una operación ya hecha, en el lienzo (D-507): el asa de lo elegido (`forms.grips`), con la medida al lado mientras se tira. Mientras tanto se prueba de
verdad en el motor, en su hilo y siempre con lo último; si no cabe, se queda en lo último que cabía y dice por qué. Al soltar, un solo paso de deshacer.

Se ve con «Elegir» en la mano y una operación elegida en el árbol, o una cara suya en la pieza. `GripMixin` es de la ventana; `Grips`, la capa del lienzo.
"""
from __future__ import annotations

import math
import threading

import numpy as np
from PySide6.QtCore import QTimer, Qt

import forms_grip as GP
import settings_link as SL
import theme as T
from forms import doc as D
from forms import grips as GR
from forms import weld as WE
from forms import params as PA
from textos import claro

tr = SL.tr


class Grips:
    """Las asas de una operación encima del lienzo."""

    def __init__(self, canvas, view, fid: str, items: list):
        self.c, self.v, self.fid, self.items = canvas, view, fid, items
        self.hov, self.typed = -1, ""
        self.held: dict | None = None

    # --- sitios
    def _px(self, i: int, p):
        from forms_canvas import GZ, UP
        _a, _b, w, h = self.c._rect(i)
        q, ok = GZ.project(self.c.layout3d.cams[i], w, h, UP @ np.asarray(p, float))
        return q[0] if ok[0] else None

    def hit(self, x, y) -> int:
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None or self.c.work != "select":
            return -1
        a, b, _w, _h = self.c._rect(i)
        best, most = -1, GP.REACH
        for k, g in enumerate(self.items):
            q = self._px(i, g.at)
            d = float(np.hypot(q[0] + a - x, q[1] + b - y)) if q is not None else most
            if d < most:
                best, most = k, d
        return best

    def _ray(self, i: int, x, y):
        from forms_canvas import TO
        a, b, w, h = self.c._rect(i)
        o, u = self.c.layout3d.cams[i].ray(x - a, y - b, w, h)
        return TO @ o, TO @ u

    # --- ratón
    def look(self, x, y) -> bool:
        k = self.hit(x, y)
        if k != self.hov:
            self.hov = k
            self.c.setCursor(Qt.OpenHandCursor if k >= 0 else Qt.ArrowCursor)
            self.c.update()
        return k >= 0

    def press(self, x, y) -> bool:
        if self.held:
            self.drop()
        k = self.hit(x, y)
        if k < 0 or self.v.busy:
            return False
        i, g = self.c.layout3d.at(x, y, self.c.width(), self.c.height()), self.items[k]
        if not g.grab(self._ray(i, x, y)):
            self.c.said.emit("Desde esta vista no se ve hacia dónde tira: gírala un poco")
            return True
        v = g.drag.last if g.kind == "spot" else g.value
        self.held = {"g": g, "pane": i, "xy": (x, y), "moved": False, "ask": v, "good": v, "bad": None, "why": "", "free": False, "done": False, "testing": False, "raw": None,
                     "stop": threading.Event()}
        self.c.update()
        return True

    def move(self, x, y, free: bool) -> None:
        H = self.held
        if H is None or H["done"] or self.typed or not H["moved"] and abs(x - H["xy"][0]) + abs(y - H["xy"][1]) < 5:
            return
        H["moved"], H["free"] = True, free or not self.c.magnet
        v = H["g"].value_at(self._ray(H["pane"], x, y), 0.0 if H["free"] else None)
        if v is None:
            return
        H["ask"] = v
        self.v.grip_try()
        self.c._tell()
        self.c.update()

    def release(self) -> None:
        H = self.held
        if H is None or self.typed:                            # se está escribiendo: Intro la pone y Esc lo deja
            return
        if not H["moved"]:                                     # un clic sin tirar: elige lo que hay debajo, como siempre
            self.held = None
            self.c.update()
            self.c._click(*H["xy"], False)
            return
        H["done"] = True
        self.v.grip_try()

    def drop(self) -> None:
        """Suelta sin cambiar nada."""
        H, self.held, self.typed = self.held, None, ""
        if H:
            H["stop"].set()
            self.c.trial_body(None)
            self.c._tell()
            self.c.update()

    def blocked(self, v) -> bool:
        """¿Está más allá de lo que se sabe que no cabe?"""
        H = self.held
        if H["bad"] is None:
            return False
        if H["g"].kind == "spot":
            return GR.same(v, H["bad"])
        return (v - H["good"]) * (H["bad"] - H["good"]) > 0 and abs(v - H["good"]) >= abs(H["bad"] - H["good"]) - 1e-9

    def stuck(self) -> str:
        """Por qué se ha quedado antes de lo pedido, o «»."""
        return self.held["why"] if self.blocked(self.held["ask"]) else ""

    # --- teclado y medida
    def key(self, e) -> bool:
        t, k, H = e.text(), e.key(), self.held
        if H is None or H["done"]:
            return False
        if k == Qt.Key_Escape:
            self.drop()
            return True
        if H["g"].kind == "spot":
            return False
        if k in (Qt.Key_Return, Qt.Key_Enter) and self.typed:
            try:
                raw = self.v.read(self.typed)
                v = float(PA.number(raw, self.v._vals()))
                if H["g"].unit in GR.WHOLE and v != round(v):
                    raise ValueError("Tiene que ser un número entero")
                if not v > 0 and H["g"].least > -math.inf:     # una separación sí puede ser cero o ir hacia dentro
                    raise ValueError("La medida tiene que ser mayor que cero")
            except (ValueError, PA.ParamError) as err:
                self.c.said.emit(claro(err))
                return True
            self.typed = ""
            H.update(ask=v, raw=raw, moved=True, done=True, bad=None)
            self.v.grip_try()
        elif k == Qt.Key_Backspace and self.typed:
            self.typed = self.typed[:-1]
        elif t and t in "0123456789,." or t == "-" and not self.typed and H["g"].least == -math.inf:
            self.typed += t
        else:
            return False
        self.c._tell()
        self.c.update()
        return True

    def measure(self) -> tuple[str, str]:
        H = self.held
        if H is None or not H["moved"] and not self.typed:
            return "", ""
        return "Medida", self.typed + "▏" if self.typed else self._now()

    def _now(self) -> str:
        """Lo que se lee junto al asa: la medida o, en un punto, su sitio."""
        H = self.held
        v = H["good"] if self.blocked(H["ask"]) else H["ask"]
        if H["g"].kind == "spot":
            from forms_canvas import GZ
            p = next(e["p"] for e in v.sk["entities"] if e["id"] == H["g"].key)
            return f"{GZ.show(p[0], '')} · {GZ.show(p[1])}"
        return H["g"].text(v)

    # --- pintar
    def _dirs(self, i: int, g, at):
        if g.kind in ("turn", "share"):
            return "turn"
        ways = [g.dir] if g.kind == "line" else [np.array(g.frame["x"], float), np.array(g.frame["y"], float)]
        p, out = self._px(i, at), []
        for d in ways:
            q = self._px(i, at + d * 1e-2)
            if p is not None and q is not None:
                out.append(tuple(q - p))
        return out

    def top(self, p, cam, w, h) -> None:
        from forms_canvas import MARK as ACCENT
        if self.c.work != "select":
            return
        i = next((k for k, c in enumerate(self.c.layout3d.cams) if c is cam), 0)
        H = self.held
        for k, g in enumerate(self.items):
            if H and H["g"] is not g:
                continue
            if H is None:
                q = self._px(i, g.at)
                if q is not None:
                    GP.paint(p, q, ACCENT, "over" if k == self.hov else "", self._dirs(i, g, g.at))
                continue
            stuck = self.blocked(H["ask"])
            at = g.at_value(H["good"] if stuck else H["ask"])
            q = self._px(i, at)
            if q is None:
                continue
            GP.paint(p, q, ACCENT, "held", self._dirs(i, g, at), stuck)
            if H["moved"] or self.typed:
                step = "" if H["free"] or g.unit in GR.WHOLE else tr("Imán:") + " " + (g.text(g.step).replace(g.pre, "") if g.kind != "spot" else "1 mm")
                GP.label(p, w, h, q, self.typed + "▏" if self.typed else self._now(), ACCENT, step, H["why"] if stuck else "")

    def before(self, p, cam, w, h) -> None:
        """La forma de antes, a trazos, mientras se tira."""
        if self.held and self.held["moved"]:
            self.c.still(p, cam, w, h, ("asa", self.c.shown), lambda q: GP.before(self.c, q, cam, w, h))


class JoinGrips(Grips):
    """La misma asa en un ensamblaje: la forma de después la enseña el propio lienzo, a trazos."""

    def before(self, p, cam, w, h) -> None:
        pass


class JoinMixin:
    """Lo que hace la ventana de un ensamblaje con el asa de la unión elegida: la separación entre dos caras."""
    _grip_busy = False

    def _vals(self) -> dict:
        try:
            return PA.resolve(self.doc["params"])
        except PA.ParamError:
            return {}

    def show_grips(self) -> None:
        old = self.v.grips
        if old and old.held and not old.held["done"]:
            return
        items = []
        if self.joint and self.tab == "unir" and self.tool == "select":
            try:
                items = self._join_grip(next(j for j in self.doc["joints"] if j["id"] == self.joint))
            except (StopIteration, ValueError, KeyError):
                pass
        self.v.grips = JoinGrips(self.v, self, self.joint, items) if items else None

    def _join_grip(self, j: dict) -> list:
        still = [bool(next(c for c in self.doc["copies"] if c["id"] == j[k]["copy"]).get("fixed")) for k in "ab"]
        if j["type"] != "faces" or all(still) or j["id"] in self.got["report"].failed:
            return []
        place = {}
        for k in "ab":
            n, it = self._face_of(j[k]), self.v.items.get(j[k]["copy"])
            if n is None:
                return []
            f, m = it["shown"].faces[n], np.array(it["m"], float).reshape(-1, 4)
            place[k] = m[:3, :3] @ np.array(f["frame"]["o"], float) + m[:3, 3], m[:3, :3] @ np.array(f["frame"]["n"], float)
        side = "a" if still[1] else "b"                        # tira de la que no está quieta
        way = place["a"][1] * (-1 if side == "a" else 1)
        return GR.of_joint(j, place[side][0], way, float(PA.number(j["distance"], self._vals())))

    def grip_try(self) -> None:
        """Prueba lo último que se ha pedido en otro ensamblaje igual. Si las otras uniones no lo dejan, se queda en lo último que cabía."""
        L = self.v.grips
        H = L.held if L else None
        if H is None or self._grip_busy:
            return
        v, g, raw = H["ask"], H["g"], H["raw"]
        if L.blocked(v) or GR.same(v, H["good"]):
            return self._grip_end(L) if H["done"] else None
        if self.busy:
            QTimer.singleShot(60, self, self.grip_try)
            return
        self._grip_busy, had = True, set(self.got["report"].failed)

        def go():
            t = self.a.trial()
            t.change(g.name, lambda d: g.write(d, v if raw is None else raw), H["stop"])
            return t.doc, t.report

        def end(got, err):
            self._grip_busy = False
            if self.v.grips is not L or L.held is not H:       # se ha dejado, o es otra
                if self.v.grips and self.v.grips.held:
                    self.grip_try()
                return
            bad = str(err) if err is not None else next((t for k, t in got[1].failed.items() if k not in had), "")
            if bad:
                H["bad"], H["why"] = v, claro(bad)
            else:
                H["good"], at = v, {c["id"]: c["m"] for c in self.doc["copies"]}
                self.v.ghost = {"poses": {c["id"]: c["m"] for c in got[0]["copies"] if not np.allclose(c["m"], at[c["id"]], atol=1e-6)}, "text": ""}
            self.v._tell()
            self.v.update()
            self.grip_try()
        self.bg.run(go, end)

    def _grip_end(self, L) -> None:
        stuck = L.stuck()
        H, L.held = L.held, None
        g, v, raw = H["g"], H["good"], H["raw"] if not stuck else None
        if stuck:
            self.ui.say(stuck)
        self.v.trial_body(None)
        self.v._tell()
        if abs(v - g.value) < 1e-9:
            self.show_grips()
            return
        self.do("Cambiar la unión", lambda a: a.change("Cambiar la unión", lambda d: g.write(d, v if raw is None else raw)))


class GripMixin:
    """Lo que hace la ventana de FORMS con las asas."""

    def grip_op(self) -> str:
        """De qué operación se tira ahora: la elegida en el árbol, o la de la cara elegida en la pieza."""
        if self.tool != "select" or self.skt or self.asm or self.why or not self.s.shown or self.group or len(self.picked) > 1:
            return ""
        if self.sel:
            return self.sel
        faces = self.v.chosen_faces()
        if len(faces) != 1 or self.v.edges:
            return ""
        ids = [f["id"] for f in self.part["features"]]
        mine = {n.split("/", 1)[0] for n in faces[0].get("names") or []} & set(ids)
        return max(mine, key=ids.index) if mine else ""

    def show_grips(self) -> None:
        """Las asas de lo elegido, o ninguna."""
        old = self.v.grips
        if self.tool == "stretch":                             # ahí manda la forma que se estira (`forms_free_card`)
            return self.show_free()
        if old and old.held and not old.held["done"] and self.tool == "select":
            return
        fid = self.grip_op()
        w = self.ui.weld
        if w and w.on and self.tool == "select" and not self.asm and not self.s.stale and len(w.sel) == 1:
            try:
                items = GR.of_line(self.part, line := next(iter(w.sel)), next((m["id"] for m in self.part["weld"]["members"] if m["line"] == line), ""), self.s.doc["params"])
            except (ValueError, KeyError, StopIteration):
                items = []
            self.v.grips = Grips(self.v, self, "", items) if items else None
            self.v.update()
            return
        items = GR.of(self.part, fid, self.v.shown, (self.s.result or {}).get("frames"), self.s.doc["params"]) if fid and not self.s.stale else []
        self.v.grips = Grips(self.v, self, fid, items) if items else None
        self.v.update()

    # --- probar
    _grip_busy = False

    def grip_try(self) -> None:
        """Prueba lo último que se ha pedido; entre lo que cabe y lo que no, busca el límite. Al soltar, lo deja puesto."""
        L = self.v.grips
        H = L.held if L else None
        if H is None or self._grip_busy:
            return
        if self.busy:
            QTimer.singleShot(60, self, self.grip_try)
            return
        v, g = H["ask"], H["g"]
        if L.blocked(v):
            step = 0.0 if g.kind == "spot" or H["raw"] is not None else max(g.step, 1.0) if g.unit in GR.WHOLE else g.step if not H["free"] else abs(H["bad"] - H["good"]) / 2 \
                if abs(H["bad"] - H["good"]) > 0.05 else 0.0
            mid = (H["good"] + H["bad"]) / 2
            if step and not H["free"]:
                mid = round(mid / step) * step
            if step and min(H["good"], H["bad"]) + 1e-9 < mid < max(H["good"], H["bad"]) - 1e-9:
                v = mid
            else:
                return self._grip_end(L) if H["done"] else None
        elif GR.same(v, H["good"]):
            return self._grip_end(L) if H["done"] else None
        self._grip_busy = True
        raw, seen, had = H["raw"], {}, {f["feature"] for f in self.s.failed}

        def go():
            def fn(p):
                out = GR.put(p, g, v, raw)
                if g.write:                                    # una pieza soldada: sus líneas van con la prueba
                    pts = WE.xyz(p["weld"], D.values(p, self.s.doc["params"]))
                    seen.update({x["id"]: (pts[x["a"]], pts[x["b"]]) for x in p["weld"]["lines"]})
                return out
            return self.s.trial(fn, H["stop"])

        def end(r, err):
            self._grip_busy = False
            if self.closed or self.v.grips is not L or L.held is not H:      # se ha dejado, o es otra
                if self.v.grips and self.v.grips.held:
                    self.grip_try()
                return
            bad = str(err) if err is not None else next((f["message"] for f in r["failed"] if f["feature"] == g.fid or g.write and f["feature"] not in had), "")
            if bad:
                H["bad"], H["why"] = v, claro(bad)
            else:
                H["good"] = v
                if H["bad"] is not None and g.kind != "spot" and not min(H["bad"], v) < max(H["bad"], v):
                    H["bad"] = None
                self.v.trial_body(r, seen)
            self.v._tell()
            self.v.update()
            self.grip_try()
        self.bg.run(go, end)

    def _grip_end(self, L) -> None:
        """Se ha soltado y ya se sabe hasta dónde cabe."""
        stuck = L.stuck()
        H, L.held = L.held, None
        g, v = H["g"], H["good"]
        if stuck:
            self.ui.say(stuck)
        first = g.drag.full if g.kind == "spot" else g.value
        if v.sk == first if g.kind == "spot" else abs(v - first) < 1e-9:
            self.v.trial_body(None)
            self.show_grips()
            self.v._tell()
            return
        had = {f["feature"] for f in self.s.failed}

        def told():
            bad = next((f for f in self.s.failed if f["feature"] not in had), None)
            if bad:                                            # algo se apoyaba en lo que ha cambiado
                self.ui.say(f"{self.op_name(bad['feature'])}: {bad['message']}")
        raw = H["raw"] if not stuck else None
        self.change(g.name, lambda p: GR.put(p, g, v, raw) and None, then=told, typed=True)
