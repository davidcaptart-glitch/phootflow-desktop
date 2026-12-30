"""Mechanics en la ventana: las páginas Uniones, Límites, Recorrido y Medir, y lo que se pinta sobre la escena (el giro del motor, su etiqueta y por dónde
pasa una pieza). Va aparte de `cinematics.view` para poder llevarlo a otro sitio: solo pide de la ventana el documento, la escena, `act` y `player`."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout

import cinematics.anim as A
import cinematics.mech as ME
import cinematics.mech_tools as MT
import cinematics.model as M
import shell_inside as IN
import theme as T
from motion.timeline import clock
from render3d import gizmo as GZ
from render3d import scene as SC

TASKS = [("joints", "Uniones", "Cómo van unidas las piezas, tal como llegaron de Forms"), ("limits", "Límites", "Hasta dónde puede llegar una pieza en este rodaje"),
         ("trace", "Recorrido", "Por dónde pasa una pieza al moverse"), ("measure", "Medir", "Cuánto hueco queda entre dos piezas")]
PANELS = {k: name for k, name, _tip in TASKS}
SAMPLES = {"joints": ("88",)}


def mm(v: float) -> str:
    return (f"{v:.0f}" if abs(v) >= 100 or abs(v) < 5e-3 else f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}").replace(".", ",") + " mm"


def _edge(alpha: int) -> QColor:
    """El borde oscuro de lo que se pinta encima de la escena: el mismo de noche y de día, para que se lea sobre cualquier fondo."""
    c = QColor(Qt.black)
    c.setAlpha(alpha)
    return c


class MechPages:
    """Lo que `CinemaView` suma cuando hay un mecanismo."""

    def _mech_pages(self) -> None:
        self.gap, self._gap_key, self._gap_work, self._trace = None, None, None, (None, None)
        self.gap_soon = QTimer(self, singleShot=True, interval=350, timeout=self._find_gap)
        p = self._page("joints")
        self.joint_box = QVBoxLayout()
        self.joint_box.setSpacing(6)
        p.addLayout(self.joint_box)
        p.addWidget(IN.text("Toca una para verla en la escena. Se cambian en el ensamblaje de Forms; luego, «Actualizar» aquí."))
        p.addStretch(1)
        p = self._page("limits")
        self.limit_of = self._combo("Qué pieza", self.pick_motor)
        p.addWidget(IN.section("La pieza"))
        p.addWidget(self.limit_of)
        self.limit_rows = [self._slider("lim_lo", "Hacia atrás", 0, 360, 0, 1, self._limit_word, lambda d, v: self._limit(d, 0, v), "Límite hacia atrás"),
                           self._slider("lim_hi", "Hacia delante", 0, 360, 0, 1, self._limit_word, lambda d, v: self._limit(d, 1, v), "Límite hacia delante")]
        for w in self.limit_rows:
            p.addWidget(w)
        self.l_limit = IN.text("", "")
        p.addWidget(self.l_limit)
        self.b_limit = IN.button("Volver a los de Forms", self.free_limits, "inQuiet")
        p.addWidget(self.b_limit)
        p.addWidget(IN.text("Solo valen en este rodaje: el ensamblaje de Forms no cambia. Pueden cerrar sus topes, no abrirlos."))
        p.addStretch(1)
        p = self._page("trace")
        self.trace_of = self._combo("De qué pieza", self._pick_trace)
        p.addWidget(IN.section("La pieza"))
        p.addWidget(self.trace_of)
        self.l_trace = IN.text("", "")
        p.addWidget(self.l_trace)
        p.addWidget(IN.text("Es el camino del punto de la pieza que más lejos llega, en todo el rodaje. Se ve en la escena y no sale en el vídeo."))
        p.addStretch(1)
        p = self._page("measure")
        self.gap_of = [self._combo("Primera pieza", self._pick_gap), self._combo("Segunda pieza", self._pick_gap)]
        p.addWidget(IN.section("Entre"))
        for c in self.gap_of:
            p.addWidget(c)
        self.l_gap = IN.text("", "inStrong")
        self.l_gap_least = IN.text("", "")
        p.addWidget(self.l_gap)
        p.addWidget(self.l_gap_least)
        self.b_gap = IN.button("Ir a ese momento", self._see_gap)
        p.addWidget(self.b_gap)
        p.addWidget(IN.text("La distancia más corta entre las dos. No calcula fuerzas ni si aguanta."))
        p.addStretch(1)

    # ------------------------------------------------------------- rellenar
    def mech_nodes(self) -> list[tuple[str, str]]:
        """[(objeto, nombre)] de las piezas de los mecanismos."""
        by = {n["id"]: n["name"] for n in self.doc["scene"]["nodes"]}
        return [(nid, by[nid]) for mid, c in self.doc["mechs"].items() for cid in c["nodes"] if (nid := ME.node_of(self.doc, mid, cid)) in by]

    def _fill_mech(self, page: str) -> None:
        if self.sc is None:
            return
        {"joints": self._fill_joints, "limits": self._fill_limits, "trace": self._fill_trace, "measure": self._fill_measure}[page]()

    def _choices(self, box, rows, now: str, none: str) -> None:
        rows = [(none, ""), *((name, nid) for nid, name in rows)]
        if [(box.itemText(i), box.itemData(i)) for i in range(box.count())] != rows:
            box.clear()
            for name, nid in rows:
                box.addItem(name, nid)
        box.setCurrentIndex(max(0, box.findData(now)))

    def _fill_joints(self) -> None:
        rows = MT.joints(self.doc)
        if getattr(self.joint_box, "of", None) == rows:
            return
        self._empty(self.joint_box)
        self.joint_box.of = rows
        for r in rows:
            b = IN.button(f"{r['title']}" + (f" · {r['teeth'][0]} y {r['teeth'][1]} dientes" if r["teeth"] and all(r["teeth"]) else "") + f"\n{r['names'][0]}\n{r['names'][1]}",
                          lambda r=r: self.see_joint(r), tip="Verla en la escena")
            b.setMinimumHeight(b.fontMetrics().lineSpacing() * (b.text().count("\n") + 1) + 16)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)              # un nombre largo no ensancha el panel
            self.joint_box.addWidget(b)

    def see_joint(self, r: dict) -> None:
        self.set_through(False)
        self.stage.select([n for n in r["nodes"] if n])

    def _limit_word(self, v: float) -> str:
        top, unit = self._limit_top()
        return "Sin límite" if v >= top else f"{v:.0f}{unit}"

    def _limit_top(self) -> tuple[float, str]:
        d = ME.driver_of(self.doc, self.picked()[0]) if len(self.picked()) == 1 else None
        return (360.0, "°") if d is None or d["kind"] == "turn" else (300.0, " mm")

    def _fill_limits(self) -> None:
        nid = self.picked()[0] if len(self.picked()) == 1 else ""
        self._choices(self.limit_of, [(n, d["name"]) for n, d in ME.movable(self.doc)], nid, "Elige una pieza…")
        lim = MT.limits(self.doc, nid) if nid else None
        for w in (*self.limit_rows, self.b_limit):
            w.setVisible(lim is not None)
        if lim is None:
            self.l_limit.setText("Elígela aquí o tócala en la escena.")
            return
        top, _unit = self._limit_top()
        for key, v in zip(("lim_lo", "lim_hi"), lim):
            self.rows[key].hi = top
            self.rows[key].set(top if v is None else min(top, abs(v)))
        own = MT.is_own(self.doc, nid)
        self.b_limit.setEnabled(own)
        self.l_limit.setText("Límite puesto en este rodaje." if own else "Sin topes: puede dar las vueltas que quieras." if lim == (None, None) else "Son los topes de Forms.")

    def _limit(self, d: dict, side: int, v: float) -> None:
        top, _unit = self._limit_top()
        lim = list(MT.limits(d, self._on))
        lim[side] = None if v >= top else v if side else -v
        MT.set_limits(d, self._on, *lim)

    def free_limits(self) -> None:
        nid = self.picked()[0]
        self.act("Límites de Forms", lambda d: MT.set_limits(d, nid, None, None))

    def _pick_trace(self, *_a) -> None:
        if not self._filling:
            self.stage.select([n for n in [self.trace_of.currentData()] if n])
            self._sync()

    def traced(self) -> dict | None:
        """El recorrido que toca enseñar: el de la pieza elegida, con la página abierta."""
        if self.part != "mech" or self.open_page != "trace" or len(self.picked()) != 1 or self.ed._base is not None:
            return None
        key = (self.picked()[0], self.stamp)
        if self._trace[0] != key:
            self._trace = key, MT.trace(self.doc, self.sc, key[0])
        return self._trace[1]

    def _fill_trace(self) -> None:
        nid = self.picked()[0] if len(self.picked()) == 1 else ""
        self._choices(self.trace_of, self.mech_nodes(), nid, "Elige una pieza…")
        got = self.traced()
        self.l_trace.setText("Elígela aquí o tócala en la escena." if not nid else "Esa pieza no se mueve en este rodaje. Pon un motor que la lleve." if got is None else
                             f"Recorre {mm(got['length'])}\nOcupa {mm(got['size'][0])} de ancho, {mm(got['size'][2])} de fondo y {mm(got['size'][1])} de alto")

    def _pick_gap(self, *_a) -> None:
        if not self._filling:
            self.stage.select([n for n in dict.fromkeys(c.currentData() for c in self.gap_of) if n])
            self._fill()

    def _fill_measure(self) -> None:
        rows, two = self.mech_nodes(), [n for n in self.picked()][:2]
        if len(two) == 2 or not all(c.currentData() for c in self.gap_of):
            for c, nid in zip(self.gap_of, [*two, "", ""]):
                self._choices(c, rows, nid, "Elige una pieza…")
        a, b = (c.currentData() for c in self.gap_of)
        ok = bool(a and b and a != b)
        key = (a, b, self.stamp, self.player.t) if ok else None
        if key != self._gap_key:
            if key is None or self._gap_key is None or key[:3] != self._gap_key[:3]:
                self.gap = None
            self._gap_key = key
            if ok:
                self.gap_soon.start()
        g = self.gap
        say = lambda v: f"más de {mm(MT.NEAR)}" if v is None else "se tocan" if v < 1e-3 else mm(v)
        self.l_gap.setText("Elige dos piezas aquí, o tócalas en la escena con Mayús." if not ok else "Midiendo…" if g is None else g["why"] or f"Ahora: {say(g['now'])}")
        self.l_gap_least.setVisible(bool(ok and g and not g["why"] and g["at"] is not None))
        self.b_gap.setVisible(self.l_gap_least.isVisibleTo(self.l_gap_least.parentWidget()))
        if g and g["at"] is not None:
            self.l_gap_least.setText(f"Lo más cerca en todo el rodaje: {say(g['least'])}, a {clock(g['at'])}")

    def _find_gap(self) -> None:
        if self.gone or self._gap_key is None or self.open_page != "measure" or self.player.playing:
            return
        if self._gap_work is not None:
            self.gap_soon.start()
            return
        from cinematics.view import Work
        doc, sc, key = M.clone(self.doc), self.sc, self._gap_key
        w = self._gap_work = Work(lambda: MT.gap(doc, sc, key[0], key[1], lambda: self.gone or key[:3] != (self._gap_key or ())[:3], key[3]), self)
        w.finished.connect(lambda: self._gap_found(w, key))
        w.start()

    def _gap_found(self, w, key) -> None:
        self._gap_work = None
        w.deleteLater()
        if self.gone:
            return
        if key != self._gap_key:
            self.gap_soon.start()
            return
        self.gap = w.out or {"now": None, "least": None, "at": None, "why": w.error}
        self._sync()

    def _see_gap(self) -> None:
        if self.gap and self.gap["at"] is not None:
            self.player.stop()
            self.player.seek(self.gap["at"])

    # ------------------------------------------------------------- sobre la escena
    def paint_mech(self, p, cam, w: int, h: int, tone: QColor, clear: QRectF | None) -> None:
        """El giro de cada motor, con su etiqueta, y el recorrido elegido. `clear` = donde no hay que poner etiquetas."""
        if self.part != "mech" or self.stage.sc is None:
            return
        got = self.traced()
        if got is not None:
            self._draw_way(p, cam, w, h, got["way"], tone, Qt.DashLine)
        for tr in self.doc["tracks"]:
            if tr["what"] != "motor":
                continue
            a = MT.arrow(self.doc, self.stage.sc, tr, self.player.t)
            if a is None:
                continue
            q = self._draw_way(p, cam, w, h, a["way"], tone, Qt.SolidLine, 4)
            if q is None:
                continue
            tip, d = q[-1], q[-1] - q[-4]
            size = float(np.hypot(*d))
            if size > 1e-3:
                d = d / size
                n = np.array([-d[1], d[0]])
                p.setPen(QPen(_edge(120), 1.4))
                p.setBrush(tone)
                p.drawPolygon(QPolygonF([QPointF(*map(float, v)) for v in (tip + d * 15, tip + n * 8.5, tip - n * 8.5)]))
            top, ok = GZ.project(cam, w, h, [a["top"]])
            if ok[0]:
                self._draw_label(p, QPointF(*map(float, top[0])), f"Motor · {A.say_speed(self.doc, tr)}", tone, w, clear)

    def _draw_way(self, p, cam, w, h, way, tone, style, wide: float = 2.6):
        q, ok = GZ.project(cam, w, h, way)
        if not ok.all():
            return None
        line = QPainterPath(QPointF(*map(float, q[0])))
        for v in q[1:]:
            line.lineTo(QPointF(*map(float, v)))
        p.setBrush(Qt.NoBrush)
        for ink, k in ((_edge(130), wide + 2.4), (tone, wide)):
            p.setPen(QPen(ink, k, style, Qt.FlatCap if style == Qt.SolidLine else Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(line)
        return np.asarray(q, float)

    def _draw_label(self, p, at: QPointF, text: str, tone: QColor, w: int, clear) -> None:
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        tw = p.fontMetrics().horizontalAdvance(text) + 22
        r = QRectF(max(4.0, min(at.x() - tw - 40, w - tw - 4)), max(4.0, at.y() - 86), tw, 30)
        if clear is not None and clear.intersects(r):
            r.moveBottom(clear.top() - 6)
        p.setPen(QPen(tone, 1.6))
        p.drawLine(QPointF(r.center().x(), r.bottom()), at)
        p.setBrush(tone)
        p.drawEllipse(at, 3.5, 3.5)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(r, Qt.AlignCenter, text)

    def red(self) -> set[str]:
        """Los objetos que se están tocando a esta hora."""
        return {i for h in self.clashes_now() for k in (h["a"], h["b"]) for i in SC.children(self.stage.sc, [k])} if self.stage.sc else set()
