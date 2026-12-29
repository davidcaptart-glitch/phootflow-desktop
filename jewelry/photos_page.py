"""Joyería › Fotos (Qt, lámina D-368): todas las variantes a la vez, y una en grande, de cerca o dando la vuelta. Las hace `photos` en su hilo.

Lo que se ve en la rejilla es el visor (al momento); lo que se guarda es la foto de verdad, con «Imagen de diseño» encima.
"""
from __future__ import annotations

import os
import shutil

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QFrame, QGridLayout, QLabel, QMenu, QProgressBar, QScrollArea, QSizePolicy, QStackedWidget, QWidget

import theme as T
import ui as UI
import workspaces.view_kit as VK

from . import photos as P
from . import pieces as PC
from . import rings as R
from . import stones as ST
from . import ui_kit as U
from . import worn as WN
from .gems_side import GEMS
from .pages import Side, column

METALS = (("y", "Oro"), ("r", "Oro rosa"), ("w", "Oro blanco"), ("silver925", "Plata"), ("platinum950", "Platino"))


class Shot(QAbstractButton):
    """Una variante: su imagen llena la celda y su nombre va encima."""

    def __init__(self, color: str, text: str, height: int):
        super().__init__()
        self.color, self.pix, self.ok = color, None, False
        self.done = None                                       # la medida a la que se ha hecho su imagen
        self.setText(text)
        self.setAccessibleName(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self.setMinimumWidth(60)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Verla en grande")

    def set_pic(self, pix: QPixmap | None) -> None:
        self.pix = pix
        if pix is not None and not pix.isNull():
            self.back = pix.copy(0, 0, 1, 1).toImage().pixelColor(0, 0)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r, path = QRectF(self.rect()).adjusted(1, 1, -1, -1), QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.fillPath(path, QColor(T.SURFACE_2))
        if self.pix is not None and not self.pix.isNull():
            p.save()
            p.setClipPath(path)
            s = self.pix.deviceIndependentSize()
            p.fillPath(path, self.back)
            k = min(r.width() / s.width(), r.height() / s.height())      # la joya entera, también en una celda apaisada
            p.drawPixmap(QRectF(r.center().x() - s.width() * k / 2, r.center().y() - s.height() * k / 2, s.width() * k, s.height() * k), self.pix, QRectF(self.pix.rect()))
            p.restore()
        f = p.font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        text = ("✓ " if self.ok else "") + self.text()
        text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(r.width() - 26))
        q = QRectF(r.x() + 6, r.bottom() - 25, p.fontMetrics().horizontalAdvance(text) + 14, 19)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.INK))
        p.setOpacity(0.86)
        p.drawRoundedRect(q, 6, 6)
        p.setOpacity(1)
        p.setPen(QColor(T.WHITE))
        p.drawText(q, Qt.AlignCenter, text)
        on = self.isChecked()
        p.setPen(QColor(self.color if on else T.EDGE_HOVER if self.underMouse() or self.hasFocus() else T.LINE))
        pen = p.pen()
        pen.setWidth(2 if on or self.hasFocus() else 1)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


class Big(QLabel):
    """La foto grande, entera dentro de su hueco."""

    def __init__(self):
        super().__init__()
        self.im: QImage | None = None
        self.back = T.SURFACE
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setMinimumHeight(200)
        self.setAccessibleName("La foto, como va a salir")

    def set(self, im: QImage | None, back: str) -> None:
        self.im, self.back = im, back
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(self.back))
        if self.im is None or self.im.isNull():
            return
        k = min(self.width() / self.im.width(), self.height() / self.im.height())
        w, h = self.im.width() * k, self.im.height() * k
        p.drawImage(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self.im)


class WornBox(QWidget):
    """La grande y las otras dos al lado. Tocar una pequeña la pone en grande."""
    resized = Signal()

    def __init__(self, color: str):
        super().__init__()
        self.big, self.of = "main", {}
        for k, t in WN.VIEWS.items():
            b = self.of[k] = Shot(color, t, 100)
            b.setParent(self)
            b.setMinimumHeight(60)
            b.setMaximumHeight(16777215)
            b.clicked.connect(lambda _=False, k=k: self.pick(k))
        self.of["main"].setChecked(True)

    def pick(self, k: str) -> None:
        self.big = k
        for x, b in self.of.items():
            b.setChecked(x == k)
        self._lay()
        self.resized.emit()

    def _lay(self) -> None:
        w, h, g = self.width() - 32, self.height() - 30, 12
        a = round((w - g) * 0.66)
        self.of[self.big].setGeometry(16, 15, a, h)
        for i, k in enumerate(k for k in self.of if k != self.big):
            half = (h - g) // 2
            self.of[k].setGeometry(16 + a + g, 15 + i * (half + g), w - g - a, half)

    def sizes(self) -> dict[str, tuple[int, int]]:
        k = self.devicePixelRatioF()
        return {x: (max(64, round(self.of[x].width() * k)), max(64, round(self.of[x].height() * k))) for x in [self.big, *(x for x in self.of if x != self.big)]}

    def resizeEvent(self, _e) -> None:
        self._lay()
        self.resized.emit()


def chip_row(color: str, items: list, fn, one: bool = True) -> tuple[QWidget, dict]:
    group, by = QButtonGroup(), {}
    group.setExclusive(one)
    for k, t in items:
        b = by[k] = UI.chip(t)
        group.addButton(b)
        b.clicked.connect(lambda _=False, k=k: fn(k))
    w = UI.flow(list(by.values()))
    w.group = group
    return w, by


class PhotosPage(QStackedWidget):
    def __init__(self, view):
        super().__init__()
        self.v, c = view, view.color
        self.metals, self.gems, self.kind, self.back, self.out = ["y", "r", "w", "silver925"], ["diamond", "sapphire", "ruby"], "whole", "warm", "web"
        self.zoom, self.light, self.yaw, self.seconds, self.turn = 3.0, 0.0, P.YAW, 6, "tall"
        self.cur: dict | None = None                           # el anillo de la foto grande
        self.cells: list[tuple[Shot, dict]] = []
        self.cache: dict = {}
        self.busy = ""
        self.live = QTimer(self, interval=0, timeout=self._draw_one)
        self.fit = QTimer(self, singleShot=True, interval=120, timeout=self._fit)
        self.fine = QTimer(self, singleShot=True, interval=500, timeout=self._fine)
        # --- todas
        self.every, v = column(margins=(18, 14, 18, 12), spacing=10)
        h = QLabel("Todas a la vez")
        h.setObjectName("h1")
        v.addWidget(U.row(h, U.plain("Misma luz y mismo sitio: solo cambia la joya"), None, U.act("Ver una grande", lambda: self.show_big(self.v.ring))))
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.hold = QWidget()
        self.grid = QGridLayout(self.hold)
        self.grid.setContentsMargins(0, 0, 4, 0)
        self.grid.setSpacing(8)
        scroll.setWidget(self.hold)
        v.addWidget(scroll, 1)
        self.addWidget(self.every)
        # --- una
        self.one, v = column(spacing=0)
        self.seg = U.Segments(c, list(P.KINDS.items()))
        self.seg.picked.connect(self.set_kind)
        bar = U.row(self.seg, None, U.act("‹ Todas", lambda: self.show_big(None)))
        bar.layout().setContentsMargins(12, 8, 12, 8)
        v.addWidget(bar)
        self.big = Big()
        v.addWidget(self.big, 1)
        self.strip, s = column(margins=(12, 8, 12, 10), spacing=6)
        self.t_strip = U.title("")
        s.addWidget(self.t_strip)
        self.turns = [Shot(c, f"{round(45 * i)}°", 78) for i in range(8)]
        for i, b in enumerate(self.turns):
            b.setToolTip("Hacer la foto desde aquí")
            b.clicked.connect(lambda _=False, i=i: self._from(P.YAW + 45 * i))
        s.addWidget(U.row(*self.turns, spacing=6))
        v.addWidget(self.strip)
        self.addWidget(self.one)
        # --- puesta en el maniquí
        self.shirt, self.on, self.trouble, self._shown = "navy", False, "", None
        self.worn = WornBox(c)
        self.addWidget(self.worn)
        self.again = QTimer(self, singleShot=True, interval=250, timeout=self._dress)
        self.worn.resized.connect(self.again.start)
        self.side = Side()

    # ------------------------------------------------------------------ qué sale
    def _metal(self, k: str) -> str:
        return f"gold{'585' if '585' in self.v.ring['metal'] else '750'}{k}" if k in "yrw" else k

    def variants(self) -> list[dict]:
        r = self.v.ring
        return [P.variant(r, self._metal(m), g) for g in (self.gems if r["stone"] else [None]) for m, _t in METALS if m in self.metals]

    def current(self) -> bool:
        """¿La foto grande es la del anillo elegido en Diseño?"""
        return self.cur is not None and P.signature(self.cur) == P.signature(self.v.ring)

    def _flip(self, box: list, k: str) -> None:
        if k in box and len(box) > 1:                          # siempre queda una
            box.remove(k)
        elif k not in box:
            box.append(k)
        self.refresh()

    def set_kind(self, k: str) -> None:
        self.kind = k
        self.refresh()

    def _set(self, key: str, value) -> None:
        setattr(self, key, value)
        self.refresh()

    def _from(self, yaw: float) -> None:
        self.yaw = yaw
        self.refresh()

    def show_big(self, ring: dict | None) -> None:
        self.cur = ring and R.clean(ring)
        self.setCurrentWidget(self.one if ring else self.every)
        self.refresh()

    # ------------------------------------------------------------------ pintar
    def refresh(self) -> None:
        if self.on and self.v.ring is not None and WN.possible(self.v.ring):
            self.setCurrentWidget(self.worn)
            self._worn()
        elif self.currentWidget() is self.worn:
            self.setCurrentWidget(self.every)
            self._grid()
        elif self.currentWidget() is self.one:
            if self._stale():
                self.cur = R.clean(self.v.ring)
            self._one()
        else:
            self._grid()
        self.v.next_step()

    def _stale(self) -> bool:
        """El anillo ha cambiado (no solo de metal o de piedra) desde que se eligió la foto grande."""
        same = P.variant(self.v.ring, self.cur["metal"], self.cur["stone"] and self.cur["stone"]["gem"])
        return P.signature(same) != P.signature(self.cur)

    def _grid(self) -> None:
        VK.clear_layout(self.grid)
        self.cells = []
        rows, cols = self.variants(), sum(m in self.metals for m, _t in METALS)
        wide, tall = self._cell(len(rows), cols)
        for i, r in enumerate(rows):
            b = Shot(self.v.color, P.title(r), tall)
            b.setChecked(P.signature(r) == P.signature(self.v.ring))
            b.clicked.connect(lambda _=False, r=r: self.show_big(r))
            self.grid.addWidget(b, i // cols, i % cols)
            self.cells.append((b, r))
        for c in range(8):
            self.grid.setColumnStretch(c, int(c < cols))
        self.grid.setRowStretch(len(rows) // max(cols, 1) + 1, 1)
        self.live.start()
        self._grid_side(len(rows))

    def _cell(self, n: int, cols: int) -> tuple[int, int]:
        """El tamaño de cada foto: la rejilla llena la página y, si no caben, se desliza."""
        port, lines = self.scroll.viewport(), max(1, -(-n // max(cols, 1)))
        wide = max(60, (port.width() - 4 - 8 * (cols - 1)) // max(cols, 1))
        return wide, max(136, min(round(wide * 1.35), (port.height() - 8 * lines) // lines))

    def _fit(self) -> None:
        """La ventana ha cambiado de tamaño: las fotos también, y se vuelven a hacer a su medida."""
        if self.cells and self.currentWidget() is self.every:
            _w, tall = self._cell(len(self.cells), sum(m in self.metals for m, _t in METALS))
            if any(b.height() != tall for b, _r in self.cells):
                for b, _r in self.cells:
                    b.setFixedHeight(tall)
                    b.done = None
                self.live.start()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.fit.start()

    def _quick(self, ring: dict, kind: str, yaw: float, w: int, h: int) -> QPixmap | None:
        """La imagen del visor, guardada para no repetirla."""
        key = (P.signature(ring), bool(self.v.solved(self.v.ring)), kind, round(yaw), self.back, w, h, round(self.zoom, 2) if kind == "close" else 0, round(self.light, 2))
        if key not in self.cache:
            sc = P.scene(ring, self.back, self.v.parts("finished")[0])
            s = P.shot(sc, ring, "close" if kind == "close" else "whole", self.zoom, size=(w, h), yaw=yaw)
            im = self.v.stage.picture(sc, w, h, cam=P.SH.camera(s), light=self.light)
            if im.isNull():
                return None
            while len(self.cache) > 150:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = QPixmap.fromImage(im)
        return self.cache[key]

    def _draw_one(self) -> None:
        """Una por vuelta: la ventana sigue respondiendo mientras se llena la rejilla."""
        if not self.isVisible() or self.currentWidget() is self.worn:
            self.live.stop()
            return
        if self.currentWidget() is self.every:
            for b, r in self.cells:
                if b.done is None:
                    k = max(1.0, 440 / max(b.width(), 1))      # nunca más pequeña que antes; y a pasos, para aprovechar las ya hechas
                    w, h = (max(40, 40 * round(x * k / 40)) for x in (b.width(), b.height()))
                    b.done = (w, h)
                    b.set_pic(self._quick(r, self.kind, P.YAW, w, h) or QPixmap())
                    return
        else:
            for i, b in enumerate(self.turns):
                if b.pix is None:
                    b.set_pic(self._quick(self.cur, "whole", P.YAW + 45 * i, 200, 150) or QPixmap())
                    return
        self.live.stop()

    def _backs(self) -> QWidget:
        out = []
        for k, (name, hexa) in P.BACKS.items():
            b = UI.chip("")
            b.setFixedSize(30, 30)
            b.setChecked(k == self.back)
            b.setAccessibleName("Fondo " + name.lower())
            b.setToolTip(name)
            b.setStyleSheet(f"QPushButton {{ background: {hexa}; border: {'3px solid ' + self.v.color if k == self.back else '1px solid ' + T.EDGE_HOVER}; border-radius: 9px; }}")
            b.clicked.connect(lambda _=False, k=k: self._set("back", k))
            out.append(b)
        return U.row(*out, None)

    def _doing(self) -> list[QWidget]:
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        self.bar, self.said = bar, U.plain(self.busy)
        return [self.said, bar]

    def next(self) -> tuple:
        """La acción principal, fija abajo a la derecha."""
        if self.busy:
            return "Cancelar", self.cancel
        if self.on and self.currentWidget() is self.worn:
            return ("Hacer las 3 fotos", self.make_worn) if WN.ready() and not self.trouble else ("", None)
        film = self.kind == "turn"
        if self.currentWidget() is self.one:
            return ("Guardar el vídeo" if film else "Guardar la foto"), self.save_one
        n = len(self.variants())
        return (f"Hacer {'los' if film else 'las'} {n}" if n > 1 else "Hacer el vídeo" if film else "Hacer la foto"), self.make_all

    def _grid_side(self, n: int) -> None:
        wide = self.v.ring["stone"] is not None
        m, by = chip_row(self.v.color, list(METALS), lambda k: self._flip(self.metals, k), False)
        for k, b in by.items():
            b.setChecked(k in self.metals)
        out = [*self._where(), U.title("Metales"), m]
        if wide:
            keys = [*GEMS, *(g for g in self.gems if g not in GEMS)]
            g, by = chip_row(self.v.color, [(k, ST.gem(k)["name"]) for k in keys], lambda k: self._flip(self.gems, k), False)
            for k, b in by.items():
                b.setChecked(k in self.gems)
            more = VK.button("Otra piedra", "flat")
            menu = QMenu(more)
            for x in ST.gems():
                if x["id"] not in keys:
                    menu.addAction(x["name"], lambda k=x["id"]: self._flip(self.gems, k))
            more.setMenu(menu)
            out += [U.title("Piedras"), g, U.row(more, None)]
        k, by = chip_row(self.v.color, list(P.KINDS.items()), self.set_kind)
        by[self.kind].setChecked(True)
        out += [U.title("Foto"), k, U.title("Fondo"), self._backs()]
        if self.kind != "turn":
            s, by = chip_row(self.v.color, [(k, t) for k, (t, _n) in P.SIZES.items()], lambda k: self._set("out", k))
            by[self.out].setChecked(True)
            out += [U.title("Tamaño"), s]
        else:
            out.append(VK.note("Un vídeo tarda bastante más que una foto: puedes seguir con otra cosa mientras."))
        if self.busy:
            out += self._doing()
        else:
            what = "vídeos" if self.kind == "turn" else "fotos"
            out.append(U.line("Salen", f"{n} {what}" if n > 1 else "1 " + what[:-1]))
        self.side.fill(*out)

    # ------------------------------------------------------------------ puesta en el maniquí
    def _where(self) -> list[QWidget]:
        """«Dónde»: en el maniquí o sola. Un anillo, de momento, solo."""
        if not WN.possible(self.v.ring):
            return []
        w, by = chip_row(self.v.color, [("on", WN.WHERE[self.v.ring["kind"]]), ("", "Sin maniquí")], lambda k: self._set("on", bool(k)))
        by["on" if self.on else ""].setChecked(True)
        return [U.title("Dónde"), w]

    def _worn(self) -> None:
        self.again.start()
        c, r = self.v.color, self.v.ring
        out = [U.strong("Verla puesta", 17), VK.note("A su tamaño real, sobre un maniquí gris con camiseta. No es una persona."), *self._where()]
        if not WN.ready():
            out.append(U.Notice("info", "Falta el maniquí", "Es el cuerpo 3D de MakeHuman, de uso libre (CC0). Se baja una vez, 45 MB, y vale también para TATTOO, FASHION y SCULPT."))
            if self.busy:
                out += self._doing()
            else:
                out.append(U.row(U.act("Bajarlo", self.fetch, "primary"), None))
            self.side.fill(*out)
            return
        if r["kind"] == "pendant":
            w, by = chip_row(c, [(n, f"{n // 10} cm") for n in WN.CHAINS], lambda n: self.v.edit(lambda x: x.update(size=float(n)), "La cadena"))
            if r["size"] in by:
                by[r["size"]].setChecked(True)
            out += [U.title("La cadena"), w, VK.note("La cadena de la foto es solo un ejemplo: no va en la joya.")]
        elif r["kind"] == "bracelet":
            out += [U.title("La muñeca"), U.line("Contorno", PC.sized(r).split(" de ")[-1]), VK.note("Es la muñeca que has puesto arriba: el brazo del maniquí se ajusta a ella."
                                                                                                                 if r["base"] not in ("links", "plate") else
                                                                                                                 "En la foto el brazo sale hasta un 8 % más fino: aquí la cadena no se amolda, y puesta sí.")]
        b = VK.button(WN.SHIRTS[self.shirt][0])
        m = QMenu(b)
        for k, (t, _h) in WN.SHIRTS.items():
            m.addAction(t, lambda k=k: self._set("shirt", k))
        b.setMenu(m)
        if r["kind"] != "bracelet":                             # en la muñeca no se ve
            out += [U.title("El maniquí"), U.row(U.plain("Camiseta"), None, b)]
        out += [U.title("Fondo"), self._backs(), U.title("La foto"), U.line("Lleva escrito", P.LABEL)]
        if self.trouble:
            out.append(U.Notice("warn", "Así no se puede poner", self.trouble))
        elif self.busy:
            out += self._doing()
        else:
            out.append(U.Notice("info", "¿Con una persona?", "Haz tú las fotos y retócalas en STUDIO."))
        self.side.fill(*out)

    def _dress(self) -> None:
        """Pinta las tres, si han cambiado."""
        if self.currentWidget() is not self.worn or not self.isVisible() or not WN.ready() or self.busy:
            return
        r, sizes = R.clean(self.v.ring), self.worn.sizes()
        key = (P.signature(r), bool(self.v.solved(r)), self.shirt, self.back, tuple(sizes.items()))
        if key == self._shown:
            return
        self._shown = key
        for k in WN.VIEWS:
            self.worn.of[k].setText(WN.said(r, k))
            self.worn.of[k].setAccessibleName(WN.said(r, k))

        def each(k, im):
            self.worn.of[k].set_pic(QPixmap.fromImage(im))
            if self.trouble:
                self.trouble = ""
                self.refresh()

        def bad(e):
            self.trouble = self.v.says(e)
            for b in self.worn.of.values():
                b.set_pic(None)
            self.refresh()
        self.v.worn(r, self.shirt, P.BACKS[self.back][1], sizes, each, bad)

    def make_worn(self) -> None:
        d = self.v.ask_folder("¿Dónde guardo las fotos?")
        if d:
            parts, size = self.v.parts("finished")[0], self.out if self.out != "clear" else "print"
            tasks = [P.worn_task(self.v.ring, parts, k, d, self.shirt, self.back, size, self.v.doc["name"]) for k in WN.VIEWS]
            self.run(tasks, lambda got: self.v.given(got, f"Hecho: {len(got)} en «{os.path.basename(d)}»"))

    def fetch(self) -> None:
        """Baja el cuerpo común; solo cuando se pide."""
        from body3d import source as BS

        def run(stop):
            BS.install(progress=lambda a, b: self.v.photo.tell(stop, self._say, a / max(b, 1)), cancelled=stop.is_set)

        def end(_r):
            self.busy = ""
            self.refresh()
        self.busy = "Bajando el maniquí… Solo esta vez."
        self.refresh()
        self.v.photo.go("shoot", run, end, "Bajando el maniquí", self._bad)

    # ------------------------------------------------------------------ la grande
    def _one(self) -> None:
        self.seg.set(self.kind)
        self.t_strip.setText(("Por dónde empieza la vuelta" if self.kind == "turn" else "Por dónde se mira").upper())
        near = [round((self.yaw - P.YAW) / 45) % 8 == i for i in range(8)]
        for b, on in zip(self.turns, near):
            b.setChecked(on)
            b.set_pic(None)
        self.live.start()
        self._big()
        self._one_side()

    def _big(self) -> None:
        side = max(400, min(900, self.big.height() or 500))
        self.big.set(None, P.BACKS[self.back][1])
        q = self._quick(self.cur, self.kind, self.yaw, side, side)
        if q is not None:
            self.big.set(q.toImage(), P.BACKS[self.back][1])
        self.fine.start()

    def _shot(self, side: int) -> tuple[dict, dict]:
        sc = P.scene(self.cur, self.back, self.v.parts("finished")[0])
        return sc, P.shot(sc, self.cur, "close" if self.kind == "close" else "whole", self.zoom, self.light, (side, side), yaw=self.yaw)

    def _fine(self) -> None:
        """Con la mano quieta, la foto como saldrá."""
        if self.currentWidget() is not self.one or not self.isVisible() or self.busy:
            return
        sc, s = self._shot(max(400, min(900, self.big.height())))
        back = P.BACKS[self.back][1]
        self.v.still("fine", sc, s, lambda im: self.big.set(im, back))

    def _dial(self, key: str, x: float) -> None:
        setattr(self, key, x)
        self._big()

    def _one_side(self) -> None:
        c, here = self.v.color, self.current()
        out = [U.title(P.title(self.cur))]
        if self.kind == "close":
            z = U.Dial(c, "Acercar", *P.ZOOM, 0.1, "veces")
            z.set(self.zoom)
            z.moved.connect(lambda x: self._dial("zoom", x))
            z.done.connect(lambda x: self._dial("zoom", x))
            out.append(z)
        lamp = U.Dial(c, "Luz", -1.0, 1.0, 0.1, "")
        lamp.set(self.light)
        lamp.moved.connect(lambda x: self._dial("light", x))
        lamp.done.connect(lambda x: self._dial("light", x))
        out += [lamp, U.title("Fondo"), self._backs()]
        if self.kind == "turn":
            a, b = VK.button(f"{self.seconds} segundos"), VK.button(P.TURNS[self.turn][0])
            ma, mb = QMenu(a), QMenu(b)
            for n in P.SECONDS:
                ma.addAction(f"{n} segundos", lambda n=n: self._set("seconds", n))
            for k, (t, _s) in P.TURNS.items():
                mb.addAction(t, lambda k=k: self._set("turn", k))
            a.setMenu(ma)
            b.setMenu(mb)
            out += [U.title("La vuelta"), U.row(a, b)]
        else:
            s, by = chip_row(c, [(k, t) for k, (t, _n) in P.SIZES.items()], lambda k: self._set("out", k))
            by[self.out].setChecked(True)
            out += [U.title("Tamaño"), s]
        out.append(U.title("Dónde va"))
        b = U.act("Llevar a la ficha del cliente", self.to_client, tip="" if here else "La ficha enseña el anillo que has elegido en Diseño, no otra variante")
        b.setEnabled(here and self.kind != "turn" and not self.busy)
        g = U.act("Llevar a Graphics", self.to_graphics)
        g.setEnabled(self.kind != "turn" and not self.busy)
        out += [b, g, U.act("Abrir en RENDER", self.to_render, tip="Una copia de la escena para cambiarle la luz, el fondo o la cámara")]
        if self.busy:
            out += self._doing()
        else:
            out.append(U.Notice("info", "Sale con el aviso «Imagen de diseño»", "La joya aún no existe."))
        self.side.fill(*out)

    # ------------------------------------------------------------------ hacerlas
    def _task(self, ring: dict, folder: str, **kw) -> dict:
        t = P.task(ring, self.kind, folder, self.back, self.out, self.zoom, self.light, self.seconds, self.turn, self.v.doc["name"], parts=self.v.parts("finished")[0], **kw)
        if self.currentWidget() is self.one:
            n = t["shot"]["size"]
            s = P.shot(t["scene"], ring, self.kind, self.zoom, self.light, n, t["shot"]["transparent"], yaw=self.yaw)
            t["shot"] = {**s, "name": t["shot"]["name"]}
        return t

    def run(self, tasks: list, done, text: str = "") -> None:
        """Las hace en su hilo; `done(rutas)`. Lo que falla se dice, y lo demás sigue."""
        what = "vídeo" if self.kind == "turn" and not self.on else "foto"
        self.busy = text or f"Haciendo {what} 1 de {len(tasks)}"
        got = []

        def each(i: int, path: str) -> None:
            t = tasks[i]
            got.append(path)
            for b, r in self.cells:
                if P.signature(r) == P.signature(t["ring"]):
                    b.ok = True
                    b.update()
            if i + 1 < len(tasks):
                self.busy = f"Haciendo {what} {i + 2} de {len(tasks)}"
                self._say(0.0)

        def end(_r) -> None:
            self.busy = ""
            self.refresh()
            done(got)
        self.refresh()                                         # antes de empezar: pone la barra
        self.v.shoot(tasks, each, self._say, end, self._bad)

    def _say(self, f: float) -> None:
        try:
            self.said.setText(self.busy)
            self.bar.setValue(round(1000 * f))
        except RuntimeError:                                   # la página se ha rehecho
            pass

    def _bad(self, e) -> None:
        self.busy = ""
        self.v._warn("No se ha podido hacer: " + self.v.says(e))
        self.refresh()

    def cancel(self) -> None:
        self.v.photo.cancel("shoot")
        self.busy = ""
        self.refresh()
        self.v.toast("Parado. Lo que ya estaba hecho se queda.")

    def make_all(self) -> None:
        d = self.v.ask_folder("¿Dónde guardo las fotos?")
        if d:
            tasks = [self._task(r, d) for r in self.variants()]
            self.run(tasks, lambda got: self.v.given(got, f"Hecho: {len(got)} en «{os.path.basename(d)}»"))

    def save_one(self) -> None:
        d = self.v.ask_folder("¿Dónde la guardo?")
        if d:
            self.run([self._task(self.cur, d)], lambda got: self.v.given(got, "Guardada: " + os.path.basename(got[0]) if got else ""))

    def to_client(self) -> None:
        tmp, kind = os.path.join(P.folder(self.v.cfg, self.v.doc["id"]), "_paso"), self.kind

        def end(got):
            shutil.rmtree(tmp, ignore_errors=True)
            if got:
                self.v.doc["photo"] = kind
                self.v.commit("Foto de la ficha")
                self.v.frame.go("deliver")
                self.v.deliver.open_kind("client")
        self.run([self._task(self.cur, tmp, side=1400)], end, "Haciendo la foto de la ficha")

    def to_graphics(self) -> None:
        def end(got):
            if not got or self.v.host is None:
                return
            import shell_open as SO
            ok, why = SO.place_in(self.v.host, "graphics", got[0], "ws:jewelry")
            if not ok and why:
                self.v._warn(why)
        self.run([self._task(self.cur, os.path.join(P.folder(self.v.cfg, self.v.doc["id"]), "graphics"))], end, "Haciendo la foto para Graphics")

    def to_render(self) -> None:
        from render3d import scene_glb
        folder = P.folder(self.v.cfg, self.v.doc["id"])
        path = os.path.join(folder, "".join(c for c in f"{self.v.doc['name']} - {P.title(self.cur)}" if c not in '<>:"/\\|?*·').replace("  ", " ") + ".glb")
        try:
            os.makedirs(folder, exist_ok=True)
            scene_glb.export(path, P.scene(self.cur, self.back, self.v.parts("finished")[0]), self.v.doc["name"])
        except (OSError, ValueError) as e:
            self.v._warn("No se ha podido preparar para RENDER: " + self.v.says(e))
            return
        if self.v.host is None:
            self.v.toast("Escena guardada para RENDER.")
        else:
            self.v.host.open_in("render", path, "ws:jewelry", True)
