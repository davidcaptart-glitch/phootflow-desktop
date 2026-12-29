"""COMIDA: el recorrido entero con la ventana real, trabajos en segundo plano incluidos. Platos y fotos inventados."""
import hashlib
import os
import shutil
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import flow_store as FLS  # noqa: E402
import food.model as FM  # noqa: E402
import food_synth as S  # noqa: E402
from tests.test_food import _Base  # noqa: E402

NAMES = ("Hamburguesa", "Patatas", "Ensalada", "Tarta", "Croquetas")


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Recorrido(_Base):
    N = 5
    SIZE = (800, 600)

    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.tmp, "Fotos")
        os.makedirs(self.dir)
        first = S.make(os.path.join(self.dir, "base.jpg"), size=self.SIZE)
        self.names = [NAMES[i] if i < len(NAMES) else f"Plato {i:03d}" for i in range(self.N)]
        for n in self.names:
            shutil.copyfile(first, os.path.join(self.dir, n + ".jpg"))
        os.remove(first)
        self.before = {n: sha(os.path.join(self.dir, n + ".jpg")) for n in self.names}
        self.cfg = os.path.join(self.tmp, "cfg")
        self.said, self.asked, self.opened = [], [], []

    def open(self):
        from food.view import FoodView
        v = FoodView(self.cfg, None)
        v.qs = QSettings(os.path.join(self.tmp, "t.ini"), QSettings.IniFormat)
        v._info = self.said.append
        v._ask = lambda t: self.asked.append(t) or True
        v.open_in = lambda env, p: self.opened.append((env, p))
        v.resize(1290, 700)
        v.show()
        self.v = v
        v._open_last()
        self.wait()
        return v

    def wait(self, s=600):
        end, calm = time.time() + s, 0
        while calm < 3:
            self.assertLess(time.time(), end, "no acaba")
            QApplication.processEvents()
            calm = 0 if self.v.jobs or self.v.render_timer.isActive() else calm + 1
            time.sleep(0.01)

    def close(self):
        self.v.shutdown()
        self.v.close()

    def files(self):
        return sorted(os.path.relpath(os.path.join(b, f), self.dir) for b, _d, fs in os.walk(self.dir) for f in fs
                      if "Comida" in b)

    def test_recorrido(self):
        v = self.open()
        v.new_project("Carta de otoño")
        v.add_photos([os.path.join(self.dir, n + ".jpg") for n in self.names])
        self.wait()
        self.assertEqual(len(v._thumbs), self.N)
        v.frame.go("improve")
        self.wait()
        self.assertTrue(v.photo()["plan"]["proposed"])
        self.assertIsNotNone(v.compare.after)
        v.set_background("slate")
        # lo mismo en las otras: se miran sin parar la ventana
        v.like()
        v.show_step("deliver")
        plans = [(p["state"], dict(p["plan"]["bg"])) for p in v.doc["photos"][1:]]
        v.b_same.click()
        self.wait()
        self.assertEqual([p["state"] for p in v.doc["photos"][1:]], ["review"] * (self.N - 1))
        self.assertTrue(all(p["plan"]["bg"]["kind"] == "slate" for p in v.doc["photos"][1:]))
        v.undo()
        self.assertEqual([(p["state"], dict(p["plan"]["bg"])) for p in v.doc["photos"][1:]], plans)
        v.redo()
        self.assertTrue(all(p["plan"]["bg"]["kind"] == "slate" for p in v.doc["photos"][1:]))
        # guardar y cambiar de foto mientras guarda: se apunta igual, y la segunda vez no sale «… 2»
        v.save_all()
        v.pick(v.doc["photos"][1]["id"])
        self.wait()
        self.assertEqual(v.doc["photos"][0]["state"], "ready")
        self.assertEqual(len(self.files()), 4)
        # guardar todas; cerrar a mitad: lo guardado se sabe al volver
        v.save_every()
        self.assertIn("por revisar", self.asked[-1])
        end = time.time() + 60
        while sum(bool(p["delivered"]) for p in v.doc["photos"]) < 2 and time.time() < end:
            QApplication.processEvents()
        v.new_project("Otra")                               # mientras guarda, no se cambia de carta
        self.assertEqual(v.doc["name"], "Carta de otoño")
        self.close()
        v = self.open()
        half = sum(bool(p["delivered"]) for p in v.doc["photos"])
        self.assertEqual(len(self.files()), 4 * half)
        self.assertTrue(2 <= half < self.N, half)
        v.save_every()
        self.wait()
        self.assertEqual({FM.saved_state(p) for p in v.doc["photos"]}, {"current"})
        self.assertEqual(len(self.files()), 4 * self.N)
        self.assertFalse([f for f in self.files() if f.endswith((" 2.jpg", " 2.tif", ".part"))])
        # deshacer no olvida lo guardado; cambiar algo después se dice
        v.pick(v.doc["photos"][0]["id"])
        v.set_level("strong")
        self.assertIn("cambiada", v.ph_list.item(0).text())
        v.undo()
        self.assertEqual(FM.saved_state(v.doc["photos"][0]), "current")
        # la carta: platos de las fotos, ficha, orden, montar, precio nuevo y al día
        v.frame.go("panel")
        v.dishes_from_photos()
        self.assertEqual(v.dishes.t.rowCount(), self.N)
        v._record_dialog = lambda _t, vals: {**vals, "price": "12", "allergens": "gluten", "section": "Platos"}
        for d in list(v.doc["dishes"]):
            v.edit_record("dishes", d["id"])
        self.assertTrue(v.mount_menu("a4"))
        env, path = self.opened[-1]
        self.assertEqual(env, "flow")
        els = [e for p in FLS.read(path)["pages"] for e in p["elements"]]
        self.assertEqual(sum(e.get("text") == "12,00 €" for e in els), self.N)
        self.assertEqual(sum(str(e.get("path", "")).endswith("Carta.tif") for e in els), self.N)
        v._record_dialog = lambda _t, vals: {**vals, "price": "14,5"}
        v.edit_record("dishes", v.doc["dishes"][0]["id"])
        self.assertTrue(v.b_update.isVisibleTo(v))
        v.undo()
        self.assertFalse(v.b_update.isVisibleTo(v), "deshacer el precio: la carta vuelve a estar al día")
        v.redo()
        self.assertTrue(v.update_menu())
        self.assertIn("14,50 €", [e.get("text") for p in FLS.read(path)["pages"] for e in p["elements"]])
        out = os.path.join(self.tmp, "carta.pdf")
        v.menu_pdf(out)
        self.wait()
        self.assertGreater(os.path.getsize(out), 1000)
        self.close()
        # carpeta movida, abriendo otra vez
        new = os.path.join(self.tmp, "Otro sitio")
        shutil.move(self.dir, new)
        self.dir = new
        v = self.open()
        self.assertTrue(v.ph_lost.isVisibleTo(v.frame) or v.ph_lost.t.text())
        self.assertTrue(v.find_photos(new))
        self.wait()
        self.assertEqual({FM.saved_state(p) for p in v.doc["photos"]}, {"current"})
        self.assertTrue(v.b_update.isVisibleTo(v), "las fotos de la carta están en otro sitio")
        self.assertTrue(v.update_menu())
        self.assertEqual(len(v.doc["dishes"]), self.N)
        # una versión de antes no olvida lo guardado ni la carta montada
        v.restore_version(self.version(v))
        self.assertEqual({FM.saved_state(p) for p in v.doc["photos"]}, {"current"})
        self.assertTrue(v.doc["menu"])
        self.close()
        self.assertEqual({n: sha(os.path.join(self.dir, n + ".jpg")) for n in self.names}, self.before)

    def version(self, v):
        import food.store as FS
        FS.STORE.snapshot(self.cfg, dict(v.doc, menu={}, photos=[dict(p, delivered={}) for p in v.doc["photos"]]), "x")
        return next(x["path"] for x in FS.STORE.versions(self.cfg, v.doc["id"]) if x["label"] == "x")


if __name__ == "__main__":
    unittest.main()
