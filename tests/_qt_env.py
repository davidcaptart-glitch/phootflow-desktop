"""Entorno Qt común de las pruebas: plataforma sin pantalla y las fuentes de Windows.

Cada archivo de pruebas que usa Qt hace, antes de importar PySide6:

    import tests._qt_env  # noqa: E402,F401

Sin `QT_QPA_FONTDIR`, la plataforma `offscreen` no ve las fuentes del sistema y usa una de respaldo mucho más ancha:
los textos no caben donde caben de verdad (`test_all.Graphics.test_templates_fit_long_texts_without_overlap`) y las
letras salen como cajas. Como la plataforma la fija el primer módulo que se importa, todos tienen que ponerla igual.
Lo que ya venga del entorno (p. ej. `QT_QPA_PLATFORM=windows`) se respeta.

Mover el ratón: `QTest.mouseMove` lleva **el puntero de verdad** con `QT_QPA_PLATFORM=windows`. Molesta a quien está usando el equipo y la prueba falla
si esa persona lo mueve a la vez. En su lugar, `mouse_move(widget, punto)`, que solo se lo dice a ese widget. Los clics y las teclas de QTest no tienen ese
problema. Si el puntero de verdad puede andar por encima de lo que se prueba, `widget.setAttribute(Qt.WA_TransparentForMouseEvents)`: lo de la
prueba sigue llegando y lo suyo no.
"""
import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Sin pantalla, Qt abre cada letra como un archivo, y un programa de Windows solo puede tener 512 así: al pasarse, las letras salían cambiadas
# por otras a mitad de una prueba. En una ventana de verdad no pasa (las da Windows).
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.CDLL("ucrtbase")._setmaxstdio(4096)
    except (OSError, AttributeError):
        pass

# Una carpeta temporal por proceso para todo lo que las pruebas crean con `tempfile` (mkdtemp, TemporaryDirectory,
# NamedTemporaryFile, el APPDATA de prueba…) y para los procesos que lancen (TEMP/TMP), borrada al salir. Antes
# quedaba todo en %TEMP%: decenas de miles de carpetas `tmp*`. Solo se borra la que crea este mismo proceso (su ruta
# exacta, nunca por patrón), así que vale con varias baterías a la vez. Si quien importa esto ya va dentro de la
# carpeta de otro proceso de pruebas (un hijo), crea la suya dentro y borra solo esa. Está dentro de la de `aislar`, que
# se borra después y, si el proceso se cae, la quita `temporales.limpiar`.
_BASE = tempfile.gettempdir()
TEMP_ROOT = tempfile.mkdtemp(prefix="p-", dir=_BASE)
tempfile.tempdir = TEMP_ROOT
os.environ["TEMP"] = os.environ["TMP"] = TEMP_ROOT


def _remove_temp_root() -> None:
    """Al salir, después de ordenar Qt (`_tidy_exit`) y antes de la salida de PySide6, con la QApplication aún viva
    (recoger objetos de Qt después de destruirla tumba el proceso): cierra lo que aún tenga abiertos archivos de la
    carpeta —el historial de prueba, conexiones que solo esperan al recolector— y la borra. Lo que Windows no deje
    borrar porque sigue abierto se queda, sin fallar."""
    try:
        hs = sys.modules.get("history_shell")
        if hs is not None:
            hs.stop()
    except Exception:  # noqa: BLE001
        pass
    try:
        import gc
        gc.collect()
    except Exception:  # noqa: BLE001
        pass
    tempfile.tempdir = None
    shutil.rmtree(TEMP_ROOT, ignore_errors=True)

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
        for w in qa.allWidgets():
            stop = getattr(w, "stop_threads", None)     # Studio y Edits: sus hilos avisan a la ventana, y destruirla a la vez tumba el proceso
            if stop is not None:
                stop()
        for w in qa.topLevelWidgets():
            w.deleteLater()            # sin close(): un closeEvent podría abrir un diálogo y dejar la salida esperando
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    except Exception:  # noqa: BLE001
        pass


import PySide6.QtWidgets  # noqa: E402,F401
atexit.register(_remove_temp_root)     # `atexit` va al revés: primero _tidy_exit, luego esta, luego PySide6
atexit.register(_tidy_exit)


def mouse_move(w, at, buttons=None) -> None:
    """El ratón por encima de `w`, en `at` (QPoint), sin tocar el puntero de verdad. `buttons`: los que van pulsados, al arrastrar."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(w, QMouseEvent(QEvent.MouseMove, QPointF(at), QPointF(w.mapToGlobal(at)), Qt.NoButton, buttons or Qt.NoButton, Qt.NoModifier))
