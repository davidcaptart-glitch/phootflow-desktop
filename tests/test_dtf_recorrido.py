"""DTF PRODUCTION de punta a punta con las ventanas reales: de una prenda de FASHION al archivo del taller (docs/dtf_cierre.md).
Sin fotos reales ni red."""
import hashlib
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_dtf as T  # noqa: E402

from PIL import Image  # noqa: E402

import dtf.model as DM  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import dtf.store as DS  # noqa: E402


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Recorrido(T.ViewCase):
    def setUp(self):
        super().setUp()
        self.v.sync_render = True

    def garment(self):
        import fashion_design as DZ
        import fashion_doc as FD
        import fashion_garments as FG
        defn = FG.catalog(self.cfg)["tee-sport"]
        doc = FD.new_project("Club")
        g = FD.add_garment(doc, defn)
        L = DZ.add_layer(g, DZ.new_layer("shape", "front", shape="rect", color="#C81E1E", w=80, h=50))
        DZ.place(L, "chest", FG.pieces(defn, g["size"]))
        DZ.set_width(L, 80)
        return doc, g, defn, L

    def dialog(self, doc, g, defn, job=None):
        import fashion_dtf_ui as XU
        d = XU.SendDialog(self.cfg, doc, g, defn)
        if job:
            d.job.setCurrentIndex(d.job.findData(job))
        d._send()
        self.assertTrue(d.result_job, d.err.text())
        d.deleteLater()
        return d.result_job

    def test_de_la_prenda_al_taller(self):
        v = self.v
        doc, g, defn, L = self.garment()
        job = self.dialog(doc, g, defn)
        self.assertTrue(v.open_path(DS.STORE.path_of(self.cfg, job["id"])))
        d = v.doc["designs"][0]
        self.assertAlmostEqual(d["size_mm"][0], 80, delta=.5)
        src = v.doc["assets"][d["asset"]]["path"]
        before = sha(src)
        # el logo con fondo del cliente: preparar
        logo = T.logo(os.path.join(self.dir, "cliente.png"))
        logo_sha = sha(logo)
        c = v.add_paths([logo])[0]
        v.show_section("prep")
        v.prep._pick(c["id"])
        v.prep.add_step("remove_bg")
        v.prep.add_step("trim")
        v.prep.fit_size()
        c = DM.design(v.doc, c["id"])
        c["qty"] = 6
        v._changed("Copias")
        # blanco
        v.show_section("white")
        v.white._pick(c["id"])
        v.white._set(choke_mm=.2)
        self.assertIsNotNone(v.white.white)
        # plancha
        v.show_section("gang_sheet")
        res = v.sheets.auto(False)
        self.assertEqual((res["placed"], res["left"]), (7, {}))
        # corte
        v.show_section("cut")
        v.cut._pick(c["id"])
        v.cut._set(on=True)
        # revisión y exportar
        v.show_section("preflight")
        v.preflight.run()
        self.assertIn("Colocar automáticamente", next(i["fix"] for i in v.doc["preflight"][0]["issues"] if i["code"] == "cut_cross"))
        v.show_section("gang_sheet")
        v.sheets.auto(False)                                      # como dice el aviso
        v.show_section("preflight")
        v.preflight.run()
        errs = [i for i in v.doc["preflight"][0]["issues"] if i["level"] == "error"]
        self.assertEqual(errs, [])
        v.show_section("export")
        v.export.checks["svg"].setChecked(True)
        v.export.start()
        rec = v.doc["exports"][0]
        self.assertEqual((rec["copies"], rec["cut"]), (7, ["svg"]))
        with Image.open(rec["path"]) as im:
            a = np.asarray(im)
        self.assertEqual(tuple(a[0, 0]), (0, 0, 0, 0))
        self.assertGreater((a[..., 3] == 255).sum(), 0)
        self.assertEqual((sha(src), sha(logo)), (before, logo_sha))
        # cerrar y reabrir
        v.shutdown()
        w = self.DV.DtfView(self.cfg, None, self.DV.QSettings(self.ini, self.DV.QSettings.IniFormat))
        w._open_last()
        self.assertEqual({k: w.doc[k] for k in ("designs", "sheets", "exports", "preflight")},
                         {k: v.doc[k] for k in ("designs", "sheets", "exports", "preflight")})
        import dtf.preflight as DF
        self.assertEqual(DF.state(w.doc, w.prep.profile()), "current")
        w.deleteLater()

    def test_reenviar_con_el_trabajo_abierto(self):
        """Volver a enviar desde FASHION a un trabajo que DTF tiene abierto: no se pierde lo de ninguno."""
        import fashion_design as DZ
        v = self.v
        doc, g, defn, L = self.garment()
        job = self.dialog(doc, g, defn)
        path = DS.STORE.path_of(self.cfg, job["id"])
        v.open_path(path)
        v.doc["client"]["name"] = "Peña Norte"
        v._changed("Cliente")                                     # aún sin guardar
        DZ.set_width(L, 120)
        self.assertEqual(self.dialog(doc, g, defn, job["id"])["client"]["name"], "")
        v.open_path(path)
        self.assertEqual((v.doc["client"]["name"], len(v.doc["designs"])), ("Peña Norte", 1))
        self.assertAlmostEqual(v.doc["designs"][0]["size_mm"][0], 120, delta=.5)
        self.assertEqual(DM.links(v.doc)[v.doc["designs"][0]["id"]], "ok")
        saved = DS.STORE.load(self.cfg, job["id"])
        self.assertEqual((saved["client"]["name"], saved["designs"][0]["size_mm"]), ("Peña Norte", v.doc["designs"][0]["size_mm"]))
        # sin abrirlo desde FASHION: al volver a DTF está, y Ctrl+Z lo deshace
        DZ.set_width(L, 60)
        self.dialog(doc, g, defn, job["id"])
        v.show()
        self.assertAlmostEqual(v.doc["designs"][0]["size_mm"][0], 60, delta=.5)
        v.hide()
        v.undo()
        self.assertAlmostEqual(v.doc["designs"][0]["size_mm"][0], 120, delta=.5)
        v.save_now()
        v.show()
        self.assertAlmostEqual(v.doc["designs"][0]["size_mm"][0], 120, delta=.5)
        v.hide()

    def test_plancha_llena(self):
        v = self.v
        v.new_job()
        p = os.path.join(self.dir, "c.png")
        Image.new("RGBA", (1181, 1181), (200, 0, 0, 255)).save(p, dpi=(300, 300))      # 100 × 100 mm
        d = v.add_paths([p])[0]
        d["qty"] = 20
        v._changed("Copias")
        v.show_section("gang_sheet")
        s = v.sheets.new_sheet()
        s.update(width_mm=330, length_mm=250)
        v.sheets.auto(False)
        self.assertEqual(sum(DSH.missing(v.doc).values()), 0)
        self.assertTrue(all(x["items"] for x in v.doc["sheets"]))
        # algo que no cabe ni en una plancha vacía no crea planchas sin fin
        big = v.add_paths([self.png("grande.png", (5000, 5000), 300)])[0]
        n = len(v.doc["sheets"])
        self.said.clear()
        v.sheets.auto(True)
        self.assertEqual(len(v.doc["sheets"]), n)
        self.assertIn("grande", " ".join(self.said))
        self.assertIsNotNone(big)

    def test_diseno_cambiado_y_perdido(self):
        v = self.v
        v.new_job()
        p = self.png("a.png", (600, 600), 300)
        d = v.add_paths([p])[0]
        v.show_section("gang_sheet")
        v.sheets.auto(False)
        v.show_section("export")
        v.export.start()
        self.assertEqual(len(v.doc["exports"]), 1)
        Image.new("RGBA", (600, 300), (0, 0, 200, 255)).save(p, dpi=(300, 300))
        os.utime(p, (1, 2_000_000_000))
        v.show_section("designs")
        self.assertEqual(DM.links(v.doc)[d["id"]], "modified")
        v.show_section("preflight")
        self.assertIn("vuelve a revisar", v.preflight.old.text())
        v.preflight.run()
        codes = {i["code"] for i in v.doc["preflight"][0]["issues"]}
        self.assertTrue({"modified", "aspect"} <= codes)
        os.remove(p)
        v.show_section("export")
        self.said.clear()
        v.export.start()
        self.assertEqual(len(self.said), 1)                       # se dice y no se pregunta: no hay archivo posible
        self.assertIn("a: No se encuentra el archivo original", self.said[0])
        self.assertNotIn(self.dir, self.said[0])
        self.assertEqual((len(v.doc["exports"]), v.frame.current(), v.export.busy), (1, "preflight", False))
        # se encuentra en otro sitio: se enlaza y sale
        q = self.png("movido.png", (600, 600), 300)
        DM.relink(v.doc, d["id"], q)
        v._changed("Volver a enlazar")
        v.show_section("export")
        v.export.start()
        self.assertEqual(len(v.doc["exports"]), 2)


if __name__ == "__main__":
    unittest.main()
