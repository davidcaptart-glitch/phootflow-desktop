"""Abrir otra carpeta con una foto elegida: la rejilla se vacía sin «elegir» fotos de la sesión anterior."""
import unittest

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


if __name__ == "__main__":
    unittest.main()
