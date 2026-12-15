"""«Convertir en vector»: diálogo común y su integración en VECTOR (Qt, sin fotos reales ni red)."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import vector_geom as VG  # noqa: E402
import vector_model as VM  # noqa: E402
import vectorize_ui as VU  # noqa: E402
from ai_core.vectorize import engine as VE  # noqa: E402


def logo(w=320, h=240):
    a = np.full((h, w, 3), 255, np.uint8)
    cv2.circle(a, (110, 120), 70, (220, 30, 60), -1)
    cv2.rectangle(a, (180, 60), (290, 180), (20, 60, 200), -1)
    return a


def dispose(*widgets):
    """Cerrar y destruir de verdad: un widget vivo al apagar Qt puede colgar el proceso al salir."""
    for w in widgets:
        w.close()
        w.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def pump_until(cond, timeout=60.0):
    t0 = time.time()
    while not cond():
        app.processEvents()
        if time.time() - t0 > timeout:
            raise AssertionError("tiempo agotado")
        time.sleep(0.01)


class _EngineCase(unittest.TestCase):
    def setUp(self):
        # la silueta usa el modelo de personas si otra prueba lo dejó configurado: aquí, siempre sin él
        import masks
        self._masks_dir = masks._CFG.get("model_dir")
        masks._CFG["model_dir"] = None
        self.tmp = tempfile.TemporaryDirectory()
        self.eng = VE.VectorizeEngine(os.path.join(self.tmp.name, "ia", "vectorizar"))
        self._old, VE._ENGINE = VE._ENGINE, self.eng

    def tearDown(self):
        import masks
        masks._CFG["model_dir"] = self._masks_dir
        VE._ENGINE = self._old
        self.eng.shutdown()
        self.tmp.cleanup()


class TestDialog(_EngineCase):
    def test_converts_and_switches_profile(self):
        dlg = VU.ConvertToVectorDialog(None, logo(), "graphics", (("insert", "Insertar aquí"),), name="logo",
                                       profile="logo_icon")
        pump_until(lambda: dlg.status.text() == "Listo")
        self.assertIsNotNone(dlg.view.b)
        self.assertIn("trazados", dlg.stats.text())
        self.assertTrue(all(b.isEnabled() for b in dlg.own + dlg.common))
        first = dlg.job_id
        for i in range(dlg.plist.count()):
            if dlg.plist.item(i).data(0x0100) == "silhouette":
                dlg.plist.setCurrentRow(i)
        self.assertNotEqual(dlg.job_id, first)
        self.assertFalse(dlg.colors.isEnabled())  # la silueta no usa colores
        pump_until(lambda: dlg.status.text() == "Listo")
        self.assertEqual(self.eng.record(dlg.job_id)["profile"], "silhouette")
        # ajustes → reconversión tras la pausa
        before = dlg.job_id
        dlg.detail.setValue(20)
        pump_until(lambda: dlg.job_id != before and dlg.status.text() == "Listo")
        self.assertEqual(self.eng.record(dlg.job_id)["params"]["detail"], 20)
        dlg._common(VU.SAVE_LIBRARY)
        self.assertTrue(self.eng.record(dlg.job_id)["saved_to_library"])
        dlg._choose("insert")
        self.assertEqual(dlg.action, "insert")
        dispose(dlg)

    def test_origin_is_recorded(self):
        p = os.path.join(self.tmp.name, "logo.png")
        cv2.imwrite(p, cv2.cvtColor(logo(), cv2.COLOR_RGB2BGR))
        dlg = VU.ConvertToVectorDialog(None, p, "vector", (), origin={"node": "n1"})
        pump_until(lambda: dlg.status.text() == "Listo")
        src = self.eng.record(dlg.job_id)["source"]
        self.assertEqual(src["path"], os.path.abspath(p))
        self.assertEqual(src["node"], "n1")
        dlg.reject()
        dispose(dlg)


class TestVectorIntegration(_EngineCase):
    def setUp(self):
        super().setUp()
        import vector
        self.view = vector.VectorView(os.path.join(self.tmp.name, "cfg"))
        self.png = os.path.join(self.tmp.name, "logo.png")
        cv2.imwrite(self.png, cv2.cvtColor(logo(), cv2.COLOR_RGB2BGR))
        self.view._files_dropped([self.png], 300.0, 300.0)
        self.img = self.view._selected_image()
        self.assertIsNotNone(self.img)
        job = self.eng.submit(self.img["href"], "logo_icon", module="vector")
        self.assertEqual(self.eng.wait(job.id, 60)["status"], "done")
        self.job = job.id

    def tearDown(self):
        self.view.shutdown()
        dispose(self.view)
        super().tearDown()

    def test_insert_over_image(self):
        self.assertIn("Convertir la imagen", self.view._vectorize_label())
        gid = self.view.insert_vectorized(self.job, over=self.img)
        g, _, _ = VM.find(self.view.doc, gid)
        self.assertEqual(g["type"], "group")
        self.assertGreater(len(g["children"]), 0)
        self.assertEqual(g["vectorized"]["job"], self.job)
        bi = VG.world_bbox(self.view.doc, self.img["id"])
        bg = VG.world_bbox(self.view.doc, gid)
        self.assertAlmostEqual((bg[0] + bg[2]) / 2, (bi[0] + bi[2]) / 2, delta=2)
        self.assertAlmostEqual((bg[1] + bg[3]) / 2, (bi[1] + bi[3]) / 2, delta=2)
        self.assertLessEqual(bg[2] - bg[0], bi[2] - bi[0] + 1)
        self.assertIsNotNone(VM.find(self.view.doc, self.img["id"])[0])  # el original sigue
        self.view.undo()
        self.assertIsNone(VM.find(self.view.doc, gid)[0])

    def test_replace_is_undoable(self):
        gid = self.view.insert_vectorized(self.job, replace=self.img, over=self.img)
        self.assertIsNone(VM.find(self.view.doc, self.img["id"])[0])
        self.assertIsNotNone(VM.find(self.view.doc, gid)[0])
        self.assertTrue(os.path.exists(self.img["href"]))  # el archivo de la imagen no se toca
        self.view.undo()
        self.assertIsNotNone(VM.find(self.view.doc, self.img["id"])[0])
        self.assertIsNone(VM.find(self.view.doc, gid)[0])

    def test_insert_without_image(self):
        self.view.canvas.set_selection([])
        self.assertIn("una imagen", self.view._vectorize_label())
        gid = self.view.insert_vectorized(self.job)
        self.assertIsNotNone(VM.find(self.view.doc, gid)[0])
        self.assertEqual(self.eng.store.load_job(self.job)["imported_into"][-1]["module"], "vector")


if __name__ == "__main__":
    unittest.main()
