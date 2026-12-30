"""Abrir otra carpeta con una foto elegida: la rejilla se vacía sin «elegir» fotos de la sesión anterior."""
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import app as A
import engine as E


class Reabrir(unittest.TestCase):
    def test_vaciar_la_rejilla_no_elige_nada(self):
        A.make_app()
        m = A.Main()
        try:
            m.photos = [E.Photo(path=f"C:/x/{i}.jpg", name=str(i)) for i in range(4)]
            m.fill_grid()
            m.grid.setCurrentRow(1)
            seen = []
            m.grid.currentRowChanged.connect(seen.append)
            m.photos = []
            m.fill_grid()
            self.assertEqual((seen, m.grid.count()), ([], 0))
        finally:
            m.deleteLater()

    def test_una_carpeta_sin_fotos_no_deja_las_de_antes(self):
        A.make_app()
        m = A.Main()
        try:
            m.photos = [E.Photo(path=f"C:/x/{i}.jpg", name=str(i)) for i in range(4)]
            m.fill_grid()
            m.grid.setCurrentRow(1)
            with tempfile.TemporaryDirectory() as d, mock.patch.object(A.QMessageBox, "information") as say:
                m.src.setText(d)
                m.start_analyze()
                say.assert_called_once()
            self.assertEqual((m.photos, m.grid.count(), m.cur), ([], 0, None))
            m.set_keep(False)                                   # daba error: la rejilla enseñaba fotos que ya no estaban
            m.set_filter("fav")
        finally:
            m.deleteLater()


if __name__ == "__main__":
    unittest.main()
