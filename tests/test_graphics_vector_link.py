"""Dibujos de VECTOR enlazados en Graphics (graphics_vector_link): colocar, aviso de cambio, actualizar y abrir."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics_engine as G
import graphics_vector_link as GVL
import vector_model as VM

APP = QApplication.instance() or QApplication([])


def _drawing(path, color="#C8102E", w=400, h=200):
    doc = VM.new_document(w, h, "Logo")
    VM.layers(doc)[0]["children"].append(VM.rect(20, 20, 120, 80, st=VM.style(fill=color, stroke=None)))
    VM.save(doc, path)
    return doc


class LinkEngineTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "logo.pfvector")
        _drawing(self.src)
        self.d = G.design_from_preset("Instagram cuadrado")

    def test_place_change_refresh(self):
        el = GVL.make_element(self.d, self.dir, self.src)
        lk = GVL.link_of(el)
        self.assertEqual((lk["orig"], lk["board"]), (os.path.abspath(self.src), 0))
        self.assertIn(el["type"], ("vector", "image"))
        self.assertAlmostEqual(el["w"] / el["h"], 2.0, places=3)        # la proporción de la mesa
        self.assertEqual(GVL.state(el), "ok")
        doc = VM.load(self.src)                                       # guardar sin cambiar lo que se ve: sin aviso
        doc.setdefault("view", {})["zoom"] = 3
        VM.save(doc, self.src)
        self.assertEqual(GVL.state(el), "ok")
        _drawing(self.src, color="#1A7F37")                           # cambia el dibujo
        self.d["elements"].append(el)
        self.assertEqual(GVL.state(el), "changed")
        self.assertEqual([e["id"] for e in GVL.outdated(self.d)], [el["id"]])
        self.assertIn("ha cambiado", GVL.summary(self.d))
        el.update(x=10, y=20, w=300, h=300, rot=15)
        new = GVL.refresh(el, self.d, self.dir)
        self.assertEqual((new["id"], new["rot"]), (el["id"], 15))
        self.assertAlmostEqual(new["w"], 300)                         # encajada en la caja de antes, sin deformar
        self.assertAlmostEqual(new["h"], 150)
        self.assertAlmostEqual(new["y"], 20 + 75)
        self.assertEqual(GVL.state(new), "ok")
        os.remove(self.src)
        self.assertEqual(GVL.state(new), "missing")
        with self.assertRaises(GVL.LinkError):
            GVL.refresh(new, self.d, self.dir)

    def test_not_linked(self):
        self.assertEqual(GVL.state({"type": "shape"}), "")
        self.assertFalse(GVL.is_vector_file("a.svg"))
        self.assertTrue(GVL.is_vector_file("A.PFVECTOR"))
        with self.assertRaises(GVL.LinkError):
            GVL.make_element(self.d, self.dir, os.path.join(self.dir, "no.pfvector"))


class GraphicsViewLinkTest(unittest.TestCase):
    def test_view_place_update_and_edit(self):
        import graphics as GR
        cfg = tempfile.mkdtemp()
        src = os.path.join(cfg, "logo.pfvector")
        _drawing(src)
        v = GR.GraphicsView(cfg)
        v.place_photo(src)                                            # soltar un .pfvector = colocarlo enlazado
        els = GVL.linked(v.d)
        self.assertEqual(len(els), 1)
        _drawing(src, color="#1A7F37")
        self.assertEqual(v.update_linked_vectors(), 1)
        self.assertEqual(GVL.state(GVL.linked(v.d)[0]), "ok")
        v.undo()                                                      # un paso de Ctrl+Z
        self.assertEqual(GVL.state(GVL.linked(v.d)[0]), "changed")
        calls = []
        v.open_in = lambda *a: calls.append(a) or True
        self.assertTrue(v.edit_in_vector(GVL.linked(v.d)[0]))
        self.assertEqual(calls, [("vector", os.path.abspath(src), "graphics", True)])
        from actions import registry as R
        R.load_builtin()
        for aid in ("graphics.file.place_vector", "graphics.object.update_vector", "graphics.object.edit_in_vector"):
            self.assertIsNotNone(R.get(aid))
            self.assertIn(aid, v.action_handlers())


class PlaceInTest(unittest.TestCase):
    """Fase 2: «Colocar en GRAPHICS / FLOW» desde VECTOR (shell_open.place_in y vector_hooks.place_in)."""

    def test_place_in(self):
        import types
        import graphics as GR
        import shell_open as SO
        import vector_hooks as VHK
        cfg = tempfile.mkdtemp()
        src = os.path.join(cfg, "logo.pfvector")
        _drawing(src)
        placed = []
        flow = types.SimpleNamespace(doc=None, lib=types.SimpleNamespace(import_files=lambda ps: [{"id": "a", "p": ps}]),
                                     place_asset=lambda rec: placed.append(rec))
        allowed = {"graphics", "flow"}
        sh = types.SimpleNamespace(graphics=GR.GraphicsView(cfg), flow=flow, env="vector")
        sh.switch = lambda env: (setattr(sh, "env", env), env in allowed)[1]
        self.assertEqual(SO.place_in(sh, "graphics", src), (True, ""))
        self.assertEqual(len(GVL.linked(sh.graphics.d)), 1)
        ok, msg = SO.place_in(sh, "flow", src)
        self.assertFalse(ok)
        self.assertIn("FLOW", msg)
        flow.doc = {"pages": []}
        self.assertEqual(SO.place_in(sh, "flow", src), (True, ""))
        self.assertEqual(placed[0]["p"], [src])
        allowed.clear()                                               # la licencia no lo abre: no se coloca
        self.assertEqual(SO.place_in(sh, "graphics", src), (False, ""))
        self.assertFalse(SO.place_in(sh, "graphics", os.path.join(cfg, "no.pfvector"))[0])
        infos = []
        VHK._info = lambda v, t, x: infos.append(x)
        view = types.SimpleNamespace(path="", save_now=lambda: None, window=lambda: sh)
        self.assertFalse(VHK.place_in(view, "graphics"))              # sin guardar: lo dice
        self.assertTrue(infos)
        from actions import registry as R
        R.load_builtin()
        for aid in ("vector.file.place_graphics", "vector.file.place_flow"):
            self.assertEqual(R.get(aid).via, "menu")


class LibraryDropTest(unittest.TestCase):
    """Fase 3: soltar en el lienzo de VECTOR lo arrastrado desde LIBRARY (library.link.MIME)."""

    def test_dropped_paths(self):
        import json
        from PySide6.QtCore import QMimeData, QUrl
        from library import link as LL
        import vector_canvas as VCV
        d = tempfile.mkdtemp()
        a, b = os.path.join(d, "a.svg"), os.path.join(d, "b.png")
        for p in (a, b):
            open(p, "w").close()
        md = QMimeData()
        md.setData(LL.MIME, json.dumps({"v": 1, "assets": [
            {"id": "1", "path": a, "type": "vector"}, {"id": "2", "path": os.path.join(d, "falta.svg")}]}).encode())
        md.setUrls([QUrl.fromLocalFile(a), QUrl.fromLocalFile(b)])
        self.assertEqual(VCV.dropped_paths(md), [a, b])               # sin repetir y solo lo que existe
        md2 = QMimeData()
        md2.setData(LL.MIME, b"no es json")
        self.assertEqual(VCV.dropped_paths(md2), [])


class OpenInVectorTest(unittest.TestCase):
    """Fase 4: tras vectorizar, «Abrir en VECTOR» = el resultado como .pfvector nuevo y abierto con vuelta."""

    def test_save_as_vector_doc(self):
        import cv2
        from ai_core.vectorize import engine as VE
        import vectorize_ui as VU
        cfg = tempfile.mkdtemp()
        eng = VE.VectorizeEngine(os.path.join(cfg, "ia", "vectorizar"))
        try:
            from tests.test_vectorize_ui import logo
            img = logo()
            png = os.path.join(cfg, "logo.png")
            cv2.imwrite(png, cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            job = eng.submit(png, "logo_icon", module="graphics")
            self.assertEqual(eng.wait(job.id, 60)["status"], "done")
            p1 = VU.save_as_vector_doc(eng, job.id, cfg, "Logo")
            p2 = VU.save_as_vector_doc(eng, job.id, cfg, "Logo")
            self.assertNotEqual(p1, p2)                               # nunca pisa
            self.assertEqual(os.path.dirname(p1), VM.docs_dir(cfg))
            doc = VM.load(p1)
            self.assertTrue(VM.layers(doc)[0]["children"])
            ab = doc["artboards"][0]
            self.assertAlmostEqual(ab["w"] / ab["h"], img.shape[1] / img.shape[0], places=2)
        finally:
            eng.shutdown()


class DropDrawingTest(unittest.TestCase):
    """Soltar un .pfvector en un lienzo con dibujo pega su contenido; en uno vacío, lo abre."""

    def test_drop(self):
        import vector
        import vector_hooks as VHK
        cfg = tempfile.mkdtemp()
        src = os.path.join(cfg, "logo.pfvector")
        d = _drawing(src)
        hidden = VM.group([VM.rect(0, 0, 5, 5)], layer=True)
        hidden["visible"] = False
        d["root"]["children"].append(hidden)
        VM.save(d, src)
        v = vector.VectorView(cfg)
        v._files_dropped([src], 0, 0)                            # vacío: lo abre
        self.assertEqual(os.path.normcase(v.path), os.path.normcase(src))
        other = os.path.join(cfg, "otro.pfvector")
        o = _drawing(other, color="#000000")
        VM.save(o, other)
        v.open_path(other)
        before = len(VM.layers(v.doc)[0]["children"])
        v._files_dropped([src], 500.0, 300.0)
        kids = VM.layers(v.doc)[0]["children"]
        self.assertEqual(len(kids), before + 1)
        g = kids[-1]
        self.assertEqual((g["type"], g["name"]), ("group", "logo"))
        self.assertEqual(len(g["children"]), 1)                  # sin la capa oculta
        self.assertNotEqual(g["children"][0]["id"], VM.layers(d)[0]["children"][0]["id"])
        import vector_ops as VO
        box = VO.bbox_of(v.doc, [g["id"]])
        self.assertAlmostEqual((box[0] + box[2]) / 2, 500.0, places=3)
        self.assertAlmostEqual((box[1] + box[3]) / 2, 300.0, places=3)
        v.undo()
        self.assertEqual(len(VM.layers(v.doc)[0]["children"]), before)
        self.assertIsNone(VHK.drawing_group(VM.new_document()))


if __name__ == "__main__":
    unittest.main()
