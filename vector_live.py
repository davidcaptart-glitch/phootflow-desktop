"""Seguir un dibujo de VECTOR mientras se dibuja, sin esperar a que se guarde (D-306). Común: TATTOO lo usa; FASHION lo puede usar igual.

    w = vector_live.Watch(shell.vector, lambda ruta: ruta in las_mias, fn, parent)
    fn(ruta, foto)                 # tras cada paso (soltar un trazo, mover, deshacer…)
    doc = vector_live.load(foto)   # en el hilo que lo vaya a pintar

No toca VECTOR: escucha los avisos que ya da su historial (`vector_history.add_listener`). La «foto» es una copia cerrada del documento, así
que se puede llevar a otro hilo. Si llegan varios pasos seguidos sale una sola foto, la del último.
"""
from __future__ import annotations

import os
import pickle

from PySide6.QtCore import QObject, QTimer

import vector_history as VH


def same(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def snapshot(view) -> bytes:
    return pickle.dumps(view.doc, pickle.HIGHEST_PROTOCOL)


def load(photo: bytes) -> dict:
    return pickle.loads(photo)                # siempre de este mismo proceso: nunca se lee de un archivo


class Watch(QObject):
    def __init__(self, view, wants, fn, parent=None):
        super().__init__(parent)
        self.view, self.wants, self.fn = view, wants, fn
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self._send)
        VH.add_listener(self._step)

    def _step(self, hist, what, _label, _key, _merged) -> None:
        if what in ("commit", "undo", "redo") and hist is getattr(self.view, "history", None) and self.view.path and self.wants(self.view.path):
            self._soon.start()

    def _send(self) -> None:
        if self.view.path and self.wants(self.view.path):
            self.fn(self.view.path, snapshot(self.view))

    def stop(self) -> None:
        VH.remove_listener(self._step)
        self._soon.stop()
