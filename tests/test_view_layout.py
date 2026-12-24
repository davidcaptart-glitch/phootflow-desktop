"""Distribución aprobada de los espacios (workspaces.view_layout): recorrido, tira, propiedades y plegado."""
import unittest

import tests._qt_env  # noqa: F401  (offscreen + fuentes de Windows)
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import fold_panel as FP  # noqa: E402
import workspaces.view_kit as VK  # noqa: E402

APP = QApplication.instance() or QApplication([])
STEPS = [("job", "Trabajo"), ("designs", "Diseños"), ("prep", "Preparar"), ("white", "Tinta blanca"),
         ("gang_sheet", "Planchas"), ("cut", "Corte"), ("preflight", "Preflight"), ("export", "Exportar")]


def frame(layout="route", w=1290, sides=True):
    s = FP._settings()
    s.remove("fold/ws.dtf.strip")
    s.remove("fold/ws.dtf.props")
    f = VK.WorkspaceFrame("dtf", layout=layout)
    f.add_page("panel", "Panel", "info", QWidget())
    for k, t in STEPS:
        f.add_page(k, t, "image", VK.Page(t))
    if sides:
        f.tira = f.strip("Diseños", add=lambda: None, empty="Nada todavía")
        f.datos = f.props()
    f.resize(w, 560)
    f.show()
    APP.processEvents()
    return f


class OptionalTest(unittest.TestCase):
    def test_sin_pedirla_todo_igual(self):
        f = frame("nav", sides=False)
        self.assertIsNone(f.route)
        self.assertIsNone(f._sides)
        self.assertFalse(f.nav.isHidden())
        self.assertEqual(f.body.count(), 2)
        f.set_done("job")                      # no molesta
        f.close()

    def test_distribucion_desconocida(self):
        with self.assertRaises(ValueError):
            VK.WorkspaceFrame("dtf", layout="otra")


class RouteTest(unittest.TestCase):
    def test_pinta_la_navegacion_y_navega(self):
        f = frame()
        r = f.route
        self.assertEqual(list(r.steps), f.keys())
        self.assertTrue(f.nav.isHidden())
        f.go("panel")
        QTest.mouseClick(r.steps["prep"], Qt.LeftButton)
        self.assertEqual(f.current(), "prep")
        self.assertTrue(r.steps["prep"].isChecked())
        QTest.mouseClick(r.steps["prep"], Qt.LeftButton)     # pulsarlo otra vez no lo apaga
        self.assertEqual([k for k, s in r.steps.items() if s.isChecked()], ["prep"])
        f.set_enabled("cut", False)
        self.assertFalse(r.steps["cut"].isEnabled())
        f.set_enabled("cut", True)
        self.assertTrue(r.steps["cut"].isEnabled())
        f.set_done("job")
        self.assertTrue(r.steps["job"].done)
        f.close()

    def test_bloqueada_y_desbloqueada(self):
        f = VK.WorkspaceFrame("dtf", layout="route")
        f.add_page("panel", "Panel", "info", QWidget())
        f.add_locked("rip", "Comprobar el RIP")
        s = f.route.steps["rip"]
        self.assertTrue(s.locked and not s.isEnabled())
        self.assertEqual(s.text(), "Comprobar el RIP")
        f.unlock("rip", QWidget())
        s = f.route.steps["rip"]
        self.assertTrue(s.isEnabled() and not s.locked)
        self.assertEqual(s.text(), "Comprobar el RIP")

    def test_cabe_y_no_agranda_la_ventana(self):
        f = frame()
        self.assertFalse(any(s.compact for s in f.route.steps.values()), "a 1366 con el carril caben los nombres")
        for w in (1290, 800):
            f.resize(w, 560)
            APP.processEvents()
            self.assertEqual(f.width(), w)
            last = f.route.steps["export"]
            self.assertLessEqual(last.geometry().right(), f.route.width())
        self.assertTrue(f.route.steps["cut"].compact, "estrecha: solo el número")
        f.close()


class StripTest(unittest.TestCase):
    def test_elegir_rellenar_y_vacia(self):
        f = frame()
        t, got = f.tira, []
        t.picked.connect(got.append)
        t.set_items([("a", "Escudo", "28 × 31 cm", None), ("b", "Dorsal", "", None, True)], "b")
        self.assertEqual((t.current(), got), ("b", []), "rellenarla no elige nada")
        t.set_current("a")
        self.assertEqual((t.current(), got), ("a", []))
        t.list.setCurrentRow(1)
        self.assertEqual(got, ["b"])
        t.set_items([])
        self.assertTrue(t.list.isHidden() and not t.empty.isHidden())
        self.assertEqual(t.current(), "")
        f.close()


class PropsTest(unittest.TestCase):
    def test_datos_y_siguiente_paso(self):
        f = frame()
        p, ran = f.datos, []
        p.fact("size", "Tamaño")
        self.assertTrue(p.facts["size"]._card.isHidden(), "sin dato no hay tarjeta")
        p.set_fact("size", "28 × 31 cm")
        self.assertFalse(p.facts["size"]._card.isHidden())
        p.table("Proyecto", [("film", "Film")])
        p.set_row("film", "")
        self.assertEqual(p.rows["film"][1].text(), "—")
        self.assertTrue(p.b_next.isHidden())
        p.set_next("Preparar los diseños", lambda: ran.append(1))
        p.b_next.click()
        self.assertEqual(ran, [1])
        f.close()

    def test_ajustes_de_una_pagina(self):
        f = frame()
        a, b = QWidget(), QWidget()
        f.datos.page_card("prep", a)
        f.go("prep")
        f.datos.page_card("white", b)
        self.assertTrue(a.isVisible() and not b.isVisible())
        f.go("white")
        self.assertTrue(b.isVisible() and not a.isVisible())
        f.go("job")
        self.assertFalse(a.isVisible() or b.isVisible())
        f.close()

    def test_una_pagina_grande_no_agranda_la_ventana(self):
        f = frame()
        big = QWidget()
        big.setMinimumSize(1900, 1200)
        f.add_page("big", "Grande", "image", big)
        self.assertLess(f.minimumSizeHint().width(), 1291)
        self.assertLess(f.minimumSizeHint().height(), 600)
        f.close()

    def test_la_mascota_no_tapa_las_propiedades(self):
        import assistant_ui
        f = frame()
        self.assertTrue(f.datos.property(assistant_ui.AVOID))
        f.close()

    def test_una_sola_accion_principal(self):
        f = frame()
        f.page("job").primary("Nuevo")
        f.go("job")
        self.assertEqual(f.datos.b_next.objectName(), "ghost")
        f.go("prep")
        self.assertEqual(f.datos.b_next.objectName(), "primary")
        f.close()


class SidesTest(unittest.TestCase):
    def state(self, f):
        return f._sides.left.holder.isHidden(), f._sides.right.holder.isHidden()

    def test_que_se_ve_en_cada_pagina(self):
        f = frame()
        f.go("panel")
        self.assertEqual(self.state(f), (True, True))
        f.go("prep")
        self.assertEqual(self.state(f), (False, False))
        f.sides_for("job", strip=False)
        f.go("job")
        self.assertEqual(self.state(f), (True, False))
        f.add_hidden("modulo", VK.BorrowBand("dtf"))
        f.go("modulo")
        self.assertEqual(self.state(f), (True, True))
        f.close()

    def test_estrecha_pliega_y_vuelve(self):
        f = frame()
        f.go("prep")
        left, right = f._sides.left.fold, f._sides.right.fold
        self.assertTrue(left.is_open() and right.is_open(), "a 1366 caben los dos")
        self.assertGreaterEqual(f.pages.width(), f._sides.work_min)
        f.resize(1000, 560)
        APP.processEvents()
        self.assertFalse(left.is_open())
        self.assertTrue(right.is_open())
        f.resize(1290, 560)
        APP.processEvents()
        self.assertTrue(left.is_open(), "al ensanchar vuelve")
        left.set_open(False)                    # plegada por la persona: ensanchar no la abre
        f.resize(1500, 560)
        APP.processEvents()
        self.assertFalse(left.is_open())
        left.set_open(True)
        f.close()

    def test_abrirla_a_mano_en_estrecho_se_respeta(self):
        f = frame(w=1000)
        f.go("prep")
        left = f._sides.left.fold
        self.assertFalse(left.is_open())
        left.set_open(True)
        f.resize(990, 560)
        APP.processEvents()
        self.assertTrue(left.is_open())
        f.close()

    def test_nada_suelto_como_ventana(self):
        before = set(APP.topLevelWidgets())
        f = frame()
        loose = [w for w in APP.topLevelWidgets() if w not in before and w is not f and w.isVisible()]
        self.assertEqual(loose, [])
        f.close()

    def test_tab_pliega_y_vuelve(self):
        f = frame()
        f.go("prep")
        FP.tab(f.fold_panels)
        self.assertFalse(any(x.is_open() for x in f.fold_panels))
        FP.tab(f.fold_panels)
        self.assertTrue(all(x.is_open() for x in f.fold_panels))
        f.close()


if __name__ == "__main__":
    unittest.main()
