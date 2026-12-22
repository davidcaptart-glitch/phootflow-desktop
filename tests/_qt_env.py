"""Entorno Qt común de las pruebas: plataforma sin pantalla y las fuentes de Windows.

Cada archivo de pruebas que usa Qt hace, antes de importar PySide6:

    import tests._qt_env  # noqa: E402,F401

Sin `QT_QPA_FONTDIR`, la plataforma `offscreen` no ve las fuentes del sistema y usa una de respaldo mucho más ancha:
los textos no caben donde caben de verdad (`test_all.Graphics.test_templates_fit_long_texts_without_overlap`) y las
letras salen como cajas. Como la plataforma la fija el primer módulo que se importa, todos tienen que ponerla igual.
Lo que ya venga del entorno (p. ej. `QT_QPA_PLATFORM=windows`) se respeta.
"""
import atexit
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(FONT_DIR):
    os.environ.setdefault("QT_QPA_FONTDIR", FONT_DIR)


def app():
    """La QApplication de las pruebas (la crea si no existe)."""
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _clear_clipboard() -> None:
    """Al salir, el portapapeles vacío. Un QMimeData creado desde Python que una prueba deja en el portapapeles (copiar
    en Graphics o en VECTOR, pegar SVG) lo destruye la plataforma `offscreen` cuando Qt ya está cerrándose, y el
    proceso acaba con un acceso indebido (0xC0000005) aunque las pruebas hayan pasado: así salía test_vector_paste, y
    con la batería en un solo proceso (el build) bastaría con que lo hiciera una. Con la plataforma de Windows no pasa:
    no afecta al programa. Se registra después de importar PySide6, para que corra antes que su salida (que destruye
    la QApplication): `atexit` va en orden inverso."""
    try:
        from PySide6.QtWidgets import QApplication
        qa = QApplication.instance()
        if qa is not None:
            qa.clipboard().clear()
    except Exception:  # noqa: BLE001
        pass


import PySide6.QtWidgets  # noqa: E402,F401
atexit.register(_clear_clipboard)
