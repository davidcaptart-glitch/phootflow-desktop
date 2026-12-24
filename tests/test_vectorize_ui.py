"""«Convertir en vector»: diálogo común y su integración en VECTOR (Qt, sin fotos reales ni red)."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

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
    """Cerrar y destruir de verdad: un widget vivo al apagar Qt puede colgar el proceso al salir. Antes se dejan
    correr los temporizadores pendientes (encuadres diferidos de los lienzos) para que no lleguen ya destruidos."""
    t0 = time.time()
    while time.time() - t0 < 0.3:
        app.processEvents()
        time.sleep(0.01)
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


class TestModules(_EngineCase):
    """Graphics, Edits, Studio y Events abren el diálogo común y colocan el resultado (el diálogo se sustituye
    por uno que convierte sin interfaz y elige la acción)."""

    def setUp(self):
        super().setUp()
        self.calls = []
        self._orig = VU.convert_to_vector

        def fake(parent, source, module, actions=(("insert", "Insertar aquí"),), **kw):
            src = source if isinstance(source, (str, np.ndarray)) else None
            job = self.eng.submit(src, kw.get("profile") or "flat", module=module, origin=kw.get("origin"))
            self.assertEqual(self.eng.wait(job.id, 60)["status"], "done")
            self.calls.append((module, [a for a, _ in actions], kw))
            return (actions[0][0], job.id) if actions else (None, None)

        VU.convert_to_vector = fake
        self.photos = os.path.join(self.tmp.name, "fotos")
        os.makedirs(self.photos)
        self.jpg = os.path.join(self.photos, "DSC_0001.jpg")
        cv2.imwrite(self.jpg, cv2.cvtColor(logo(480, 320), cv2.COLOR_RGB2BGR))

    def tearDown(self):
        VU.convert_to_vector = self._orig
        super().tearDown()

    def test_graphics_inserts_vector_element(self):
        import graphics
        import graphics_engine as G
        v = graphics.GraphicsView(os.path.join(self.tmp.name, "cfg"))
        el = G.image_el(v.d, self.jpg, aspect=1.5)
        v.d["elements"].append(el)
        v._sel_image = lambda: el
        n = len(v.d["elements"])
        v.vectorize()
        self.assertEqual(self.calls[0][0], "graphics")
        self.assertEqual(self.calls[0][1], ["insert", "replace"])
        self.assertEqual(len(v.d["elements"]), n + 1)
        new = v.d["elements"][v.d["elements"].index(el) + 1]
        self.assertEqual(new["type"], "vector")
        self.assertGreater(len(new["paths"]), 0)
        self.assertEqual((new["x"], new["y"], new["w"], new["h"]), (el["x"], el["y"], el["w"], el["h"]))
        self.assertEqual(new["vectorized"]["source"], self.jpg)
        dispose(v)

    def test_edits_adds_layer(self):
        import edits
        v = edits.EditsView(os.path.join(self.tmp.name, "cfg"))
        hints = []
        v.hints_ready.connect(lambda *a: hints.append(a))   # el hilo de sugerencias no debe emitir ya destruida
        v.open_folder(self.photos)
        pump_until(lambda: v.cur is not None and v.doc is not None and hints, 60)
        n = len(v.doc["layers"])
        v.convert_to_vector()
        self.assertEqual(self.calls[0][0], "edits")
        self.assertEqual(len(v.doc["layers"]), n + 1)
        lay = next(l for l in v.doc["layers"] if l.get("vectorized"))
        self.assertEqual(lay["kind"], "image")
        self.assertTrue(os.path.exists(lay["path"]))
        self.assertEqual(cv2.imread(lay["path"]).shape[1], 480)
        v.shutdown()
        dispose(v)

    def test_studio_and_events_only_common_actions(self):
        import studio
        v = studio.StudioView(os.path.join(self.tmp.name, "cfg"))
        v.open_folder(self.photos)
        pump_until(lambda: v.cur is not None, 30)
        v.convert_to_vector()
        module, actions, kw = self.calls[-1]
        self.assertEqual((module, actions), ("studio", []))
        self.assertEqual(kw["origin"]["path"], self.jpg)
        dispose(v)

    def test_flow_places_library_vector(self):
        import flow
        import flow_model as FM
        import flow_store as FS
        cfg = os.path.join(self.tmp.name, "cfg")
        v = flow.FlowView(cfg, lambda: "")
        doc = FM.new_document("Prueba", FM.PRESENTATION)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        rec = v.lib.import_files([self.jpg])[0]
        v.convert_to_vector(rec)
        self.assertEqual(self.calls[0][:2], ("flow", ["place"]))
        vec = [a for a in v.lib.assets.values() if a.get("kind") == "vector"]
        self.assertEqual(len(vec), 1)
        self.assertTrue(vec[0]["path"].endswith(".svg") and os.path.exists(vec[0]["path"]))
        els = v.doc["pages"][v.page]["elements"]
        self.assertTrue(any(e.get("asset") == vec[0]["id"] for e in els))
        dispose(v)

    def test_fashion_adds_svg_layer(self):
        import fashion
        from PySide6.QtWidgets import QFileDialog
        added = []

        class Fake:                       # sin el visor 3D: solo lo que usa add_vectorized
            cur = staticmethod(lambda: {"id": "g1"})
            _needs_garment = staticmethod(lambda: {"id": "g1"})
            defn = staticmethod(lambda g: {})
            _default_piece = staticmethod(lambda: "front")
            _add_files = staticmethod(lambda paths, piece, at, extra=None: added.append((paths, piece, extra)))

        old = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (self.jpg, ""))
        try:
            fashion.FashionView.add_vectorized(Fake())
        finally:
            QFileDialog.getOpenFileName = old
        module, actions, kw = self.calls[0]
        self.assertEqual((module, actions, kw["profile"]), ("fashion", ["place"], "logo_icon"))
        (paths, piece, extra), = added
        self.assertEqual(piece, "front")
        self.assertTrue(paths[0].endswith(".svg") and os.path.exists(paths[0]))
        v = extra["vectorized"]                       # de qué foto sale (Library: «sale de»)
        self.assertEqual(set(v), {"job", "source", "profile"})
        self.assertTrue(v["job"])
        self.assertEqual(os.path.normcase(v["source"]), os.path.normcase(os.path.abspath(self.jpg)))


if __name__ == "__main__":
    unittest.main()
