"""COMIDA (FOOD STUDIO, D-360): la ventana de la lámina, pantalla por pantalla, y su registro. Plato sintético."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402

import food_synth as S  # noqa: E402
import food.model as FM  # noqa: E402
from tests.test_food import _Base  # noqa: E402


class TestWindow(_Base):
    """La ventana de la lámina, pantalla por pantalla."""

    def _view(self):
        from food.view import FoodView
        cfg = os.path.join(self.tmp, "cfg")
        v = FoodView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        v.sync = True
        v.said = []
        v._info = v.said.append
        v._ask = lambda _t: True
        v.resize(1366, 768)
        return v

    def test_tarjetas_con_raton_y_teclado(self):
        """Lo que no es un botón: niveles, fondos, recortes, círculos y la línea de antes y después."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        v = self._view()
        v.add_photos([self.photo])
        v.show()
        plan = lambda: v.photo()["plan"]                      # noqa: E731
        for step, cards, read in (("amount", v.levels, lambda: plan()["level"]),
                                  ("background", v.bgs, lambda: plan()["bg"]["kind"]),
                                  ("crops", v.crop_cards, lambda: v.crop_sel)):
            v.show_step(step)
            for k, c in cards.items():
                QTest.mouseClick(c, Qt.LeftButton)
                self.assertEqual((read(), c.on), (k, True), step)
            first = next(iter(cards))
            QTest.keyClick(cards[first], Qt.Key_Space)
            self.assertEqual(read(), first)
            self.assertTrue(cards[first].accessibleName())
        v.show_step("overview")
        QApplication.processEvents()
        at = v.compare.split
        QTest.mousePress(v.compare, Qt.LeftButton, Qt.NoModifier, QPoint(v.compare.width() // 3, v.compare.height() // 2))
        self.assertNotEqual(v.compare.split, at)
        v.show_step("clean")
        QApplication.processEvents()
        sp, r = v.spot_view, v.spot_view._rect()
        s, n = next(x for x in sp.spots if not x["keep"]), len(sp.spots)
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, QPoint(int(r.x() + s["u"] * r.width()), int(r.y() + s["v"] * r.height())))
        self.assertTrue(any(x["keep"] for x in sp.spots))
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, QPoint(int(r.x() + 3), int(r.y() + 3)))
        self.assertEqual(len(sp.spots), n + 1)
        v.shutdown()

    def test_six_screens(self):
        v = self._view()
        p2 = S.make(os.path.join(self.tmp, "Patatas.jpg"), dark=1.0, cast=(0, 0, 0))
        v.add_photos([self.photo, p2])
        self.assertEqual(len(v.doc["photos"]), 2)
        self.assertEqual(v.strip.title.text(), "Fotos · 2")
        # 1 · propuestas con antes y después
        v.frame.go("improve")
        v.show_step("overview")
        self.assertEqual(v.i_title.text(), "Hamburguesa")
        self.assertEqual(v.rows["clean"].sub.text(), f"{len(S.CRUMBS)} migas y una mancha")
        self.assertTrue(v.rows["light"].box.isChecked())
        self.assertIsNotNone(v.compare.before)
        self.assertIsNotNone(v.compare.after)
        v.rows["texture"].box.setChecked(False)
        self.assertFalse(v.photo()["plan"]["on"]["texture"])
        v.undo()
        self.assertTrue(v.photo()["plan"]["on"]["texture"])
        # 2 · ¿cuánto?
        v.show_step("amount")
        self.assertTrue(v.levels["recommended"].on)
        self.assertIn("Fuerte", v.lv_warn.text())
        v.set_level("strong")
        self.assertTrue(v.levels["strong"].on)
        self.assertIsNotNone(v.levels["soft"].pic.pixmap())
        # 3 · limpiar: tocar un círculo lo deja; tocar la foto añade otro; Cancelar no cambia nada
        v.show_step("clean")
        n = len([s for s in v.spot_view.spots if not s["keep"]])
        self.assertEqual(v.b_clean.text(), f"Quitar {n}")
        self.assertTrue(v.c_near.isVisibleTo(v.c_near.parentWidget()))
        first = next(s for s in v.spot_view.spots if not s["keep"])
        v.spot_view.click(first["u"], first["v"])
        self.assertEqual(v.b_clean.text(), f"Quitar {n - 1}")
        v.spot_view.click(0.02, 0.02)
        self.assertEqual(v.b_clean.text(), f"Quitar {n}")
        v.cancel_clean()
        self.assertEqual(len(v.photo()["plan"]["spots"]), n + 1)
        v.show_step("clean")
        first = next(s for s in v.spot_view.spots if not s["keep"])
        v.spot_view.click(first["u"], first["v"])
        v.apply_clean()
        self.assertEqual(sum(1 for s in v.photo()["plan"]["spots"] if not s["keep"]), n - 1)
        # 4 · fondo
        v.show_step("background")
        v.set_background("slate")
        self.assertTrue(FM.is_montage(v.photo()["plan"]))
        self.assertIn("montaje", v.bg_warn.text())
        self.assertEqual(v.bg_tag.text(), "El plato es el tuyo; el fondo, no.")
        v.set_background("dark")
        self.assertFalse(FM.is_montage(v.photo()["plan"]))
        # 5 · recortes
        v.like()
        self.assertEqual(v.frame.current(), "delivery")
        self.assertIsNotNone(v.crop_cards["web"].pic.pixmap())
        titles = [n["title"] for n in v.last_crop_notes]
        self.assertTrue(any("imprimir" in t or "blanda" in t for t in titles), titles)
        v.pick_crop("social")
        v.b_text.setChecked(True)
        self.assertTrue(v.photo()["plan"]["crops"]["social"]["text"])
        # 6 · entrega
        v.show_step("deliver")
        self.assertIn("No se ha añadido comida", v.d_ok.text())
        self.assertFalse(v.d_montage.isVisibleTo(v.d_montage.parentWidget()))
        self.assertTrue(v.d_done.text().startswith("Plato limpio"))
        v.save_all()
        files = v.photo()["delivered"]["files"]
        self.assertEqual(len(files), 4)
        self.assertTrue(all(os.path.isfile(f["path"]) for f in files))
        self.assertEqual(v.photo()["state"], "ready")
        v.open_graphics()
        self.assertTrue(any("GRAPHICS" in t for t in v.said))
        self.assertEqual(v.b_same.text(), "Hacer lo mismo en las otras 1")
        v.same_on_others()
        self.assertEqual(v.doc["photos"][1]["state"], "review")
        self.assertEqual(v.doc["photos"][1]["plan"]["crops"]["social"]["text"], True)
        v.save_now()
        import food.store as FS
        self.assertEqual(len(FS.STORE.load(v.cfg, v.doc["id"])["photos"]), 2)
        v.shutdown()

    def test_original_never_changes(self):
        import hashlib
        with open(self.photo, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        v = self._view()
        v.add_photos([self.photo])
        v.frame.go("improve")
        v.like()
        v.save_all()
        with open(self.photo, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), h)
        v.shutdown()


    def test_new_and_recover_by_clicking(self):
        """Los botones y el menú, pulsados: el clic manda un False que «Nueva carta» tomaba por el nombre."""
        from unittest import mock

        from PySide6.QtWidgets import QInputDialog, QPushButton, QToolButton
        v = self._view()
        text = lambda t: mock.patch.object(QInputDialog, "getText", lambda *_a, **_k: (t, True))      # noqa: E731
        v.frame.go("panel")
        with text("Carta de verano"):
            next(b for b in v.findChildren(QPushButton) if b.text().strip() == "Nueva carta").click()
        self.assertEqual(v.doc["name"], "Carta de verano")
        menu = next(b.menu() for b in v.findChildren(QToolButton) if b.menu() and "Cartas" in b.toolTip())
        acts = {a.text(): a for a in menu.actions()}
        with text("Carta de invierno"):
            acts["Nueva carta"].trigger()
        self.assertEqual(v.doc["name"], "Carta de invierno")
        pid = v.doc["id"]
        acts["Eliminar esta carta (a la papelera)"].trigger()
        self.assertIsNone(v.doc)
        with mock.patch.object(QInputDialog, "getItem", lambda _p, _t, _l, names, *_a: (names[0], True)):
            acts["Recuperar una carta eliminada…"].trigger()
        self.assertEqual((v.doc["id"], v.doc["name"]), (pid, "Carta de invierno"))


class TestRegistry(unittest.TestCase):
    def test_registered_in_development_not_for_sale(self):
        import derechos as D
        import workspaces.registry as R
        R.load_builtin()
        self.assertNotIn("food.workspace", R.load_errors())
        w = R.get("food")
        self.assertEqual(w.status, R.DEVELOPMENT)
        self.assertEqual(w.view, "food.view:FoodView")
        self.assertTrue(R.reserved(w), "sin alta comercial: derecho reservado")
        self.assertNotIn("workspace.food.access", {g for g, _, _ in D.GRANTS})


if __name__ == "__main__":
    unittest.main()
