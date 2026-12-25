"""«Otra versión de toda la serie» (D-433, pieza 5; lámina «VersionesPlantillas», hoja 5).

Los formatos a la izquierda, y por equipo cómo quedaría cada uno (miniaturas solo de lo que se ve); lo que hay que
revisar, con su motivo. «Crear N versiones» lo hace en un paso para toda la serie, con progreso y Cancelar (a mitad,
todo como estaba); después, «Deshacer las versiones de la serie» las quita. Motor: `graphics_series_versions`.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressDialog, QScrollArea, QVBoxLayout, QWidget)

import graphics_series_versions as GSV
import graphics_versions as GV
import graphics_versions_ui as GVU
import team_series as TS
import workspaces.view_kit as VK

CELL = 120


def _section(t: str) -> QLabel:
    lab = QLabel(t)
    lab.setObjectName("sectionTitle")
    return lab


def series_of(view):
    """(serie, fila) del diseño abierto, o None."""
    try:
        return TS.series_of(GV.stored(view.d), view.cfg_dir)
    except Exception:
        return None


class SeriesDialog(QDialog):
    """«Otra versión de toda la serie»: cada formato con su propia colocación; lo retocado a mano no se pisa."""

    def __init__(self, view, s: dict):
        super().__init__(view)
        self.view, self.s = view, s
        self.setWindowTitle("Otra versión de toda la serie")
        self.resize(1280, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        t = QLabel("Otra versión de toda la serie")
        t.setObjectName("h1")
        top.addWidget(t, 1)
        self.review = VK.note("", "warn")
        top.addWidget(self.review)
        lay.addLayout(top)
        lay.addWidget(VK.note("Cada formato, con su propia colocación. Lo que retocaste a mano no se pisa.", "muted"))
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_section("FORMATOS DE LA SERIE"))
        self.checks = {}
        have = {(round(float(f["w"])), round(float(f["h"]))) for f in s.get("versions") or []}
        own = {(round(float(GV.stored(d)["w"])), round(float(GV.stored(d)["h"])))
               for d in (GSV._design(it) for it in s.get("items") or []) if d is not None}
        for name, w, h, on in GVU.FORMATS:
            c = QCheckBox(name)
            if (w, h) in own:                            # la medida de los carteles: no es otra versión
                c.setText(f"{name} · la del cartel")
                c.setEnabled(False)
                on = False
            c.setChecked(on and (w, h) not in have)
            c.toggled.connect(self.refresh)
            self.checks[name] = (c, w, h)
            left.addWidget(c)
        left.addWidget(_section("CUÁNTOS"))
        self.count = VK.note("", "muted")
        left.addWidget(self.count)
        left.addWidget(_section("REVISAR"))
        self.notes = QVBoxLayout()
        left.addLayout(self.notes)
        left.addStretch(1)
        left.addWidget(VK.note("La palabra va a la misma altura en todos.", "muted"))
        lw = QFrame()
        lw.setObjectName("wsCard")
        lw.setLayout(left)
        lw.setFixedWidth(260)
        body.addWidget(lw)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.gridw = QWidget()
        self.grid = QGridLayout(self.gridw)
        self.grid.setSpacing(8)
        self.scroll.setWidget(self.gridw)
        self.scroll.verticalScrollBar().valueChanged.connect(lambda _v: self._timer.start(0))
        body.addWidget(self.scroll, 1)
        lay.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Se guardan junto a cada cartel de la serie. Se puede parar a mitad: lo hecho hasta ahí "
                               "se deshace.", "muted"), 1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        self.b_create = VK.button("", "primary")
        self.b_create.clicked.connect(self.create)
        foot.addWidget(cancel)
        foot.addWidget(self.b_create)
        lay.addLayout(foot)
        self._todo: list = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._thumbs_step)
        self.step = None
        self.refresh()

    def formats(self) -> list[tuple]:
        return [(n, w, h, "auto") for n, (c, w, h) in self.checks.items() if c.isChecked()]

    def refresh(self):
        fm = self.formats()
        self.plan = GSV.plan(self.s, fm)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        heads = ["", "El cartel"] + [n for n, *_ in fm]
        for c, h in enumerate(heads):
            lab = VK.note(h, "muted")
            lab.setAlignment(Qt.AlignCenter)
            self.grid.addWidget(lab, 0, c)
        self._todo = []
        for r, row in enumerate(self.plan["rows"], start=1):
            name = QLabel(row["label"])
            name.setObjectName("cardTitle")
            name.setWordWrap(True)
            name.setFixedWidth(110)
            self.grid.addWidget(name, r, 0)
            if row.get("missing") or row.get("design") is None:
                self.grid.addWidget(VK.note("No está el cartel", "warn"), r, 1)
                continue
            main = GV.stored(row["design"])
            self._cell(r, 1, main, None, "")
            for c, (n, w, h, lay) in enumerate(fm, start=2):
                cell = row["cells"][n]
                if cell["place"]:
                    self._cell(r, c, main, (w, h, cell["place"]), cell["note"])
                else:
                    lab = VK.note(cell["skip"], "faint" if cell["skip"] == "Ya la tiene" else "warn")
                    lab.setFixedWidth(CELL)
                    lab.setAlignment(Qt.AlignCenter)
                    self.grid.addWidget(lab, r, c)
        n_t = len([r for r in self.plan["rows"] if r.get("design") is not None])
        n = self.plan["count"]
        fm = [f for f in fm if any(r["cells"].get(f[0], {}).get("place") for r in self.plan["rows"])]
        self.count.setText(f"{n_t} equipos × {len(fm)} formatos = {n} versiones" if n_t != 1 else
                           f"1 equipo × {len(fm)} formatos = {n} versiones")
        while self.notes.count():
            w = self.notes.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        for who, text in self.plan["notes"]:
            card = QFrame()
            card.setObjectName("wsCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(8, 6, 8, 6)
            tt = QLabel(who)
            tt.setObjectName("cardTitle")
            cv.addWidget(tt)
            cv.addWidget(VK.note(text, "warn"))
            self.notes.addWidget(card)
        if not self.plan["notes"]:
            self.notes.addWidget(VK.note("Nada que revisar.", "faint"))
        k = len({who for who, _t in self.plan["notes"]})
        self.review.setText(f"● {k} por revisar" if k else "")
        self.b_create.setText(f"Crear {n} versión" if n == 1 else f"Crear {n} versiones")
        self.b_create.setEnabled(n > 0)
        self._timer.start(0)

    def _cell(self, r, c, main, fmt, note):
        lab = QLabel()
        lab.setFixedSize(CELL + 8, CELL + 8)
        lab.setAlignment(Qt.AlignCenter)
        lab.setObjectName("wsCard")
        if note:
            lab.setToolTip(note)
            lab.setProperty("kind", "warn")
        self.grid.addWidget(lab, r, c)
        self._todo.append((lab, main, fmt))

    def _thumbs_step(self):
        """Solo las que se ven, unas pocas cada vez."""
        view_r = self.scroll.viewport().rect()
        done = 0
        for item in list(self._todo):
            if done >= 6:
                break
            lab, main, fmt = item
            pos = lab.mapTo(self.scroll.viewport(), lab.rect().topLeft())
            if not view_r.intersects(lab.rect().translated(pos)):
                continue
            self._todo.remove(item)
            d = GV.view(main, GV.MAIN)
            if fmt is not None:
                w, h, place = fmt
                for pg in d["pages"]:
                    for e in pg["elements"]:
                        if e.get("id") in place:
                            e.update(place[e["id"]])
                d["w"], d["h"] = float(w), float(h)
                d["elements"] = d["pages"][d.get("page", 0)]["elements"]
            lab.setPixmap(GVU.thumb(d, CELL))
            done += 1
        if done:
            self._timer.start(0)

    def thumbs_now(self):
        while True:
            n = len(self._todo)
            self._thumbs_step()
            if len(self._todo) == n:
                return

    def create(self, ask: bool = True):
        fm = self.formats()
        prog = QProgressDialog("Creando las versiones…", "Cancelar", 0, max(1, len(self.s.get("items") or [])), self)
        prog.setWindowTitle("Otra versión de toda la serie")
        prog.setMinimumDuration(400)

        def step(i, n, who):
            prog.setMaximum(max(1, n))
            prog.setValue(i)
            prog.setLabelText(f"{who} · {i + 1} de {n}")
            QApplication.processEvents()
        try:
            self.step = GSV.apply(self.s, fm, self.view.cfg_dir, progress=step, cancel=prog.wasCanceled)
        except GSV.Cancelled:
            prog.close()
            if ask:
                QMessageBox.information(self, "Otra versión de toda la serie",
                                        "Parado: los carteles están como antes.")
            return
        prog.close()
        self.view._series_versions_step = (self.s["id"], self.step)
        try:
            self.view.saved_lbl.setText("Versiones creadas en toda la serie · Archivo › «Deshacer las versiones de "
                                        "la serie»")
        except AttributeError:
            pass
        strip = getattr(self.view, "version_strip", None)
        if strip is not None:
            strip.refresh()
        self.accept()


def open_series(view) -> bool:
    got = series_of(view)
    if got is None:
        QMessageBox.information(view, "Otra versión de toda la serie", "Este diseño no es de una serie de carteles.")
        return False
    SeriesDialog(view, got[0]).exec()
    return True


def undo_series(view) -> int:
    """«Deshacer las versiones de la serie»: quita las del último paso (lo demás de cada cartel se queda)."""
    rec = getattr(view, "_series_versions_step", None)
    got = series_of(view)
    if not rec or got is None or got[0]["id"] != rec[0]:
        return 0
    n = GSV.undo(got[0], view.cfg_dir, rec[1])
    view._series_versions_step = None
    strip = getattr(view, "version_strip", None)
    if strip is not None:
        strip.refresh()
    return n
