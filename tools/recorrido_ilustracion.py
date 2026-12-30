"""Pulsa de verdad todo lo que hay en ILUSTRACIÓN, dentro de la ventana de PhootFlow y con un personaje ya empezado, y lo apunta.

    python tools/recorrido_ilustracion.py <carpeta> [1366x768|1920x1080] [aceptar] [gl] [solo=<apartado>]

Es `tools/recorrido_botones.py` con lo propio de este espacio: el personaje de muestra de `capturas_ejemplos`, el grupo de «Mis personajes», los
tres pasos del modelo 3D (con «gl», que pinta con la tarjeta gráfica sin enseñar la ventana) y, en «Pintar», los pinceles y la banda: las
herramientas de Vector tienen su propio recorrido."""
import os
import sys
import tempfile
import time

GL = "gl" in sys.argv
sys.argv = [sys.argv[0], sys.argv[1], "illustration", *[a for a in sys.argv[2:] if a != "gl"]]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import recorrido_botones as R  # noqa: E402

if GL:
    os.environ["QT_QPA_PLATFORM"] = "windows" if sys.platform == "win32" else "cocoa"
    os.environ.update(QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR="1")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QColorDialog  # noqa: E402


def _seed(_space: str) -> tuple:
    """Lo guardado, hecho con el motor; lo pintado se añade ya en la ventana."""
    from illustration import anatomy as AN
    from illustration import model as IM
    from illustration import store as ST
    cfg = tempfile.mkdtemp()
    c = next(x for x in AN.characters("comic") if x["id"] == "exploradora")
    doc = IM.new_project("Vera, la exploradora", c, True)
    ST.save(cfg, doc)
    ST.save_character(cfg, c, "Vera de siempre")
    return cfg, None


class Walk(R.Walk):
    step = ""

    def install(self) -> None:
        super().install()

        def color(start=None, _parent=None, title="", *_a, **_k):
            self.note("color", title)
            return QColor("#8844CC") if R.ACCEPT else QColor()
        QColorDialog.getColor = staticmethod(color)

    def all_pages(self) -> None:
        if GL:
            self.sh.setAttribute(Qt.WA_DontShowOnScreen, True)
        import tools.capturas_ejemplos as CE
        self.v.frame.go("paint")
        R.pump(.5)
        CE._ink(self.v)
        self.v.frame.go("panel")
        super().all_pages()

    def controls(self) -> list:
        lent, top = self.v.paint.view, getattr(getattr(self.v, "mc", None), "top", None)
        own = [w for w in super().controls() if lent is None or not lent.isAncestorOf(w)]
        return own + [w for w in (top.findChildren(QAbstractButton) if top is not None else ()) if w.isVisible()]

    def look(self) -> bytes:
        """La ventana entera: la barra de arriba es del marco, no del espacio. Sin la mascota ni el foco."""
        a, f = getattr(self.sh, "assistant", None), QApplication.focusWidget()
        if a is not None and a.isVisible():
            a.hide()
        if f is not None and f.window() is self.sh:
            f.clearFocus()
            R.pump(.02)
        im = self.sh.grab().toImage()
        return bytes(im.constBits())

    def go(self, key: str) -> None:
        super().go(key)
        m = self.v.p_model
        if key == "model" and GL:
            end = time.time() + 90
            while not m.ready and time.time() < end:
                R.pump(.05)
            if self.step and m.step != self.step:
                m.go(self.step)
                R.pump(.4)
        elif key == "paint" and self.v.paint.lends():
            self.v.paint.b_more.click()
            R.pump(.2)

    def page_walk(self, key: str) -> None:
        if key != "model" or not GL:
            return super().page_walk(key)
        for self.step in ("pose", "light", "trace"):
            self.v.frame.go("panel")
            super().page_walk(key)
            self.shot(self.sh, f"modelo_{self.step}")
        self.step = ""


R.seed, R.Walk = _seed, Walk
if __name__ == "__main__":
    R.main()
