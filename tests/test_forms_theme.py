"""FORMS de noche a día con la pieza abierta (D-536): cambia el programa, nunca la pieza ni lo que se exporta."""
import json
import os
import unittest

import theme as T
import theme_live as TL
from forms import colors as CO
from forms import export as X
from tests import test_forms_view as V


class Aspecto(V.Ventana):
    def setUp(self):
        super().setUp()
        self.addCleanup(TL.switch, T.THEME["id"])
        TL.switch(T.NIGHT)

    def test_the_piece_and_its_files_do_not_change(self):
        w = self.w
        self.plate()
        w.change("Color", lambda p: p.update(color="#E8B04A", paint={"ops": {p["features"][-1]["id"]: "#0C101B"}}))      # dos colores que también tiene el programa
        self.idle()
        out = []

        def state(name):
            files = []
            for ext in (".stl", ".glb"):
                p = os.path.join(self.cfg, name + ext)
                X.export(w.engine, w.part, p)
                with open(p, "rb") as f:
                    files.append(f.read())
            own = [(m["color"], m["opacity"]) for m in w.v.sc["materials"].values() if not m.get("tone")]
            out.append((json.dumps({k: v for k, v in w.s.doc.items() if k != "modified"}, sort_keys=True), files, own))      # la hora, la del guardado
        state("a")
        TL.switch("dia")
        self.idle()
        state("a")
        TL.switch(T.NIGHT)
        self.idle()
        state("a")
        self.assertEqual(out[0], out[1])
        self.assertEqual(out[0], out[2])

    def test_a_preview_takes_the_new_tone(self):
        import forms_canvas as FC
        from render3d import scene as SC
        w = self.w
        self.plate()
        mat = SC.add_material(w.v.sc, SC.material(color=FC.MARK, tone="mark"))
        TL.switch("dia")
        self.assertEqual(w.v.sc["materials"][mat]["color"].lower(), FC.MARK.lower())
        self.assertEqual(w.v._stills, {})

    def test_the_sizes_window_is_not_written_by_itself(self):
        from forms_sizes_ui import SizesDialog
        w = self.w
        self.plate()
        w.change("Medida", lambda p: p["params"].update(ancho={"value": 60.0}))
        self.idle()
        d = SizesDialog(w)
        self.addCleanup(d.deleteLater)
        d.show()
        was = json.dumps(d.p, sort_keys=True)
        TL.switch("dia")
        self.assertEqual((json.dumps(d.p, sort_keys=True), d.say.text()), (was, ""))

    def test_the_colour_of_a_row_is_the_one_of_the_piece(self):
        import forms_colors_ui as CUI
        pic = CUI.dot("#E8B04A", 16).pixmap(16, 16).toImage()
        TL.switch("dia")
        self.assertEqual(CUI.dot("#E8B04A", 16).pixmap(16, 16).toImage(), pic)
        self.assertTrue(CO.color("#E8B04A"))


for _n in [n for n in dir(V.Ventana) if n.startswith("test")]:      # solo las de aquí
    setattr(Aspecto, _n, None)

if __name__ == "__main__":
    unittest.main()
