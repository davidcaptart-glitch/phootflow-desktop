"""La revisión de Events cabe en pantallas de 1080 y de portátil, también con el escalado de Windows al 125 y 150 %: nada se pisa,
nada desaparece y, si el panel no cabe, se desplaza (antes pedía 1140 px de alto)."""
import os
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QPixmap, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QComboBox, QLabel, QScrollArea,  # noqa: E402
                               QSlider, QWidget)

# lo que queda para la ventana: 1920×1080 y 1366×768 al 100, 125 y 150 %
SIZES = [(1920, 1032), (1366, 720), (1536, 826), (1280, 688), (1093, 576), (911, 480)]


class ReviewFits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import engine as E
        import numpy as np
        import review
        from tests import pick_session as S
        A.make_app()
        cls.tmp = tempfile.mkdtemp()
        cls.host = QWidget()
        cls.host.photos = S.build(cls.tmp, 6)[0]
        cls.host.thumb_pixmap = lambda ph: QPixmap(120, 80)
        img = np.full((400, 600, 3), 90, np.uint8)
        prop = types.SimpleNamespace(folder=cls.tmp, kind=lambda ph: "", has_edit=lambda ph: False)
        cls._sync = review.ReviewDialog._refresh_prop
        review.ReviewDialog._refresh_prop = lambda s: s.prop_info.setText("Edita una foto en Studio o en Edits, apruébala y "
                                                                         "pulsa «Copiar…» para llevar esa edición a otras fotos.")
        cls.d = review.ReviewDialog(cls.host, lambda ph, bw: img, lambda ph, bw: img, lambda ph: False, prop=prop)
        cls.d.setWindowState(Qt.WindowNoState)
        cls.d.show()
        cls.names = {id(w) for w in cls.controls()}
        cls.E = E

    @classmethod
    def tearDownClass(cls):
        import review
        review.ReviewDialog._refresh_prop = cls._sync
        cls.d.deleteLater()
        cls.host.deleteLater()
        QApplication.processEvents()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def controls(cls):
        def inner(w):               # las piezas de dentro de una lista o un desplegable no son controles sueltos
            p = w.parentWidget()
            while p is not None and p is not cls.d:
                if isinstance(p, (QAbstractItemView, QComboBox)):
                    return True
                p = p.parentWidget()
            return False
        return [w for w in cls.d.findChildren(QWidget) if isinstance(w, (QAbstractButton, QComboBox, QSlider, QAbstractItemView, QLabel))
                and w.isVisibleTo(cls.d) and not inner(w)]

    def _size(self, w, h):
        self.d.resize(w, h)
        for _ in range(4):
            QApplication.processEvents()

    def test_fits_without_overlap(self):
        for w, h in SIZES:
            with self.subTest(size=(w, h)):
                self._size(w, h)
                self.assertEqual((self.d.width(), self.d.height()), (w, h), "la ventana pide más que la pantalla")
                cs = self.controls()
                self.assertEqual({id(c) for c in cs}, self.names, "un control ha desaparecido")
                rects = [(c, c.rect().translated(c.mapTo(self.d, QPoint(0, 0)))) for c in cs]
                for i, (a, ra) in enumerate(rects):
                    if isinstance(a, (QAbstractButton, QComboBox, QSlider)):
                        need = a.minimumSizeHint()
                        self.assertGreaterEqual(ra.width(), need.width() - 1, a.toolTip())
                        self.assertGreaterEqual(ra.height(), need.height() - 1, a.toolTip())
                    for b, rb in rects[i + 1:]:
                        if _panel(a) is not _panel(b):      # lo desplazado del panel no se ve fuera de él
                            continue
                        over = ra.intersected(rb)
                        self.assertFalse(over.width() > 1 and over.height() > 1, f"se pisan «{_what(a)}» y «{_what(b)}»: {ra} {rb}")

    def test_everything_can_be_reached(self):
        for w, h in SIZES:
            self._size(w, h)
            for c in self.controls():
                with self.subTest(size=(w, h), control=_what(c)):
                    p = _panel(c)
                    if p is not None:
                        p.ensureWidgetVisible(c, 0, 0)
                        QApplication.processEvents()
                        r = c.rect().translated(c.mapTo(p.viewport(), QPoint(0, 0)))
                        view = p.viewport().rect()
                    else:
                        r, view = c.rect().translated(c.mapTo(self.d, QPoint(0, 0))), self.d.rect()
                    self.assertTrue(r.left() >= view.left() and r.right() <= view.right(), "cortado a lo ancho")
                    self.assertTrue(view.contains(r) or r.height() > view.height(), "no se llega a verlo")

    def test_wheel_over_a_setting_does_not_change_it(self):
        self._size(1366, 720)
        for c in (self.d.bokeh_cb, self.d.speed_cb, self.d.ret_cb, self.d.ratio_cb, self.d.enh_amt, self.d.ang):
            get = c.value if isinstance(c, QSlider) else c.currentIndex
            c.setFocus()
            old = get()
            p = QPointF(c.rect().center())
            for dy in (-120, 120):
                QApplication.sendEvent(c, QWheelEvent(p, QPointF(c.mapToGlobal(p.toPoint())), QPoint(), QPoint(0, dy), Qt.NoButton,
                                                      Qt.NoModifier, Qt.NoScrollPhase, False))
                self.assertEqual(get(), old, c.toolTip())

    def test_two_thousand_photos_on_the_narrowest_screen(self):
        self._size(911, 480)
        old = self.d.title.text(), self.d.counts.text(), self.d.b_export.text()
        self.d.title.setText(self.d.title.text().replace("1/6", "1250/2000"))
        self.d.counts.setText("1750 aprobadas · 1250 rechazadas · 1750 sin revisar")
        self.d.b_export.setText("Exportar 1750 aprobadas")
        self.d.layout().activate()
        self.assertLessEqual(self.d.layout().minimumSize().width(), 911)
        self.d.title.setText(old[0])
        self.d.counts.setText(old[1])
        self.d.b_export.setText(old[2])

    def test_names_come_back_when_there_is_room(self):
        self._size(911, 480)
        self._size(1920, 1032)
        for b, t in ((self.d.b_crop, "Recortar"), (self.d.b_studio, "Editar en Studio"), (self.d.b_edits, "Editar en Edits")):
            self.assertEqual(b.text().strip(), t)


def _panel(w):
    p = w.parentWidget()
    while p is not None and not isinstance(p, QScrollArea):
        p = p.parentWidget()
    return p


def _what(w):
    return (w.toolTip() or getattr(w, "text", lambda: "")() or type(w).__name__)[:50]


if __name__ == "__main__":
    unittest.main()
