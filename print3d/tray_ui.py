"""«Bandeja» en tres dimensiones (láminas Impresion3D y Impresion3D3, D-369): mover, girar, subir, meter en un hueco, apilar y colocar solas (Qt).

- Lo que se calcula (huecos, torres, repartos) va en el otro hilo y sale como **propuesta**: no cambia el trabajo hasta que se acepta.
- Lo movido, girado o subido a mano manda; lo que lleva «No mover» no lo toca nadie.
- El trabajo se guarda siempre; para imprimir, antes hay que arreglar los choques.
"""
from __future__ import annotations

import copy
import json

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QSlider, QStackedWidget, QVBoxLayout, QWidget

import shell_inside_old as OLD
import theme as T
import ui as UI
import workspaces.view_kit as VK

from . import job as J
from . import picture as PI
from . import plate as PL
from . import stage as S
from . import ui_kit as U
from .pages import StagePage, act, head

MODES = (("move", "Mover"), ("turn", "Girar"), ("up", "Subir"), ("nest", "Meter en un hueco"), ("stack", "Apilar"))
TINTS = ("#B7EE6A", "#7FC4DE", "#E2B56A", "#E59BB8", "#B9A5F0", "#8FD8B4")          # cada pieza, de un color en los dibujos de las propuestas
SPLIT = "#F0A030"
THEME_FIXED = ("TINTS", "SPLIT")      # cada pieza, de su color: igual de noche y de día


class Slide(QWidget):
    """Un regulador con su valor a la derecha. `live(v)` mientras se arrastra; `done(v)` al soltar o con el teclado."""

    def __init__(self, name: str, val: float, lo: float, hi: float, step: float, done, live=None, unit: str = "mm"):
        super().__init__()
        self.step, self.unit = step, unit
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.top = U.line(name, "")
        self.bar = QSlider(Qt.Horizontal)
        self.bar.setAccessibleName(name)
        self.bar.setRange(round(lo / step), max(round(lo / step), round(hi / step)))
        self.wait = QTimer(self, singleShot=True, interval=350, timeout=lambda: done(self.value()))
        self.show_value(val)

        def moved(_n):
            self.top.value.setText(f"{U.num(self.value(), 2)} {unit}")
            if live:
                live(self.value())
            if not self.bar.isSliderDown():
                self.wait.start()
        self.bar.valueChanged.connect(moved)
        self.bar.sliderReleased.connect(self.wait.start)
        lay.addWidget(self.top)
        lay.addWidget(self.bar)

    def value(self) -> float:
        return round(self.bar.value() * self.step, 3)

    def show_value(self, v: float) -> None:
        self.bar.blockSignals(True)
        self.bar.setValue(round(v / self.step))
        self.bar.blockSignals(False)
        self.top.value.setText(f"{U.num(v, 2)} {self.unit}")


class TrayPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        self.node, self.said, self.left, self.mode = "", "", [], "move"
        self.pick_no, self.whole = 0, False                                  # qué hueco se enseña; y si se ve entera o cortada
        self._slim = False
        self.per: dict[str, int] = {}                                        # cuántas por torre
        self.sep: float | None = None
        self.tilt, self.tall, self.chosen = False, None, None
        self.asked: dict = {}                                                # lo que se está calculando o ya se sabe: {clave: resultado | {"wait"} | {"error"}}
        self.b_place = act("Colocar solas", self.ask_place, tip="Propone dos repartos y los compara. Las que llevan «No mover» se quedan.")
        self.tabs = {k: UI.chip(n) for k, n in MODES}
        for k, b in self.tabs.items():
            b.clicked.connect(lambda _=False, k=k: self.set_mode(k))
        self.b_top = UI.chip("Desde arriba", checkable=False)
        self.b_top.clicked.connect(lambda: view.stage.from_top())
        self.b_fit = UI.chip("Encuadrar", checkable=False)
        self.b_fit.clicked.connect(lambda: view.stage.look())
        self.b_whole = UI.chip("Ver entera")
        self.b_whole.clicked.connect(self._see_whole)
        self.trays = QHBoxLayout()
        self.trays.setSpacing(6)
        h = self.bar(*self.tabs.values())
        h.addStretch(1)
        for b in (self.b_whole, self.b_top, self.b_fit, self.b_place):
            h.addWidget(b)
        self._row = [*self.tabs.values(), self.b_whole, self.b_top, self.b_fit, self.b_place]
        self.trays_row = QWidget()
        self.trays_row.setLayout(self.trays)
        self.trays.setContentsMargins(0, 0, 0, 0)
        self.tools_lay.addWidget(self.trays_row, 0, Qt.AlignLeft)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.hold)
        w = QWidget()
        g = QVBoxLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(VK.note("Son propuestas: luego mueves lo que quieras.", "muted"))
        row = QHBoxLayout()
        row.setSpacing(12)
        self.cards = [U.Choice(view.color, "En una planta", "Todas apoyadas en la base"), U.Choice(view.color, "Aprovechando la altura", "Giradas y unas sobre otras")]
        for i, c in enumerate(self.cards):
            c.clicked.connect(lambda _=False, i=i: self._choose(i))
            row.addWidget(c, 1)
        g.addLayout(row, 1)
        self.stack.addWidget(w)
        self.lay.addWidget(self.stack, 1)
        self.low = QWidget()
        self.foot = QHBoxLayout(self.low)
        self.foot.setContentsMargins(0, 0, 0, 0)
        self.foot.setSpacing(24)
        self.lay.addWidget(self.low)
        view.stage.turned.connect(self._ringed)
        view.stage.raised.connect(self._raised)
        view.stage.grabbed.connect(self._grabbed)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._tight)

    def has_low(self) -> bool:
        return self.foot.count() > 0

    def fit_tools(self, room: int) -> None:
        self._tight(room)

    def _tight(self, room: int = 0) -> None:
        """Con el marco nuevo la letra es mayor: si la fila de arriba no cabe, sus botones van con menos margen («Meter en un hueco» se cortaba)."""
        framed = bool(OLD.tone(self, ""))
        if self._slim and not framed:
            self._slim = False
            for b in self._row:
                b.setStyleSheet("")
        if not room and self.v.air.on:
            return                                                     # lo mide quien coloca lo que flota
        on = framed and sum(b.sizeHint().width() + 6 + 16 * self._slim for b in self._row if not b.isHidden()) > (room or self.width()) - 24
        if self._slim and not on and framed:
            self._slim = False
            for b in self._row:
                b.setStyleSheet("")
        if on and not self._slim:
            self._slim = True
            for b in self._row:
                b.setStyleSheet("padding: 0 4px;")

    def first_node(self, pid: str) -> str:
        d, k = self.v.doc, self.v.tray
        for i in (k, *range(len(d["trays"]))):
            for o in d["trays"][i] if i < len(d["trays"]) else ():
                if o["id"] == pid:
                    self.v.tray = i
                    return f"{pid}:{o['copy']}"
        return ""

    def _item(self) -> dict | None:
        d, k = self.v.doc, self.v.tray
        return next((o for o in (d["trays"][k] if k < len(d["trays"]) else ()) if f"{o['id']}:{o['copy']}" == self.node), None)

    def _try(self, fn, label: str) -> None:
        try:
            got = fn(self.v.doc, self.v.printer())
        except ValueError:
            return                                                     # la página dice qué falta
        self.left = got["left"]
        self.v.commit(label)

    def arrive(self) -> None:
        """Al entrar, lo que no tiene sitio se coloca; lo ya puesto no se mueve."""
        if J.unplaced(self.v.doc):
            self._try(J.put_new, "Colocar en la bandeja")
        if self._item() is None and self.v.cur:
            self.node = self.first_node(self.v.cur)

    # ---------------------------------------------------------------- herramientas
    def set_mode(self, m: str) -> None:
        self.mode, self.pick_no = m, 0
        self.v._show_page()

    def ask_place(self) -> None:
        self.set_mode("move" if self.mode == "place" else "place")

    def leave(self) -> None:
        """Al cambiar de página, el visor vuelve a su ser."""
        st = self.v.stage
        st.grip, st.dots = None, []

    def place(self) -> None:
        self._try(J.place, "Colocar solas")

    def move(self, node: str, dx: float, dy: float) -> None:
        self.node = node
        o, d = self._item(), self.v.doc
        if o and not o["locked"]:
            for q in [o] if not o.get("tower") else [q for q in d["trays"][self.v.tray] if q.get("tower") == o["tower"] and q["id"] == o["id"]]:       # una torre va entera
                q["x"], q["y"] = round(q["x"] + dx, 2), round(q["y"] + dy, 2)
            self.v.commit("Mover en la bandeja")

    def _solve(self, key: str, fn, text: str) -> dict:
        """`fn()` en el otro hilo, una vez por clave. {"wait": True} mientras tanto; {"error": texto} si no se puede."""
        if key not in self.asked:
            v = self.v
            while len(self.asked) > 30:
                self.asked.pop(next(iter(self.asked)))
            self.asked[key] = {"wait": True}

            def end(got):
                self.asked[key] = got
                v._show_page()

            def bad(e):
                self.asked[key] = {"error": v.says(e)}
                v._show_page()
            v.run.go("tray:" + key[:4], fn, end, text, bad, first=True)
        return self.asked[key]

    def stopped(self) -> None:
        """Se ha cancelado lo que se estaba calculando."""
        self.asked = {k: g for k, g in self.asked.items() if not g.get("wait")}

    def _ctx(self) -> str:
        """Lo que cambia una propuesta: las piezas, dónde están, la máquina y el material."""
        d, pr, mt = self.v.doc, self.v.printer(), self.v.material()
        return json.dumps([[J.signature(x) + str(x["qty"]) + str(x["fill"]) for x in d["pieces"]], d["trays"], d["gap_mm"], {k: pr.get(k) for k in sorted(pr) if k not in ("modified", "name")},
                           mt.get("density"), mt.get("exposure_s"), mt.get("bottom_exposure_s"), mt.get("bottom_layers")], sort_keys=True)

    def _change(self, label: str, **kw) -> None:
        o = self._item()
        if o:
            o.update(kw)
            self.v.commit(label)

    def go(self, k: int) -> None:
        self.v.tray = k
        d = self.v.doc
        if d["trays"][k]:
            o = d["trays"][k][0]
            self.node, self.v.cur = f"{o['id']}:{o['copy']}", o["id"]
            self.v.strip.set_current(o["id"])
        self.v._show_page()

    # ---------------------------------------------------------------- lo que se ve
    def refresh(self) -> None:
        v, d, pr = self.v, self.v.doc, self.v.printer()
        x, st = v.piece(), self.take(movable=self.mode in ("move", "turn", "up"))
        VK.clear_layout(self.trays)
        VK.clear_layout(self.foot)
        st.marks, st.dots, st.grip = [], [], None
        for k, b in self.tabs.items():
            b.setChecked(k == self.mode)
        self.b_whole.setVisible(self.mode == "nest")
        self.b_whole.setChecked(self.whole)
        self.b_place.setText("Volver a la bandeja" if self.mode == "place" else "Colocar solas")
        self.stack.setCurrentIndex(1 if self.mode == "place" else 0)
        if x is None:
            return
        try:
            PL.bed(pr)
        except ValueError:
            for b in (*self.tabs.values(), self.b_place, self.b_top, self.b_fit):
                b.setEnabled(False)
            st.caption = ""
            st.show_pieces([])
            self.side.fill(head("BANDEJA"), U.Notice("warn", "Faltan las medidas de tu impresora", "Sin ellas no sé si las piezas caben.",
                                                     (("Completar la ficha…", lambda: v.edit_card("printer", pr or None)),)))
            return
        self.b_place.setEnabled(True)
        for b in (*self.tabs.values(), self.b_top, self.b_fit):
            b.setEnabled(True)
        resin = pr["kind"] == "resin"
        word = "Cuba" if resin else "Bandeja"
        if self._item() is None:
            self.node = self.first_node(v.cur)
        for k in range(len(d["trays"])):
            b = UI.chip(f"{word} {k + 1}")
            b.setChecked(k == v.tray)
            b.clicked.connect(lambda _=False, k=k: self.go(k))
            self.trays.addWidget(b)
        self.trays_row.setVisible(len(d["trays"]) > 1 and self.mode != "place")
        if self.mode in ("place", "nest", "stack"):
            {"place": self._place, "nest": self._nest, "stack": self._stack}[self.mode](resin, word)
            return
        items, late = self._items()
        st.fixed = {f"{o['id']}:{o['copy']}" for tr in d["trays"] for o in tr if o["locked"]}
        st.show_pieces(items, bed=(pr["x_mm"], pr["y_mm"]), lit=self.node)
        st.caption = "Preparando las piezas…" if late else {"turn": "Arrastra un aro para girarla", "up": "Arrastra la flecha para subirla"}.get(self.mode, "Propuesta: puedes mover cualquiera")
        got = v.found_of(v.tray)
        st.marks = [(str(n + 1), T.DANGER, np.array(c["at"][len(c["at"]) // 2:][:1])) for n, c in enumerate((got or {}).get("clash", ())[:9])]
        st.dots = [p for c in (got or {}).get("clash", ()) for p in c["at"]]
        if self.mode in ("turn", "up"):
            self._grip()
            self._turn_side(x, resin, word)
        else:
            self._totals(resin)
            self._side(x, resin, word)

    def show_tray(self, caption: str) -> None:
        """La bandeja tal cual en el visor de otra página."""
        v, pr = self.v, self.v.printer()
        items, late = self._items()
        v.stage.marks = []
        v.stage.show_pieces(items, bed=(pr["x_mm"], pr["y_mm"]))
        v.stage.caption = "Preparando las piezas…" if late else caption

    def _items(self) -> tuple[list[dict], bool]:
        v, d = self.v, self.v.doc
        items, late = [], False
        for o in d["trays"][v.tray] if v.tray < len(d["trays"]) else ():
            y = J.piece(d, o["id"])
            prims = v.prims_for(y, False, v._show_page)
            if prims is None:
                late = True
                continue
            r, at = PL.pose(o, y["size"])
            items.append({"node": f"{o['id']}:{o['copy']}", "prims": prims, "rot": r, "at": at})
        return items, late

    def _notices(self, resin: bool, word: str) -> list:
        v, d = self.v, self.v.doc
        out = []
        lost = J.unplaced(d)
        if lost:
            why = {(o["id"], o["copy"]): o["why"] for o in self.left}
            names = dict.fromkeys(J.piece(d, i)["name"] + (f": {why[(i, c)].lower()}" if (i, c) in why else "") for i, c in lost)
            big = {i for i, _c in lost if any(r["key"] == "fits" for r in (v.review_of(J.piece(d, i)) or {}).get("issues", ()))}
            tip = ". Prueba otra postura en Revisar. Si no cabe en ninguna, hazla más pequeña o tráela en trozos" if big else ""
            out.append(U.Notice("bad", f"{len(lost)} sin sitio", "; ".join(names) + tip, (("Colocarlas", lambda: self._try(J.put_new, "Colocar en la bandeja")),)))
        if v.tray < len(d["trays"]) and d["trays"][v.tray]:
            off, got = J.outside(d, v.tray, v.printer()), v.found_of(v.tray)
            if off:
                names = dict.fromkeys(J.piece(d, k[0])["name"] for k in off)
                out.append(U.Notice("bad", "Se sale de la zona", ", ".join(names)))
            if got is None:
                out.append(U.Notice("info", "Mirando si se tocan…"))
            for n, c in enumerate((got or {}).get("clash", ())[:4]):
                out.append(U.Notice("bad", "Dos piezas " + J.HOW[c["how"]], f"{J.names(d, [c['a'], c['b']])}: saldrían pegadas.",
                                    (("Separarlas", lambda c=c: self.separate([[c["a"], c["b"]]])), ("Ir al sitio", lambda c=c: v.stage.go_to(c["at"][0]))), str(n + 1)))
            if len((got or {}).get("clash", ())) > 4:
                out.append(VK.note(f"Y {len(got['clash']) - 4} choques más.", "muted"))
            for s in (got or {}).get("stuck", ()):
                if not s["meant"]:
                    more = (f"{J.names(d, s['who'][:1])}, dentro de {J.names(d, s['who'][1:])}. No hemos encontrado por dónde sacarla." if s["how"] == "inside" else
                            f"{J.names(d, s['who'])}. No se tocan, pero no hemos encontrado por dónde sacarlas.")
                    out.append(U.Notice("bad", "Quedaría encerrada" if s["how"] == "inside" else "Quedarían como una cadena", more, (("Separarlas", lambda s=s: self.separate([s["who"][:2]])), ("Es a propósito", lambda s=s: self._mean(s)))))
            if got and got["close"]:
                c = got["close"][0]
                out.append(U.Notice("warn", "Van muy juntas", f"{J.names(d, [c['a'], c['b']])}: {U.num(c['mm'])} mm" + (f", y {len(got['close']) - 1} más" if len(got["close"]) > 1 else ""),
                                    (("Separarlas", lambda: self.separate([[c["a"], c["b"]] for c in got["close"]])),)))
            if got is not None and not (lost or off or got["close"] or got["clash"] or got["stuck"]):
                n = sum(len(t) for t in d["trays"])
                out.append(U.Notice("ok", "Cabe" if n == 1 else f"Caben las {n}", f"En {len(d['trays'])} {word.lower()}s" if len(d["trays"]) > 1 else "No se toca ninguna" if n > 1 else ""))
        bad = J.blocked(d, v.tray, v.review_of) if v.tray < len(d["trays"]) else []
        if bad:
            x = J.piece(d, bad[0][0])
            out.append(U.Notice("bad", f"{x['name']} no se puede preparar", bad[0][1], (("Revisar", lambda: (v.pick(x["id"]), v.frame.go("review"))),)))
        waxes = [x for x in d["pieces"] if x["no_hollow"]]
        if waxes and resin:
            out.append(U.Notice("info", f"{waxes[0]['name']}: no se vacía", waxes[0]["no_hollow"]))
        return out

    def _side(self, x: dict, resin: bool, word: str) -> None:
        v, d, o = self.v, self.v.doc, self._item()
        qty = U.Counter("Copias", 1, J.MOST)
        qty.set(x["qty"])
        qty.changed.connect(self._qty)
        gap = self._gap_row()
        h = x["hollow"]
        rows = [head(x["name"].upper()), U.line("Medida", U.size(x["size"])), U.line("Vaciado", f"pared {U.num(h['wall'])} mm" if h else "No") if resin else None, U.line("Copias", qty)]
        if o:
            lock = UI.chip("No mover")
            lock.setChecked(o["locked"])
            lock.clicked.connect(lambda on: self._change("No mover", locked=bool(on)))
            rows.append(UI.flow([act("Girar 90°", lambda: self.turn(0, 0, 90), on=not o["locked"]), lock, act("Quitar", v.remove, tip="Quita la pieza y sus copias del trabajo. Ctrl+Z la devuelve.")]))
        pr = v.printer()
        rows += [head(word.upper()), U.line("Zona", f"{U.num(pr['x_mm'])} × {U.num(pr['y_mm'])} × {U.num(pr['z_mm'])} mm"), gap, *self._notices(resin, word)]
        on = v.tray < len(d["trays"]) and bool(d["trays"][v.tray]) and not v.run.busy("export")
        got = v.found_of(v.tray) or {"clash": [], "stuck": []}                     # mientras se mira, quien manda es `view.gate`
        why = J.stops(d, v.tray, pr, v.review_of, got) if on else []
        on, tip = on and not why, "\n".join(why[:4])
        two = QWidget()
        two_l = QHBoxLayout(two)
        two_l.setContentsMargins(0, 0, 0, 0)
        two_l.addWidget(act("Guardar 3MF", lambda: v.save_as(".3mf"), tip=tip, on=on))
        two_l.addWidget(act("STL", lambda: v.save_as(".stl"), tip=tip, on=on))
        broken = [[c["a"], c["b"]] for c in got["clash"]] + [s["who"][:2] for s in got["stuck"] if not s["meant"]]
        if broken:
            rows += [VK.note("Se guarda siempre. Para imprimirla, arregla antes los choques.", "muted"), act("Separar todas", lambda: self.separate(broken), "primary")]
        rows += [act("Abrir en mi programa ›", v.open_in_program, "ghost" if broken else "primary", tip or "Guarda la bandeja y la abre con el programa que Windows tenga para los 3MF", on), two]
        if self.said:
            rows.append(VK.note(self.said, "muted"))
        rows.append(VK.note("PhootFlow prepara la bandeja. No enciende la impresora. Los soportes los pone, por ahora, tu programa.", "faint"))
        self.side.fill(*rows)

    def _mean(self, s: dict) -> None:
        self.v.doc["meant"].append(s["key"])
        self.v.commit("Enganchadas a propósito")

    def _qty(self, n: int) -> None:
        J.set_qty(self.v.doc, self.v.piece(), n)
        try:
            self.left = J.put_new(self.v.doc, self.v.printer())["left"]
        except ValueError:
            pass
        self.v.commit("Copias", key="qty:" + self.v.cur)

    def _gap_row(self) -> Slide:
        now = self.v.doc["gap_mm"]
        return Slide("Entre piezas", now, 0, max(20, now), 0.1, self._gap)

    def _gap(self, n: float) -> None:
        self.v.doc["gap_mm"] = float(n)
        self.v.commit("Separación", key="gap")

    def _totals(self, resin: bool) -> None:
        v, d = self.v, self.v.doc
        plastic = {x["id"]: v.plastic_of(x) for x in d["pieces"]}
        pr, mt = v.printer(), v.material()
        got = J.totals(d, v.tray, pr, mt, plastic)
        name = "Resina" if resin else "Material"
        if got["waiting"]:
            cells = [(name, "falta la boquilla" if not pr.get("nozzle_mm") else "calculando…", "")]
        else:
            grams = f" · {U.num(got['grams'], 0)} g" if got["grams"] else ""
            line = next((x for x in got["lines"] if x["what"] == "Material"), None)
            cells = [(name, U.cm3(got["cm3"] * 1000) + grams, "calculado, sin soportes")]
            cells.append(("Coste del material", U.money(line["value"]) if line else "—", line["how"] if line else "falta " + ("el precio" if mt else "elegir el material")))
            if resin:
                cells.append(("Tiempo", U.clock(got["seconds"]) if got["seconds"] else "—", "calculado con tus segundos" if got["seconds"] else "faltan datos en las fichas"))
            else:
                cells.append(("Tiempo", "—", "lo dirá tu programa"))
        found = v.found_of(v.tray)
        if found is not None:
            n = len(found["clash"])
            cells.append(("Choques", str(n) if n else "Ninguno", ""))
        for a, b, c in cells:
            self.foot.addWidget(U.cell(a, b, c))
        self.foot.addStretch(1)

    # ---------------------------------------------------------------- separar
    def separate(self, pairs: list) -> None:
        """Aparta lo justo las que se pisan. En el otro hilo; al acabar, un paso que se deshace."""
        v, doc, k, pr = self.v, copy.deepcopy(self.v.doc), self.v.tray, self.v.printer()
        before = J.tray_key(doc, k)

        def work():
            left = J.separate(doc, k, pr, v.solid_of, pairs)
            return left, doc["trays"][k]

        def end(got):
            left, tray = got
            if v.doc is None or v.doc["id"] != doc["id"] or k >= len(v.doc["trays"]) or J.tray_key(v.doc, k) != before:
                return                                                       # la bandeja ya es otra
            v.doc["trays"][k] = tray
            v.commit("Separar")
            if left:
                v._info(f"No hay sitio en esta bandeja para apartar {J.names(v.doc, left)}. Muévela, quita el «No mover» de alguna o usa «Colocar solas».")
        v.run.go("tray:sepa", work, end, "Buscando sitio", first=True)

    # ---------------------------------------------------------------- girar y subir
    def _center(self, o: dict, x: dict) -> tuple[np.ndarray, np.ndarray]:
        size = np.array(PL.extent(o, x["size"]))
        return np.array([o["x"], o["y"], o.get("z") or 0.0]) + size / 2, size

    def _most(self, size) -> float:
        return max(0.0, float(PL.bed(self.v.printer())[2] - size[2]))

    def _grip(self) -> None:
        o, x = self._item(), self.v.piece()
        if o is None or o["locked"]:
            return
        c, size = self._center(o, x)
        self.v.stage.grip = {"node": self.node, "what": self.mode, "deg": S.angles(J.rotation(o)), "rings": (2,) if x["hollow"] else (0, 1, 2), "center": c.tolist(),
                             "radius": float(np.linalg.norm(size)) / 2, "low": o.get("z") or 0.0, "beside": float(size[0]) / 2 + 6, "most": self._most(size)}

    def _ringed(self, node: str, deg) -> None:
        if self.mode == "turn" and node == self.node:
            self.turn_to(deg)

    def _raised(self, node: str, z: float) -> None:
        if node == self.node:
            self.lift(z)

    def _grabbed(self, v) -> None:
        if self.mode == "turn" and isinstance(v, list):
            for box, a in zip(getattr(self, "angle_boxes", ()), v):
                box.set(round(a))
        elif self.mode == "up" and not isinstance(v, list) and getattr(self, "high", None) is not None:
            self.high.show_value(v)

    def turn(self, *add) -> None:
        o = self._item()
        if o:
            if self.v.piece()["hollow"] or not (add[0] or add[1]):                # sobre sí misma, esté como esté
                self._pose(S.rotation((0, 0, add[2])) @ J.rotation(o), None)
            else:
                self.turn_to([a + b for a, b in zip(S.angles(J.rotation(o)), add)])

    def turn_to(self, deg) -> None:
        self._pose(S.rotation(deg), None)

    def lift(self, z: float) -> None:
        o = self._item()
        if o:
            self._pose(None, min(max(0.0, z), self._most(PL.extent(o, self.v.piece()["size"]))))

    def _pose(self, rot, z) -> None:
        """Girar o subir la copia elegida: su forma puede hacer falta por primera vez, así que va en el otro hilo."""
        v, o, x, node = self.v, self._item(), self.v.piece(), self.node
        if o is None or o["locked"]:
            return
        label = "Girar en la bandeja" if rot is not None else "Subir en la bandeja"

        def put(points):
            now = self._item() if self.node == node else None
            if now is None or v.piece() is not x and v.piece()["id"] != x["id"]:
                return
            J.pose_copy(v.piece(), now, points, rot, z)
            if rot is not None:                                              # que al girar no se salga de la máquina
                pr, size = v.printer(), PL.extent(now, x["size"])
                m = pr.get("margin_mm") or 0.0
                J.pose_copy(v.piece(), now, z=min(now.get("z") or 0.0, self._most(size)))
                for k, side in (("x", pr["x_mm"]), ("y", pr["y_mm"])):
                    i = "xy".index(k)
                    if size[i] <= side - 2 * m:
                        now[k] = round(min(max(now[k], m), side - m - size[i]), 3)
            v.commit(label, key=("turn:" if rot is not None else "up:") + node)
        if rot is None:
            put(None)
        elif getattr(v._solids.get(J.signature(x)), "_hull", None) is not None:      # ya se sabe: al momento
            put(v.solid_of(x).corners())
        else:
            y = copy.deepcopy(x)
            v.run.go("tray:pose", lambda: v.solid_of(y).corners(), put, "Girando", first=True)

    def _turn_side(self, x: dict, resin: bool, word: str) -> None:
        v, o, d = self.v, self._item(), self.v.doc
        self.high = None
        self.angle_boxes = []
        if o is None:
            self.side.fill(head("GIRAR" if self.mode == "turn" else "SUBIR"), U.Notice("info", "Elige una pieza de la bandeja"))
            return
        c, size = self._center(o, x)
        rows = [head(f"{x['name'].upper()} · {'GIRAR' if self.mode == 'turn' else 'SUBIR'}")]
        if o["locked"]:
            rows.append(U.Notice("info", "Lleva «No mover»", "Quítaselo para girarla o subirla.", (("Quitar «No mover»", lambda: self._change("No mover", locked=False)),)))
        deg, on = S.angles(J.rotation(o)), not o["locked"]
        for i, name in enumerate(("Adelante", "De lado", "Sobre sí")):
            box = U.Counter(name + ", en grados", -180, 180)
            box.set(round(deg[i]))
            box.setEnabled(on and (i == 2 or not x["hollow"]))
            box.changed.connect(lambda n, i=i: self.turn_to([n if k == i else a for k, a in enumerate(deg)]))
            self.angle_boxes.append(box)
            w = U.line(f"<span style='color:{S.RINGS[i]}'>●</span> {name} (°)", box)
            rows.append(w)
        if x["hollow"]:
            rows.append(U.Notice("info", "Va hueca: solo gira sobre sí", "Sus agujeros son para esta postura. Para inclinarla, cámbiala en «Revisar» y vuelve a vaciarla."))
        else:
            rows.append(UI.flow([act(n, lambda a=a: self.turn_to([a, 0, deg[2]]), on=on) for n, a in (("De pie", 0), ("Tumbada", 90), ("A 45°", 45))]))
        rows.append(head("ALTURA"))
        self.high = Slide("Sobre la base", o.get("z") or 0.0, 0, self._most(size), 0.5, self.lift, lambda z: self._live(z))
        self.high.setEnabled(on)
        rows += [self.high, act("Bajar hasta la base", lambda: self.lift(0), on=on and bool(o.get("z")))]
        rows += [head("QUÉ CAMBIA"), U.line("Alto total", f"{U.num(J.height(d, v.tray))} mm")]
        y, q = copy.deepcopy(x), dict(o)

        def weigh():
            from . import tower as TW
            s, limit = v.solid_of(y), v.printer().get("overhang_deg")
            limit = 45.0 if limit is None else limit
            r, at = PL.pose(q, y["size"])
            one = lambda r, at: TW.air([{"key": 0, "solid": s, "rot": r, "at": at}], limit)["mm3"]  # noqa: E731
            return {"now": one(r, at), "flat": one(np.eye(3), np.zeros(3))}
        got = self._solve("air:" + J.signature(x) + json.dumps([o.get("rot"), o["turned"], o.get("z"), v.printer().get("overhang_deg")]), weigh, "")
        if "now" in got:
            a, b = got["now"], got["flat"]
            same = abs(a - b) <= 0.05 * max(a, b, 1.0)
            w = U.line("Soportes", "los mismos" if same else "más" if a > b else "menos")
            w.setToolTip("Calculado por encima: el aire que queda debajo de lo que cuelga, frente a su postura de «Revisar»")
            if not same:
                w.value.setStyleSheet(f"color: {T.WARN if a > b else T.OK}; font-weight: 600;")
            rows.append(w)
        if o.get("z"):
            rows.append(U.Notice("info", "Va en el aire", "Necesita soportes para sostenerse. Los pone, por ahora, tu programa."))
        elif resin and self.mode == "turn":
            rows.append(U.Notice("info", "En resina, muchas veces va inclinada", "Así cada capa tiene menos superficie. A cambio, pide soportes."))
        rows += [n for n in self._notices(resin, word) if n.kind == "bad"]
        rows.append(act("Listo", lambda: self.set_mode("move"), "primary"))
        self.side.fill(*rows)
        found = v.found_of(v.tray)
        for cell in (("Piezas", "1", "elegida"), ("Alto", f"{U.num(size[2])} mm", f"de pie, {U.num(x['size'][2])}" if abs(size[2] - x["size"][2]) > 0.05 else ""),
                     ("Choques", "mirando…" if found is None else str(len(found["clash"])) if found["clash"] else "Ninguno", "")):
            self.foot.addWidget(U.cell(*cell))
        self.foot.addStretch(1)

    def _live(self, z: float) -> None:
        st = self.v.stage
        o = self._item()
        if o and st.sc:
            from render3d import scene as SC
            nd = SC.node(st.sc, self.node)
            if nd:
                m = np.array(nd["matrix"], float)
                m[1, 3] = PL.pose({**o, "z": z}, self.v.piece()["size"])[1][2]
                nd["matrix"] = m.tolist()
                if st.grip:
                    st.grip["low"] = z
                st.update()

    # ---------------------------------------------------------------- meter en un hueco
    def _see_whole(self, on: bool) -> None:
        self.whole = bool(on)
        self.v._show_page()

    def _show(self, doc: dict, caption: str, lit=(), cut: tuple | None = None, extra=None) -> None:
        """Una propuesta en el visor. `lit`: (id, copia) de las que se señalan; `cut`: la que se ve cortada por la mitad."""
        v, d, pr, items, late = self.v, doc, self.v.printer(), [], False
        for o in d["trays"][v.tray] if v.tray < len(d["trays"]) else ():
            y, key = J.piece(d, o["id"]), (o["id"], o["copy"])
            prims = v.prims_for(y, False, v._show_page)
            if prims is None:
                late = True
                continue
            r, at = PL.pose(o, y["size"])
            it = {"node": f"{o['id']}:{o['copy']}", "prims": prims, "rot": r, "at": at}
            if key == cut:
                mid = o["y"] + PL.extent(o, y["size"])[1] / 2
                k = "cut:" + J.signature(y) + json.dumps([r.tolist(), at.tolist()])
                got = self._solve(k, lambda prims=prims, r=r, at=at, mid=mid: {"prims": S.cut(prims, np.stack([r[0], r[2], -r[1]]), -(mid - at[1]))}, "")
                if "prims" in got:                                           # se quita la mitad de delante: se ve por dentro
                    it.update(prims=got["prims"], node="open:0")
            elif key in lit:
                it.update(node=f"lit:{o['id']}:{o['copy']}", prims=self._twin(prims), color=v.color)
            items.append(it)
            if extra:
                items += extra(o, y, prims, r, at)
        st = v.stage
        st.fixed, st.marks, st.dots, st.grip = set(), [], [], None
        st.show_pieces(items, bed=(pr["x_mm"], pr["y_mm"]))
        st.caption = "Preparando las piezas…" if late else caption

    def _twin(self, prims: list) -> list:
        """La misma malla con otro color: las listas van aparte para no pintar la de siempre."""
        key = id(prims)
        kept = getattr(self, "_twins", None)
        if kept is None or len(kept) > 60:
            kept = self._twins = {}
        if key not in kept or kept[key][0] is not prims:
            kept[key] = prims, [dict(q) for q in prims]
        return kept[key][1]

    def _nest(self, resin: bool, word: str) -> None:
        v, k, pr = self.v, self.v.tray, self.v.printer()
        doc = copy.deepcopy(v.doc)
        got = self._solve("nest" + str(k) + self._ctx(), lambda: {"rows": J.hollows(doc, k, pr, v.solid_of) if k < len(doc["trays"]) else []}, "Buscando huecos")
        gap = self._gap_row()
        if "rows" not in got or not got["rows"]:
            self._show(v.doc, "")
            tell = (U.Notice("info", "Buscando huecos…") if got.get("wait") else U.Notice("warn", "No se ha podido", got["error"]) if "error" in got else
                    U.Notice("info", "No hay ningún hueco que valga", "Busco piezas de esta bandeja que quepan dentro de otra entrando por arriba, con la separación que pides."))
            self.side.fill(head("METER EN UN HUECO"), tell, gap, act("Volver a la bandeja", lambda: self.set_mode("move"), "primary" if not got.get("wait") else "ghost"))
            return
        rows = got["rows"]
        h = rows[self.pick_no % len(rows)]
        host, who, n = J.piece(v.doc, h["host"][0]), J.piece(v.doc, h["who"]), len(h["items"])
        J.put_in(doc, k, h["items"])
        inside = {(o["id"], o["copy"]) for o in h["items"]}
        self._show(doc, "Propuesta" if self.whole else "Vista cortada: lo ves por dentro", inside, None if self.whole else h["host"])
        total = who["qty"]
        self.side.fill(head(f"DENTRO DE {host['name'].upper()}"), U.Notice("ok", f"{who['name']}: {'cabe' if n == 1 else 'caben'} {n}{f' de {total}' if total > n else ''}", "Ocupan un sitio que ya estaba gastado."),
                       gap, U.line("Levantadas del fondo", f"{U.num(h['up'])} mm"), head("PODRÁS SACARLAS"),
                       U.Notice("ok", "Salen por arriba", "Se han puesto entrando por ahí: nada las sujeta."),
                       U.Notice("warn", "Llevan soportes dentro", "Quitarlos ahí cuesta más." + ("" if resin else " Con filamento, prueba antes con una.")),
                       act("Probar otro hueco", self._next_hole, on=len(rows) > 1, tip="" if len(rows) > 1 else "Es el único que he encontrado"),
                       act("Dejarlas dentro", lambda: self._keep_nest(h), "primary"))
        for cell in (("Dentro", str(n), "calculado"), ("Alto", f"{U.num(J.height(doc, k))} mm", f"antes, {U.num(J.height(v.doc, k))}"), ("Choques", "—", "se miran al dejarlas")):
            self.foot.addWidget(U.cell(*cell))
        self.foot.addStretch(1)

    def _next_hole(self) -> None:
        self.pick_no += 1
        self.v._show_page()

    def _keep_nest(self, h: dict) -> None:
        J.put_in(self.v.doc, self.v.tray, h["items"])
        self.mode = "move"
        self.v.commit("Meter en un hueco")

    # ---------------------------------------------------------------- apilar
    def _sep(self, resin: bool) -> float:
        return self.sep if self.sep is not None else self.v.doc["gap_mm"] if resin else self.v.printer().get("layer_mm") or 0.2

    def _stack(self, resin: bool, word: str) -> None:
        v, d, pr = self.v, self.v.doc, self.v.printer()
        doc, sep = copy.deepcopy(d), self._sep(resin)
        per = {x["id"]: min(self.per.get(x["id"], 1), x["qty"]) for x in d["pieces"]}

        def work():
            from . import tower as TW
            ups = {x["id"]: J.tower_step(x, sep, v.solid_of) for x in doc["pieces"] if per[x["id"]] > 1}
            tall = {i: (min(per[i], TW.most(v.solid_of(J.piece(doc, i)), up, pr)), up) for i, up in ups.items()}
            got = J.stack(doc, pr, tall)
            return {"trays": doc["trays"], "left": got["left"], "tall": tall}
        any_up = any(n > 1 for n in per.values())
        got = self._solve("stac" + json.dumps([sorted(per.items()), sep]) + self._ctx(), work, "Apilando") if any_up else {}
        rows = [head("TORRES"), VK.note("Cuántas iguales van una sobre otra.", "muted")]
        for x in d["pieces"]:
            c = U.Counter(f"{x['name']}: por torre", 1, max(1, x["qty"]))
            c.set(per[x["id"]])
            c.changed.connect(lambda n, i=x["id"]: self._per(i, n))
            w = U.line(f"{x['name']} (de {x['qty']})", c)
            if x["qty"] < 2:
                w.setToolTip("Hacen falta al menos dos copias")
            rows.append(w)
        rows += [head("ENTRE UNA Y OTRA"), Slide("Separación", sep, 0.05 if not resin else 0.5, 3 if not resin else 20, 0.05 if not resin else 0.5, self._set_sep)]
        if resin:
            rows.append(U.Notice("warn", "Con resina, separadas de verdad", "Una capa fina no vale: se quedarían pegadas. Cada una necesita sus soportes."))
        else:
            layer = pr.get("layer_mm")
            rows.append(VK.note(f"Se parte de una capa ({U.num(layer or 0.2, 2)} mm), que es lo habitual. La cara que toca sale menos lisa. Con más hueco, tu programa lo llenará de soportes.", "muted"))
            rows.append(U.Notice("warn", "Prueba con dos primero", "Si la separación es poca, se quedan pegadas. Mira las capas en tu programa antes de imprimir."))
        rows.append(U.Notice("bad", "Si una se suelta, caen las de encima", "Cuanto más alta la torre, más riesgo."))
        if got.get("error"):
            rows.append(U.Notice("bad", "No se ha podido", got["error"]))
        ready = "trays" in got
        short = [J.piece(d, i)["name"] for i, (n, _u) in got.get("tall", {}).items() if n < per[i]]
        if short:
            rows.append(U.Notice("info", "No caben tantas en alto", ", ".join(short)))
        rows.append(act("Poner las torres", lambda: self._keep_stack(got), "primary", on=ready, tip="" if any_up else "Sube antes alguna cuenta a dos o más"))
        self.side.fill(*rows)
        show = {**d, "trays": got["trays"]} if ready else d
        k = min(v.tray, max(0, len(show["trays"]) - 1))

        def between(o, y, prims, r, at):
            if not (o.get("tower") and o.get("z")):
                return []
            twin = self._twin(self._twin(prims))                             # otra lista: el color de la capa que separa
            mid = np.array([o["x"], o["y"], 0]) + [*(np.array(PL.extent(o, y["size"])[:2]) / 2), 0]
            m = np.diag([0.998, 0.998, 1.0])
            return [{"node": f"sep-{o['id']}:{o['copy']}", "prims": twin, "rot": m @ r, "at": m @ (at - mid) + mid - [0, 0, sep], "color": SPLIT}]
        was, v.tray = v.tray, k
        try:
            self._show(show, "En naranja, lo que las separa" if ready else "Apilando…" if got.get("wait") else "", extra=between if ready and not resin else None)
        finally:
            v.tray = was
        if ready:
            t = show["trays"][k] if show["trays"] else []
            n = len({o["tower"] for o in t if o.get("tower")})
            for cell in (("Piezas", str(len(t)), f"{n} torre{'s' if n != 1 else ''}"), ("Alto", f"{U.num(J.height(show, k))} mm", f"antes, {U.num(max((J.height(d, i) for i in range(len(d['trays']))), default=0))}"),
                         (word + "s", str(len(show["trays"])), f"antes, {len(d['trays'])}")):
                self.foot.addWidget(U.cell(*cell))
            self.foot.addStretch(1)

    def _per(self, pid: str, n: int) -> None:
        self.per[pid] = n
        self.v._show_page()

    def _set_sep(self, mm: float) -> None:
        self.sep = mm
        self.v._show_page()

    def _keep_stack(self, got: dict) -> None:
        self.v.doc["trays"], self.left, self.mode = copy.deepcopy(got["trays"]), got["left"], "move"
        self.node = ""
        self.v.commit("Apilar")

    # ---------------------------------------------------------------- colocar solas
    def _place(self, resin: bool, word: str) -> None:
        v, d, pr, mt = self.v, self.v.doc, self.v.printer(), self.v.material()
        doc, tilt, tall = copy.deepcopy(d), self.tilt, self.tall
        plastic = {x["id"]: v.plastic_of(x) for x in d["pieces"]}
        colors = {x["id"]: TINTS[i % len(TINTS)] for i, x in enumerate(d["pieces"])}

        def work():
            got = J.compare(doc, pr, mt, v.solid_of, plastic, tilt, tall)
            for o in (got["flat"], got["high"]):
                o["pix"] = PI.tray(J.bodies({**doc, "trays": o["items"]}, 0, v.solid_of), (pr["x_mm"], pr["y_mm"]), 460, 330, colors) if o["items"] else None
            return got
        got = self._solve("plac" + json.dumps([tilt, tall, sorted(plastic.items(), key=str)], default=str) + self._ctx(), work, "Comparando los dos repartos")
        many, option = sum(x["qty"] for x in d["pieces"]), self._pick(got)
        for i, (c, o) in enumerate(zip(self.cards, (got.get("flat"), got.get("high")))):
            c.setChecked(i == option)
            c.setEnabled(o is not None)
            if o is None:
                c.tell(rows=[], pix=None, wait="Calculando…" if got.get("wait") else got["error"])
                continue
            if "drawn" not in o:
                o["drawn"] = None if o["pix"] is None else U.pixmap(o.pop("pix"), 1.0)
            runs = f"{o['trays']} {'tanda' if o['trays'] == 1 else 'tandas'}"
            cells = [("Piezas por tanda", str(o["most"]))]
            if resin:
                cells += [("Tiempo", U.clock(o["first"]) if o["first"] else "faltan datos"), ("Alto", f"{U.num(o['height'])} mm"),
                          (f"Para hacer {many}" if not o["left"] else f"Para hacer {o['count']}", runs + (f" · {U.clock(o['seconds'])}" if o["seconds"] else ""))]
            else:
                dens = mt.get("density")
                cells += [("Alto", f"{U.num(o['height'])} mm"), ("Filamento de las piezas", f"{U.num(o['mm3'] / 1000 * dens, 0)} g" if o["mm3"] and dens else "faltan datos"),
                          ("Filamento de soportes", ("0 g" if o["support_g"] < 0.5 else f"unos {U.num(o['support_g'], 0)} g") if o["support_g"] is not None else "faltan datos"),
                          (f"Para hacer {many}" if not o["left"] else f"Para hacer {o['count']}", runs)]
            c.tell(rows=cells, pix=o["drawn"], wait="" if o["drawn"] is not None else "No cabe ninguna")
        gap = self._gap_row()
        top = float(PL.bed(pr)[2])
        lean = UI.chip("Probar también tumbadas")
        lean.setChecked(tilt)
        lean.setToolTip("Tarda más, y cambia dónde llevan soportes. Las huecas no se tumban")
        lean.clicked.connect(self._set_tilt)
        rows = []
        if "say" in got:
            say, o = got["say"], (got["flat"], got["high"])[option]
            rows += [head("QUÉ GANAS EN ALTURA"), VK.note(" ".join(say["gain"]) or "Nada: ya caben igual en una planta.", "muted")]
            rows += [head("QUÉ CUESTA"), VK.note(" ".join(say["cost"]) or "Nada que se vea en los números.", "muted")]
            rows.append(U.Notice("ok", "Ninguna enganchada", "Todas entran por arriba, así que salen por arriba."))
            if say["worth"] is False and got["high"]["air"]["flying"]:
                rows.append(U.Notice("warn", "No siempre compensa llenarla", "Mira lo que se iría en soportes."))
            if o["left"]:
                names = dict.fromkeys(f"{J.piece(d, y['id'])['name']}: {y['why'].lower()}" for y in o["left"])
                rows.append(U.Notice("bad", f"{len(o['left'])} sin sitio", "; ".join(names)))
        elif got.get("wait"):
            rows.append(U.Notice("info", "Comparando los dos repartos…", "Puedes seguir en otra página."))
        else:
            rows.append(U.Notice("bad", "No se ha podido", got["error"]))
        rows += [head("COLOCAR"), gap, Slide("Hasta qué altura", min(tall or top, top), min(10, top), top, 1, self._set_tall), lean,
                 VK.note("Tiempo calculado con tus segundos, sin soportes." if resin else "Soportes calculados por encima. Las horas te las dirá tu programa.", "faint"),
                 act("Usar esta", lambda: self._use(got), "primary", on="say" in got and bool((got["flat"], got["high"])[option]["items"]))]
        self.side.fill(*rows)

    def _pick(self, got: dict) -> int:
        """La elegida; sin elegir, la altura solo si de verdad compensa."""
        return self.chosen if self.chosen is not None else int("say" in got and got["say"]["worth"] is not False)

    def _choose(self, i: int) -> None:
        self.chosen = i
        self.v._show_page()

    def _set_tilt(self, on: bool) -> None:
        self.tilt = bool(on)
        self.v._show_page()

    def _set_tall(self, mm: float) -> None:
        self.tall = None if mm >= float(PL.bed(self.v.printer())[2]) - 0.5 else mm
        self.v._show_page()

    def _use(self, got: dict) -> None:
        o, self.chosen = (got["flat"], got["high"])[self._pick(got)], None
        J.use(self.v.doc, o)
        self.left, self.mode, self.node, self.v.tray = o["left"], "move", "", 0
        self.v.commit("Colocar solas")
