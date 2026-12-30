"""Mechanics (ENGINEERING) en la ventana: las páginas Motor, Choques, Uniones, Límites, Recorrido y Medir, y lo que se pinta sobre la escena (el giro del
motor, su etiqueta, por dónde pasa una pieza y dónde se toca con otra). Es lo que `engineering.view.MechanicsView` suma a la ventana de la escena."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import cinematics.anim as A
import engineering.clash as CL
import engineering.mech as ME
import engineering.mech_tools as MT
import cinematics.model as M
import shell_inside as IN
import theme as T
from motion.player import Work
from motion.timeline import clock
from render3d import gizmo as GZ
from render3d import scene as SC

TASKS = [("motor", "Motor", "Que una pieza gire o corra y mueva lo que lleva unido"), ("joints", "Uniones", "Cómo van unidas las piezas, tal como llegaron de Forms"),
         ("clash", "Choques", "Qué piezas se meten una en otra al moverse, y cuándo"), ("limits", "Límites", "Hasta dónde puede llegar una pieza en este ensayo"),
         ("trace", "Recorrido", "Por dónde pasa una pieza al moverse"), ("measure", "Medir", "Cuánto hueco queda entre dos piezas")]
PANELS = {k: name for k, name, _tip in TASKS}
SAMPLES = {"joints": ("88",), "clash": ("88",), "motor": ("88 rpm",)}


def mm(v: float) -> str:
    return (f"{v:.0f}" if abs(v) >= 100 or abs(v) < 5e-3 else f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}").replace(".", ",") + " mm"


def _edge(alpha: int) -> QColor:
    """El borde oscuro de lo que se pinta encima de la escena: el mismo de noche y de día, para que se lea sobre cualquier fondo."""
    c = QColor(Qt.black)
    c.setAlpha(alpha)
    return c


class MechPages:
    """Lo que se suma a la ventana de la escena."""
    MECH = True

    def _own_pages(self) -> None:
        self.clash, self._clash_key, self._clash_work, self._clash_stop = None, None, None, []      # lo que se toca, de qué proyecto es, y quien lo busca
        self.clash_soon = QTimer(self, singleShot=True, interval=500, timeout=self._find_clash)
        self._motor_pages()
        self._mech_pages()

    def _own_sync(self) -> tuple[dict, dict]:
        """(qué tareas se pueden usar, qué dice cada una)."""
        some, motors = bool(self.doc["mechs"]), [tr for tr in self.doc["tracks"] if tr["what"] == "motor"]
        self._ask_clash()
        return ({**dict.fromkeys(PANELS, some), "clash": bool(motors), "motor": bool(some and self.doc["shots"])},
                {"motor": A.say_speed(self.doc, motors[0]) if len(motors) == 1 else str(len(motors) or ""),
                 "clash": str(len(self.clash["hits"])) if self.clash and self.clash["hits"] else "", "joints": str(len(MT.joints(self.doc))) if some else ""})

    def _own_stop(self) -> tuple:
        """Al cerrar: lo que hay que esperar."""
        for s in self._clash_stop:
            s.append(True)
        self.clash_soon.stop()
        self.gap_soon.stop()
        return self._clash_work, self._gap_work

    def _motor_pages(self) -> None:
        # motor
        p = self._page("motor")
        self.motor_of = self._combo("Qué mueve el motor", self.pick_motor)
        p.addWidget(IN.section("La pieza"))
        p.addWidget(self.motor_of)
        self.b_motor = IN.button("Poner el motor", self.add_motor, "inMain", tip="Durante todo el ensayo")
        p.addWidget(self.b_motor)
        self.motor_box = QWidget()
        q = QVBoxLayout(self.motor_box)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(p.spacing())
        p.addWidget(self.motor_box)
        q.addWidget(self._slider("speed", "Velocidad", 1, 240, 30, 1, lambda v: f"{v:g}".replace(".", ",") + " " + self._unit, self._speed, "Velocidad del motor"))
        q.addWidget(IN.section("Sentido"))
        self.m_way = IN.Segments((("1", "Izquierda"), ("-1", "Derecha")), "1")
        self.m_way.changed.connect(lambda _k: self._filling or self.act("Sentido del motor", self._turn_round))
        q.addWidget(self.m_way)
        q.addWidget(IN.section("Lo que mueve"))
        self.l_moves = IN.text("", "")
        q.addWidget(self.l_moves)
        self.l_stop = IN.text("", "inStrong")
        q.addWidget(self.l_stop)
        self.near_box = QVBoxLayout()
        self.near_box.setSpacing(6)
        q.addLayout(self.near_box)
        self.b_nomotor = IN.button("Quitar el motor", self.remove_motor, "inQuiet")
        q.addWidget(self.b_nomotor)
        self.l_motor = IN.text("")
        p.addWidget(self.l_motor)
        p.addWidget(IN.text("Las uniones y los topes son los de Forms. Solo es movimiento: no calcula fuerzas ni si aguanta."))
        p.addStretch(1)
        # choques
        p = self._page("clash")
        self.l_clash = IN.text("", "")
        p.addWidget(self.l_clash)
        self.clash_box = QVBoxLayout()
        self.clash_box.setSpacing(10)
        p.addLayout(self.clash_box)
        self.l_blind = IN.text("")
        p.addWidget(self.l_blind)
        p.addWidget(IN.text("Mira si las piezas del mecanismo se meten una en otra. No calcula fuerzas ni si aguantan."))
        p.addStretch(1)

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
        p.addWidget(IN.text("Solo valen en este ensayo: el ensamblaje de Forms no cambia. Pueden cerrar sus topes, no abrirlos."))
        p.addStretch(1)
        p = self._page("trace")
        self.trace_of = self._combo("De qué pieza", self._pick_trace)
        p.addWidget(IN.section("La pieza"))
        p.addWidget(self.trace_of)
        self.l_trace = IN.text("", "")
        p.addWidget(self.l_trace)
        p.addWidget(IN.text("Es el camino del punto de la pieza que más lejos llega, en todo el ensayo. Se ve en la escena y no sale al exportar."))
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

    def _fill_motor(self) -> None:
        able = ME.movable(self.doc)
        nid = next((n for n, _d in able if n in self.picked()), "")
        d, tr = next((d for n, d in able if n == nid), None), A.track(self.doc, nid) if nid else None
        box = self.motor_of
        if [box.itemData(i) for i in range(1, box.count())] != [n for n, _d in able]:
            box.clear()
            box.addItem("Elige una pieza…", "")
            for n, e in able:
                box.addItem(e["name"], n)
        box.setCurrentIndex(max(0, box.findData(nid)))
        on = tr is not None and tr["what"] == "motor"
        self.b_motor.setVisible(d is not None and not on)
        self.motor_box.setVisible(on)
        self.l_motor.setVisible(not on)
        self.l_motor.setText("Ninguna pieza puede girar ni correr: en Forms, déjale libre un giro o un movimiento." if not able else
                             "Elígela aquí o tócala en la escena." if d is None else "Gira durante todo el ensayo." if d["kind"] == "turn" else "Corre durante todo el ensayo.")
        if not on:
            return
        m, bar = A.motor(self.doc, tr), self.rows["speed"]
        self._unit = m["unit"]
        bar.setEnabled(m["speed"] is not None)
        if self.ed._base is None:
            bar.hi = max(240.0 if m["kind"] == "turn" else 200.0, m["speed"] or 0)
        bar.set(m["speed"] or 0)
        for k, w in (("1", "Izquierda"), ("-1", "Derecha")) if m["kind"] == "turn" else (("1", "Adelante"), ("-1", "Atrás")):
            self.m_way.b[k].setText(w)
        self.m_way.set(str(m["way"]))
        self.l_moves.setText("\n".join(self.moves_words(tr)))
        stop = A.stops(self.doc, tr) if self.ed._base is None else None
        if self.ed._base is None:
            self.l_stop.setVisible(stop is not None)
        if stop:
            self.l_stop.setText(f"Llega a su tope a {clock(stop[0])} y ahí se queda.")
        self._cards_of_clash(self.near_box, [h for h in (self.clash or {"hits": []})["hits"] if h["motor"] == tr["on"]][:1])

    # ------------------------------------------------------------- choques
    def _ask_clash(self) -> None:
        """Con un motor puesto se buscan solos; lo de antes deja de valer en cuanto cambia algo."""
        moving = any(tr["what"] == "motor" for tr in self.doc["tracks"])
        now = CL.key(self.doc, (self.doc["id"], self.serial)) if moving and self.sc is not None else None
        if now == self._clash_key:
            return
        self._clash_key, self.clash = now, None
        for s in self._clash_stop:
            s.append(True)
        if now is not None:
            self.clash_soon.start()

    def _find_clash(self) -> None:
        if self.gone or self._clash_key is None or self.clash is not None or self._clash_work is not None:
            return
        if not self.isVisibleTo(self.window()):        # sin que se vea no se gasta en ello
            self.clash_soon.start(1500)
            return
        doc, sc, key, stop = M.clone(self.doc), self.sc, self._clash_key, []
        self._clash_stop = [stop]
        w = self._clash_work = Work(lambda: CL.find(doc, sc, lambda: bool(stop)), self)
        w.finished.connect(lambda: self._clash_found(w, key))
        w.start()

    def _clash_found(self, w, key) -> None:
        self._clash_work = None
        w.deleteLater()
        if self.gone:
            return
        if key != self._clash_key:                     # ha cambiado mientras tanto: otra vez
            self.clash_soon.start()
            return
        self.clash = w.out or {"hits": [], "blind": [], "why": w.error}
        self._sync()

    def _fill_clash(self) -> None:
        got = self.clash
        hits = got["hits"] if got else []
        self.l_clash.setText("Buscando si algo se toca…" if got is None else got.get("why") or
                             ("Nada se toca en todo el ensayo." if not hits else "Un choque" if len(hits) == 1 else f"{len(hits)} choques"))
        self._cards_of_clash(self.clash_box, hits)
        blind = got["blind"] if got else []
        self.l_blind.setVisible(bool(blind))
        self.l_blind.setText("No se ha podido comparar, porque su forma no está cerrada: " + ", ".join(blind))

    def _cards_of_clash(self, lay, hits: list[dict]) -> None:
        if getattr(lay, "of", None) == [id(h) for h in hits]:
            return
        self._empty(lay)
        lay.of = [id(h) for h in hits]
        for h in hits:
            card = QFrame()
            card.setObjectName("clash")
            card.setStyleSheet(f"#clash {{ border: 1px solid {T.DANGER}; border-radius: 10px; background: {T.veil(T.DANGER, .15)}; }}")
            v = QVBoxLayout(card)
            v.setContentsMargins(12, 10, 12, 10)
            v.addWidget(IN.text(self.clash_words(h), ""))
            row = QHBoxLayout()
            row.addWidget(IN.button("Ver", lambda h=h: self.see_clash(h)))
            row.addWidget(IN.button("Parar ahí", lambda h=h: self.stop_at_clash(h), tip="El motor se para justo antes de tocar"))
            row.addStretch(1)
            v.addLayout(row)
            lay.addWidget(card)

    def clash_words(self, h: dict) -> str:
        d = ME.driver_of(self.doc, h["motor"])
        how = "" if d is None else f", con el motor a {abs(h['amount']):.0f}" + ("°" if d["kind"] == "turn" else " mm")
        return f"«{h['names'][0]}» toca «{h['names'][1]}» a {clock(h['t0'])}{how}."

    def see_clash(self, h: dict) -> None:
        self.player.stop()
        self.set_through(False)
        self.player.seek(h["t0"])

    def stop_at_clash(self, h: dict) -> None:
        self.player.stop()
        self.act("Parar el motor antes del choque", CL.stop_at, h)

    def clashes_now(self) -> list[dict]:
        return [h for h in (self.clash or {"hits": []})["hits"] if h["t0"] <= self.player.t < h["t1"]]

    def moves_words(self, tr: dict) -> list[str]:
        """Cada pieza que va con ese motor, y a qué velocidad si se sabe."""
        _mid, cid, m = ME.find(self.doc, tr["on"])
        did, speed = ME.driver_of(self.doc, tr["on"])["id"], A.motor(self.doc, tr)
        ratio, out = m.ratios(did), []
        for k in sorted(ME.moved(m, did), key=lambda k: (k != cid, k not in ratio, k not in m.card["wheels"], m.names[k])):
            teeth = m.card["wheels"].get(k, {}).get("teeth")
            name = m.names[k] + (f" · {teeth} dientes" if teeth and "dientes" not in m.names[k] else "")
            if speed["speed"] and (k in ratio or k == cid):
                r = ratio.get(k, 1.0)
                name += f"  —  {speed['speed'] * abs(r):.3g} {speed['unit']}".replace(".", ",") + (" al revés" if r < 0 else "")
            out.append(name)
        return out

    def pick_motor(self, nid: str) -> None:
        if not self._filling:
            self.stage.select([nid] if nid else [])

    def _speed(self, d: dict, v: float) -> None:
        A.set_speed(d, self._on, v, A.motor(d, A.track(d, self._on))["way"])

    def _turn_round(self, d: dict) -> None:
        nid = self.picked()[0]
        m = A.motor(d, A.track(d, nid))
        if m["speed"] is None:
            raise M.CinemaError("Este motor está hecho a mano: cambia sus puntos.")
        A.set_speed(d, nid, m["speed"], -m["way"])

    def add_motor(self) -> None:
        nid = next(iter(self.picked()), "")
        if not nid or not self.doc["shots"]:
            self.say("Toca antes la pieza que hará girar el motor.")
            return
        self.player.stop()
        self.act("Poner un motor", A.set_motor, nid, 0, M.duration(self.doc))

    def remove_motor(self) -> None:
        nid = next(iter(self.picked()), "")
        tr = A.track(self.doc, nid) if nid else None
        if tr is None or tr["what"] != "motor":
            self.say("Toca antes la pieza que lleva el motor.")
            return
        self.act("Quitar el motor", A.remove, nid)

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
        self.l_limit.setText("Límite puesto en este ensayo." if own else "Sin topes: puede dar las vueltas que quieras." if lim == (None, None) else "Son los topes de Forms.")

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
        if self.open_page != "trace" or len(self.picked()) != 1 or self.ed._base is not None:
            return None
        key = (self.picked()[0], self.stamp)
        if self._trace[0] != key:
            self._trace = key, MT.trace(self.doc, self.sc, key[0])
        return self._trace[1]

    def _fill_trace(self) -> None:
        nid = self.picked()[0] if len(self.picked()) == 1 else ""
        self._choices(self.trace_of, self.mech_nodes(), nid, "Elige una pieza…")
        got = self.traced()
        self.l_trace.setText("Elígela aquí o tócala en la escena." if not nid else "Esa pieza no se mueve en este ensayo. Pon un motor que la lleve." if got is None else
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
            self.l_gap_least.setText(f"Lo más cerca en todo el ensayo: {say(g['least'])}, a {clock(g['at'])}")

    def _find_gap(self) -> None:
        if self.gone or self._gap_key is None or self.open_page != "measure" or self.player.playing:
            return
        if self._gap_work is not None:
            self.gap_soon.start()
            return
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
        if self.stage.sc is None:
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
