"""Instantáneas y copias virtuales de Studio (S6): almacén, que nadie las confunda con fotos, y la ventana."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import studio_engine as SE  # noqa: E402


class Almacen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.photo = os.path.join(self.tmp, "boda.jpg")
        open(self.photo, "wb").close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copias(self):
        SE.save(self.tmp, self.photo, SE.new_settings(exposure=1.0))
        self.assertEqual(SE.list_copies(self.tmp, self.photo), [])
        a = SE.new_copy(self.tmp, self.photo, SE.new_settings(contrast=30))
        b = SE.new_copy(self.tmp, self.photo)
        self.assertEqual((a, b), (1, 2))
        self.assertEqual(SE.list_copies(self.tmp, self.photo), [1, 2])
        self.assertEqual(SE.load(self.tmp, self.photo, 1)["contrast"], 30)
        self.assertEqual(SE.load(self.tmp, self.photo)["exposure"], 1.0)          # la foto, intacta
        SE.add_snapshot(self.tmp, self.photo, "Cálida", SE.new_settings(temp=20), 1)
        SE.delete_copy(self.tmp, self.photo, 1)
        self.assertEqual(SE.list_copies(self.tmp, self.photo), [2])
        self.assertEqual(SE.load_snapshots(self.tmp, self.photo, 1), [])
        self.assertTrue(os.path.isfile(self.photo))
        self.assertEqual(SE.copy_name("boda", 2), "boda (copia 2)")

    def test_events_y_portrait_solo_ven_fotos(self):
        SE.save(self.tmp, self.photo, SE.new_settings(_events_override=True, flag=1))
        SE.new_copy(self.tmp, self.photo, SE.new_settings(_events_override=True, flag=1))
        SE.add_snapshot(self.tmp, self.photo, "A", SE.new_settings(flag=1))
        self.assertEqual(sorted(f for f in os.listdir(SE.settings_dir(self.tmp)) if f.endswith(".json")),
                         ["boda.jpg.json"])
        import review
        self.assertEqual(list(review.pending_studio_paths(self.tmp)), [os.path.normcase(self.photo)])
        import portrait.selection as PS
        self.assertEqual(PS.picked_count(self.tmp), 1)

    def test_instantaneas(self):
        SE.add_snapshot(self.tmp, self.photo, "Antes", SE.new_settings(contrast=10, _splash_view=True))
        SE.add_snapshot(self.tmp, self.photo, "Después", SE.new_settings(contrast=40))
        SE.add_snapshot(self.tmp, self.photo, "Antes", SE.new_settings(contrast=20))   # mismo nombre: sustituye
        snaps = SE.load_snapshots(self.tmp, self.photo)
        self.assertEqual([x["name"] for x in snaps], ["Después", "Antes"])
        self.assertEqual(snaps[1]["settings"]["contrast"], 20)
        self.assertNotIn("_splash_view", snaps[1]["settings"])
        cur = SE.new_settings(contrast=0, rating=4, flag=1, _events_override=True)
        out = SE.apply_snapshot(cur, snaps[0])
        self.assertEqual((out["contrast"], out["rating"], out["flag"], out["_events_override"]), (40, 4, 1, True))
        SE.save_snapshots(self.tmp, self.photo, [])
        self.assertFalse(os.path.exists(SE.snapshots_file(self.tmp, self.photo)))

    def test_archivo_dañado(self):
        p = SE.snapshots_file(self.tmp, self.photo)
        os.makedirs(os.path.dirname(p))
        with open(p, "w", encoding="utf-8") as f:
            f.write("{no es json")
        self.assertEqual(SE.load_snapshots(self.tmp, self.photo), [])
        with open(p, "w", encoding="utf-8") as f:
            json.dump([{"name": "x"}, {"name": "y", "settings": {"contrast": 5}}], f)
        self.assertEqual([x["name"] for x in SE.load_snapshots(self.tmp, self.photo)], ["y"])


class Ventana(unittest.TestCase):
    def test_copia_virtual_e_instantanea(self):
        import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            img = (np.random.default_rng(0).random((200, 300, 3)) * 255).astype(np.uint8)
            cv2.imwrite(os.path.join(photos, "a.jpg"), img)
            cv2.imwrite(os.path.join(photos, "b.jpg"), img)

            def wait(v):
                t0 = time.time()
                while (v.cur is None or v.cur.path not in v._proxy) and time.time() - t0 < 30:
                    app.processEvents()
                    time.sleep(0.01)

            def settle():  # que el hilo de revelado acabe antes de cerrar la ventana
                t0 = time.time()
                while time.time() - t0 < 1.5:
                    app.processEvents()
                    time.sleep(0.02)

            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.open_folder(photos)
            wait(v)
            v._set("contrast", 25.0, True)
            v.new_virtual_copy()
            self.assertEqual([it.name for it in v.items], ["a", "a (copia 1)", "b"])
            self.assertIs(v.cur, v.items[1])
            self.assertEqual(v.cur.settings["contrast"], 25.0)                      # empieza con los de ahora
            v._set("contrast", -40.0, True)
            with mock.patch.object(QInputDialog, "getText", return_value=("Fría", True)):
                v.take_snapshot()
            self.assertEqual(v.snap_list.count(), 1)
            v._set("contrast", 60.0, True)
            v.apply_snapshot(v.snap_list.item(0))
            self.assertEqual(v.cur.settings["contrast"], -40.0)
            v.undo()
            self.assertEqual(v.cur.settings["contrast"], 60.0)
            v._save_cur()
            self.assertEqual(SE.load(photos, v.cur.path)["contrast"], 25.0)          # la foto no cambia
            self.assertEqual(SE.load(photos, v.cur.path, 1)["contrast"], 60.0)
            settle()
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)

            v = studio.StudioView(os.path.join(tmp, "cfg"))                         # al volver a abrir, sigue
            v.open_folder(photos)
            wait(v)
            self.assertEqual([it.name for it in v.items], ["a", "a (copia 1)", "b"])
            v.film.setCurrentRow(1)
            wait(v)
            self.assertEqual(v.snap_list.count(), 1)
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                v.delete_virtual_copy()
            self.assertEqual([it.name for it in v.items], ["a", "b"])
            self.assertEqual(SE.list_copies(photos, os.path.join(photos, "a.jpg")), [])
            settle()
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
