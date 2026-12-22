"""Preferencias de FORMS (QSettings), compartidas por su ventana y Ajustes › Forms.

`forms/threads`: cómo se ven las roscas en 3D: «simple» (el agujero con su halo; de partida) o «detail» (la hélice de verdad en las
modeladas). Solo cambia lo que se ve y lo que se calcula mientras se edita: ni la receta ni lo que se exporta.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QSettings, Signal

THREADS = (("simple", "Simplificadas"), ("detail", "Detalladas"))


class _Told(QObject):
    changed = Signal()


told = _Told()


def _q() -> QSettings:
    return QSettings("PhootFlow", "PhootFlow")


def threads() -> str:
    v = _q().value("forms/threads", "simple", str)
    return v if v in dict(THREADS) else "simple"


def set_threads(v: str) -> None:
    if v in dict(THREADS) and v != threads():
        _q().setValue("forms/threads", v)
        told.changed.emit()
