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
    elif family and family not in _here and family not in _asked:
        _asked.add(family)
        if not is_here(family):
            mine()


def mine() -> None:
    """Las que la persona ha añadido, bajado o hecho en «Letra»: una vez, al arrancar o cuando un dibujo pide una que aún no está."""
    global _mine
    if _mine:
        return
    _mine = True
    import graphics_elements as GE
    import graphics_online as GO
    from storage import home
    try:
        GE.register_fonts(GO.Store(home.data(fallback="~/.config")))
    except OSError:
        pass


# ------------------------------------------------------------------ la letra que falta
# Si un diseño pide una letra que no está en este equipo, Qt pone cualquiera (una finísima, o Tahoma para una manuscrita). Se pinta con una de las
# nuestras del mismo tipo, y el diseño sigue pidiendo la suya: al instalarla vuelve sola.
STAND_IN = {"Serif": "Crimson Text", "Sans": "Work Sans", "Manuscrita": "Caveat", "Display": "Archivo Black", "Mono": "JetBrains Mono", "Estrecha": "Oswald"}
_WORDS = (("Mono", ("mono", "code", "courier", "consol", "typewriter")),
          ("Manuscrita", ("script", "hand", "brush", "signature", "calligra", "marker", "cursive", "vibes", "chancery", "segoe print")),
          ("Estrecha", ("condensed", "narrow", "compressed", "cond ")),
          ("Sans", ("sans", "grotesk", "grotesque", "gothic", "helvetica", "arial", "futura", "avenir", "gill")),
          ("Serif", ("serif", "garamond", "baskerville", "bodoni", "didot", "caslon", "times", "roman", "georgia", "cambria", "palatino", "slab", "antiqua",
                     "playfair", "minion")),
          ("Display", ("black", "heavy", "poster", "display", "stencil", "ultra")))
_mine, _asked = False, set()
_here: set = set()                        # las que ya se ha visto que están


def kind(family: str) -> str:
    """De qué tipo es una letra por su nombre: la lista de Google Fonts primero; si no, lo que dice el propio nombre."""
    import graphics_online as GO
    low = " ".join((family or "").lower().split())
    for name, cat in GO.FONTS:
        if low == name.lower():
            return "Estrecha" if "condensed" in low else cat
    return next((k for k, words in _WORDS if any(w in low + " " for w in words)), "Sans")


def is_here(family: str) -> bool:
    """¿Se puede pintar con esa letra en este equipo? Sin Qt, se supone que sí."""
    if not family or family in _here or family in FILES:
        return True
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QGuiApplication
    if QGuiApplication.instance() is None:
        return True
    got = QFontInfo(QFont(family)).family().lower()         # Windows da «Archivo» por «Archivo Black»: también vale
    if QFontDatabase.hasFamily(family) or (got and (family.lower() + " ").startswith(got + " ")):
        _here.add(family)
        return True
    return False


def usable(family) -> str:
    """La letra con la que se pinta: la pedida (cargándola si es de las nuestras) o, si falta, su suplente."""
    family = family or "Segoe UI"
    need(family)
    if is_here(family) or "emoji" in family.lower() or "symbol" in family.lower():
        return family
    load()
    return STAND_IN[kind(family)]


def missing(d: dict) -> list:
    """Las letras que pide un diseño y no están en este equipo, en orden y sin repetir."""
    load()
    out = []
    for pg in d.get("pages") or [d]:
        for el in pg.get("elements") or []:
            f = el.get("font")
            if el.get("type") == "text" and f and f not in out and not is_here(f):
                out.append(f)
    return out


def summary(names) -> str:
    """Lo que se dice al abrir o exportar un diseño con letras que faltan («» si no falta ninguna)."""
    names = list(names)
    if not names:
        return ""
    if len(names) == 1:
        return f"Falta la letra «{names[0]}»: se ve con «{usable(names[0])}» hasta que la añadas en Elementos › Fuentes"
    return f"Faltan {len(names)} letras ({', '.join(names[:3])}{'…' if len(names) > 3 else ''}): se ven con otras parecidas hasta que las añadas en Elementos › Fuentes"
