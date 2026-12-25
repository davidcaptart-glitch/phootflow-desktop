"""Ventana «Recortar el equipo»: quita el fondo a un grupo entero (`group_cutout`) y deja retocarlo a mano, también
con el lápiz de una tableta (`cutout_brush_ui.BrushCanvas` sobre `cutout_edit.MaskEditor`). El cálculo, en un hilo;
lo pintado manda sobre lo de la IA. «Retocar en EDITS…» guarda el recorte como PNG y lo abre allí con
vuelta al módulo de partida."""
from __future__ import annotations

import os
import threading

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout)

import group_cutout as GC


class _Bridge(QObject):
    done = Signal(object, object)          # (alfa, objetos) o None, error


def _qimage(rgba: np.ndarray) -> QImage:
    a = np.ascontiguousarray(rgba)
    fmt = QImage.Format_RGBA8888 if a.shape[2] == 4 else QImage.Format_RGB888
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], fmt).copy()


class GroupCutoutDialog(QDialog):
    """`rgb` uint8. Al aceptar, `result` = RGBA uint8 del tamaño de `rgb` (o None). La IA propone y tú mandas: lo que
    pintes no se recalcula encima (`cutout_edit`). Cabe en una pantalla de 11"; los botones son grandes para el dedo."""

    def __init__(self, parent, rgb: np.ndarray, sync: bool = False, base: np.ndarray | None = None,
                 poster: np.ndarray | None = None):
        super().__init__(parent)
        from cutout_brush_ui import BACK_NAMES, BRUSH, LASSO, TOUCH, BrushCanvas
        import cutout_edit as CE
        self.setWindowTitle("Recortar el equipo")
        self.resize(1180, 700)
        self.rgb = np.ascontiguousarray(rgb[..., :3]).astype(np.uint8)
        self.base = None                     # alfa de la IA, al tamaño de la foto
        self.objs = []
        self.ed = None
        self.result = None
        self.sync = sync
        self._zones, self._zi = [], -1
        v = QVBoxLayout(self)
        tools = QHBoxLayout()

        def big(text, tip="", check=False):
            b = QPushButton(text)
            b.setMinimumSize(78, 44)                # para el dedo y el lápiz
            b.setToolTip(tip)
            b.setCheckable(check)
            return b

        self.b_add = big("＋ Añadir", "Pinta lo que falta (Alt cambia a quitar)", True)
        self.b_sub = big("－ Quitar", "Pinta lo que sobra (la goma del lápiz también quita)", True)
        self.b_add.setChecked(True)
        self.b_add.clicked.connect(lambda: self._mode(CE.ADD))
        self.b_sub.clicked.connect(lambda: self._mode(CE.REMOVE))
        self.kinds = {}
        for k, t, tip in ((CE.PLAIN, "Pincel", "Pincel normal"),
                          (CE.SNAP, "Al borde", "Pegado al borde: pinta por encima y se ajusta al contorno"),
                          (CE.HAIR, "Pelo", "Repasa el contorno del pelo: saca los mechones"),
                          ("hard", "Duro", "Duro, para ir píxel a píxel"),
                          (LASSO, "Lazo", "Bordes rectos: clic en cada esquina, doble clic o Intro cierra"),
                          (TOUCH, "Tocar", "Toca a una persona, balón u objeto para que entre o salga entero")):
            b = big(t, tip, True)
            b.clicked.connect(lambda _=False, k=k: self._kind(k))
            self.kinds[k] = b
        self.kinds[CE.PLAIN].setChecked(True)
        self.b_undo = big("↶", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(lambda: self.canvas.undo())
        self.b_redo = big("↷", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(lambda: self.canvas.redo())
        self.b_orig = big("Original", "Mantén pulsado (o la tecla O) para ver la foto")
        self.b_orig.pressed.connect(lambda: self._orig(True))
        self.b_orig.released.connect(lambda: self._orig(False))
        for b in (self.b_add, self.b_sub, *self.kinds.values(), self.b_undo, self.b_redo, self.b_orig):
            tools.addWidget(b)
        tools.addStretch(1)
        v.addLayout(tools)
        opts = QHBoxLayout()
        opts.addWidget(QLabel("Tamaño"))
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(1, 200)
        self.size.setValue(30)
        self.size.setFixedWidth(150)
        self.size.valueChanged.connect(lambda n: setattr(self.canvas, "size_px", float(n)))
        opts.addWidget(self.size)
        opts.addWidget(QLabel("Dureza"))
        self.hard = QSlider(Qt.Horizontal)
        self.hard.setRange(0, 100)
        self.hard.setValue(75)
        self.hard.setFixedWidth(110)
        self.hard.valueChanged.connect(lambda n: setattr(self.canvas, "hardness", n / 100))
        opts.addWidget(self.hard)
        self.b_press = QPushButton("Presión del lápiz")
        self.b_press.setCheckable(True)
        self.b_press.setChecked(True)
        self.b_press.toggled.connect(lambda on: setattr(self.canvas, "use_pressure", on))
        opts.addWidget(self.b_press)
        from PySide6.QtWidgets import QComboBox
        self.back = QComboBox()
        for k, n in BACK_NAMES.items():
            self.back.addItem(n, k)
        if poster is not None:                       # repasar desde el cartel: verlo sobre el cartel (solo vista)
            self.back.insertItem(0, "Sobre el cartel", "poster")
            self.back.setCurrentIndex(0)
        self.back.currentIndexChanged.connect(lambda _: self.canvas.set_back(self.back.currentData()))
        opts.addWidget(QLabel("Fondo"))
        opts.addWidget(self.back)
        self.b_prev = big("‹ Dudosa", "Zona dudosa anterior")
        self.b_next = big("Dudosa ›", "Siguiente zona donde el borde no está claro")
        self.b_prev.clicked.connect(lambda: self._zone(-1))
        self.b_next.clicked.connect(lambda: self._zone(1))
        opts.addWidget(self.b_prev)
        opts.addWidget(self.b_next)
        self.b_fit = big("Encajar", "Ver la foto entera")
        self.b_fit.clicked.connect(lambda: self.canvas.fit())
        opts.addWidget(self.b_fit)
        opts.addStretch(1)
        v.addLayout(opts)
        self.canvas = BrushCanvas()
        if poster is not None:
            self.canvas.poster_bg = np.ascontiguousarray(poster[..., :3])
            self.canvas.back = "poster"
        self.canvas.changed.connect(self._changed)
        v.addWidget(self.canvas, 1)
        self.info = QLabel("Buscando a todos y quitando el fondo…")
        self.info.setObjectName("meta")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        bb = QHBoxLayout()
        self.b_edits = QPushButton("Retocar en EDITS…")
        self.b_edits.clicked.connect(self._to_edits)
        bb.addWidget(self.b_edits)
        bb.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        bb.addWidget(cancel)
        self.ok = QPushButton("Aplicar")
        self.ok.setObjectName("primary")
        self.ok.setMinimumHeight(44)
        self.ok.clicked.connect(self._accept)
        bb.addWidget(self.ok)
        v.addLayout(bb)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence.Undo, self, activated=lambda: self.canvas.undo())
        QShortcut(QKeySequence.Redo, self, activated=lambda: self.canvas.redo())
        self._busy(True)
        self._bridge = _Bridge()
        self._bridge.done.connect(self._done)
        if base is not None:                 # revisar uno ya recortado: sin recalcular
            self._bridge.done.emit((base.astype(np.float32), GC.detect(self.rgb)), None) if sync else \
                threading.Thread(target=lambda: self._bridge.done.emit((base.astype(np.float32), GC.detect(self.rgb)),
                                                                       None), daemon=True).start()
        elif sync:
            self._work()
        else:
            threading.Thread(target=self._work, daemon=True).start()

    def _busy(self, on: bool) -> None:
        for b in (self.ok, self.b_edits, self.b_add, self.b_sub, self.b_undo, self.b_redo, self.b_prev,
                  self.b_next, *self.kinds.values()):
            b.setEnabled(not on)

    # ---------------------------------------------------------------- cálculo
    def _work(self) -> None:
        try:
            objs = GC.detect(self.rgb)
            a = GC.alpha(self.rgb, objs)
            self._bridge.done.emit((a, objs), None)
        except Exception as e:  # noqa: BLE001
            self._bridge.done.emit(None, e)

    def _candidate(self, box):
        """El alfa de una caja sola (para meter a alguien entero tocándolo): IS-Net en ese trozo."""
        import cv2
        import product.cutout as PC
        x0, y0, x1, y1 = box
        try:
            a = PC.predict(self.rgb[y0:y1, x0:x1])
        except Exception:  # noqa: BLE001 - sin modelo, la caja entera
            return None
        return cv2.resize(a, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)

    def _done(self, res, err) -> None:
        import cutout_edit as CE
        if res is None:
            self.info.setText(f"No se ha podido recortar: {err}")
            return
        self.base, self.objs = res
        self.ed = CE.MaskEditor(self.rgb, self.base, self.objs, self._candidate)
        self.canvas.set_editor(self.ed)
        self._busy(False)
        self._zones = self.ed.doubtful()
        self._report()

    def _report(self) -> None:
        m = GC.measure(self.alpha(), self.objs)
        txt = f"{m['people_in']} de {m['people']} personas dentro del recorte"
        if m["balls"]:
            txt += f" · {m['balls_in']} de {m['balls']} balones"
        txt += f" · {len(self._zones)} zonas dudosas" if self._zones else ""
        txt += (". «＋ Añadir» lo que falte (una pancarta, un trofeo), «－ Quitar» lo que sobre; «Tocar» mete o saca a "
                "alguien entero. Rueda o dos dedos = acercar; espacio = mover. El original no cambia.")
        self.info.setText(txt)

    def alpha(self) -> np.ndarray | None:
        return None if self.ed is None else self.ed.alpha()

    def _rgba(self, full: bool = True) -> np.ndarray:
        a = self.alpha()
        return np.dstack([GC.decontaminate(self.rgb, a), np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)])

    # ---------------------------------------------------------------- pincel
    def _mode(self, m: str) -> None:
        import cutout_edit as CE
        self.b_add.setChecked(m == CE.ADD)
        self.b_sub.setChecked(m == CE.REMOVE)
        self.canvas.mode = m

    def _kind(self, k: str) -> None:
        from cutout_brush_ui import BRUSH, LASSO, TOUCH
        for kk, b in self.kinds.items():
            b.setChecked(kk == k)
        if k in (LASSO, TOUCH):
            self.canvas.tool = k
        else:
            self.canvas.tool, self.canvas.kind = BRUSH, k
            if k == "hard":
                self.size.setValue(min(self.size.value(), 4))
        self.canvas.setFocus()

    def _orig(self, on: bool) -> None:
        self.canvas.show_original = on
        self.canvas.update()

    def _zone(self, step: int) -> None:
        if not self._zones:
            return
        self._zi = (self._zi + step) % len(self._zones)
        x, y, _ = self._zones[self._zi]
        self.canvas.center_on(x, y, max(self.canvas.scale, 1.5))

    def _changed(self) -> None:
        self._report()

    def _undo(self) -> None:
        self.canvas.undo()

    def _paint_test(self, x, y, r, mode):
        """Para las pruebas: un toque del pincel en (x, y) de la imagen."""
        self.ed.begin(mode)
        self.ed.dab(x, y, r, 1.0)
        self.ed.end()
        self.canvas.refresh()

    # ---------------------------------------------------------------- salida
    def _accept(self) -> None:
        if self.ed is not None:
            self.result = self._rgba(True)
        self.accept()

    def save_png(self, folder: str, name: str = "equipo") -> str:
        """El recorte como PNG nuevo en `folder` (nunca pisa)."""
        os.makedirs(folder, exist_ok=True)
        path, k = os.path.join(folder, f"{name}.png"), 2
        while os.path.exists(path):
            path, k = os.path.join(folder, f"{name}-{k}.png"), k + 1
        from PIL import Image                 # OpenCV no escribe rutas con «ñ» («diseños»)
        Image.fromarray(self._rgba(True), "RGBA").save(path)
        return path

    def _to_edits(self) -> None:
        """Guarda el recorte y lo abre en EDITS con vuelta aquí (lo retocado vuelve como capa al volver)."""
        folder = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow", "diseños", "recortes")
        path = self.save_png(folder)
        self.edits_path = path
        shell = self.parent()
        while shell is not None and not hasattr(shell, "open_in"):
            shell = shell.parent()
        if shell is not None:
            self.result = self._rgba(True)
            self.accept()
            shell.open_in("edits", path, "graphics", True)
        else:
            self.info.setText(f"Guardado en {path}. Ábrelo en EDITS para retocarlo.")
