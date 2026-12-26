"""Las letras que trae PhootFlow para sus plantillas (assets/graphics/fuentes). Sin ventanas.

`load()` se las da a Qt una vez (28 letras, unos 15 ms); la llaman GRAPHICS y FLOW al abrirse y, por si nadie los ha abierto (exportar,
una miniatura, VECTOR), quien va a pintar un texto con `need(familia)`. Si el equipo ya tiene esa familia instalada, manda la suya."""
from __future__ import annotations

import contextlib
import os
import threading

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "graphics", "fuentes")
FILES = {"Amatic SC": "amatic-sc", "Anton": "anton", "Archivo Black": "archivo-black", "Baloo 2": "baloo-2", "Bangers": "bangers", "Bebas Neue": "bebas-neue",
         "Bellefair": "bellefair", "Black Ops One": "black-ops-one", "Bungee": "bungee", "Caveat": "caveat", "Chewy": "chewy", "Cinzel": "cinzel",
         "Courier Prime": "courier-prime", "Crimson Text": "crimson-text", "Fraunces": "fraunces", "Great Vibes": "great-vibes", "JetBrains Mono": "jetbrains-mono",
         "Jost": "jost", "Kanit": "kanit", "Luckiest Guy": "luckiest-guy", "Monoton": "monoton", "Oswald": "oswald", "Pacifico": "pacifico", "Poppins": "poppins",
         "Prata": "prata", "Spectral": "spectral", "Work Sans": "work-sans", "Young Serif": "young-serif"}
_lock = threading.RLock()                 # al dar una letra a Qt, los selectores de fuente avisan y pueden volver a entrar aquí
_loaded = False
_loading = False


def load() -> tuple:
    """Todas, una sola vez. Devuelve sus nombres. Sin aplicación de Qt no hace nada (se puede volver a llamar)."""
    global _loaded, _loading
    if _loaded:
        return tuple(FILES)
    from PySide6.QtGui import QFontDatabase, QGuiApplication
    if QGuiApplication.instance() is None:
        return ()
    with _lock:
        if not _loaded and not _loading:
            _loading = True
            try:
                with quiet():
                    for family, name in FILES.items():
                        path = os.path.join(HERE, name + ".ttf")
                        if not QFontDatabase.hasFamily(family) and os.path.isfile(path):
                            QFontDatabase.addApplicationFont(path)
                _loaded = True
            finally:
                _loading = False
    return tuple(FILES)


@contextlib.contextmanager
def quiet():
    """Dar letras a Qt rehace los selectores de fuente abiertos, y avisan como si la persona hubiera cambiado la letra: se callan mientras."""
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication, QFontComboBox
    app = QApplication.instance()
    boxes = []
    if isinstance(app, QApplication) and QThread.currentThread() is app.thread():
        boxes = [w for w in app.allWidgets() if isinstance(w, QFontComboBox) and not w.signalsBlocked()]
    for w in boxes:
        w.blockSignals(True)
    try:
        yield
    finally:
        for w in boxes:
            w.blockSignals(False)


def need(family) -> None:
    """Antes de pintar con esta familia: si es de las nuestras y aún no están, se cargan."""
    if not _loaded and family in FILES:
        load()
