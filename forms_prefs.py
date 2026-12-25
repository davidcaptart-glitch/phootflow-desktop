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


def by_radius() -> bool:
    """¿Los círculos se miden por el radio? De partida, por el diámetro."""
    return _q().value("forms/circle", "d", str) == "r"


def set_by_radius(on: bool) -> None:
    if on != by_radius():
        _q().setValue("forms/circle", "r" if on else "d")


def helpers() -> bool:
    """¿Se ven los planos, ejes y puntos auxiliares? De partida, sí."""
    return _q().value("forms/helpers", 1, int) == 1


def set_helpers(on: bool) -> None:
    _q().setValue("forms/helpers", int(on))


def least(what: str) -> float | None:
    """Los mínimos de «Grabar y relieve» en mm: «line» = el trazo, «wall» = la pared que queda. None hasta que los pone el usuario."""
    v = _q().value(f"forms/least_{what}", 0.0, float)
    return v if 0 < v <= 100 else None


def set_least(what: str, v: float | None) -> None:
    if v is None or not 0 < v <= 100:
        _q().remove(f"forms/least_{what}")
    else:
        _q().setValue(f"forms/least_{what}", float(v))


def bar() -> float:
    """El largo de barra de la última vez, mm."""
    v = _q().value("forms/bar", 6000.0, float)
    return v if 0 < v <= 30000 else 6000.0


def set_bar(v: float) -> None:
    _q().setValue("forms/bar", float(v))


def kerf() -> float:
    """Lo que se come la sierra, mm."""
    v = _q().value("forms/kerf", 3.0, float)
    return v if 0 <= v <= 20 else 3.0


def set_kerf(v: float) -> None:
    _q().setValue("forms/kerf", float(v))
