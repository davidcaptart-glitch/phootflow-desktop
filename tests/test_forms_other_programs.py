"""«Abrir» de FORMS con piezas de otros programas (D-517), con la ventana real y piezas inventadas en `xt_maker`."""
import os
import unittest

from cad_read import registry as R
from forms import assembly as A
from forms import doc as D
from forms import importer as IM
from tests import test_forms_view as V
from tests import xt_maker as M


class Abrir(V.Ventana):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.reset)
        self.w._choose_body = lambda r: (0, None, False)       # la ventana de «qué trae», aceptada

    def reset(self):
        R._off.clear()
        R._file = ""

    def part(self, name="Soporte.sldprt", *streams):
        p = os.path.join(self.cfg, name)
        with open(p, "wb") as f:
            f.write(M.sldprt(*(streams or (M.box().data(),))))
        return p

    def test_una_pieza_de_solidworks_entra_y_se_deshace(self):
        p = self.part()
        with open(p, "rb") as f:
            before = f.read()
        asked = []
        self.w._ask = lambda t: asked.append(t)               # si se reconocen sus operaciones: no
        self.assertTrue(self.w.open_path(p))
        self.idle()
        self.assertEqual((self.types, len(asked)), (["import"], 1))      # se pregunta, y sin un sí no se toca nada
        self.assertGreater(self.vol, 0)
        self.assertEqual(self.w.s.doc["name"], "Soporte")
        s = self.w.part["sources"][0]
        self.assertEqual((s["kind"], IM.state(s)), ("solidworks", "ok"))
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)
        pid = self.w.s.doc["id"]
        self.w.save_now()
        self.w.new_doc()
        self.idle()
        self.assertTrue(self.w.open_id(pid))
        self.idle()
        self.assertGreater(self.vol, 0)                       # cerrar y volver a abrir

    def test_lo_que_no_se_abre_dice_por_que_y_no_cambia_nada(self):
        for name, word in (("a.catpart", "CATIA"), ("a.sldasm", "ensamblaje"), ("rota.sldprt", "")):
            p = os.path.join(self.cfg, name)
            with open(p, "wb") as f:
                f.write(b"nada de esto es una pieza" * 40)
            self.said.clear()
            self.w.open_path(p)
            self.idle()
            self.assertEqual(self.types, [], name)
            self.assertTrue(any(name in t and word in t for t in self.said), (name, self.said))

    def test_apagado_no_sale_en_la_lista_ni_se_abre(self):
        self.assertIn("*.sldprt", IM.masks())
        self.assertIn("SolidWorks", IM.programs())
        R.turn("solidworks", R.READ, False)
        self.assertNotIn("*.sldprt", IM.masks())
        self.assertNotIn("SolidWorks", IM.programs())
        self.w.open_path(self.part())
        self.idle()
        self.assertEqual(self.types, [])
        self.assertTrue(any("apagado" in t for t in self.said), self.said)

    def test_en_un_ensamblaje_entra_guarda_y_vuelve(self):
        p = self.part()
        self.w.show_assembly(A.new("Conjunto"), True)
        self.idle()
        a = self.w.asm
        self.assertTrue(self.w.open_path(p))
        V.wait(until=lambda: not a.busy and len(a.doc["copies"]) == 1)
        self.assertEqual(a.doc["parts"][0]["link"]["kind"], "solidworks")
        A.clean(a.doc)                                        # el archivo guardado vale
        a.shutdown(True)


for _n in [n for n in dir(V.Ventana) if n.startswith("test")]:      # solo las de aquí
    setattr(Abrir, _n, None)

if __name__ == "__main__":
    unittest.main()
