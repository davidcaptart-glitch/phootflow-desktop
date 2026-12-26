"""SCULPT, repaso de cierre: lo que no se puede perder (docs/sculpt_cierre.md)."""
import errno
import os
import shutil
import unittest
from unittest import mock

import numpy as np

from sculpt import mesh as M
from sculpt import store as ST
from tests.test_sculpt_window import Con


def full(*_a, **_k):
    raise OSError(errno.ENOSPC, "No space left on device")


class NoSePierde(Con):
    def setUp(self):
        super().setUp()
        self.asked, self.answer = [], False
        self.w._ask = lambda t: self.asked.append(t) or self.answer

    def tearDown(self):
        self.w._save.stop()
        self.w._unsaved = False

    def test_con_el_disco_lleno_no_se_cambia_de_figura_sin_preguntar(self):
        w = self.w
        self.save()
        other = w.model.doc["id"]
        self.bring()
        self.poke()
        now = w.model
        for go in (w.new_doc, lambda: w.open_id(other), lambda: w.import_drawing(self.path), lambda: w.restore("nada")):
            self.asked.clear()
            with mock.patch.object(ST, "save", full):
                go()
                self.wait()
            self.assertIs(w.model, now)
            self.assertEqual(len(self.asked), 1)
            self.assertIn("disco está lleno", self.asked[0].lower())
        with mock.patch.object(ST, "save", full):
            w.duplicate()
        self.assertIs(w.model, now)
        self.assertTrue(self.said)
        w.save_now(wait=True)                                # con sitio otra vez, se guarda como siempre
        self.assertTrue(w.new_doc())
        self.assertFalse(w.model.doc["parts"])

    def test_volver_por_el_historial_no_pierde_lo_ultimo(self):
        w = self.w
        self.save()
        before = w.saved
        pos = self.poke(k=5)["pos"].copy()
        w._save.stop()
        self.assertTrue(w.put_saved(before))
        self.wait()
        self.assertFalse(np.allclose(w.model.mesh(self.id["Nariz"])["pos"], pos))
        back = ST.restore_version(self.cfg, w.versions()[0]["path"])[0]
        np.testing.assert_allclose(back.mesh(self.id["Nariz"])["pos"], pos, atol=1e-5)

    def test_una_danada_se_abre_desde_library_con_lo_ultimo_bueno(self):
        w = self.w
        self.poke()
        w.save_now(True, wait=True)
        path, pid = w.path(), w.model.doc["id"]
        w.new_doc()
        with open(path, "wb") as f:
            f.write(b"\0" * 900)
        self.said.clear()
        self.assertTrue(w.open_path(path))
        self.wait()
        self.assertEqual(w.model.doc["id"], pid)
        self.assertEqual(len(w.model.doc["parts"]), 15)
        self.assertIn("dañado", self.said[0])

    def test_una_carpeta_copiada_de_otro_pc_trae_lo_esculpido(self):
        w = self.w
        pos = self.poke()["pos"].copy()
        self.save()
        far = os.path.join(self.tmp.name, "usb")
        shutil.copytree(os.path.dirname(w.path()), far)
        shutil.rmtree(os.path.dirname(w.path()))
        w.fresh = True
        self.said.clear()
        self.assertTrue(w.open_path(os.path.join(far, os.path.basename(w.path()))))
        self.wait()
        np.testing.assert_allclose(w.model.mesh(self.id["Nariz"])["pos"], pos, atol=1e-5)
        self.assertEqual(self.said, [])

    def test_un_archivo_suelto_sin_sus_mallas_lo_dice(self):
        w = self.w
        self.poke()
        self.save()
        alone = os.path.join(self.tmp.name, "suelto.pfsculpt")
        shutil.copy(w.path(), alone)
        self.said.clear()
        w.open_path(alone)
        self.wait()
        self.assertIn("mallas", " ".join(self.said))

    def test_al_exportar_se_ven_los_avisos_y_se_vuelve_a_traer(self):
        w = self.w
        self.said.clear()
        for ext in (".stl", ".3mf", ".obj", ".glb"):
            p = os.path.join(self.tmp.name, "sale" + ext)
            w.export(p)
            self.wait()
            self.assertTrue(os.path.getsize(p))
        self.assertIn("cuerpos sueltos", " ".join(self.said))
        n = w.tris()
        w._ask_model = lambda info: ("mm", info["up"] or "y")
        w.new_doc()
        w.add_model(os.path.join(self.tmp.name, "sale.glb"), fresh=True)
        self.wait()
        self.assertEqual(w.tris(), n)
        self.assertTrue(all(M.closed(m["tri"]) for m in w.model._mesh.values()))

    def test_lo_que_sale_vuelve_con_su_tamano_y_llega_a_impresion_3d(self):
        from print3d import piece as P
        from render3d import link as LK
        w = self.w
        self.poke()
        w.save_now(wait=True)

        def size(pieces):
            a = np.concatenate([x["pos"] for x in pieces])
            return a.max(axis=0) - a.min(axis=0)
        row = next(r for r in LK.figures(self.cfg) if r["project"] == w.model.doc["id"])
        got, _notes = P.from_scene(LK.read(self.cfg, row)["scene"], row["name"])      # lo que hace IMPRESIÓN 3D al traerla
        want = size(got)
        self.assertGreater(want.min(), 1)
        for ext in (".glb", ".obj", ".3mf", ".stl"):
            out = os.path.join(self.tmp.name, "fuera" + ext)
            w.export(out)
            self.wait()
            back, _n = P.from_file(P.read(out), units="mm")
            np.testing.assert_allclose(size(back), want, atol=0.05, err_msg=ext)


if __name__ == "__main__":
    unittest.main()
