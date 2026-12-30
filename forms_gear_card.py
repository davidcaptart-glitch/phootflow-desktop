"""Los engranajes en la ventana de FORMS: una pareja que engrana (o una rueda sola), con la distancia entre ejes a la vista y dibujada sobre la pieza.
Las cuentas las hace `forms.gear_pair` sobre `forms.gears`; el sólido, `forms.occt_gear`."""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import gear_pair as GP
from forms import gears as GE
from forms import params as PA
from textos import claro

tr = SL.tr
TOOL = "gear"
TITLE = "Engranajes"
TIPS = {"spur": "Dos ruedas con los ejes paralelos", "rack": "Una rueda que mueve una barra recta", "worm": "Un tornillo que mueve una rueda: reduce mucho",
        "bevel": "Dos ruedas con los ejes a 90°"}


def name_of(f: dict) -> str:
    return GE.NAMES[f.get("gear", "spur")]


def _flat(s: dict) -> list[tuple]:
    """El contorno en puntos, girado como quedará."""
    o, x, _n = s["pose"]
    return [(o[0] + p[0] * x[0] - p[1] * x[1], o[1] + p[0] * x[1] + p[1] * x[0]) for e in s["outline"] for p in e["p"][:-1]]


@T.picture
def _look(kind: str, w: int = 132, h: int = 66) -> QPixmap:
    """El dibujo de cada pareja: la primera en gris y la segunda en verde."""
    from forms_canvas import MARK as ACCENT
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    grey, green, dark = QColor(T.TEXT_SOFT), QColor(ACCENT), QColor(T.SURFACE_3)
    if kind in ("spur", "rack"):
        two = GP.look({**GP.fresh(kind), "z1": 12, "z2": 18 if kind == "spur" else 9, "dir": 0.0 if kind == "spur" else -90.0}, {})
        lines = [np.array(_flat(s)) for s in two]
        lo, hi = np.min([q.min(0) for q in lines], axis=0), np.max([q.max(0) for q in lines], axis=0)
        k = min((w - 14) / (hi[0] - lo[0]), (h - 10) / (hi[1] - lo[1]))
        at = lambda q: QPointF(w / 2 + (q[0] - (lo[0] + hi[0]) / 2) * k, h / 2 - (q[1] - (lo[1] + hi[1]) / 2) * k)  # noqa: E731
        for q, s, col in zip(lines, two, (grey, green)):
            p.setBrush(col)
            p.drawPolygon(QPolygonF([at(x) for x in q]))
            if s["gear"] == "spur":
                p.setBrush(dark)
                p.drawEllipse(at(s["pose"][0]), 3.2, 3.2)
    elif kind == "worm":
        wheel = GP.look({**GP.fresh("spur"), "alone": True, "z1": 20}, {})[0]
        q = np.array(_flat(wheel))
        k = 19 / q.max()
        p.setBrush(green)
        p.drawPolygon(QPolygonF([QPointF(w / 2 + x * k, h - 23 + y * k) for x, y in q]))
        p.setBrush(dark)
        p.drawEllipse(QPointF(w / 2, h - 23), 3.2, 3.2)
        r = QRectF(w / 2 - 36, 9, 72, 15)
        p.setBrush(grey)
        p.drawRoundedRect(r, 2, 2)
        p.setClipRect(r)
        p.setPen(QPen(dark, 1.8))
        for i in range(-1, 10):
            p.drawLine(QPointF(r.left() + 8 * i, r.bottom()), QPointF(r.left() + 8 * i + 6, r.top()))
    else:
        c = QPointF(w / 2 - 26, h - 8.0)
        for pts, col in ((((-6, -10), (-6, 0), (52, 0), (52, -5), (40, -17), (10, -17)), grey), (((58, -6), (46, -18), (46, -40), (58, -52), (66, -52), (66, -6)), green)):
            p.setBrush(col)
            p.drawPolygon(QPolygonF([c + QPointF(*q) for q in pts]))
        p.setPen(QPen(dark, 1.4))
        for i in range(8):
            p.drawLine(c + QPointF(13 + 3.6 * i, -17), c + QPointF(1 + 7 * i, -6))
        for i in range(6):
            p.drawLine(c + QPointF(46, -20 - 3.4 * i), c + QPointF(58, -10 - 7.4 * i))
    p.end()
    return pm


# ------------------------------------------------------------------ el lienzo
class Layer:
    """La línea entre los dos ejes con su medida, y los toques: el suelo o una cara para poner el eje, u otro engranaje para que engrane con él."""

    def __init__(self, canvas, view, seen: list[dict], bad: str):
        self.c, self.v, self.seen, self.bad = canvas, view, seen, bad

    _at = SW.Layer._at

    def press(self, x, y) -> bool:
        return False

    def touch(self, x: float, y: float) -> dict | None:
        own, got = set(self.v.gear_own()), self.c.face_at(x, y)
        names = {n.split("/", 1)[0] for n in self.c.shown.faces[got[0]]["names"]} if got else set()
        for f in self.v.part["features"]:
            if f["type"] == "gear" and f["id"] in names - own and not self.v.gr["edit"] and GP.fits(f.get("gear", "spur")):
                return {"kind": "mate", "id": f["id"]}
        where = self.c.plane_at(x, y)
        if isinstance(where, dict) and {n.split("/", 1)[0] for n in where.get("names") or []} & own:      # encima de lo que se está haciendo
            where = self.v.gr["m"]["plane"]
        if where is None or isinstance(where, dict) and "frame" not in where:
            return None
        s = self.c._point(x, y, where)
        return {"kind": "spot", "where": where, "p": (float(s.p[0]), float(s.p[1]))} if s else None

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        for a, b in zip(self.seen, self.seen[1:]):
            two = GP.axle(a, b)
            if two is None:
                continue
            q0, q1 = self._at(cam, w, h, two[0]), self._at(cam, w, h, two[1])
            if q0 is None or q1 is None:
                continue
            for col, wide in ((T.CHROME, 5.0), (RI.STRONG, 2.0)):
                p.setPen(QPen(QColor(col), wide, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(q0, q1)
            p.setPen(QPen(QColor(T.CHROME), 1.6))
            p.setBrush(QColor(RI.STRONG))
            for q in (q0, q1):
                p.drawEllipse(q, 4.5, 4.5)
            self.c._tag(p, cam, w, h, (two[0] + two[1]) / 2, f"{tr('Al eje' if b['gear'] == 'rack' else 'Entre ejes')} {GP.num(b['centers'])} mm", ACCENT)
        hov = self.c._hover.get("way")
        if hov and hov["kind"] == "mate" and self.c.shown:
            for e, ln in zip(self.c.shown.edges, self.c.shown.lines):
                if e.get("body") == hov["id"]:
                    line(ln, RI.STRONG, 2.0)
        elif hov and hov["kind"] == "spot" and not self.v.gr["m"]["with"]:
            dot(self.c._lift(self.v.gear_frame(hov["where"]), [hov["p"]])[0], RI.STRONG)


# ------------------------------------------------------------------ la tarjeta
def _tiles(ui, now: str, can, use) -> None:
    from forms_canvas import MARK as ACCENT
    from forms_panels import label
    row = QWidget()
    g = QGridLayout(row)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(6)
    for i, (k, t) in enumerate(GP.KINDS.items()):
        on = now == k
        b = QPushButton()
        b.setObjectName("grPick")
        b.setCheckable(True)
        b.setChecked(on)
        b.setEnabled(k in can)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(tr(t))
        b.setToolTip(tr(TIPS[k]))
        b.setFixedHeight(96)
        b.setStyleSheet(f"QPushButton#grPick {{ background: {T.SURFACE_2}; border: {2 if on else 1}px solid {ACCENT if on else T.LINE}; border-radius: 10px; padding: 0; min-height: 92px; }}")
        v = QVBoxLayout(b)
        v.setContentsMargins(3, 3, 3, 5)
        img, name = QLabel(), label(t, "fmTitle" if on else "fmBody", False)
        img.setPixmap(_look(k))
        for w in (img, name):
            w.setAlignment(Qt.AlignCenter)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(w)
        b.clicked.connect(lambda _=0, k=k: use(k))
        ui.card["Tipo:" + k] = b
        g.addWidget(b, i // 2, i % 2)
    ui.p_lay.addWidget(row)


def _facts(ui, rows) -> None:
    from forms_panels import label
    for what, much in rows:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label(what, "fmHint"), 1)
        b = ui.card["Dato:" + what] = label(much, "fmTitle", False)
        h.addWidget(b)
        ui.p_lay.addWidget(row)


def fill(ui, gr: dict) -> None:
    from forms_hole_card import _combo, _field, _seg
    from forms_panels import button, label
    v, lay, m = ui.v, ui.p_lay, gr["m"]
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    k, have, bad = m["kind"], v.gear_mates(), v.gear_bad()
    use = lambda **q: None if ui.hole_look else v.use_gear({**m, **q})  # noqa: E731
    if gr["edit"]:
        lay.addWidget(label(GP.KINDS[k].upper(), "fmLbl"))
    else:
        can = GP.fits(v.gear_kind(m["with"])) if m["with"] else list(GP.KINDS)
        lay.addWidget(label("QUÉ PAREJA", "fmLbl"))
        _tiles(ui, k, can, lambda x: v.use_gear(GP.to_kind(m, x)))
        items = [("", "Una pareja nueva")] + ([("one", "Una rueda sola")] if k != "rack" else []) + [(i, tr("Engrana con") + " " + v.gear_name(i)) for i in have]
        _combo(ui, "Qué se hace", items, m["with"] or ("one" if m["alone"] else ""), v.gear_with, "Una pareja, una rueda sola, o una rueda para un engranaje que ya está")
    get = lambda key: (lambda x: use(**{key: x}))  # noqa: E731
    first, second, two = not m["with"], not m["alone"], v.gear_look()

    def apart():                                               # la distancia, junto al módulo: una sale de la otra
        if two and k == "spur" and second:
            _field(ui, "Entre ejes", round(two[-1]["centers"], 4), lambda x: None if ui.hole_look else v.gear_apart(x), tip="Escribe la que necesitas: cambia el módulo, no los dientes")
    if first:
        lay.addWidget(label("EL SINFÍN" if k == "worm" else "LA PRIMERA" if second and k != "rack" else "LA RUEDA", "fmLbl"))
        _field(ui, "Módulo", m["module"], get("module"), tip="El tamaño del diente. Las dos llevan el mismo; con una comprada, tiene que ser el suyo")
        apart()
        if k == "worm":
            _field(ui, "Diámetro", m["size"], get("size"))
            _field(ui, "Entradas", m["starts"], get("starts"), tip="Cuántos hilos lleva: con 2, la rueda va el doble de rápido")
            _seg(ui, (("right", "A derechas", "Como un tornillo normal"), ("left", "A izquierdas", "")), m["hand"], get("hand"), "Hilo")
        else:
            _field(ui, "Dientes", m["z1"], get("z1"))
        _field(ui, "Largo" if k == "worm" else "Ancho", m["width"], get("width"))
        _field(ui, "Agujero", m["bore1"], get("bore1"), "Sin agujero", "Para el eje, en mm")
    if second:
        lay.addWidget(label({"rack": "LA CREMALLERA", "worm": "LA CORONA"}.get(k, "LA SEGUNDA"), "fmLbl"))
        if k != "bevel" or first:
            _field(ui, "Sus dientes", m["z2"], get("z2"))
        same = "Como la primera" if first else "mm"
        _field(ui, "Su ancho", m["width2"] if first or m["width2"] is not None else m["width"], get("width2"), same)
        if k != "rack":
            _field(ui, "Su agujero", m["bore2"], get("bore2"), "Sin agujero", "Para su eje, en mm")
        _field(ui, "Hacia dónde", m["dir"], get("dir"), tip="En grados, alrededor de la primera")
    elif k == "bevel":
        _field(ui, "Sus dientes", m["z2"], get("z2"), tip="Con cuántos dientes engranará: el cono depende de las dos")
    if first:
        _field(ui, "Holgura", m["gap"], get("gap"), tip="El hueco entre los dientes de una y otra")
        lay.addWidget(label("La holgura es un punto de partida: pruébala en tu impresora."))
    if first and not gr["edit"]:
        lay.addWidget(label(v.gear_place if v.gear_place else "Toca el suelo o una cara plana para poner ahí el eje de la primera." if not have else "Toca el suelo para poner el eje, o un engranaje de antes para que engrane con él."))
    if two and not bad:
        a = (v.gear_solved().get(m["with"]) if m["with"] else two[0])
        rows = GP.facts(a, two[-1] if second else None)
        lay.addWidget(label("CÓMO QUEDAN", "fmLbl"))
        _facts(ui, rows)
    if bad:
        SW._note(ui, "bad", "Así no sale", bad)
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.gear_go = button("Cambiar" if gr["edit"] else "Hacer la rueda" if m["alone"] or m["with"] else "Hacer la pareja", v.apply, "Intro", True)
    ui.gear_go.setEnabled(v.gear_ready() and not bad)
    if not gr["edit"] and not v.gear_place and not m["alone"]:
        lay.addWidget(label("Cada rueda será una pieza, juntas en un ensamblaje."))
    h.addWidget(ui.gear_go, 2)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """La de uno del árbol."""
    from forms_panels import button, label
    v = ui.v
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    all_ = v.gear_solved()
    pair = [f["mate"], f["id"]] if f.get("mate") else [f["id"], next((g["id"] for g in v.part["features"] if g["type"] == "gear" and g.get("mate") == f["id"]), "")]
    if pair[1]:
        other = pair[0] if pair[1] == f["id"] else pair[1]
        if any(g["id"] == other for g in v.part["features"]):
            ui.p_lay.addWidget(label(tr("Engrana con") + " «" + v.op_name(other) + "».", "fmBody"))
    if pair[0] in all_ and (not pair[1] or pair[1] in all_):
        _facts(ui, GP.facts(all_[pair[0]], all_.get(pair[1])))
    ui.card["Cambiar"] = button("Cambiar los engranajes…" if pair[1] else "Cambiar el engranaje…", lambda: v.open_gear(f["id"]), "También con doble clic en la lista", True)
    ui.p_lay.addWidget(ui.card["Cambiar"])
    if v.inside is None:
        ui.card["Pasar"] = button("Pasar a un ensamblaje", v.gears_apart, "Cada engranaje, una pieza con su nombre y su material, unidas para girar juntas. Esta pieza se queda como está")
        ui.p_lay.addWidget(ui.card["Pasar"])


# ------------------------------------------------------------------ en la ventana
class GearMixin:
    """Lo de los engranajes en `forms_view.FormsView`."""
    gr: dict = {"m": GP.fresh(), "edit": []}
    gear_place = ""                                            # lo que dice la tarjeta de dónde van, si no se señala

    def gear_kind(self, k: str) -> str:
        return D.get(self.part, k).get("gear", "spur")

    def gear_name(self, k: str) -> str:
        return self.op_name(k)

    def begin_gear(self) -> None:
        self.sel, self.trial = "", None
        self.gr = {"m": GP.fresh(), "edit": []}
        self.ui.options()
        self._show()
        self.preview()

    def open_gear(self, fid) -> bool:
        """Doble clic en la lista."""
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        if not (f and f["type"] == TOOL and self.has_engine):
            return False
        try:
            m, ids = GP.of(self.part, fid)
        except (ValueError, KeyError) as e:
            self.ui.say(claro(e))
            return True
        self.set_tool(TOOL)
        self.gr = {"m": m, "edit": ids}
        self.trial = None
        self._show()
        self.preview()
        return True

    # --- lo que se sabe sin el motor
    def _gear_vals(self) -> dict:
        try:
            return D.values(self.part, self.s.doc["params"])
        except PA.ParamError:
            return {}

    def gear_solved(self) -> dict:
        try:
            return GP.solved(self.part, self.s.doc["params"])
        except PA.ParamError:
            return {}

    def gear_mates(self) -> list[str]:
        """Los engranajes de la pieza con los que se puede engranar."""
        return [k for k, s in self.gear_solved().items() if GP.fits(s["gear"])]

    def gear_own(self) -> list[str]:
        """Los que se están haciendo o cambiando."""
        return self.gr["edit"] or (self.trial or {}).get("mine") or []

    def gear_look(self) -> list[dict]:
        try:
            m = self.gr["m"]
            return GP.look(m, self._gear_vals(), self.gear_solved()[m["with"]] if m["with"] else None)
        except (ValueError, KeyError):
            return []

    def gear_bad(self) -> str:
        """Por qué no sale, o «»: primero las cuentas, que son al momento, y luego lo que diga el motor."""
        m = self.gr["m"]
        try:
            mate = self.gear_solved().get(m["with"]) if m["with"] else None
            if m["with"] and mate is None:
                return "Ese engranaje tiene un fallo: arréglalo antes"
            GP.look(m, self._gear_vals(), mate)
        except (ValueError, KeyError) as e:
            return claro(e)
        return next((claro(f["message"]) for f in self.trial["failed"] if f["feature"] in self.trial["mine"]), "") if self.gear_ready() else ""

    def gear_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.gr)

    def gear_frame(self, where) -> dict:
        from forms import gestures as G
        return G.frame_of(where)

    # --- lo que se elige
    def use_gear(self, m: dict) -> None:
        self.gr = {**self.gr, "m": m}
        self.trial = None
        self._show()
        self.preview()

    def gear_with(self, k: str) -> None:
        m = {**self.gr["m"], "alone": k == "one", "with": "" if k == "one" else k}
        if m["with"]:
            can = GP.fits(D.get(self.part, k).get("gear", "spur"))
            if m["kind"] not in can:
                m = {**GP.to_kind(m, can[0]), "with": k}
        self.use_gear(m)

    def gear_apart(self, v) -> None:
        m, vals = self.gr["m"], self._gear_vals()
        try:
            self.use_gear({**m, "module": GP.module_for(m, vals, PA.number(v, vals))})
        except ValueError as e:
            self.ui.say(claro(e))

    def tap_gear(self, d: dict | None) -> None:
        from forms import gestures as G
        m = self.gr["m"]
        if d is None:
            raise ValueError("Toca el suelo o una cara plana: ahí va el eje")
        if d["kind"] == "mate":
            return self.gear_with(d["id"])
        if m["with"]:
            return self._aim(d)
        self.use_gear({**m, "plane": G._plane(d["where"]), "center": [round(x, 4) + 0.0 for x in d["p"]]})

    def _aim(self, d: dict) -> None:
        """Engranando con uno que ya está, un toque dice por qué lado."""
        got = (self.trial or {}).get("gears") or {}
        a, b = got.get(self.gr["m"]["with"]), got.get((self.gear_own() or [""])[-1])
        if not a or not b:
            return
        n, o = np.array(a["n"], float), np.array(a["o"], float)
        q = np.array(self.v._lift(self.gear_frame(d["where"]), [d["p"]])[0], float) - o
        was = np.array(b["o"], float) - o
        q, was = q - n * float(q @ n), was - n * float(was @ n)
        if np.linalg.norm(q) < 1e-6 or np.linalg.norm(was) < 1e-6:
            return
        by = math.degrees(math.atan2(float(np.cross(was, q) @ n), float(was @ q)))
        now = PA.number(self.gr["m"]["dir"] or 0, self._gear_vals())
        self.use_gear({**self.gr["m"], "dir": round((now + by + 180) % 360 - 180) + 0.0})

    # --- lo que se ve
    def show_gear(self) -> None:
        if self.tool != TOOL:
            return
        ids = {f["id"] for f in self.part["features"]}
        if set(self.gr["edit"]) - ids or self.gr["m"]["with"] and self.gr["m"]["with"] not in ids:      # se ha deshecho
            self.gr = {"m": {**self.gr["m"], "with": ""}, "edit": []}
            self.trial = None
            QTimer.singleShot(0, self, self.preview)
        got = (self.trial or {}).get("gears") or {}
        line = ([self.gr["m"]["with"]] if self.gr["m"]["with"] else []) + list(self.gear_own())
        self.v.stamp = Layer(self.v, self, [got[k] for k in line if k in got], self.gear_bad())

    # --- probar y hacer
    def _put_gear(self, p: dict, gr: dict) -> list[str]:
        return GP.change(p, gr["m"], gr["edit"]) if gr["edit"] else GP.put(p, gr["m"])

    def _try_gear(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        gr, mine = self.gr, []
        if self.gear_ready() or self.gear_bad():
            return self.changed.emit()

        def go(p):
            mine[:] = self._put_gear(p, gr)
            return mine[-1]

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.gr != gr:
                return self.preview()
            if r:
                self.trial = {**r, "asked": copy.deepcopy(gr), "mine": list(mine), "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(go), end)

    def make_gear(self) -> None:
        gr, bad = self.gr, self.gear_bad()
        if bad:
            raise ValueError(bad)
        if not self.gear_ready():
            raise ValueError("Espera un momento: aún está calculando")

        if not gr["edit"] and not gr["m"]["alone"]:
            return self._gears_out(gr["m"])

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        self.change("Cambiar los engranajes" if gr["edit"] else "Engranajes", lambda p: self._put_gear(p, gr)[-1], then=done)

    # --- cada rueda, su pieza (D-513)
    def _gears_out(self, m: dict) -> None:
        """La pareja nueva, a un ensamblaje. Si en esta pieza ya hay algo, entra también y se queda quieta."""
        if self.inside is not None:
            raise ValueError("Aquí solo se puede hacer una rueda sola. Para una pareja, termina de editar esta pieza y usa «Engranajes» en el ensamblaje")
        p = copy.deepcopy(self.part)
        mine = GP.put(p, m)
        self._to_assembly(p, self.trial["gears"], mine, D.has_body(self.part))

    def gears_apart(self) -> None:
        """«Pasar a un ensamblaje»: las parejas de esta pieza, cada rueda por su lado. La pieza se queda como estaba."""
        if self.busy:
            return
        self._to_assembly(copy.deepcopy(self.part), dict((self.s.result or {}).get("gears") or {}), None, False)

    def _to_assembly(self, part: dict, at: dict, only, host: bool) -> None:
        from forms import assembly as A
        from forms import gear_asm as GM
        ids = [k for k in GM.apart(part, self.s.doc["params"]) if only is None or k in only]
        if not ids or any(k not in at for k in ids):
            raise ValueError("Uno de los engranajes tiene un fallo: arréglalo antes")
        fid, common = self.s.doc["id"], copy.deepcopy(self.s.doc["params"])
        if host and not self.save_now():
            return
        self.set_tool("select")
        self.show_assembly(A.new(tr(TITLE)), True, lambda _o: self.asm.bring_gears(part, at, common, ids, fid if host else ""))
