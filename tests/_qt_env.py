"""Entorno Qt común de las pruebas: plataforma sin pantalla y las fuentes de Windows.

Cada archivo de pruebas que usa Qt hace, antes de importar PySide6:

    import tests._qt_env  # noqa: E402,F401

Sin `QT_QPA_FONTDIR`, la plataforma `offscreen` no ve las fuentes del sistema y usa una de respaldo mucho más ancha:
los textos no caben donde caben de verdad (`test_all.Graphics.test_templates_fit_long_texts_without_overlap`) y las
letras salen como cajas. Como la plataforma la fija el primer módulo que se importa, todos tienen que ponerla igual.
Lo que ya venga del entorno (p. ej. `QT_QPA_PLATFORM=windows`) se respeta.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(FONT_DIR):
    os.environ.setdefault("QT_QPA_FONTDIR", FONT_DIR)


def app():
    """La QApplication de las pruebas (la crea si no existe)."""
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
