"""«Una copia de este trabajo»: otro documento igual que no comparte con el original nada que se pueda cambiar."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
import vector_model as VM  # noqa: E402
import vector_raster as VRA  # noqa: E402
import work_copy as WC  # noqa: E402


def setUpModule():
    from PySide6.QtWidgets import QApplication
    global APP
    APP = QApplication.instance() or QApplication([])


def tree(root):
    """{archivo: huella} de todo lo que hay."""
    out = {}
    for d, _s, fs in os.walk(root):
        for n in fs:
            p = os.path.join(d, n)
            with open(p, "rb") as f:
                out[p] = hashlib.sha256(f.read()).hexdigest()
    return out


def painted(doc, res, color=(255, 0, 0, 255)):
    """Una capa de pintura con algo dentro."""
    n = VRA.make(0, 0, 64, 64)
    a = np.zeros((64, 64, 4), np.uint8)
    a[10:40, 10:40] = color
    VRA.from_rgba(n, a)
    doc["root"]["children"][-1]["children"].append(n)
    VRA.save_all(doc, res)
    return n


class Copies(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)

    def drawing(self, name="Rosa"):
        doc = VM.new_document(200, 100, name)
        painted(doc, os.path.join(VM.docs_dir(self.cfg), "recursos"))
        return VM.save(doc, os.path.join(VM.docs_dir(self.cfg), name + VM.EXT))

    def copy(self, path):
        """La copia, tras comprobar que no ha cambiado ni un archivo de los que había."""
        was = tree(self.cfg)
        new = WC.copy_work(self.cfg, path)
        now = tree(self.cfg)
        self.assertEqual({p: now.get(p) for p in was}, was)
        self.assertTrue(os.path.isfile(new))
        self.assertNotIn(new, was)
        return new

    @staticmethod
    def js(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def test_painting_on_the_copy_does_not_touch_the_original(self):
        src = self.drawing()
        a = VRA.raster_nodes(VM.load(src))[0]
        tiles = tree(a["src"])
        new = self.copy(src)
        doc = VM.load(new)
        b = VRA.raster_nodes(doc)[0]
        self.assertEqual(doc["name"], "Rosa (copia)")
        self.assertNotEqual((a["id"], a["src"]), (b["id"], b["src"]))
        self.assertEqual(VRA.flatten(a)[0].tolist(), VRA.flatten(b)[0].tolist())
        VRA.forget()
        px = VRA.pixels(b)                                        # se pinta en la copia y se guarda
        for k, t in px.surface.tiles.items():
            t[:] = 0
            px.touch([k])
        VRA.save_all(doc, os.path.join(VM.docs_dir(self.cfg), "recursos"))
        self.assertEqual(tree(a["src"]), tiles)
        self.assertEqual(os.path.basename(self.copy(src)), "Rosa (copia 2).pfvector")
        self.assertEqual(os.path.basename(self.copy(new)), "Rosa (copia 3).pfvector")

    def test_a_design_takes_its_own_copy_of_the_linked_drawing(self):
        import graphics_engine as G
        import graphics_vector_link as GVL
        src = self.drawing()
        folder = G.designs_dir(self.cfg)
        d = G.new_design(800, 600, name="Cartel")
        el = GVL.make_element(d, folder, src)
        d["elements"] += [el, {**json.loads(json.dumps(el)), "id": "otro"}]
        d["series"] = {"id": "x"}
        path = G.save(d, folder)
        got = self.js(self.copy(path))
        links = [e["link"]["orig"] for e in got["elements"]]
        self.assertEqual(len(set(links)), 1)                       # enlazado dos veces, copiado una
        self.assertEqual(os.path.basename(links[0]), "Rosa (copia).pfvector")
        self.assertEqual([GVL.state(e) for e in got["elements"]], ["ok", "ok"])
        self.assertEqual((got["name"], got["id"] != d["id"], "series" in got), ("Cartel (copia)", True, False))

    def test_a_flow_document_is_not_shared_with_the_client(self):
        import flow_assets as FA
        import flow_store as FS
        import flow_templates as TP
        src = self.drawing()
        d = TP.create(TP.TEMPLATES[0][0])
        rec = FA.asset_record(src)
        FA.place(d, rec)
        d["shares"] = [{"folder_id": "abc", "link": "https://drive"}]
        path = FS.save(self.cfg, d)
        got = FS.read(self.copy(path))
        self.assertFalse(got.get("shares"))
        self.assertEqual(os.path.basename(got["assets"][rec["id"]]["path"]), "Rosa (copia).pfvector")
        self.assertEqual(FA.check_links(got), {})
        self.assertNotEqual(got["id"], d["id"])

    def test_a_garment_with_a_linked_drawing(self):
        import fashion_design as DZ
        import fashion_doc as FD
        import fashion_garments as FG
        src = self.drawing()
        d = FD.new_project("Camiseta")
        g = FD.add_garment(d, next(iter(FG.catalog(None).values())))
        g["layers"] = [{"id": "l1", "type": "image", **DZ.import_drawing(self.cfg, src)}]
        FD.save(self.cfg, d)
        got = self.js(self.copy(FD.path_of(self.cfg, d["id"])))
        L = got["garments"][0]["layers"][0]
        self.assertEqual(os.path.basename(L["orig"]), "Rosa (copia).pfvector")
        self.assertFalse(DZ.original_changed(L))

    def test_a_jewel_takes_its_own_piece(self):
        from forms import doc as D
        from forms import store as FST
        from jewelry import project as PJ
        part = D.new_form("Aro")
        FST.STORE.save(self.cfg, part)
        d = PJ.new("Marta")
        d["away"] = {"forms": {"id": part["id"], "sig": "x", "ring": d["ring"], "sink": 0.0}}
        PJ.STORE.save(self.cfg, d)
        new = self.copy(PJ.STORE.path_of(self.cfg, d["id"]))
        got = PJ.STORE.read(new)
        self.assertEqual((got["name"], got["ring"]), ("Marta (copia)", d["ring"]))
        mine = got["away"]["forms"]["id"]
        self.assertNotEqual(mine, part["id"])
        self.assertTrue(os.path.isfile(FST.STORE.path_of(self.cfg, mine)))

    def test_a_tattoo_with_painted_layers_and_an_outside_drawing(self):
        import tattoo.model as TM
        import tattoo.store as TS
        from tattoo.styles import DEFAULT
        d = TM.new_project("Rosa de los vientos", DEFAULT)
        TM.new_vector_design(d, TS.designs_dir(self.cfg, d["id"]), "Dibujo", 80, 120, d["style"])
        rec = next(iter(d["assets"].values()))
        doc = VM.load(rec["path"])
        painted(doc, os.path.join(VM.docs_dir(self.cfg), "recursos"))
        VM.save(doc, rec["path"])
        TS.save(self.cfg, d)
        new = self.copy(TS.path_of(self.cfg, d["id"]))
        got = TS.read(new)
        p = next(iter(got["assets"].values()))["path"]
        self.assertTrue(p.startswith(TS.project_dir(self.cfg, got["id"])))
        a, b = VRA.raster_nodes(doc)[0], VRA.raster_nodes(VM.load(p))[0]
        self.assertNotEqual((a["id"], a["src"]), (b["id"], b["src"]))
        self.assertEqual(sorted(os.listdir(a["src"])), sorted(os.listdir(b["src"])))

    def test_a_scene_a_figure_and_a_piece(self):
        from forms import doc as D
        from forms import store as FST
        from render3d import scene_doc as SD
        from sculpt import doc as SDOC
        from sculpt import store as SST
        src = self.drawing()
        part = D.new_form("Tapa")
        FST.STORE.save(self.cfg, part)
        scene = SD.new_doc("Mesa")
        scene["models"]["m1"] = {"id": "m1", "name": "Tapa", "root": None, "source": {
            "kind": "form", "path": FST.STORE.path_of(self.cfg, part["id"]), "project": part["id"], "item": part["id"], "linked": True}}
        SD.STORE.save(self.cfg, scene)
        got = SD.STORE.read(self.copy(SD.STORE.path_of(self.cfg, scene["id"])))
        s = got["models"]["m1"]["source"]
        self.assertNotEqual(s["project"], part["id"])
        self.assertEqual((s["path"], s["item"]), (FST.STORE.path_of(self.cfg, s["project"]), s["project"]))
        fig = SDOC.new_doc("Figura")
        fig["source"] = {"kind": "vector", "path": src, "scale": 1.0, "by": "color", "board": 0}
        SST.STORE.save(self.cfg, fig)
        got = SST.STORE.read(self.copy(SST.STORE.path_of(self.cfg, fig["id"])))
        self.assertEqual(os.path.basename(got["source"]["path"]), "Rosa (copia).pfvector")

    def test_an_assembly_takes_its_own_pieces(self):
        import tests.forms_parts as FP
        from forms import assembly as A
        from forms import store as FST
        from forms import doc as D
        part = D.new_form("Placa", FP.plate()[0])
        FST.STORE.save(self.cfg, part)
        d = A.new("Mesa")
        A.add_form(self.cfg, d, A.STORE.project_dir(self.cfg, d["id"]), part["id"])
        A.STORE.save(self.cfg, d)
        got = A.STORE.read(self.copy(A.STORE.path_of(self.cfg, d["id"])))
        p = got["parts"][0]
        self.assertNotEqual(p["link"]["id"], part["id"])
        self.assertEqual(A.state(self.cfg, p), "ok")
        self.assertTrue(A.recipe(got, A.STORE.project_dir(self.cfg, got["id"]), p["id"]))

    def test_if_it_fails_halfway_nothing_is_left(self):
        import graphics_engine as G
        import graphics_vector_link as GVL
        src = self.drawing()
        d = G.new_design(800, 600, name="Cartel")
        d["elements"].append(GVL.make_element(d, G.designs_dir(self.cfg), src))
        path = G.save(d, G.designs_dir(self.cfg))
        was = tree(self.cfg)
        with mock.patch.object(G, "save", side_effect=OSError(28, "No space left")), self.assertRaises(WC.CopyError):
            WC.copy_work(self.cfg, path)
        self.assertEqual(tree(self.cfg), was)

    def test_what_is_not_copied(self):
        p = os.path.join(self.cfg, "foto.jpg")
        open(p, "wb").close()
        self.assertFalse(WC.can_copy(p))
        with self.assertRaisesRegex(WC.CopyError, "ya no está"):
            WC.copy_work(self.cfg, os.path.join(self.cfg, "nada.pfvector"))

    def test_names(self):
        self.assertEqual(WC.next_name("Rosa", []), "Rosa (copia)")
        self.assertEqual(WC.next_name("Rosa (copia)", ["rosa (COPIA)"]), "Rosa (copia 2)")


if __name__ == "__main__":
    unittest.main()
