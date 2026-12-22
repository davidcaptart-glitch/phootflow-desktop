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


def _tidy_exit() -> None:
    """Al salir, Qt en orden: el portapapeles vacío y las ventanas que las pruebas dejan vivas, destruidas mientras la
    QApplication sigue viva. Sin esto el proceso acaba mal aunque las pruebas hayan pasado: un QMimeData creado desde
    Python en el portapapeles (copiar en Graphics o en VECTOR, pegar SVG) lo destruye la plataforma `offscreen` con Qt
    ya cerrándose (0xC0000005, test_vector_paste), y los widgets sueltos que siguen vivos se destruyen después de la
    QApplication (abort, código 3 o 0xC0000409 a veces: test_approval). Con la batería en un solo proceso (el build)
    basta con que lo haga una prueba. Se registra después de importar PySide6, para correr antes que su salida (que
    destruye la QApplication): `atexit` va en orden inverso. Un hilo que siga en marcha al destruir su ventana sigue
    saliendo («QThread: Destroyed while thread is still running»): eso es del programa, no se tapa aquí."""
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
        qa = QApplication.instance()
        if qa is None:
            return
        qa.clipboard().clear()
        for w in qa.topLevelWidgets():
            w.deleteLater()            # sin close(): un closeEvent podría abrir un diálogo y dejar la salida esperando
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    except Exception:  # noqa: BLE001
        pass


import PySide6.QtWidgets  # noqa: E402,F401
atexit.register(_tidy_exit)
