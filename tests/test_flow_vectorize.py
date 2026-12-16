"""FLOW: «Convertir en vector…» sobre la foto elegida en el lienzo (insertar encima o sustituir, con deshacer)."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_history as FH  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_vectorize as FV  # noqa: E402
import vectorize_ui as VU  # noqa: E402
from ai_core.vectorize import engine as VE  # noqa: E402


def logo(w=480, h=320):
    a = np.full((h, w, 3), 255, np.uint8)
    cv2.circle(a, (160, 160), 100, (220, 30, 60), -1)
    cv2.rectangle(a, (280, 80), (440, 260), (20, 60, 200), -1)
    return a


class _Canvas:
    def __init__(self, view):
        self.view, self.sel = view, []

    def selected(self):
        return [e for e in self.view.doc["pages"][self.view.page]["elements"] if e["id"] in self.sel]

    def update(self):
        pass


class FakeView(QWidget):
    """Lo que usa `convert` de FlowView: doc, page, canvas (selected, sel, update) y commit."""

    def __init__(self, doc):
        super().__init__()
        self.doc, self.page = doc, 0
        self.canvas = _Canvas(self)
        self.hist = FH.History(doc)

    def commit(self, label, key=""):
        self.hist.commit(self.doc, label, key or None)


class FlowVectorizeTest(unittest.TestCase):
    def setUp(self):
        import masks
        self._masks_dir = masks._CFG.get("model_dir")
        masks._CFG["model_dir"] = None
        self.tmp = tempfile.TemporaryDirectory()
        self.eng = VE.VectorizeEngine(os.path.join(self.tmp.name, "ia", "vectorizar"))
        self._old_eng, VE._ENGINE = VE._ENGINE, self.eng
        self.jpg = os.path.join(self.tmp.name, "DSC_0001.jpg")
        cv2.imwrite(self.jpg, cv2.cvtColor(logo(), cv2.COLOR_RGB2BGR))
        self.calls, self.choice = [], "insert"
        self._orig = VU.convert_to_vector

        def fake(parent, source, module, actions=(), **kw):
            job = self.eng.submit(source, "flat", module=module, origin=kw.get("origin"))
            self.assertEqual(self.eng.wait(job.id, 60)["status"], "done")
            self.calls.append((module, [a for a, _ in actions], kw, source.shape))
            return self.choice, job.id

        VU.convert_to_vector = fake
        self.doc = FM.new_document("Prueba")
        self.el = FM.add_frame(self.doc, 0, 100, 120, 300, 200, path=self.jpg, rot=5.0, opacity=0.8)
        self.view = FakeView(self.doc)
        self.view.canvas.sel = [self.el["id"]]

    def tearDown(self):
        import masks
        masks._CFG["model_dir"] = self._masks_dir
        VU.convert_to_vector = self._orig
        VE._ENGINE = self._old_eng
        self.eng.shutdown()
        self.view.deleteLater()
        self.tmp.cleanup()

    def test_insert_over_photo(self):
        v = FV.convert(self.view)
        module, actions, kw, shape = self.calls[0]
        self.assertEqual((module, actions), ("flow", ["insert", "replace"]))
        self.assertEqual(kw["origin"], {"path": self.jpg, "element": self.el["id"]})
        els = self.doc["pages"][0]["elements"]
        self.assertEqual(els.index(v), els.index(self.el) + 1, "encima de la foto")
        self.assertEqual(v["type"], "vector")
        self.assertGreater(len(v["paths"]), 0)
        self.assertEqual((v["x"], v["y"], v["w"], v["h"], v["rot"], v["opacity"]), (100, 120, 300, 200, 5.0, 0.8))
        self.assertTrue(v["vectorized"]["job"])
        self.assertEqual(v["vectorized"]["source"], self.jpg)
        self.assertEqual(self.view.canvas.sel, {v["id"]})
        self.assertTrue(os.path.exists(self.jpg), "la foto no se toca")

    def test_replace_is_undoable(self):
        self.choice = "replace"
        v = FV.convert(self.view)
        els = self.doc["pages"][0]["elements"]
        self.assertNotIn(self.el, els)
        self.assertIn(v, els)
        back = self.view.hist.undo()
        self.assertTrue(any(e["id"] == self.el["id"] for e in back["pages"][0]["elements"]))
        self.assertFalse(any(e.get("vectorized") for e in back["pages"][0]["elements"]))

    def test_frame_crop_is_used(self):
        self.el.update(zoom=2.0, fx=0.0, fy=0.0)
        FV.convert(self.view)
        h, w = self.calls[0][3][:2]
        self.assertAlmostEqual(w / h, 300 / 200, delta=0.05, msg="lo que se ve en el marco, no la foto entera")

    def test_nothing_without_photo(self):
        from PySide6.QtWidgets import QMessageBox
        old = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: None)
        try:
            self.view.canvas.sel = []
            self.assertIsNone(FV.convert(self.view))
            self.el["locked"] = True
            self.view.canvas.sel = [self.el["id"]]
            self.assertIsNone(FV.convert(self.view))
        finally:
            QMessageBox.information = old
        self.assertEqual(self.calls, [])

    def test_attach_once(self):
        FV.attach(self.view)
        FV.attach(self.view)
        from PySide6.QtGui import QShortcut
        self.assertEqual(len(self.view.findChildren(QShortcut)), 1)


if __name__ == "__main__":
    unittest.main()
