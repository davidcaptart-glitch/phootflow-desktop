"""«Ajuste para imprimir» en la ventana de FORMS: las dos piezas, la holgura (de partida, escrita o la probada), hacia dónde entra y la plaquita de prueba."""
import unittest
from unittest import mock

import forms_fit_card as FI
from forms import doc as D
from forms import fit_plate as FP
from forms import holes as HO
from print3d import cards as K
from tests import forms_parts as P
from tests import test_forms_view as V
from tests.test_forms_combine import Base, box, mix


def socket(p, through=False):
    """Una caja con un hueco de 20 × 10 y un taco que entra justo."""
    a = box(p, 0, 0, 60, 40, 20)
    mix(p, "subtract", a, box(p, 20, 15, 20, 10, 30 if through else 15, -5 if through else 5, "new"))
    box(p, 20, 15, 20, 10, 25, 5)


class Placa(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(FP.gaps(FP.START), [.1, .2, .3, .4, .5])
        self.assertEqual([FP.text(g) for g in (.1, .15, 1.0)], ["0,1", "0,15", "1"])
        for bad in ({"count": 1}, {"step": 0}, {"first": -1}, {"first": 5}):
            with self.assertRaises(ValueError):
                FP.gaps({**FP.START, **bad})
        for bad in ({"diameter": 1}, {"thickness": 0.5}, {"diameter": float("nan")}):
            with self.assertRaises(ValueError):
                FP.plate(bad)

    def test_only_a_sane_gap_comes_from_the_printer(self):
        self.assertEqual([FI.proved({FI.KEY: v}) for v in (.3, None, "0.3", True, -1, 9)], [.3, None, None, None, None, None])
        self.assertEqual(K.printer(K.printer({"name": "La mía", FI.KEY: .3}))[FI.KEY], .3)          # la ficha lo conserva


@unittest.skipUnless(P.HAS, P.WHY)
class PlacaDeVerdad(Base):
    def test_every_hole_with_its_gap(self):
        for m in ({}, {"diameter": 6, "thickness": 5, "first": .05, "step": .05, "count": 9}):
            r = P.call(self.e, D.first(FP.plate(m)))
            m = {**FP.START, **m}
            self.assertEqual((r["failed"], [(b["valid"], b["solids"]) for b in r["bodies"]]), ([], [(True, 1)] * 2))
            round_ = sorted({round(f["radius"], 4) for f in r["topology"]["faces"] if f["kind"] == "cylinder"})
            self.assertEqual(round_, sorted([m["diameter"] / 2, *(round(m["diameter"] / 2 + g, 4) for g in FP.gaps(m)), m["diameter"] / 2 + 4]))
            self.assertEqual({b["bbox"][0][2] for b in r["bodies"]}, {0})                          # los dos, apoyados
            self.assertLess(r["bodies"][1]["bbox"][1][1], r["bodies"][0]["bbox"][0][1])            # y sin tocarse


@unittest.skipUnless(P.HAS, P.WHY)
class Ajuste(V.Ventana):
    for _n in [k for k in dir(V.Ventana) if k.startswith("test_")]:                       # solo la ventana: sus pruebas ya corren en su archivo
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.printer = {}
        self.w.print_settings = lambda: type("Q", (), {"value": lambda _s, _k, _d="": self.printer.get("id", "")})()

    def ready(self, bad=False):
        for _k in range(120):
            V.wait(50)
            if not self.w.busy and self.w.fit_ready():
                break
        self.idle()
        self.assertEqual(bool(self.w.fit_bad()), bad, self.w.fit_bad())
        self.assertEqual(self.w.ui.fit_go.isEnabled(), not bad)

    def write(self, key, text):
        e = self.w.ui.card[key]
        e.setText(text)
        e.setModified(True)
        e.editingFinished.emit()

    def start(self, through=False):
        w = self.w
        w.change("Encaje", lambda p: socket(p, through) and None, True)
        self.idle()
        w.set_tool("fit")
        self.ready()
        return w

    def size(self, k):
        b = self.w.body_box(k)
        return [round(float(x), 3) for x in b[1] - b[0]]

    def test_the_peg(self):
        """Con dos cuerpos ya sabe cuáles; la holgura de partida; al revés; otra escrita, con entrada; hecho, cambiado y deshecho."""
        w = self.start()
        big, peg = D.alive(w.part)
        self.assertEqual((w.ui.r_title.text(), w.fi["body"], w.fi["to"], w.fit_gap(), w.fit_walls()), ("Ajuste para imprimir", peg, big, HO.GAP, 4))
        got = {str(w.v.stamp.touch(x, y)) for x in range(60, w.v.width() - 60, 30) for y in range(60, w.v.height() - 60, 30)}
        self.assertGreaterEqual(len(got), 3)
        w.ui.card["Al revés"].click()
        self.ready()
        self.assertEqual(w.fi["body"], big)
        w.ui.card["Al revés"].click()
        self.ready()
        self.write("Por cada lado", "0,3")
        self.ready()
        self.write("Entrada", "3")
        self.ready()
        w.ui.fit_go.click()
        self.idle()
        fid = w.sel
        self.assertEqual((w.tool, w.s.failed, w.op_name(fid), self.size(peg)), ("select", [], "Ajuste 1", [19.4, 9.4, 25]))
        self.assertTrue(w.open_fit(fid))
        self.ready()
        self.write("Por cada lado", "0,1")
        self.ready()
        w.apply()
        self.idle()
        self.assertEqual((D.get(w.part, fid)["gap"], D.get(w.part, fid)["lead"], self.size(peg)), (.1, 3, [19.8, 9.8, 25]))
        w.undo()
        self.idle()
        w.undo()
        self.idle()
        self.assertEqual((self.size(peg), w.s.failed), ([20, 10, 25], []))

    def test_which_way_and_why_not(self):
        w = self.start(through=True)
        w.use_fit({**w.fi, "lead": 4, "dir": "Z"})
        self.ready()
        w.use_fit({**w.fi, "dir": "-Z"})
        self.ready()
        w.use_fit({**w.fi, "dir": "X"})
        self.ready(True)
        self.assertIn("no puede entrar", w.fit_bad())
        with self.assertRaises(ValueError):
            w.make_fit()
        with self.assertRaises(ValueError):
            w.tap_fit(None)
        w.use_fit({**w.fi, "dir": "", "gap": 8})
        self.ready(True)

    def test_the_little_plate(self):
        """Se lleva a IMPRESIÓN 3D, y la que entra bien se queda en la ficha de la impresora y se usa desde entonces."""
        import forms_send as SEND
        w = self.w
        w.set_tool("fit")                                                                  # también sin pieza
        self.idle()
        self.write("Pasador", "6")
        with mock.patch.object(SEND, "print_copy", return_value=True) as sent:
            w.ui.card["Plaquita"].click()
        self.assertEqual((sent.call_args[0][1]["name"], len(D.first(sent.call_args[0][1])["features"]) > 5), ("Plaquita de prueba", True))
        w.set_tool("select")
        self.start()
        lib = K.Library(w.cfg, "printer")
        self.printer.update(lib.save(K.printer({"name": "La mía", "kind": "filament", "x_mm": 200, "y_mm": 200, "z_mm": 200})))
        w.keep_gap(.3)
        self.ready()
        self.assertEqual((w.fit_gap(), lib.get(self.printer["id"])[FI.KEY], w.ui.card["La que entra bien"].currentData()), (.3, .3, .3))
        w.keep_gap(None)
        self.ready()
        self.assertEqual((w.fit_gap(), lib.get(self.printer["id"]).get(FI.KEY)), (HO.GAP, None))


if __name__ == "__main__":
    unittest.main()
