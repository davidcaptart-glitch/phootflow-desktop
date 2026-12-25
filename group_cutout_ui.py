"""Ventana «Recortar el equipo»: quita el fondo a un grupo entero (`group_cutout`) y deja retocarlo a mano con el
pincel de añadir y quitar de PRODUCT (`product.cutout_ui.CutoutCanvas`). El cálculo, en un hilo; los trazos se
aplican al momento sobre la máscara ya hecha. «Retocar en EDITS…» guarda el recorte como PNG y lo abre allí con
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
    """`rgb` uint8. Al aceptar, `result` = RGBA uint8 del tamaño de `rgb` (o None)."""

    PREVIEW = 1400

    def __init__(self, parent, rgb: np.ndarray, sync: bool = False):
        super().__init__(parent)
        from product.cutout_ui import CutoutCanvas
        self.setWindowTitle("Recortar el equipo")
        self.resize(1000, 720)
        self.rgb = np.ascontiguousarray(rgb[..., :3]).astype(np.uint8)
        self.base = None                     # alfa sin trazos, al tamaño de la foto
        self.objs = []
        self.strokes: list[dict] = []
        self.result = None
        self.sync = sync
        v = QVBoxLayout(self)
        self.canvas = CutoutCanvas()
        self.canvas.stroked.connect(self._stroke)
        v.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        self.b_add = QPushButton("Añadir")
        self.b_sub = QPushButton("Quitar")
        for b, m in ((self.b_add, "add"), (self.b_sub, "remove")):
            b.setCheckable(True)
            b.toggled.connect(lambda on, m=m: self._mode(m if on else ""))
            row.addWidget(b)
        row.addWidget(QLabel("Pincel"))
        self.size = QSlider(Qt.Horizontal)
        self.size.setRange(4, 120)
        self.size.setValue(30)
        self.size.setFixedWidth(140)
        self.size.valueChanged.connect(lambda n: setattr(self.canvas, "size_px", n))
        row.addWidget(self.size)
        self.b_undo = QPushButton("Deshacer trazo")
        self.b_undo.clicked.connect(self._undo)
        row.addWidget(self.b_undo)
        self.b_before = QPushButton("Ver la foto")
        self.b_before.setCheckable(True)
        self.b_before.toggled.connect(self._before)
        row.addWidget(self.b_before)
        self.b_white = QPushButton("Sobre blanco")
        self.b_white.setCheckable(True)
        self.b_white.toggled.connect(lambda on: (setattr(self.canvas, "bg", "white" if on else "checker"),
                                                 self.canvas.update()))
        row.addWidget(self.b_white)
        row.addStretch(1)
        v.addLayout(row)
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
        self.ok.clicked.connect(self._accept)
        bb.addWidget(self.ok)
        v.addLayout(bb)
        for b in (self.ok, self.b_edits, self.b_add, self.b_sub, self.b_undo):
            b.setEnabled(False)
        self._bridge = _Bridge()
        self._bridge.done.connect(self._done)
        s = min(1.0, self.PREVIEW / max(self.rgb.shape[:2]))
        import cv2
        self.small = cv2.resize(self.rgb, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else self.rgb
        self.canvas.set_images(_qimage(self.small), None)
        if sync:
            self._work()
        else:
            threading.Thread(target=self._work, daemon=True).start()

    # ---------------------------------------------------------------- cálculo
    def _work(self) -> None:
        try:
            objs = GC.detect(self.rgb)
            a = GC.alpha(self.rgb, objs)
            self._bridge.done.emit((a, objs), None)
        except Exception as e:  # noqa: BLE001
            self._bridge.done.emit(None, e)

    def _done(self, res, err) -> None:
        if res is None:
            self.info.setText(f"No se ha podido recortar: {err}")
            return
        self.base, self.objs = res
        m = GC.measure(self.base, self.objs)
        txt = f"{m['people_in']} de {m['people']} personas dentro del recorte"
        if m["balls"]:
            txt += f" · {m['balls_in']} de {m['balls']} balones"
        txt += (". Pinta con «Añadir» lo que falte (una bandera, un trofeo) y con «Quitar» lo que sobre. "
                "El original no cambia.")
        self.info.setText(txt)
        for b in (self.ok, self.b_edits, self.b_add, self.b_sub, self.b_undo):
            b.setEnabled(True)
        self._show()

    def alpha(self) -> np.ndarray | None:
        if self.base is None:
            return None
        import product.cutout as PC
        return PC.apply_strokes(self.base.copy(), self.strokes) if self.strokes else self.base

    def _rgba(self, full: bool) -> np.ndarray:
        import cv2
        a = self.alpha()
        img = self.rgb if full else self.small
        if not full:
            a = cv2.resize(a, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
        return np.dstack([GC.decontaminate(img, a), np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)])

    def _show(self) -> None:
        self.canvas.set_images(_qimage(self.small), _qimage(self._rgba(False)))

    # ---------------------------------------------------------------- pincel
    def _mode(self, m: str) -> None:
        for b, k in ((self.b_add, "add"), (self.b_sub, "remove")):
            b.blockSignals(True)
            b.setChecked(k == m)
            b.blockSignals(False)
        self.canvas.mode = m

    def _stroke(self, st: dict) -> None:
        if st["op"] in ("add", "remove") and self.base is not None:
            self.strokes.append(st)
            self._show()

    def _undo(self) -> None:
        if self.strokes:
            self.strokes.pop()
            self._show()

    def _before(self, on: bool) -> None:
        self.canvas.before = on
        self.canvas.update()

    # ---------------------------------------------------------------- salida
    def _accept(self) -> None:
        if self.base is not None:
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
