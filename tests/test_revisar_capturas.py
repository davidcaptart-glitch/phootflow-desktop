"""La revisión de la carpeta de capturas (`tools/revisar_capturas.py`), con carpetas de mentira."""
import os
import shutil
import tempfile
import unittest

from tools import revisar_capturas as RC


class Revisar(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def put(self, names, listed=None):
        for i, n in enumerate(names):
            with open(os.path.join(self.d, n), "wb") as f:
                f.write(b"imagen %d" % i)
        with open(os.path.join(self.d, "indice.csv"), "w", encoding="utf-8", newline="") as f:
            f.write(";".join(RC.HEAD) + "\n")
            for n in names if listed is None else listed:
                f.write(f"{n};Graphic Design;Vector;x;noche;1920x1080;Lo que se hace;cerrada\n")

    def notes(self):
        return " | ".join(RC.check(self.d, "Vector")["notes"])

    def test_complete(self):
        self.put(["01_inicio_noche.png", "01_inicio_dia.png", "01_inicio_noche_1366.png"])
        self.assertEqual(self.notes(), "")

    def test_what_is_missing(self):
        self.put(["01_inicio_noche.png", "02_panel_noche.png", "02_panel_dia.png"], ["01_inicio_noche.png", "09_otra_dia.png"])
        n = self.notes()
        for t in ("sin día: 01_inicio", "ninguna a 1366", "sin fila en el índice", "en el índice y sin archivo: 09_otra_dia.png"):
            self.assertIn(t, n)

    def test_same_image(self):
        self.put(["01_a_noche.png", "01_a_dia.png", "01_a_noche_1366.png"])
        shutil.copy(os.path.join(self.d, "01_a_noche.png"), os.path.join(self.d, "01_a_dia.png"))
        self.assertIn("la misma imagen: 01_a_dia.png = 01_a_noche.png", self.notes())

    def test_tidy(self):
        self.put(["01_vacío_noche.png", "01_vacío_dia.png", "03_añadir_noche.png", "03_añadir_dia.png", "02_añadir_noche_1366.png"])
        self.assertEqual(RC.tidy(self.d), 5)
        self.assertEqual(sorted(os.listdir(self.d)), ["01_vacio_dia.png", "01_vacio_noche.png", "03_anadir_dia.png", "03_anadir_noche.png",
                                                      "03_anadir_noche_1366.png", "indice.csv"])
        self.assertEqual(self.notes(), "")
        self.assertEqual(RC.tidy(self.d), 0)

    def test_tidy_never_overwrites(self):
        self.put(["01_año_noche.png", "01_ano_noche.png"])
        RC.tidy(self.d)
        self.assertEqual(sorted(os.listdir(self.d)), sorted(["01_año_noche.png", "01_ano_noche.png", "indice.csv"]))

    def test_private(self):
        self.assertTrue(RC.private("en C:\\Users\\alguien y a@b.com"))
        self.assertFalse(RC.private("Boda de Irene y Pablo"))


if __name__ == "__main__":
    unittest.main()
