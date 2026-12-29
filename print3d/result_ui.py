"""«Resultado» (lámina Impresion3D2, D-363): con resina, capa a capa y las imágenes; con filamento, lo que dijo el programa del usuario (Qt).

Las capas se miran en el otro hilo, con menos puntos que la pantalla (`SEE`): las del archivo las hace `raster.write` con todos.
"""
from __future__ import annotations

import copy

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSlider, QVBoxLayout, QWidget

import icons as I
import theme as T
import workspaces.view_kit as VK

from . import cards_ui as CU
from . import job as J
from . import plate as PL
from . import raster as RA
from . import stage as S
from . import ui_kit as U
from .pages import StagePage, act

SEE = 900                                    # puntos del lado mayor para mirar
CAP = 420                                    # y para la tapa del corte en 3D


class Screen(QWidget):
    """Lo que ilumina la pantalla en una capa."""

    def __init__(self):
        super().__init__()
        self.img, self.text = None, ""
        self.setMinimumSize(200, 130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Lo que ilumina la pantalla")

    def tell(self, img=None, text: str = "") -> None:
        self.text = text
        self.img = None if img is None else QImage(img.tobytes(), img.shape[1], img.shape[0], img.shape[1], QImage.Format_Grayscale8).copy()
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        if self.img is None or self.text:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.text)
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = min((self.width() - 2) / self.img.width(), (self.height() - 2) / self.img.height())
        w, h = self.img.width() * k, self.img.height() * k
        r = QRectF((self.width() - w) / 2, 1, w, h)
        p.drawImage(r, self.img)
        p.setPen(QColor(T.EDGE))
        p.drawRect(r)


class Layers:
    """Las capas de una bandeja, para mirarlas (en el otro hilo)."""

    def __init__(self, view, doc: dict, k: int, printer: dict):
        from . import save as SV
        self.items = [(o, J.piece(doc, o["id"])) for o in doc["trays"][k]]
        big = max(printer["x_mm"], printer["y_mm"])
        px = max(1, round(SEE * printer["x_mm"] / big)), max(1, round(SEE * printer["y_mm"] / big))
        self.st = RA.Stack(SV.meshes(J.output(view.cfg, doc, k)), {**printer, "mirror": None}, px=px)
        self.mirror = printer.get("mirror")
        self.prims = {x["id"]: S.shown(*view.mesh_of(x)) for x in {x["id"]: x for _o, x in self.items}.values()}
        self.count = self.st.count

    def at(self, n: int, color3d: bool = True) -> dict:
        """La capa n: su imagen y las piezas hasta ahí."""
        img = self.st.image(n)
        out = {"img": np.ascontiguousarray(img[:, ::-1]) if self.mirror else img, "layer": n, "mm": (n + 1) * self.st.layer}
        if not color3d:
            return out
        h, done, items = out["mm"], {}, []
        for o, x in self.items:
            r, d = PL.pose(o, x["size"])
            key = x["id"], np.round(r, 9).tobytes(), round(float(d[2]), 6)
            if key not in done:
                done[key] = S.cut(self.prims[x["id"]], r, h - float(d[2]))
            if done[key]:
                items.append({"node": f"{o['id']}:{o['copy']}", "prims": done[key], "rot": r, "at": d})
        top = S.cap(img, self.st.size, h)
        if top:
            items.append({"node": "cap:0", "prims": [top]})
        out["items"] = items
        return out


class ResultPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        self.n, self.key, self.got, self.shown, self.said, self.bad, self.jump = 0, "", None, None, "", "", 0
        self.wide = 0
        self.by_hand = self.by_ai = ""                         # de qué bandeja son las casillas a medias, y de quién
        mid = QHBoxLayout()
        mid.setSpacing(12)
        mid.addWidget(self.hold, 3)
        self.right = QWidget()
        r = QVBoxLayout(self.right)
        r.setContentsMargins(0, 0, 0, 0)
        r.addWidget(U.head("LO QUE ILUMINA LA PANTALLA"))
        self.screen = Screen()
        r.addWidget(self.screen, 1)
        self.about = VK.note("Blanco: se endurece. Negro: sigue líquido.", "muted")
        r.addWidget(self.about)
        mid.addWidget(self.right, 2)
        self.lay.addLayout(mid, 1)
        self.bottom = QWidget()
        h = QHBoxLayout(self.bottom)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.b_play = VK.button("", "ghost", "play", tip="Ver cómo crece")
        self.b_play.setFixedWidth(40)
        self.b_play.setAccessibleName("Ver cómo crece")
        self.b_play.clicked.connect(self.play)
        self.lab = QLabel()
        self.lab.setMinimumWidth(130)
        self.lab.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Capa")
        self.slider.valueChanged.connect(self._slid)
        self.high = QLabel()
        self.high.setObjectName("muted")
        self.b_warn = VK.button("Ir a los avisos")
        self.b_warn.clicked.connect(self.next_warning)
        for w in (self.b_play, self.lab):
            h.addWidget(w)
        h.addWidget(self.slider, 1)
        h.addWidget(self.high)
        h.addWidget(self.b_warn)
        self.low = QWidget()
        down = QVBoxLayout(self.low)
        down.setContentsMargins(0, 0, 0, 0)
        down.setSpacing(6)
        down.addWidget(self.bottom)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(24)
        down.addLayout(self.foot)
        self.lay.addWidget(self.low)
        self.mid, self.card = mid, None                        # con el marco nuevo, lo que ilumina la pantalla va en una tarjeta que flota
        self.timer = QTimer(self, interval=60, timeout=self._tick)

    # ---------------------------------------------------------------- con el marco nuevo
    def has_tools(self) -> bool:
        return False

    def has_low(self) -> bool:
        return self.foot.count() > 0

    def low_wide(self) -> int:
        return 780 if not self.bottom.isHidden() else 0

    def float_over(self, free: tuple) -> None:
        l, t, r, b = free
        if self.card is None:
            from shell_frame import Group
            self.card = g = Group(self.v, "Lo que ilumina la pantalla")
            g.setProperty("assistantAvoid", True)
            QVBoxLayout(g).setContentsMargins(14, 10, 14, 12)
            g.layout().addWidget(self.right)
        W, H, on = self.v.width(), self.v.height(), self.v.printer().get("kind") == "resin" and not self.bottom.isHidden()
        self.card.setVisible(on)
        if on:
            pr = self.v.printer()
            w = min(420, (W - l - r) * 2 // 5)
            h = min(H - t - b, round((w - 28) * (pr.get("y_mm") or 1) / (pr.get("x_mm") or 1)) + 84)
            self.card.setGeometry(W - r - w, t, w, max(200, h))
        self.wide = self.card.width() + 14 if on else 0

    def free(self) -> tuple:
        l, t, r, b = super().free()
        return l, t, r + self.wide, b

    def raise_own(self) -> None:
        if self.card is not None and not self.card.isHidden():
            self.card.raise_()

    def back(self) -> None:
        """El marco nuevo se apaga: la tarjeta vuelve al lado del visor."""
        if self.card is not None:
            self.mid.addWidget(self.right, 2)
            self.card.shade.deleteLater()
            self.card.deleteLater()
            self.card, self.wide = None, 0

    # ---------------------------------------------------------------- capas
    def hideEvent(self, e) -> None:
        self.stop()
        if self.card is not None:
            self.card.hide()
        super().hideEvent(e)

    def stop(self) -> None:
        self.timer.stop()
        self.b_play.setIcon(I.icon("play", 16))

    def play(self) -> None:
        if self.timer.isActive():
            self.stop()
            return
        if self.got is None:
            return
        if self.n >= self.got.count - 1:
            self.slider.setValue(0)
        self.b_play.setIcon(I.icon("pause", 16))
        self.timer.start()

    def _tick(self) -> None:
        if self.got is None or self.n >= self.got.count - 1:
            self.stop()
        elif not self.v.run.busy("layer"):                     # va al paso que dé el equipo
            self.slider.setValue(min(self.got.count - 1, self.n + max(1, self.got.count // 150)))

    def _slid(self, n: int) -> None:
        self.n = n
        self._say()
        self.look()

    def _say(self) -> None:
        if self.got is not None:
            self.lab.setText(f"Capa {self.n + 1} de {self.got.count}")
            self.high.setText(f"{U.num((self.n + 1) * self.got.st.layer)} mm de alto")

    def look(self) -> None:
        got, n = self.got, self.n
        if got is None or self.shown and self.shown["layer"] == n:
            return

        def end(out):
            if got is self.got:
                self.shown = out
                self._draw()
                if self.n != out["layer"]:
                    self.look()
        if not self.v.run.busy("layer"):                       # al acabar pide la última
            self.v.run.go("layer", lambda: got.at(n), end, "", first=True)

    def _draw(self) -> None:
        if self.shown is None or self.v.frame.current() != "result":
            return
        self.screen.tell(self.shown["img"])
        st, pr = self.take(), self.v.printer()
        st.marks, st.caption = [], "Hasta aquí ha crecido"
        st.show_pieces(self.shown["items"], bed=(pr["x_mm"], pr["y_mm"]), lit="cap:0")

    def warnings(self) -> list[dict]:
        """Los avisos de las piezas de esta bandeja, con la capa en la que caen: [{"layer", "text"}]."""
        v, d, out = self.v, self.v.doc, []
        if self.got is None:
            return out
        for o in d["trays"][v.tray]:
            x = J.piece(d, o["id"])
            if o["copy"]:
                continue
            r, t = PL.pose(o, x["size"])
            for i in v.warns(x):
                if len(i["at"]):
                    z = float((np.asarray(i["at"], float) @ r.T + t)[:, 2].min())
                    out.append({"layer": min(self.got.count - 1, max(0, int(z / self.got.st.layer))), "text": f"{x['name']}: {i['text']}"})
        return sorted(out, key=lambda w: w["layer"])

    def next_warning(self) -> None:
        rows = self.warnings()
        if rows:
            w = rows[self.jump % len(rows)]
            self.jump += 1
            self.stop()
            self.slider.setValue(w["layer"])
            self.said = w["text"]
            self.v._show_page()

    def _prepare(self, pr: dict) -> None:
        """Prepara las capas de la bandeja que se ve, una vez por cada cambio."""
        v, d = self.v, self.v.doc
        key = J.tray_key(d, v.tray) + str([pr.get(k) for k in ("x_mm", "y_mm", "z_mm", "layer_mm", "mirror")])
        if key == self.key:
            return
        self.key, self.got, self.shown, self.bad, self.said = key, None, None, "", ""
        self.stop()
        doc, k = copy.deepcopy(d), v.tray

        def end(got):
            if key != self.key:
                return
            self.got = got
            self.slider.blockSignals(True)
            self.slider.setRange(0, got.count - 1)
            self.slider.setValue(round(0.6 * (got.count - 1)))
            self.slider.blockSignals(False)
            self.n = self.slider.value()
            self._say()
            self.look()
            v._show_page()

        def bad(e):
            if key == self.key:
                self.bad = v.says(e)
                v._show_page()
        v.run.go("layers", lambda: Layers(v, doc, k, pr), end, "Preparando las capas", bad, first=True)

    # ---------------------------------------------------------------- lo que se ve
    def refresh(self) -> None:
        v, d, pr = self.v, self.v.doc, self.v.printer()
        VK.clear_layout(self.foot)
        has = v.tray < len(d["trays"]) and bool(d["trays"][v.tray])
        resin = pr.get("kind") == "resin"
        ready = has and all(pr.get(k) for k in ("x_mm", "y_mm", "z_mm", "layer_mm")) if resin else has and all(pr.get(k) for k in ("x_mm", "y_mm", "z_mm"))
        self.right.setVisible(resin)
        self.bottom.setVisible(resin)
        if not ready:
            self.key, self.got, self.shown = "", None, None
            st = self.take()
            st.marks, st.caption = [], ""
            st.show_pieces([])
            self.screen.tell()
            for w in (self.b_play, self.slider, self.b_warn):
                w.setEnabled(False)
            if not has:
                self.side.fill(U.head("RESULTADO"), U.Notice("info", "Antes, coloca las piezas", "Aquí se ve la bandeja ya preparada.", (("Ir a la bandeja", lambda: v.frame.go("tray")),)))
            else:
                self.side.fill(U.head("RESULTADO"), U.Notice("warn", "Faltan datos de tu impresora", "Sin sus medidas y su altura de capa no se puede calcular.",
                                                              (("Completar la ficha…", lambda: v.edit_card("printer", pr or None)),)))
            return
        if v.found_of(v.tray) is None:
            why = ["Mirando si se tocan…"]
        else:
            why = J.stops(d, v.tray, pr, v.review_of, v.found_of(v.tray))
        bill = J.bill(d, v.tray, pr, v.material(), {x["id"]: v.plastic_of(x) for x in d["pieces"]})
        busy = v.run.busy("export")
        (self._resin if resin else self._filament)(bill, why, busy)
        self._cells(bill, resin)

    def _cost(self, bill: dict, name: str) -> list:
        lines = {x["what"]: x for x in bill.get("lines", ())}
        out = [U.head("COSTE")]
        for what, label, none in (("Material", name, "sin precio"), ("Luz", "Luz eléctrica", "sin precio"), ("Uso de la impresora", "Máquina", "sin precio")):
            row = U.line(label, U.money(lines[what]["value"]) if what in lines else none)
            if what in lines:
                row.setToolTip(lines[what]["how"])
            else:
                row.value.setStyleSheet(f"color: {T.WARN}; font-weight: 600;")
            out.append(row)
        out.append(U.line("Calculado", U.money(bill["total"]) if bill.get("total") is not None else "—"))
        if bill["lack"]:
            lab = QLabel("Incompleto: falta " + ", ".join(bill["lack"]) + ".")
            lab.setWordWrap(True)
            lab.setStyleSheet(f"color: {T.WARN};")
            out.append(lab)
        return out

    def _resin(self, bill: dict, why: list[str], busy: bool) -> None:
        v, pr = self.v, self.v.printer()
        self._prepare(pr)
        warned = self.warnings()
        for w in (self.b_play, self.slider):
            w.setEnabled(self.got is not None)
        self.b_warn.setEnabled(bool(warned))
        if self.bad:
            self.screen.tell(text=self.bad)
            st = self.take()
            st.marks, st.caption = [], ""
            st.show_pieces([])
        elif self.shown is None:
            self.screen.tell(text="Preparando las capas…")
            self.take().caption = "Preparando las capas…"
        else:
            self._draw()
        lack = RA.missing(pr)
        rows = [*self._cost(bill, "Resina"), U.head("ANTES DE GUARDAR")]
        if why:
            rows.append(U.Notice("info" if v.found_of(v.tray) is None else "bad", "No se puede imprimir así" if v.found_of(v.tray) is not None else why[0],
                                 "" if v.found_of(v.tray) is None else " ".join(why[:3]), (("Ir a la bandeja", lambda: v.frame.go("tray")),)))
        rows.append(U.Notice("warn", "No llevan soportes", "Las capas salen tal como están las piezas. Si alguna los necesita, ponlos en tu programa."))
        if pr.get("mirror") is None:
            rows.append(U.Notice("warn", "¿Sale al revés?", "Tu ficha no dice si pide la imagen en espejo.", (("Mirarlo en la ficha", lambda: v.edit_card("printer", pr)),)))
        on = not why and not busy
        rows += [act("Abrir en mi programa ›", v.open_in_program, "primary", "\n".join(why[:4]) or "Guarda la bandeja y la abre con el programa que Windows tenga para los 3MF", on),
                 act("Guardar las capas como imágenes", v.save_layers, tip="\n".join(why[:4]) or ("Falta en la ficha: " + ", ".join(lack) if lack else "Un .zip con una imagen por capa"),
                     on=on and not lack)]
        if lack:
            rows.append(U.Notice("info", "Para las imágenes falta un dato" if len(lack) == 1 else "Para las imágenes faltan datos", ", ".join(lack),
                                 (("Completar la ficha…", lambda: v.edit_card("printer", pr)),)))
        if self.said:
            rows.append(VK.note(self.said, "muted"))
        rows.append(VK.note("Al guardar, se vuelve a abrir el archivo y se compara con las piezas. Es una imagen por capa, no el formato de tu impresora. Aún no se ha impreso ninguna.", "faint"))
        self.side.fill(*rows)

    def _filament(self, bill: dict, why: list[str], busy: bool) -> None:
        v, d, told = self.v, self.v.doc, bill["told"]
        self.key, self.got, self.shown = "", None, None
        self.take()
        v.plate.show_tray("Así la recibe tu programa")
        opened = v.opened == J.tray_key(d, v.tray)
        rows = [U.head("CON FILAMENTO, EN DOS PASOS"),
                U.Notice("ok" if opened or told else "info", "Ábrela en tu programa" if not (opened or told) else "Abierta en tu programa", "Allí se cortan las capas y se ponen los soportes."),
                U.Notice("ok" if told else "info", "Copia aquí lo que te diga", "Así queda guardado el coste con datos de tu programa.")]
        if why:
            rows.append(U.Notice("info" if v.found_of(v.tray) is None else "bad", "No se puede imprimir así" if v.found_of(v.tray) is not None else why[0],
                                 "" if v.found_of(v.tray) is None else " ".join(why[:3]), (("Ir a la bandeja", lambda: v.frame.go("tray")),)))
        now = getattr(self, "typed", None)
        key = J._result_key(d, v.tray)
        if now is None or now[0] != key:
            now = self.typed = [key, CU.says(told["hours"] or None) if told else "", CU.says(told["grams"] or None) if told else ""]
        self.boxes = []
        for i, (label, unit) in enumerate((("Horas", "h"), ("Gramos", "g")), 1):
            e = QLineEdit(now[i])
            e.setPlaceholderText("Escribir…")
            e.setAccessibleName(label)
            e.setFixedWidth(90)
            e.textEdited.connect(lambda t, i=i: self._typed(i, t))
            self.boxes.append(e)
            rows.append(U.line(f"{label} ({unit})", e))
        if self.by_ai == key:
            rows.append(U.Notice("warn", "Escrito por la IA, sin guardar", "Compruébalo con lo que dice tu programa."))
        rows += self._cost(bill, "Filamento")
        a = act("Guardar el resultado", self.keep_result, "primary" if opened or told else "ghost", on=self._numbers() is not None)
        self.b_keep = a
        b = act("Abrir otra vez en mi programa" if opened or told else "Abrir en mi programa ›", v.open_in_program, "ghost" if opened or told else "primary", "\n".join(why[:4]), not why and not busy)
        rows += [a, b] if opened or told else [b, a]
        if self.said:
            rows.append(VK.note(self.said, "muted"))
        self.side.fill(*rows)

    def propose(self, hours: float, grams: float) -> None:
        """Lo que la IA escribe por la persona, en las casillas y sin guardar. Lo que haya a medias no se pisa."""
        key = J._result_key(self.v.doc, self.v.tray)
        if self.by_hand == key:
            raise ValueError("la persona está escribiendo ahí: espera a que lo guarde")
        self.typed, self.by_ai = [key, CU.says(hours or None), CU.says(grams or None)], key
        self.v._show_page()

    def _typed(self, i: int, text: str) -> None:
        self.typed[i], self.by_hand = text, self.typed[0]
        self.b_keep.setEnabled(self._numbers() is not None)

    def _numbers(self) -> tuple | None:
        out = []
        for t, most in zip(self.typed[1:], (1e4, 1e6)):
            try:
                v = float(t.strip().replace(",", ".") or 0)
            except ValueError:
                return None
            if not 0 <= v <= most:
                return None
            out.append(v)
        return tuple(out) if any(out) else None

    def keep_result(self) -> None:
        got = self._numbers()
        if got:
            J.set_result(self.v.doc, self.v.tray, *got)
            self.by_hand = self.by_ai = ""
            self.v.commit("Guardar el resultado")

    def _cells(self, bill: dict, resin: bool) -> None:
        told = bill["told"]
        if bill["waiting"]:
            cells = [("Material", "calculando…" if self.v.printer().get("nozzle_mm") else "falta la boquilla", "")]
        elif resin:
            cells = [("Resina", U.cm3(bill["cm3"] * 1000), "calculada, sin soportes"),
                     ("Tiempo", U.clock(bill["seconds"]) if bill["seconds"] else "—", "calculado con tus segundos" if bill["seconds"] else "faltan datos en las fichas"),
                     ("Capas", str(self.got.count) if self.got else "—", f"de {CU.says(self.v.printer()['layer_mm'])} mm")]
        else:
            grams, before = bill.get("grams"), bill.get("before") if told else None
            cells = [("Material", f"{U.num(grams, 0)} g" if grams else U.cm3(bill["cm3"] * 1000), "lo dijo tu programa" if told and told["grams"] else "calculado, sin soportes"),
                     ("Tiempo", U.clock(told["hours"] * 3600) if told and told["hours"] else "—", "lo dijo tu programa" if told and told["hours"] else "lo dirá tu programa")]
            if before:
                cells.append(("Antes calculé", f"{U.num(before, 0)} g", "sin soportes"))
        for a, b, c in cells:
            self.foot.addWidget(U.cell(a, b, c))
        self.foot.addStretch(1)
