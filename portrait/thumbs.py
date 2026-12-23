"""PORTRAIT STUDIO: miniaturas de las listas (Qt), cargadas solo cuando se ven.

Una sesión tiene miles de fotos: abrir cada miniatura al llenar la lista tardaba 15 s con 2.000. `ThumbItem` pide la suya
al pintarse; `Thumbs` las guarda mientras el archivo no cambie. La lista tiene que ser de elementos iguales
(`setUniformItemSizes`): si no, Qt pide todos los iconos para medirlos.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QListWidgetItem

import icons as I


class Thumbs:
    def __init__(self):
        self._got: dict = {}           # ruta de la miniatura -> (fecha, icono)
        self._none: QIcon | None = None

    def icon(self, row: dict) -> QIcon:
        path = row.get("thumb") or ""
        try:
            t = os.stat(path).st_mtime_ns if path else 0
        except OSError:
            t = 0
        hit = self._got.get(path)
        if hit and hit[0] == t:
            return hit[1]
        pm = QPixmap(path) if t else QPixmap()
        if pm.isNull():
            if self._none is None:
                self._none = I.icon("image", 64)
            return self._none
        ic = QIcon(pm)
        self._got[path] = (t, ic)
        return ic


class ThumbItem(QListWidgetItem):
    def __init__(self, thumbs: Thumbs, row: dict | None, text: str):
        super().__init__(text)
        self._thumbs, self._row = thumbs, row

    def data(self, role):
        if role == Qt.DecorationRole:
            return self._thumbs.icon(self._row) if self._row else None
        return super().data(role)
