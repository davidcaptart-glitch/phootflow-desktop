"""Cierre de ILUSTRACIÓN: lo pintado viaja con su proyecto, y lo dañado o perdido se dice y se recupera. Con la VectorView de verdad."""
import glob
import os
import shutil
import unittest

import tests._qt_env  # noqa: F401
import vector_model as VM
import vector_raster as VRA
from illustration import model as IM
from illustration import store as ST
from tests import test_illustration as TI


class Recorrido(TI.TestVentana):
    for _t in [x for x in dir(TI.TestVentana) if x.startswith("test_")]:
        locals()[_t] = None                                                         # las suyas ya se pasan allí

    def paint(self):
        self.begin()
        self.v.frame.go("paint")
        self.v.paint.use("pf.ink")
        self.paint_line()
        a = self.alpha()
        self.v.frame.go("panel")
        self.v.save_now()
        self.assertGreater(a, 0)
        return a

    def alpha(self):
        return sum(int(t[..., 3].astype(int).sum()) for n in VRA.raster_nodes(self.host.vector.doc)
                   for t in VRA.pixels(n).surface.tiles.values())

    def src(self):
        return VRA.raster_nodes(IM.load_drawing(self.v._pdir()))[0]["src"]

    def test_la_pintura_esta_dentro_del_proyecto_y_viaja_con_el(self):
        a = self.paint()
        d = self.v._pdir()
        self.assertTrue(self.src().startswith(os.path.join(d, "pintura")))
        out = os.path.join(self.cfg, "otro sitio")
        shutil.copytree(d, out)
        self.v._set_doc(None)
        shutil.rmtree(d)
        VRA.forget()
        self.assertTrue(self.v.open_path(glob.glob(out + "/*.pfillustration")[0]))
        self.v.frame.go("paint")
        self.assertEqual(self.alpha(), a)
        self.v.frame.go("panel")
        shutil.rmtree(out)
        self.assertTrue(self.src().startswith(self.v._pdir()))                      # ya no depende de la carpeta de fuera

    def test_dos_copias_a_la_vez_no_comparten_pintura(self):
        a = self.paint()
        out = os.path.join(self.cfg, "copia")
        shutil.copytree(self.v._pdir(), out)
        first = self.v.doc["id"]
        self.assertTrue(self.v.open_path(glob.glob(out + "/*.pfillustration")[0]))
        self.assertNotEqual(self.v.doc["id"], first)
        self.v.frame.go("paint")
        self.v.paint.use("pf.eraser")
        self.paint_line()
        self.v.frame.go("panel")
        VRA.forget()
        self.v.open_project(first)
        self.v.frame.go("paint")
        self.assertEqual(self.alpha(), a)

    def test_un_dibujo_de_antes_se_trae_al_proyecto(self):
        a = self.paint()
        p, vd = IM.drawing_path(self.v._pdir()), IM.load_drawing(self.v._pdir())
        n = VRA.raster_nodes(vd)[0]
        old = os.path.join(self.cfg, "vectores", "recursos", "raster", n["id"])
        shutil.move(n["src"], old)
        n["src"] = old
        VM.save(vd, p)
        VRA.forget()
        self.v.frame.go("paint")
        self.assertEqual(self.alpha(), a)
        self.v.frame.go("panel")
        self.assertIn("pintura", self.src())
        self.assertTrue(os.listdir(old))                                            # lo de antes no se toca

    def test_lo_que_no_tiene_nada_que_hacer_lo_dice(self):
        self.begin()
        self.v.frame.go("measures")
        less, more = self.v.b_zoom
        self.assertEqual((less.isEnabled(), more.isEnabled()), (False, True))
        for _ in range(9):
            more.click()
        self.assertEqual((less.isEnabled(), more.isEnabled()), (True, False))
        for _ in range(9):
            less.click()
        self.assertEqual((less.isEnabled(), more.isEnabled()), (False, True))

    def test_pixeles_danados(self):
        a = self.paint()
        f = max(glob.glob(self.src() + "/*.png"), key=os.path.getsize)
        with open(f, "rb") as h:
            raw = h.read()
        for bad in (b"", raw[:len(raw) // 2], b"hola"):
            with open(f, "wb") as h:
                h.write(bad)
            VRA.forget()
            self.said.clear()
            self.v.frame.go("paint")
            self.assertIn("«Tinta» está dañada", self.said[0])
            self.assertLess(self.alpha(), a)
            self.v.frame.go("panel")
        self.v.frame.go("paint")
        self.v.paint.use("pf.ink")
        self.paint_line()
        self.v.frame.go("panel")
        with open(f + ".dañada", "rb") as h:
            self.assertEqual(h.read(), b"hola")                                     # se aparta, no se pisa

    def test_sin_la_carpeta_de_la_pintura(self):
        self.paint()
        s = self.src()
        os.rename(s, s + "_x")
        VRA.forget()
        self.v.frame.go("paint")
        self.assertIn("No se encuentra la carpeta con lo pintado en «Tinta»", self.said[0])

    def test_dibujo_y_proyecto_danados(self):
        a = self.paint()
        self.v.frame.go("paint")                                                    # abierto bien: queda su copia
        self.v.frame.go("panel")
        p = IM.drawing_path(self.v._pdir())
        for page in ("sheet", "paint"):
            with open(p, "w") as f:
                f.write('{"x')
            self.v.frame.go(page)
            self.assertEqual(self.said, [])
            self.v.frame.go("panel")
        self.v.frame.go("paint")
        self.assertEqual(self.alpha(), a)
        self.v.frame.go("panel")
        self.assertTrue(glob.glob(p + ".*.dañado"))
        os.remove(p + IM.GOOD)
        with open(p, "w") as f:
            f.write('{"x')
        self.v.frame.go("sheet")
        self.assertIn("No se ha podido abrir el dibujo", self.said[0])
        self.said.clear()
        pid, name = self.v.doc["id"], self.v.doc["name"]
        ST.snapshot(self.cfg, self.v.doc, "buena")
        self.v._set_doc(None)
        with open(ST.path_of(self.cfg, pid), "w") as f:
            f.write("{")
        self.v._fill_menu()
        next(a for a in self.v.menu.actions() if a.text().startswith("⚠")).trigger()     # sale en la lista, y al abrirlo vuelve
        self.assertEqual(self.v.doc["name"], name)

    def test_pincel_de_fuera_mascara_simbolo_y_texto_siguen_al_reabrir(self):
        from tests import test_draw_foreign as TF
        import vector_layer_ops as LO
        import vector_ops as VO
        import vector_symbols as VS
        self.begin()
        self.v.frame.go("paint")
        vv = self.host.vector
        c = vv.canvas
        self.v.paint.use("pf.ink")
        p = os.path.join(self.cfg, "a.gbr")
        with open(p, "wb") as f:
            f.write(TF.gbr(TF.disc(24)))
        c.raster.set_brush(c.raster.library.import_file(p)[0]["id"])
        self.paint_line()
        a = self.alpha()
        self.assertGreater(a, 0)
        t = VM.text("Hola", 200, 200)
        tx = vv.history.begin("Prueba")
        n = VRA.raster_nodes(vv.doc)[0]
        LO.add_paint_mask(tx, vv.doc, n["id"])
        LO.set_blend(tx, vv.doc, [n["id"]], "multiply")
        VO.add_node(tx, vv.doc, t, c.active_layer)
        g = VS.create(tx, vv.doc, [t["id"]], "Rótulo")
        VS.place(tx, vv.doc, VM.find(vv.doc, g)[0]["symbol"], c.active_layer, 400, 400)
        tx.commit()
        self.v.frame.go("sheet")
        VRA.forget()
        self.v.frame.go("paint")
        n = VRA.raster_nodes(vv.doc)[0]
        self.assertEqual((self.alpha(), n["blend"], bool(n.get("mask")), len(VS.instances(vv.doc))), (a, "multiply", True, 2))

    def test_difuminar_se_queda_en_tu_capa(self):
        self.begin()
        self.v.frame.go("paint")
        self.v.paint.use("pf.ink")
        was = self.host.vector.canvas.active_layer
        self.v.paint.use("pf.smudge")
        self.assertEqual(self.host.vector.canvas.active_layer, was)


if __name__ == "__main__":
    unittest.main()
