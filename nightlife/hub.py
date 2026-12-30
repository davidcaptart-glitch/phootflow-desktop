"""Lo que comparten las páginas de fotos de NIGHTLIFE (Qt): las fotos leídas en un hilo, las miniaturas, los trabajos largos
con Cancelar, el Drive y las piezas de la lámina (interruptor, tira de fotos, tarjeta con borde).

`sync`, `drive_factory`, `share_dialog` y `trash` se sustituyen en las pruebas: ninguna llama a Drive de verdad."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QProgressDialog, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

import celebration.thumbs as CT
import nightlife.cull as NC
import nightlife.model as NM
import nightlife.photos as NP
import theme
import workspaces.photowall as PW
import workspaces.view_kit as VK
from celebration.gallery_view import NO_DRIVE, _Job
from workspaces import registry as R

__all__ = ["Hub", "Switch", "Strip", "NO_DRIVE", "n_photos", "line", "chip", "strong", "frame"]


def color() -> str:
    return VK.space_color(R.get("nightlife"))


def n_photos(n: int, one: str = "foto", many: str = "fotos") -> str:
    return f"{n} {one if n == 1 else many}"


def line(*ws) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(8)
    for w in ws:
        h.addWidget(w)
    h.addStretch(1)
    return h


def chip(text: str, group=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("chip")
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    if group is not None:
        group.addButton(b)
    return b


def strong(text: str = "", color: str = theme.TEXT_STRONG, size: int = 0) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet(f"color: {color}; font-weight: 600;" + (f" font-size: {size}px;" if size else ""))
    return lab


def frame(card, color: str):
    """Tarjeta con borde: ámbar = algo que revisar, verde = hecho, rojo = sigue pendiente."""
    card.setStyleSheet(f"QFrame#wsCard {{ border: 1px solid {color}; }}")
    return card


class Switch(QAbstractButton):
    """Interruptor en el color del espacio."""

    def __init__(self, name: str, on: bool = False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedSize(36, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.color = color()

    def sizeHint(self) -> QSize:
        return QSize(36, 20)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(theme.TEXT_STRONG) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(self.color if self.isChecked() else theme.LINE))
        p.drawRoundedRect(QRectF(0.5, 0.5, 35, 19), 9.5, 9.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.TEXT_STRONG))
        p.drawEllipse(QRectF(18 if self.isChecked() else 2, 2, 16, 16))


def scrolled(grid, height: int) -> QScrollArea:
    """La rejilla con su propio desplazamiento: los botones de debajo siguen a la vista."""
    area, body = QScrollArea(), QWidget()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setMaximumHeight(height)
    area.setMinimumHeight(min(height, 130))
    v = QVBoxLayout(body)
    v.setContentsMargins(0, 0, 8, 0)
    v.addWidget(grid)
    v.addStretch(1)
    area.setWidget(body)
    return area


class Strip(CT.PhotoGrid):
    """Una sola fila de `n` fotos que llena el ancho."""

    def __init__(self, thumbs, accent: str, n: int, cap: int = 0):
        super().__init__(thumbs, accent, 60)
        self.n, self.CAP = n, cap
        self.setFixedHeight(0)          # sin fotos no ocupa: nacía con 480 px y la ventana entera crecía hasta 1100 de alto

    def cols(self) -> int:
        return self.n


class Hub(QObject):
    loaded = Signal()
    drive_factory = None          # pruebas: función que da el Drive simulado
    share_dialog = None           # pruebas: función(datos) → resultado de la ventana, o None si se cancela
    trash = None                  # pruebas: en lugar de la Papelera

    def __init__(self, view):
        super().__init__(view)
        self.v = view
        self.sync = False
        self.job: _Job | None = None
        self.reader: _Job | None = None
        self.again = False
        self.thumbs = CT.Thumbs()
        self.large = CT.Large(self)
        self.previews: dict = {}                              # miniatura → vista previa de Events, más grande
        self.big = PW.BigThumbs(self, self._look)
        self.photos: list[dict] = []
        self.by: dict = {}
        self.measures: dict = {}
        self.day = None
        self.doc_id = ""

    @property
    def doc(self) -> dict | None:
        return self.v.doc

    @property
    def cfg(self) -> str:
        return self.v.cfg

    def _look(self, path: str, side: int):
        """La vista previa de Events si está; si no, su miniatura o la propia foto (en un hilo)."""
        img = CT.read_image(self.previews.get(path) or path, side)
        return img if not img.isNull() else CT.large_image(path, side=side)

    def clear(self) -> None:
        self.photos, self.by, self.measures, self.day, self.doc_id = [], {}, {}, None, ""

    def reload(self) -> None:
        """Lee lo de Events y mide lo que falte, en su hilo. Si se pide otra vez mientras lee, lee de nuevo al acabar."""
        if self.doc is None:
            self.clear()
            return
        if self.reader is not None:
            self.again = True
            return
        snap = copy.deepcopy(self.doc)

        def work(progress, cancel):
            ps = NP.collect(snap)
            says = NC.events_says(ps)                     # solo hace falta mirar las que Events quitaría
            return snap["id"], ps, NC.measure([p for p in ps if p["key"] in says], progress, cancel), says
        j = self.reader = _Job(work)
        if self.sync:
            j.run()
            self._read(j)
            return
        j.progress.connect(lambda a, b: self.v.saved_lbl.setText(f"Mirando las fotos… {a} de {b}"))
        j.finished.connect(lambda: self._read(j))
        j.start()

    def _read(self, j: _Job) -> None:
        self.reader = None
        if self.again:
            self.again = False
            self.reload()
            return
        if j.error:
            self.v._info("No se han podido leer las fotos:\n" + j.error)
        if not j.result or self.doc is None or j.result[0] != self.doc["id"]:
            return
        self.doc_id, self.photos, self.measures, self.says = j.result
        self.by = {p["key"]: p for p in self.photos}
        self.previews = {p["thumb"]: p["preview"] for p in self.photos if p["thumb"] and p["preview"]}
        self.day = NP.night(self.doc, self.photos)
        self.loaded.emit()

    # ------------------------------------------------------------------ trabajos y Drive
    def start(self, fn, n: int, label: str, done, parent=None) -> bool:
        """En un hilo con progreso y Cancelar. `done(resultado, error)`."""
        if self.job is not None:
            return False
        j = self.job = _Job(fn)
        if self.sync:
            j.run()
            self.job = None
            done(j.result, j.error)
            return True
        dlg = QProgressDialog(label, "Cancelar", 0, max(2, n), parent or self.v)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        j.progress.connect(lambda a, _b: dlg.setValue(a))
        dlg.canceled.connect(lambda: setattr(j, "stop", True))

        def fin():
            self.job = None
            dlg.close()
            dlg.deleteLater()
            done(j.result, j.error)
        j.finished.connect(fin)
        j.start()
        return True

    def drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        import module_share_ui as MSU
        return MSU._drive(self.cfg)

    def keep(self, d: dict, label: str) -> None:
        """Guarda lo que acaba de pasar en `d`, aunque mientras tanto se haya abierto otro evento."""
        if d is self.doc:
            self.v._changed(label)
            self.v.save_now()
        else:
            from nightlife.store import STORE
            STORE.save(self.cfg, d)

    @staticmethod
    def take(d: dict, other: dict) -> None:
        """Pasa a `d` lo que ha ocurrido en una copia suya (se trabajó en otro hilo)."""
        for k in NM.HAPPENED:
            d[k] = other[k]

    def stop(self) -> None:
        for j in (self.job, self.reader):
            if j is not None:
                j.stop = True
                j.wait(8000)
        self.thumbs.stop()
        self.big.stop()


def card_row(title, *rest) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(2)
    for w in (title, *rest):
        v.addWidget(w)
    return v


def folder_label(path: str) -> str:
    return " › ".join(path.replace("\\", "/").split("/")[-2:]) if path else ""


def open_folder(path: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if os.path.isdir(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
