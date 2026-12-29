"""La vista en sección y las piezas transparentes en el lienzo y en el panel (D-523). Las cuentas son de `forms.section`; el corte lo pinta `render3d.pbr`, el mismo
que el de RENDER. `Cutter` es la capa del lienzo: el plano, su flecha y sus dos aros, con ratón, dedo o lápiz. Mientras se arrastra solo cambia la vista; al
soltar es un paso de deshacer. `Act` es lo que hace el módulo, igual en la pieza y en el ensamblaje."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QSlider, QWidget

import settings_link as SL
import render_icons as RI
import theme as T
from forms import section as SEC
from render3d import exploded as EX
from render3d import gizmo as GZ
from render3d import scene as SC

tr = SL.tr
TOOL, SEE = "section", "see"
HATCH = (9, -9, 5.5, -5.5, 14, -14)          # px entre las rayas de la cara del corte; con menos, hacia el otro lado: dos piezas que se tocan nunca llevan el mismo
TURN = 5                                     # grados del imán al girar el plano
ASIDE = ("ref-", "ghost-", "ctx-", "previa")  # lo que acompaña a la pieza y nunca se corta


def _num(v: float) -> str:
    return GZ.show(v, "")


def hatches(sc: dict, wm: dict) -> dict:
    """El rayado de cada pieza, como en un plano: distinto del de las que tiene al lado."""
    boxes, out = {}, {}
    for n in sc["nodes"]:
        ps = [np.asarray(q["pos"], float) for q in sc["meshes"][n["mesh"]]["prims"] if len(q["pos"])] if n["mesh"] in sc["meshes"] else []
        if not ps:
            continue
        lo, hi = np.min([p.min(0) for p in ps], 0), np.max([p.max(0) for p in ps], 0)
        c = np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ np.asarray(wm[n["id"]], float).T
        lo, hi = c[:, :3].min(0) - 0.05, c[:, :3].max(0) + 0.05
        used, near = list(out.values()), [out[k] for k, (a, b) in boxes.items() if (a <= hi).all() and (lo <= b).all()]
        out[n["id"]] = min(HATCH, key=lambda h: (near.count(h), used.count(h), HATCH.index(h)))
        boxes[n["id"]] = (lo, hi)
    return out


class Cutter:
    def __init__(self, canvas):
        self.c, self.s, self.see = canvas, None, {}
        self.on = False                      # con la herramienta en la mano se ven las asas
        self.held, self.hov, self._key = None, "", None
        self._lines = (None, {})             # (qué piezas hay, el rayado de cada una): no cambia mientras se mueven
        self.done = None                     # done(sección): al soltar

    # ---------------------------------------------------------------- lo que se ve
    @property
    def away(self):
        return SEC.away(self.s)

    def use(self, s: dict | None, see: dict | None = None) -> None:
        self.s, self.see = s, see or {}
        self.c.update()

    def _of(self, node: str) -> str:
        return node.removeprefix(self.c.COPY) if self.c.COPY and node.startswith(self.c.COPY) else ""

    def whole(self, node: str) -> bool:
        return node.startswith(ASIDE) or bool(self.s) and self._of(node) in self.s["skip"]

    def dress(self) -> None:
        """Lleva el corte a la escena, justo antes de pintarla: sigue a las piezas aunque se estén moviendo."""
        from forms_canvas import UP
        sc, a = self.c.sc, self.away
        if sc is None:
            return
        see = {n["id"]: self.see[k] for n in sc["nodes"] if (k := self._of(str(n["id"]))) in self.see} if self.see else {}
        if see:
            sc["see"] = see
        else:
            sc.pop("see", None)
        if a is None:
            if self._key is not None:
                self._key = None
                for k in ("away", "full", "hatch", "rim"):
                    sc.pop(k, None)
            return
        w = np.append(UP @ a[:3], a[3])
        key = (id(sc), w.tobytes(), tuple(self.s["skip"]), tuple((n["id"], id(sc["meshes"].get(n["mesh"])), np.asarray(n["matrix"], float).tobytes()) for n in sc["nodes"]), tuple(sorted(self.c.r.hidden)))
        if key == self._key and "away" in sc:
            return
        self._key, wm, rims = key, SC.world_matrices(sc), []
        who = tuple((n["id"], n["mesh"]) for n in sc["nodes"])
        if self._lines[0] != who:
            self._lines = (who, hatches(sc, wm))
        k = self.c.devicePixelRatioF()
        sc["away"], sc["full"], sc["hatch"] = {}, True, {i: h * k for i, h in self._lines[1].items()}
        for n in sc["nodes"]:
            if n["mesh"] in sc["meshes"] and not self.whole(str(n["id"])):
                sc["away"][n["id"]] = w
                if n["id"] not in self.c.r.hidden:
                    rims.append(EX.rim(sc["meshes"][n["mesh"]]["prims"], wm[n["id"]], w))
        sc["rim"] = np.concatenate(rims) if rims else np.zeros((0, 2, 3))

    def kept(self, pts, copy: str = "") -> np.ndarray:
        """Qué puntos (en los ejes de la pieza o del ensamblaje) no ha quitado el corte."""
        return SEC.kept(None if self.s and copy in self.s["skip"] else self.away, pts)

    # ---------------------------------------------------------------- las asas
    def _axes(self) -> np.ndarray:
        n = SEC.out(self.s)
        up = np.array([0.0, 0, 1]) if abs(n[2]) < 0.9 else np.array([1.0, 0, 0])
        u = np.cross(up, n)
        u /= np.linalg.norm(u)
        return np.column_stack([u, np.cross(n, u), n])

    def _handles(self, cam, w, h) -> list[dict]:
        from forms_canvas import UP
        at, ax = UP @ SEC.grip(self.s), UP @ self._axes()
        rings = [{**g, "id": "t" + g["id"]} for g in GZ.handles(cam, w, h, at, ax, "rotate") if g["id"] in "xy"]
        return rings + [{**g, "id": "at"} for g in GZ.handles(cam, w, h, at, ax, "move") if g["id"] == "z"]

    def _hit(self, x, y) -> str:
        lay, c = self.c.layout3d, self.c
        i = lay.at(x, y, c.width(), c.height())
        if not (self.on and self.s and self.s["on"]) or i is None:
            return ""
        a, b, w, h = c._rect(i)
        hs = self._handles(lay.cams[i], w, h)
        return GZ.hit([g for g in hs if g["id"] == "at"], x - a, y - b) or GZ.hit(hs, x - a, y - b) or ""

    def look(self, x, y) -> bool:
        hov = self._hit(x, y)
        if hov != self.hov:
            self.hov = hov
            self.c.setCursor(Qt.SizeAllCursor if hov else Qt.ArrowCursor)
            self.c.update()
        return bool(hov)

    def _value(self, x, y, how: str, s: dict, ax: np.ndarray):
        """Lo que marca el cursor: mm a lo largo de la flecha, o radianes en el aro."""
        ray = self.c._part_ray(x, y)
        if ray is None:
            return None
        o, d = np.array(ray[0]), np.array(ray[1]) / np.linalg.norm(ray[1])
        p = SEC.grip(s)
        if how == "at":
            n = np.array(s["axis"])
            k = 1 - (n @ d) ** 2
            return None if k < 1e-3 else float(((o - p) @ n - ((o - p) @ d) * (n @ d)) / k)
        k = "xy".index(how[1])
        a = ax[:, k]
        if abs(a @ d) < 0.12:                                 # el aro, de canto: manda lo que se mueve el cursor
            return (x - y) * 0.01
        q = o + d * ((p - o) @ a / (d @ a)) - p
        return math.atan2(q @ ax[:, (k + 2) % 3], q @ ax[:, (k + 1) % 3])

    def press(self, x, y) -> bool:
        how = self._hit(x, y)
        if not how:
            return False
        ax = self._axes()
        self.held = {"how": how, "s": self.s, "ax": ax, "v": self._value(x, y, how, self.s, ax), "moved": False}
        return True

    def move(self, x, y, free: bool) -> None:
        H = self.held
        v = self._value(x, y, H["how"], H["s"], H["ax"]) if H else None
        if v is None or H["v"] is None:
            return
        H["moved"], d = True, v - H["v"]
        if H["how"] == "at":
            at = H["s"]["at"] + d
            if not free:
                from forms_canvas import fine_step
                i = self.c.layout3d.active
                step = fine_step(self.c._scale(i, SEC.grip(H["s"])))
                at = round(at / step) * step
            self.s = SEC.moved(H["s"], at)
        else:
            d = math.degrees(math.remainder(d, 2 * math.pi))
            d = d if free else round(d / TURN) * TURN
            self.s = SEC.turned(H["s"], H["ax"][:, "xy".index(H["how"][1])], math.radians(d)) if d else H["s"]
            H["deg"] = d
        self.c.update()

    def release(self) -> None:
        H, self.held = self.held, None
        if H and H["moved"] and self.done:
            self.done(self.s)
        self.c.update()

    def cancel(self) -> bool:
        if not self.held:
            return False
        self.s, self.held = self.held["s"], None
        self.c._press = None
        self.c.update()
        return True

    # ---------------------------------------------------------------- pintar
    def paint(self, p, cam, w, h) -> None:
        from forms_canvas import MARK as ACCENT, UP
        if not (self.on and self.s and self.s["on"]):
            return
        box = self.c.bbox()
        size = float(np.linalg.norm(np.array(box[1]) - box[0])) * 0.42
        ax, g = self._axes(), SEC.grip(self.s)
        q, ok = GZ.project(cam, w, h, [UP @ (g + ax[:, 0] * a * size + ax[:, 1] * b * size) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        if ok.all():
            path = QPainterPath(QPointF(*q[0]))
            for v in q[1:]:
                path.lineTo(QPointF(*v))
            path.closeSubpath()
            edge, fill = QColor(ACCENT), QColor(ACCENT)
            edge.setAlpha(150)
            fill.setAlpha(16)
            p.setPen(QPen(edge, 1.2, Qt.DashLine))
            p.setBrush(fill)
            p.drawPath(path)
        now = self.held["how"] if self.held else self.hov
        tip = None
        for o in self._handles(cam, w, h):
            if self.held and o["id"] != now:
                continue
            color = QColor(RI.STRONG if o["id"] == now else ACCENT)
            p.setPen(QPen(color, 3.4 if o["id"] == now else 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            pts = o["pts"]
            if o["kind"] == "ring":
                for a, b, f, f2 in zip(pts, pts[1:], o["front"], o["front"][1:]):
                    if f and f2:
                        p.drawLine(QPointF(*a), QPointF(*b))
                continue
            a, tip = pts
            p.drawLine(QPointF(*a), QPointF(*tip))
            d = (tip - a) / max(np.linalg.norm(tip - a), 1e-9)
            side = np.array([-d[1], d[0]])
            head = QPainterPath(QPointF(*(tip + d * 9)))
            head.lineTo(QPointF(*(tip + side * 6 - d * 4)))
            head.lineTo(QPointF(*(tip - side * 6 - d * 4)))
            head.closeSubpath()
            p.setBrush(color)
            p.drawPath(head)
        if self.held:
            import forms_grip as GP
            at, _ok = GZ.project(cam, w, h, UP @ g)
            deg = self.held.get("deg")
            GP.label(p, w, h, tip if tip is not None else at[0], f"{_num(deg)}°" if deg is not None else GZ.show(self.s["at"]), ACCENT, "", "")


# ------------------------------------------------------------------------------------------------- lo que hace el módulo
class Act:
    """`v` = la ventana de la pieza o la del ensamblaje: `v.v` el lienzo, `v.look_doc` su documento y `v.look(nombre, documento)` un paso."""

    def __init__(self, v):
        self.v = v

    @property
    def s(self) -> dict | None:
        return self.v.look_doc.get("section")

    def put(self, s: dict | None, name: str = "Mover el corte") -> None:
        self.v.look(name, SEC.with_section(self.v.look_doc, s))

    def box(self):
        return self.v.solid_box()

    def plane(self, k: str) -> None:
        box = self.box()
        if box is None:
            return self.v.ui.say("Todavía no hay nada que cortar")
        self.put(SEC.by_plane(k, box, self.s), "Vista en sección")

    def face(self) -> None:
        f = self.v.section_face()
        if f is None:
            return self.v.ui.say("Toca antes una cara plana: el corte pasará por ella")
        self.put(SEC.by_face(*f, self.s), "Vista en sección")

    def at(self, text: str) -> None:
        v = GZ.number(text)
        if v is None:
            self.v.ui.say("Escribe una medida en mm, por ejemplo 12,5")
        elif self.s:
            self.put(SEC.moved(self.s, v))

    def flip(self) -> None:
        if self.s:
            self.put({**self.s, "flip": not self.s["flip"]}, "Invertir el corte")

    def switch(self, on: bool) -> None:
        if self.s:
            self.put({**self.s, "on": on}, "Vista en sección" if on else "Quitar el corte")

    def skip(self, cid: str, whole: bool) -> None:
        if self.s:
            self.put({**self.s, "skip": [k for k in self.s["skip"] if k != cid] + ([cid] if whole else [])}, "Dejar entera" if whole else "Cortarla también")

    def see(self, ids, much: float, name: str = "Transparencia") -> None:
        d = {k: x for k, x in (self.v.look_doc.get("see") or {}).items() if k not in ids}
        d.update({k: much for k in ids if much < 1})
        new = {k: x for k, x in self.v.look_doc.items() if k != "see"}
        d = SEC.clean_see(d)
        self.v.look(name if much < 1 else "Opaca", {**new, "see": d} if d else new)


class LookMixin:
    """Lo mismo en `FormsView` y en `AssemblyView`."""

    @property
    def cut(self) -> Act:
        return Act(self)

    def section_on(self) -> None:
        """Al coger la herramienta: si no hay corte, uno por la mitad; si estaba quitado, vuelve."""
        a = self.cut
        if a.s is None:
            if a.box() is not None:
                a.plane("xz")
        elif not a.s["on"]:
            a.switch(True)

    def show_look(self) -> None:
        d, c = self.look_doc, self.v.cutter
        c.on, c.done = self.tool == TOOL, lambda s: self.cut.put(s)
        c.use(d.get("section"), d.get("see"))


# ------------------------------------------------------------------------------------------------- los paneles
def _row(ui, *ws) -> None:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    for x in ws:
        if x is None:
            h.addStretch(1)
        else:
            h.addWidget(*x) if isinstance(x, tuple) else h.addWidget(x)
    ui.p_lay.addWidget(w)


def fill(ui) -> None:
    from forms_panels import button, label, put
    v, a = ui.v, ui.v.cut
    s = a.s
    ui.cut_ui = {}
    if a.box() is None:
        ui.p_lay.addWidget(label("Todavía no hay nada que cortar."))
        return
    on = QCheckBox(tr("Ver el corte"))
    put(on, bool(s and s["on"]))
    on.toggled.connect(lambda x: a.switch(x) if a.s else a.plane("xz"))
    ui.cut_ui["on"] = on
    _row(ui, on, None)
    ui.p_lay.addWidget(label("POR DÓNDE", "fmLbl"))
    bs = []
    for k in SEC.PLANES:
        b = ui.cut_ui[k] = button(SEC.NAMES[k], lambda k=k: a.plane(k), "El corte, por la mitad de lo que hay")
        b.setCheckable(True)
        put(b, bool(s) and s["plane"] == k)
        bs.append((b, 1))
    _row(ui, *bs)
    b = ui.cut_ui["face"] = button("Por la cara elegida", a.face, "Toca una cara plana y el corte pasa por ella")
    _row(ui, (b, 1))
    if not s:
        return
    e = ui.cut_ui["at"] = QLineEdit(_num(s["at"]))
    e.setAccessibleName(tr("Dónde corta, en mm"))
    e.returnPressed.connect(lambda: a.at(e.text()))
    fl = ui.cut_ui["flip"] = button("Invertir", a.flip, "Quita el otro lado")
    _row(ui, label("A", "fmBody", False), (e, 1), label("mm", "fmBody", False), fl)
    if s["plane"] in ("free", "face"):
        ui.p_lay.addWidget(label("La medida va a lo largo de la flecha, desde el cero de la pieza."))
    ui.p_lay.addWidget(label("Tira de la flecha para mover el corte y de los aros para girarlo. Con Ctrl, sin imán. Solo cambia lo que ves: ni la pieza ni lo que exportas."))
    if v.look_doc.get("copies") is not None and hasattr(v, "names"):
        ui.p_lay.addWidget(label("SE QUEDAN ENTERAS", "fmLbl"))
        ui.p_lay.addWidget(label("Ejes, tornillos… lo que marques no se corta."))
        for cid, name in v.names.items():
            c = QCheckBox(name)
            put(c, cid in s["skip"])
            c.toggled.connect(lambda x, i=cid: a.skip(i, x))
            ui.cut_ui["skip", cid] = c
            ui.p_lay.addWidget(c)


def fill_see(ui) -> None:
    from forms_panels import button, label
    v, a = ui.v, ui.v.cut
    see, ids = v.look_doc.get("see") or {}, list(v.sel)
    ui.see_ui = {}
    if not ids:
        ui.p_lay.addWidget(label("Toca una pieza para hacerla transparente. Con Ctrl, varias a la vez."))
    else:
        name = f"«{v.names[ids[0]]}»" if len(ids) == 1 else tr("{} piezas").format(len(ids))
        t = label("", "fmBody")
        t.setText(name)
        ui.p_lay.addWidget(t)
        now = min(see.get(k, 1.0) for k in ids)
        sl = ui.see_ui["slider"] = QSlider(Qt.Horizontal)
        sl.setRange(round(SEC.LEAST * 100), 100)
        sl.setValue(round(now * 100))
        sl.setAccessibleName(tr("Cuánto tapa la pieza"))
        n = label("", "fmBody", False)
        n.setText(f"{sl.value()} %")

        def look(x):
            n.setText(f"{x} %")
            c = v.v.cutter
            c.use(c.s, {**{k: y for k, y in see.items() if k not in ids}, **({k: x / 100 for k in ids} if x < 100 else {})})
        sl.valueChanged.connect(look)

        def done():
            a.see(ids, sl.value() / 100)
        sl.sliderReleased.connect(done)
        sl.actionTriggered.connect(lambda _k: None if sl.isSliderDown() else _later(sl, done))
        _row(ui, (sl, 1), n)
        op = ui.see_ui["opaque"] = button("Opaca", lambda: a.see(ids, 1.0), "Vuelve a taparlo todo")
        op.setEnabled(now < 1)
        half = ui.see_ui["half"] = button("Transparente", lambda: a.see(ids, 0.3), "Deja ver lo que hay detrás")
        _row(ui, (half, 1), (op, 1))
    names = v.names
    left = [k for k in see if k in names]
    if left:
        ui.p_lay.addWidget(label("TRANSPARENTES", "fmLbl"))
        for k in left:
            t = button(f"{names[k]} · {round(see[k] * 100)} %", lambda i=k: v.select([i]), "Elegirla", name="faLink")
            x = button("Opaca", lambda i=k: a.see([i], 1.0), "", name="faLink")
            ui.see_ui["back", k] = x
            _row(ui, (t, 1), x)
        if len(left) > 1:
            ui.see_ui["all"] = button("Todas opacas", lambda: a.see(list(see), 1.0))
            _row(ui, (ui.see_ui["all"], 1))
        ui.p_lay.addWidget(label("Al tocar una transparente se elige lo de detrás. Para elegirla a ella, aquí."))


def _later(w, fn) -> None:
    """Con las flechas del teclado o un clic en la guía no hay «soltar»: se apunta al volver."""
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, w, fn)
