"""PRODUCT STUDIO: el recorrido entero con la ventana real. Productos y fotos inventados; nada se sube a ninguna tienda."""
import hashlib
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])

import cv2  # noqa: E402

import product.cutout as C  # noqa: E402
import product.model as PM  # noqa: E402
import product.shop as SH  # noqa: E402
import product.store as PS  # noqa: E402
import product.thumbs as PT  # noqa: E402
import studio_engine as SE  # noqa: E402
from tests.test_product_shop import photo  # noqa: E402


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Recorrido(unittest.TestCase):
    PRODUCTS, PHOTOS, SIZE = 4, 1, (700, 500)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pf_product_")
        self.cfg, self.folder = os.path.join(self.tmp, "cfg"), os.path.join(self.tmp, "Fotos")
        card = os.path.join(self.tmp, "tarjeta")
        os.makedirs(card)
        first = os.path.join(card, "base.png")
        photo(first, self.SIZE)
        self.names = [f"Producto {i + 1:03d}" for i in range(self.PRODUCTS)]
        self.card = {n: [os.path.join(card, f"{n} {k}.png") for k in range(self.PHOTOS)] for n in self.names}
        for fs in self.card.values():
            for f in fs:
                shutil.copyfile(first, f)
        os.remove(first)
        self.said, self.asked, self.opened = [], [], []
        self.answer, self.text, self.files, self.dir = QMessageBox.Yes, "", [], ""
        for cls, name, fn in (
                (QMessageBox, "information", lambda _p, _t, x, *a: self.said.append(x)),
                (QMessageBox, "warning", lambda _p, _t, x, *a: self.said.append(x)),
                (QMessageBox, "question", lambda _p, _t, x, *a: self.asked.append(x) or self.answer),
                (QInputDialog, "getText", lambda *a, **k: (self.text, True)),
                (QInputDialog, "getItem", lambda _p, _t, _l, items, *a: (items[0], True)),
                (QFileDialog, "getOpenFileNames", lambda *a, **k: (self.files, "")),
                (QFileDialog, "getExistingDirectory", lambda *a, **k: self.dir)):
            m = mock.patch.object(cls, name, staticmethod(fn))
            m.start()
            self.addCleanup(m.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def open(self):
        from product.view import ProductView
        v = self.v = ProductView(self.cfg, None)
        v.qs = QSettings(os.path.join(self.tmp, "t.ini"), QSettings.IniFormat)
        v.open_in = lambda env, p: self.opened.append((env, p))
        v.resize(1290, 700)
        v.show()
        v._open_last()
        self.wait()
        return v

    def wait(self, s=600):
        end, calm = time.time() + s, 0
        while calm < 5:
            self.assertLess(time.time(), end, "no acaba")
            QApplication.processEvents()
            busy = self.v._busy or self.v.running() or self.v.cutout.timer.isActive() or self.v.shop._running() or self.v.shop._poll.isActive() \
                or self.v.cutout.status.text() == "Calculando…"
            calm = 0 if busy else calm + 1
            time.sleep(0.01)

    def close(self):
        self.v.shutdown()
        self.v.close()

    def shop_files(self, root=None):
        d = os.path.join(root or self.folder, SH.TIENDA)
        return sorted(os.path.relpath(os.path.join(b, f), d) for b, _d, fs in os.walk(d) for f in fs if f.endswith(".jpg"))

    def add_products(self):
        v = self.v
        v._set_doc(PS.create(self.cfg, "Colección Alba", self.folder, "cosmetica", "Alba"))
        v.show_section("products")
        for i, n in enumerate(self.names):
            self.text, self.files = n, self.card[n]
            v.new_product()
            v.pr_sku.setText(f"ALB-{i + 1:03d}")
            v.pr_sku.editingFinished.emit()
            v.import_photos()

    def test_recorrido(self):
        v = self.open()
        self.add_products()
        orig = {f: sha(f) for b, _d, fs in os.walk(self.folder) for f in (os.path.join(b, x) for x in fs) if "Originales" in b}
        self.assertEqual(len(orig), self.PRODUCTS * self.PHOTOS)
        # la referencia a medio escribir se queda en su producto al pasar a otro
        v.pick_product(v.doc["products"][0]["id"])
        v.activateWindow()
        v.pr_sku.setFocus()
        v.pr_sku.selectAll()
        QTest.keyClicks(v.pr_sku, "NUEVA")
        v.pick_product(v.doc["products"][1]["id"])
        v.save_now()
        self.assertEqual([p["sku"] for p in v.doc["products"][:2]], ["NUEVA", "ALB-002"])
        self.assertEqual(v.pr_sku.text(), "ALB-002")
        # recortar una y las demás
        v.frame.go("cutout")
        v.cutout._set(method="classic")
        self.wait()
        v.cutout.save()
        save = C.save
        slow = mock.patch.object(C, "save", lambda *a, **k: (time.sleep(.2), save(*a, **k))[1])     # que dé tiempo a cerrar a mitad
        slow.start()
        self.assertEqual(v.cutout.cut_rest(), len(orig) - 1)
        self.assertFalse(v.cutout.work_bar.isHidden())
        v.new_project()                                 # mientras trabaja no se cambia de proyecto
        self.assertIn("Espera a que acabe", self.said[-1])
        while v._bg["jobs"] < 1:
            QApplication.processEvents()
        v.pick_product(v.doc["products"][2]["id"])      # pero sí se sigue trabajando
        v._set_product(tags=["nuevo"])
        self.close()                                    # y cerrar a mitad deja apuntado lo hecho
        v = self.open()
        self.assertEqual(v.doc["products"][2]["tags"], ["nuevo"])
        left = len(C.pending(v.doc))
        self.assertTrue(0 < left < len(orig) - 1, left)
        slow.stop()
        v.frame.go("cutout")
        v.cutout._set(method="classic")
        self.wait()
        v.cutout.cut_rest()
        self.wait()
        if C.pending(v.doc):                            # la que se estaba viendo se guarda a mano
            v.cutout.save()
        self.assertEqual(C.pending(v.doc), [])
        cut = next(x for x in v.doc["products"][0]["images"] if x["process"] == "cutout")
        t = cv2.imread(PT.thumbnail(self.cfg, v.doc["assets"][cut["asset"]]))
        self.assertGreater(int(t[2, 2].min()), 250, "la miniatura del recorte, sin su fondo")
        # la escena, en todos
        v.frame.go("scene")
        v.scene._set(background="gris_estudio")
        v.scene.save()
        self.assertEqual(v.scene.use_on_all(), self.PRODUCTS)
        self.wait()
        self.assertTrue(all(any(x["process"] == "scene" for x in p["images"]) for p in v.doc["products"]))
        self.answer = QMessageBox.No                    # la suya no se cambia sin permiso
        self.assertEqual(v.scene.use_on_all(), 1)
        self.wait()
        self.assertIn("ya tienen su escena", self.asked[-1])
        self.answer = QMessageBox.Yes
        # la tienda: revisar y guardar un producto; después todos, y cerrar a mitad
        v.frame.go("shop")
        sp = v.shop
        sp.start_review()
        n = len(sp.jobs)
        self.assertEqual(sp.save_all(), n)
        self.assertEqual(len(self.shop_files()), n)
        sp.open_all()
        sp.run_all()
        while sp._prog[0] < 2 and sp._running():
            QApplication.processEvents()
        self.close()
        self.assertGreater(SH.Batch.pending(PS.STORE.load(self.cfg, v.doc["id"])), 0)
        v = self.open()
        sp = v.shop
        v.frame.go("shop")
        sp.open_all()
        self.assertIn("Seguir", sp.b_run.text())
        sp.run_all()
        self.wait()
        files = self.shop_files()
        self.assertEqual(len(files), n * self.PRODUCTS)
        self.assertIsNone(SH.load_state(v.doc)["batch"])
        # repetir no duplica
        sp.run_all()
        self.wait()
        self.assertEqual(self.shop_files(), files)
        self.assertEqual(SH.outdated(v.doc), [])
        # se revela en Studio: el recorte y la tienda lo dicen, y al rehacerlo cambia lo guardado
        p = v.doc["products"][0]
        im = next(x for x in p["images"] if not x["process"])
        path = PM.image_path(v.doc, im)
        SE.save(os.path.dirname(path), path, dict(SE.DEFAULTS, exposure=-1.0))
        cut = PM.derived(v.doc, p["id"], im["id"], "cutout")[0]
        self.assertTrue(C.stale(v.doc, p["id"], cut))
        v.pick_product(p["id"])
        sp.fill_all()
        self.assertTrue(sp.row_of[p["id"]][1], "avisa en su fila")
        v.cutout_for(p["id"])
        self.wait()
        self.assertIn("de antes de tu último cambio", v.cutout.status.text())
        v.cutout.save()
        self.assertFalse(C.stale(v.doc, p["id"], PM.derived(v.doc, p["id"], im["id"], "cutout")[0]))
        v.frame.go("scene")
        v.scene.save()
        self.assertTrue(SH.outdated(v.doc))
        v.frame.go("shop")
        sp.redo_outdated()
        self.wait()
        self.assertEqual(SH.outdated(v.doc), [])
        self.assertEqual(self.shop_files(), files)
        # versión, y mover la carpeta: no se hace otra en el sitio de antes ni salen copias «-2»
        self.text = "Antes de mover"
        v.save_version()
        self.close()
        moved = os.path.join(self.tmp, "Archivo", "Alba")
        os.makedirs(os.path.dirname(moved))
        shutil.move(self.folder, moved)
        v = self.open()
        sp = v.shop
        self.assertFalse(v.p_lost.isHidden())
        self.dir = os.path.join(self.tmp, "tarjeta")     # una que no es
        v._change_folder()
        self.assertIn("no están las fotos", self.said[-1])
        self.assertTrue(PM.lost_folder(v.doc))
        self.dir = ""                                   # guardar sin decir dónde está: no se guarda
        v.frame.go("cutout")
        v.cutout.save()
        self.assertFalse(os.path.exists(self.folder))
        self.dir = moved
        v._change_folder()
        self.assertTrue(v.p_lost.isHidden())
        self.assertEqual(set(PM.links(v.doc).values()), {"ok"})
        v.frame.go("shop")
        sp.open_all()
        self.assertEqual(SH.outdated(v.doc), [])
        sp.run_all()
        self.wait()
        self.assertEqual(self.shop_files(moved), files)
        v.open_versions()                               # la versión es de antes de moverla: sigue la carpeta nueva
        self.assertEqual(v.doc["folder"], moved)
        self.assertEqual(set(PM.links(v.doc).values()), {"ok"})
        # lista, catálogo y deshacer
        sp.ask_csv = lambda: os.path.join(self.tmp, "lista.csv")
        self.assertTrue(os.path.exists(sp.export_csv()))
        self.assertTrue(os.path.exists(sp.catalog()))
        self.assertEqual(self.opened[-1][0], "flow")
        v.remove_product()
        self.assertEqual(len(v.doc["products"]), self.PRODUCTS - 1)
        v.undo()
        self.assertEqual(len(v.doc["products"]), self.PRODUCTS)
        self.assertFalse(os.path.exists(self.folder))
        for f, h in orig.items():
            self.assertEqual(sha(f.replace(self.folder, moved)), h)
        self.close()


if __name__ == "__main__":
    unittest.main()
