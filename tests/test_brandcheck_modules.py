"""«Comprobar marca» en Flow y Vector (`brandcheck_ui` + `brand_core.check_vector`), con las vistas reales."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import actions.bind as AB  # noqa: E402
import brand_core.check_vector as BCV  # noqa: E402
import graphics_engine as G  # noqa: E402
import vector_model as VM  # noqa: E402
from actions import registry as R  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402


def make_brand(cfg):
    b = BS.create(cfg, "Café", colors=[BM.new_color("#1D3B8A", "Azul"), BM.new_color("#F2C14E", "Oro", "secondary")])
    BM.set_fonts(b, "Georgia", "Arial")
    BS.save(cfg, b)
    BK.set_active(cfg, b["id"])
    return b


class EngineTest(unittest.TestCase):
    def doc(self):
        d = VM.new_document(400, 300, "Logo")
        lay = VM.layers(d)[0]["children"]
        lay.append(VM.rect(0, 0, 100, 100, st=VM.style(fill="#FF0000")))
        lay.append(VM.rect(0, 0, 50, 50, st=VM.style(fill="#000000", stroke="#1D3B8A", stroke_w=2)))
        lay.append(VM.rect(0, 0, 50, 50, st=VM.style(fill={"type": "linear", "x1": 0, "y1": 0, "x2": 1, "y2": 0,
                                                            "stops": [{"o": 0, "c": "#1D3B8A"},
                                                                      {"o": 1, "c": "#00FF00"}]})))
        lay.append(VM.text("Hola", 10, 60, family="Comic Sans MS", size=48))
        hidden = VM.rect(0, 0, 10, 10, st=VM.style(fill="#00FFFF"))
        hidden["visible"] = False
        lay.append(hidden)
        return d

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.b = make_brand(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_and_changes(self):
        d = self.doc()
        issues = BCV.check(d, self.b)
        msgs = " | ".join(i["message"] for i in issues)
        self.assertIn("#FF0000", msgs)
        self.assertIn("#00FF00", msgs)              # parada del degradado
        self.assertNotIn("#00FFFF", msgs)           # oculto
        self.assertNotIn("#000000", msgs)           # neutro admitido
        self.assertNotIn("#1D3B8A", msgs)           # de la paleta
        self.assertIn("Comic Sans MS", msgs)
        self.assertTrue(all(i["fix"] for i in issues if i["code"] in ("colors_only_palette", "fonts_only_brand")))
        grad = next(i for i in issues if "degradado" in i["message"])
        ch = BCV.changes(d, grad, self.b)
        self.assertEqual(ch[0][1], "style")
        self.assertIn(ch[0][2]["fill"]["stops"][1]["c"][:7], BM.palette(self.b))
        font = next(i for i in issues if i["code"] == "fonts_only_brand")
        self.assertEqual(BCV.changes(d, font, self.b)[0][1:], ("family", "Georgia"))
        # changes no toca el documento
        self.assertEqual(VM.layers(d)[0]["children"][0]["style"]["fill"], "#FF0000")


class VectorViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector as V
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = os.path.join(cls.tmp.name, "cfg")
        os.makedirs(cls.cfg)
        cls.v = V.VectorView(cls.cfg)

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_dialog_fix_undo(self):
        make_brand(self.cfg)
        v = self.v
        v.new_document(ask=False)
        c = v.canvas
        import vector_ops as VO
        rect = VM.rect(0, 0, 100, 100, st=VM.style(fill="#FF0000"))
        txt = VM.text("Hola", 10, 60, family="Comic Sans MS", size=12)
        c.do("Añadir", lambda tx: (VO.add_node(tx, c.doc, rect), VO.add_node(tx, c.doc, txt)))
        self.assertIsNotNone(R.get("vector.file.brand_check"))
        self.assertIsNotNone(AB.handler("vector.file.brand_check"))
        AB.run("vector.file.brand_check", external=False)
        dlg = v._brand_check
        self.assertTrue({"colors_only_palette", "fonts_only_brand"} <= {i["code"] for i in dlg.issues})
        self.assertEqual(VM.find(c.doc, rect["id"])[0]["style"]["fill"], "#FF0000", "comprobar no cambia nada")
        dlg._fix(selected=False)
        n = VM.find(c.doc, rect["id"])[0]
        self.assertIn(n["style"]["fill"], BM.palette(dlg.b))
        self.assertEqual(VM.find(c.doc, txt["id"])[0]["family"], "Arial")   # 12 px: fuente de texto
        self.assertFalse({"colors_only_palette", "fonts_only_brand"} & {i["code"] for i in dlg.issues})
        v.history.undo()
        c.doc = v.doc
        self.assertEqual(VM.find(v.doc, rect["id"])[0]["style"]["fill"], "#FF0000", "un solo paso de Ctrl+Z")
        self.assertEqual(VM.find(v.doc, txt["id"])[0]["family"], "Comic Sans MS")
        dlg.close()


class FlowViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flow
        import flow_model as FM
        import flow_store as FS
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = os.path.join(cls.tmp.name, "cfg")
        os.makedirs(cls.cfg)
        cls.v = flow.FlowView(cls.cfg)
        doc = FM.new_document("Prueba", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
        cls.v.load_doc(doc, FS.doc_path(cls.cfg, doc["id"]))

    @classmethod
    def tearDownClass(cls):
        cls.v.deleteLater()
        cls.tmp.cleanup()

    def test_dialog_fix_undo(self):
        make_brand(self.cfg)
        v = self.v
        t = G.text_el(v.doc, "Hola", "title", color="#FF0000", font="Comic Sans MS")
        v.doc["pages"][1]["elements"].append(t)
        v.commit("Añadir")
        self.assertIsNotNone(AB.handler("flow.design.brand_check"))
        dlg = v.check_brand()
        self.assertIsNotNone(dlg)
        bad = [i for i in dlg.issues if i["element"] == t["id"]]
        self.assertTrue({"colors_only_palette", "fonts_only_brand"} <= {i["code"] for i in bad})
        self.assertEqual(bad[0]["page"], 1)
        dlg.host.go(bad[0])
        self.assertEqual(v.page, 1)
        self.assertEqual(v.canvas.sel, [t["id"]])
        dlg._fix(selected=False)
        el = next(e for e in v.doc["pages"][1]["elements"] if e["id"] == t["id"])
        self.assertNotEqual(el["color"], "#FF0000")
        self.assertIn(el["font"], ("Georgia", "Arial"))
        v.undo()
        el = next(e for e in v.doc["pages"][1]["elements"] if e["id"] == t["id"])
        self.assertEqual((el["color"], el["font"]), ("#FF0000", "Comic Sans MS"), "un solo paso de Ctrl+Z")
        dlg.close()


if __name__ == "__main__":
    unittest.main()
