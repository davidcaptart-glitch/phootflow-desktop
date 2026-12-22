"""Soltar un dibujo de VECTOR o un SVG en Edits: capa de imagen enlazada que se actualiza (edits_vector)."""
import os
import tempfile
import time
import unittest

import cv2

import tests._qt_env as QE
import edits_engine as EE
import edits_smart as ES
import edits_vector as EV

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
       '<rect x="0" y="0" width="100" height="100" fill="{c}"/></svg>')


class VectorDropTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QE.app()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "sesion")
        os.makedirs(self.folder)

    def svg(self, color):
        p = os.path.join(self.tmp, "logo.svg")
        with open(p, "w", encoding="utf-8") as f:
            f.write(SVG.format(c=color))
        return p

    def test_svg_layer_and_update(self):
        p = self.svg("#ff0000")
        doc = EE.new_doc()
        lay = EV.make_layer(doc, self.folder, p, at=(0.3, 0.4))
        self.assertEqual((lay["kind"], lay["vector"]["kind"], lay["x"]), ("image", "svg", 0.3))
        img = cv2.imread(lay["path"], cv2.IMREAD_UNCHANGED)
        self.assertEqual(img.shape[1], EV.SIDE)                       # 2:1, lado largo SIDE
        self.assertEqual(img[600, 300].tolist(), [0, 0, 255, 255])    # el cuadrado rojo
        self.assertEqual(img[600, 1800, 3], 0)                        # transparente fuera
        self.assertEqual(ES.state(lay), "ok")
        time.sleep(0.02)
        self.svg("#00ff00")
        self.assertEqual(ES.state(lay), "modified")
        old = lay["path"]
        self.assertTrue(ES.update(self.folder, lay))
        self.assertNotEqual(lay["path"], old)
        self.assertEqual(cv2.imread(lay["path"], cv2.IMREAD_UNCHANGED)[600, 300].tolist(), [0, 255, 0, 255])
        ES.unlink(lay)
        self.assertNotIn("vector", lay)

    def test_untrusted_svg_refused(self):
        p = os.path.join(self.tmp, "malo.svg")
        with open(p, "w", encoding="utf-8") as f:
            f.write('<!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg"/>')
        with self.assertRaises(ValueError):
            EV.make_layer(EE.new_doc(), self.folder, p)

    def test_pfvector(self):
        import vector_model as VM
        doc = VM.new_document(300, 300)
        r = VM.rect(0, 0, 150, 300, st=dict(VM.DEFAULT_STYLE, fill="#0000FF", stroke=None))
        doc["root"]["children"][0]["children"].append(r)
        p = os.path.join(self.tmp, "dibujo.pfvector")
        VM.save(doc, p)
        lay = EV.make_layer(EE.new_doc(), self.folder, p)
        img = cv2.imread(lay["path"], cv2.IMREAD_UNCHANGED)
        self.assertEqual(img[1200, 300].tolist(), [255, 0, 0, 255])
        self.assertEqual(img[1200, 2000, 3], 0)

        class Shell:
            calls = []

            def open_in(self, *a):
                self.calls.append(a)
                return True
        self.assertTrue(EV.edit_in_vector(Shell(), lay))
        self.assertEqual(Shell.calls[0][:3], ("vector", os.path.abspath(p), "edits"))

    def test_view_drop_path(self):
        import edits
        import edits_smart_ui as ESU
        with tempfile.TemporaryDirectory() as cfg:
            v = edits.EditsView(cfg)
            v.folder, v.doc = self.folder, EE.new_doc()
            v._commit = lambda *a: None
            lay = ESU.add_vector(v, self.svg("#123456"))
            self.assertTrue(EV.is_vector(lay))
            v.layer_id = lay["id"]
            v._show_props()
            self.assertFalse(v.smart_vector.isVisibleTo(v))           # un SVG no se edita en VECTOR
            v.shutdown()


if __name__ == "__main__":
    unittest.main()
