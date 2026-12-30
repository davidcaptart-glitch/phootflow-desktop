"""DXF en capas técnicas de VECTOR (D-216, pieza 6; maqueta aprobada VTec4): abrir (unidades que se preguntan, nunca
se suponen; informe de lo que no entra; progreso con Cancelar) y guardar (aviso de lo que va como polilínea o no se
escribe). Con archivos dañados, enormes y con textos raros. Todo sintético."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_model as VM  # noqa: E402
import vector_technical as VTE  # noqa: E402
import vector_technical_dxf as VX  # noqa: E402
import vector_technical_dxf_ui as VDU  # noqa: E402
from sketch2d import dxf as DX  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as SM  # noqa: E402


def dxf_text(entities: str, units: int | None = 4, extra_header: str = "") -> str:
    head = "0\nSECTION\n2\nHEADER\n"
    if units is not None:
        head += f"9\n$INSUNITS\n70\n{units}\n"
    head += extra_header + "0\nENDSEC\n"
    return head + "0\nSECTION\n2\nENTITIES\n" + entities + "0\nENDSEC\n0\nEOF\n"


def line(x0, y0, x1, y1, layer="CONTORNO"):
    return f"0\nLINE\n8\n{layer}\n10\n{x0}\n20\n{y0}\n30\n0\n11\n{x1}\n21\n{y1}\n31\n0\n"


def circle(x, y, r, layer="TALADROS"):
    return f"0\nCIRCLE\n8\n{layer}\n10\n{x}\n20\n{y}\n30\n0\n40\n{r}\n"


PLATE = (line(0, 0, 120, 0) + line(120, 0, 120, 60) + line(120, 60, 0, 60) + line(0, 60, 0, 0)
         + circle(10, 10, 5) + circle(110, 10, 5)
         + "0\nMTEXT\n8\nCOTAS\n10\n5\n20\n5\n1\nTexto\n" + "0\nHATCH\n8\nCONTORNO\n10\n0\n20\n0\n")


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def write(self, name, text, enc="utf-8"):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(text.encode(enc) if isinstance(text, str) else text)
        return p

    def test_units_options_none_marked_and_sizes(self):
        _sk, rep = DX.read(self.write("a.dxf", dxf_text(PLATE, units=None)))
        self.assertTrue(rep["needs_units"])
        ops = VX.units_options(rep["hint"])
        self.assertEqual([o["units"] for o in ops], ["mm", "cm", "m", "in"])
        self.assertIn("120 × 60 mm", ops[0]["size"])
        self.assertIn("soporte de estantería", ops[0]["note"])
        self.assertIn("mesa", ops[1]["note"])
        self.assertIn("edificio", ops[2]["note"])
        self.assertEqual(ops[3]["note"], "304,8 × 152,4 cm")

    def test_build_document_one_technical_layer_per_dxf_layer(self):
        sk, rep = DX.read(self.write("a.dxf", dxf_text(PLATE)))
        doc = VX.build_document(sk, rep, "a")
        names = [L["name"] for L in VM.layers(doc)]
        self.assertEqual(sorted(names), ["CONTORNO", "TALADROS"])
        self.assertEqual(names[-1], "CONTORNO")                 # la primera del DXF, arriba
        self.assertTrue(all(VTE.is_technical(L) for L in VM.layers(doc)))
        blocks = VX.report_blocks(sk, dict(rep, file="a.dxf"))
        self.assertIn(("Líneas", "4"), blocks["exact"])
        self.assertIn(("Círculos", "2"), blocks["exact"])
        self.assertIn(("Textos (MTEXT)", "1"), blocks["missing"])
        self.assertIn(("Sombreado (HATCH)", "1"), blocks["missing"])
        self.assertEqual(blocks["approx"], [])
        self.assertIn("lo dice el archivo", blocks["head"])

    def test_round_trip_keeps_coordinates(self):
        far = line(5000, 3000, 5120, 3000) + line(5120, 3000, 5120, 3060) + circle(5010.25, 3010.125, 4.5)
        sk, rep = DX.read(self.write("a.dxf", dxf_text(far)))
        doc = VX.build_document(sk, rep, "a")
        out = os.path.join(self.dir, "b.dxf")
        VX.save(doc, out)
        sk2, _ = DX.read(out)
        for a, b in zip(GE.bbox(sk, True), GE.bbox(sk2, True)):
            self.assertAlmostEqual(a, b, places=9)

    def test_save_preview_warns_polyline_dims_and_construction(self):
        sk = SM.new_sketch()
        SM.add_line(sk, SM.add_point(sk, 0, 0), SM.add_point(sk, 50, 0))
        SM.add_ellipse(sk, SM.add_point(sk, 20, 20), (10, 0), 0.5)
        SM.add_line(sk, SM.add_point(sk, 0, 5), SM.add_point(sk, 50, 5), construction=True)
        SM.add_dim(sk, "linear", [], at=[0, -5], value=50.0)
        sk["dims"][0]["pts"] = [[0, 0], [50, 0]]
        doc = VX.build_document(sk, {"skipped": {}}, "x")
        pv = VX.save_preview(doc)
        self.assertEqual(pv["approx"], 1)
        self.assertIn("polilínea fina a menos de 0,01 mm", pv["approx_lines"][0])
        self.assertTrue(any("cota no se guarda" in t for t in pv["no"]))
        self.assertTrue(any("construcción no sale" in t for t in pv["no"]))
        self.assertTrue(VX.save_preview(doc, True)["construction"])
        out = os.path.join(self.dir, "x.dxf")
        rep = VX.save(doc, out)
        self.assertEqual(rep["approx"], 1)
        self.assertEqual(rep["dims_skipped"], 1)

    def test_save_without_technical_layers_says_so(self):
        doc = VM.new_document(100, 100)
        pv = VX.save_preview(doc)
        self.assertFalse(pv["can_save"])
        self.assertIn("haz técnica una capa", pv["no"][0])
        with self.assertRaises(DX.DxfError):
            VX.save(doc, os.path.join(self.dir, "a.dwg"))

    def test_remember_units_per_folder(self):
        p = self.write("a.dxf", dxf_text(PLATE, units=None))
        self.assertIsNone(VX.remembered(self.dir, p))
        VX.remember(self.dir, p, "cm")
        self.assertEqual(VX.remembered(self.dir, os.path.join(self.dir, "otro.dxf")), "cm")
        self.assertIsNone(VX.remembered(self.dir, os.path.join(self.dir, "sub", "c.dxf")))


class ViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import vector
        import vector_layout as VXL
        cls.cfg = tempfile.mkdtemp()
        cls.v = vector.VectorView(cls.cfg)
        VXL.install(cls.v, None)
        cls.v.resize(1300, 820)
        cls.v.show()
        APP.processEvents()
        VDU.SYNC = True

    @classmethod
    def tearDownClass(cls):
        VDU.SYNC = False
        cls.v.save_timer.stop()
        cls.v.hide()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.infos, self.asked = [], []
        self._saved = (VDU._info, VDU._ask_units, VDU._ask_partial, VDU._ask_save)
        VDU._info = lambda view, title, text: self.infos.append(text)
        VDU._ask_units = lambda view, name, hint: (self.asked.append(hint) or (None, False))
        VDU._ask_partial = lambda view, msg: False

    def tearDown(self):
        VDU._info, VDU._ask_units, VDU._ask_partial, VDU._ask_save = self._saved

    def write(self, name, data):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p

    def test_open_with_units_report_and_panel(self):
        before = self.v.path
        self.assertTrue(VDU.open_dxf(self.v, self.write("soporte.dxf", dxf_text(PLATE))))
        self.assertEqual(self.asked, [])                         # dice sus unidades: no se pregunta
        self.assertNotEqual(self.v.path, before)
        self.assertEqual(len(VTE.technical_layers(self.v.doc)), 2)
        self.assertTrue(VTE.is_technical(VM.find(self.v.doc, self.v.canvas.active_layer)[0]))
        APP.processEvents()
        p = self.v.dxf_panel
        self.assertTrue(self.v.host.docks["dxf"].isVisible())
        b = p.blocks()
        self.assertIn(("Sombreado (HATCH)", "1"), b["missing"])
        self.assertTrue(p.save_btn.isEnabled())
        self.assertFalse(p.dwg.isEnabled())
        self.assertIn("exacto", p.preview["ok"][0])

    def test_units_asked_never_assumed(self):
        path = self.write("sin.dxf", dxf_text(PLATE, units=None))
        before = self.v.path
        self.assertFalse(VDU.open_dxf(self.v, path))             # cancelar la pregunta = no se abre nada
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.v.path, before)
        VDU._ask_units = lambda view, name, hint: ("cm", True)
        self.assertTrue(VDU.open_dxf(self.v, path))
        sk = VX.drawing_sketch(self.v.doc)[0]
        box = GE.bbox(sk, True)
        self.assertAlmostEqual(box[2] - box[0], 1200.0)
        self.assertIn("lo elegiste", self.v.dxf_panel.blocks()["head"])
        # recordado para la carpeta: la segunda vez no pregunta
        self.asked.clear()
        VDU._ask_units = lambda view, name, hint: (self.asked.append(1) or (None, False))
        self.assertTrue(VDU.open_dxf(self.v, self.write("otro.dxf", dxf_text(PLATE, units=None))))
        self.assertEqual(self.asked, [])
        self.assertIn("recordado", self.v.dxf_panel.blocks()["head"])

    def test_units_dialog_starts_without_choice(self):
        _sk, rep = DX.read(self.write("u.dxf", dxf_text(PLATE, units=None)))
        d = VDU.UnitsDialog(self.v, "u.dxf", rep["hint"])
        self.assertFalse(any(b.isChecked() for b in d.buttons.values()))
        self.assertFalse(d.ok.isEnabled())
        self.assertEqual(d.ok.text(), "Abrir · elige una medida")
        d.buttons["cm"].click()
        self.assertEqual(d.choice, "cm")
        self.assertTrue(d.ok.isEnabled())
        d.deleteLater()

    def test_damaged_files_say_why_and_open_nothing(self):
        before = self.v.path
        cases = {
            "binario.dxf": b"AutoCAD Binary DXF\r\n\x1a\x00" + bytes(range(256)),
            "vacio.dxf": b"",
            "imagen.dxf": b"\x89PNG\r\n\x1a\n" + bytes(200),
            "numeros.dxf": dxf_text(line(0, 0, "abc", 10) + line("nan", 0, 10, "inf")).encode(),
            "bloque_circular.dxf": ("0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n2\nA\n10\n0\n20\n0\n0\nINSERT\n2\nA\n10\n0\n20\n0\n"
                                    "0\nENDBLK\n0\nENDSEC\n" + dxf_text("0\nINSERT\n8\n0\n2\nA\n10\n0\n20\n0\n")).encode(),
        }
        for name, data in cases.items():
            self.infos.clear()
            ok = VDU.open_dxf(self.v, self.write(name, data))
            self.assertFalse(ok, name)
            self.assertEqual(len(self.infos), 1, name)
            self.assertEqual(self.v.path, before, name)
        # cortado al copiarlo: se abre lo que hay y se dice que puede faltar
        self.assertTrue(VDU.open_dxf(self.v, self.write("cortado.dxf", dxf_text(PLATE)[:260])))
        self.assertIn("cortado", self.v.dxf_panel.blocks()["approx"][0][0])
        VDU.open_dxf(self.v, self.write("bin2.dxf", cases["binario.dxf"]))
        self.assertIn("DXF binario", self.infos[-1])
        VDU.open_dxf(self.v, self.write("num2.dxf", cases["numeros.dxf"]))
        self.assertIn("Números que no valen", self.infos[-1])

    def test_odd_texts_layers_and_encodings(self):
        weird = "Capa ñandú «Ø» 😀 / ¿?"
        ents = line(0, 0, 50, 0, layer=weird) + line(50, 0, 50, 20, layer=weird) + circle(5, 5, 2, layer="taladros ø")
        ents += "0\nMTEXT\n8\n0\n10\n1\n20\n1\n1\n\\P{\\fArial|b1;Ünïcødé} ↯ \x01\n"
        self.assertTrue(VDU.open_dxf(self.v, self.write("raro.dxf", dxf_text(ents))))
        names = [L["name"] for L in VTE.technical_layers(self.v.doc)]
        self.assertIn(weird, names)
        out = os.path.join(self.dir, "raro_out.dxf")
        VDU._ask_save = lambda view, start: out
        self.assertEqual(VDU.save_dialog(self.v), out)
        sk, _ = DX.read(out)
        self.assertEqual(sum(1 for e in sk["entities"] if e["type"] == "line"), 2)
        # cp1252 (un DXF de Windows antiguo)
        p = os.path.join(self.dir, "ansi.dxf")
        with open(p, "wb") as f:
            f.write(dxf_text(line(0, 0, 10, 0, layer="Señal ºC")).encode("cp1252"))
        self.assertTrue(VDU.open_dxf(self.v, p))
        self.assertIn("Señal ºC", [L["name"] for L in VTE.technical_layers(self.v.doc)])

    def test_huge_file_asks_for_part_and_cancel_stops(self):
        old = DX.MAX_ENTITIES
        DX.MAX_ENTITIES = 400
        try:
            big = dxf_text("".join(line(i, 0, i, 10) for i in range(300)))
            path = self.write("enorme.dxf", big)
            before = self.v.path
            self.assertFalse(VDU.open_dxf(self.v, path))         # «¿traer solo una parte?» → no
            self.assertEqual(self.v.path, before)
            VDU._ask_partial = lambda view, msg: True
            self.assertTrue(VDU.open_dxf(self.v, path))
            b = self.v.dxf_panel.blocks()
            self.assertTrue(b["approx"])
            self.assertIn("no sirve para fabricar", b["approx"][0][0])
        finally:
            DX.MAX_ENTITIES = old
        # Cancelar a mitad: el lector para y no abre nada
        r = VDU._Reader(self.write("c.dxf", dxf_text("".join(line(i, 0, i, 10) for i in range(2000)))), None, False)
        got = {}
        r.failed.connect(lambda m, cap: got.update(m=m))
        r.progress.connect(lambda d, t: setattr(r, "cancelled", d > 0))
        r.run()
        self.assertEqual(got.get("m"), "")

    def test_a_dwg_opens_like_a_dxf(self):
        from tests.dwg_maker import Dwg
        d = Dwg(2018)
        d.line((0.0, 0.0), (100.0, 0.0), "Corte")
        d.line((100.0, 0.0), (100.0, 50.0))
        d.text("SOPORTE", (10.0, 20.0), 5.0, layer="Corte")
        d.other()
        self.assertTrue(VDU.open_dxf(self.v, self.write("plano.dwg", d.data())))
        self.assertEqual(self.asked, [])
        self.assertEqual(sorted(x["name"] for x in VTE.technical_layers(self.v.doc)), ["Capa 0 del DWG", "Corte"])
        b = self.v.dxf_panel.blocks()
        self.assertIn(("Líneas", "2"), b["exact"])
        self.assertIn(("Textos", "1"), b["exact"])
        self.assertEqual(len(b["missing"]), 1)
        words = [n["text"] for x in VTE.technical_layers(self.v.doc) if x["name"] == "Corte" for n in x["children"] if n["type"] == "text"]
        self.assertEqual(words, ["SOPORTE"])
        self.assertIn("el DWG original", b["untouched"])
        sk = VX.drawing_sketch(self.v.doc)[0]
        self.assertAlmostEqual(GE.bbox(sk, True)[2], 100.0, places=9)
        # sin unidades se pregunta; dañado, con contraseña o cortado se dice y no se abre
        path = self.v.path
        self.assertFalse(VDU.open_dxf(self.v, self.write("mal.dwg", d.data()[:900])))
        self.assertIn("mal.dwg", self.infos[-1])
        d.locked = 1
        self.assertFalse(VDU.open_dxf(self.v, self.write("clave.dwg", d.data())))
        self.assertIn("contraseña", self.infos[-1])
        self.assertEqual(self.v.path, path)
        d = Dwg(2010, units=0)
        d.line((0.0, 0.0), (10.0, 0.0))
        VDU.open_dxf(self.v, self.write("sin.dwg", d.data()))
        self.assertEqual(len(self.asked), 1)

    def test_cancel_while_the_drawing_is_built(self):
        path = self.v.path
        old = VX.CHUNK, VDU._Builder._tick
        VX.CHUNK, VDU._Builder._tick = 1, lambda s, d, t: False
        try:
            self.assertFalse(VDU.open_dxf(self.v, self.write("c.dxf", dxf_text(line(0, 0, 5, 0) + line(5, 0, 5, 5)))))
        finally:
            VX.CHUNK, VDU._Builder._tick = old
        self.assertEqual((self.v.path, self.infos), (path, []))
        self.assertIn("cancelada", self.v.st_msg.text())

    def test_dropping_a_dwg_or_a_dxf_opens_it(self):
        """Soltado en el lienzo se abre en su documento, también con un dibujo ya empezado, que queda guardado como estaba."""
        import shell_open as SO
        import vector_model as VM
        from tests.dwg_maker import Dwg
        d = Dwg(2018)
        d.line((0.0, 0.0), (100.0, 0.0), "Corte")
        before = self.v.path
        for name, data in (("suelto.dwg", d.data()), ("suelto.dxf", dxf_text(line(0, 0, 50, 0)))):
            p = self.write(name, data)
            self.assertEqual(SO.place_of(p), "vector")
            self.v._files_dropped([p], None, None)
            self.assertNotEqual(self.v.path, before)
            self.assertEqual(self.v.doc["name"], "suelto")
            self.assertTrue(VTE.technical_layers(self.v.doc))
            before = self.v.path
        n = len(VM.layers(self.v.doc))
        self.v._files_dropped([self.write("nota.txt", "hola")], None, None)      # lo que no abre, lo dice
        self.assertIn("nota.txt", self.v.st_msg.text())
        self.assertEqual((self.v.path, len(VM.layers(self.v.doc))), (before, n))

    def test_many_entities_open_in_reasonable_time(self):
        import time
        ents = "".join(line(i % 200, i // 200, i % 200 + 1, i // 200) for i in range(20000))
        t = time.perf_counter()
        self.assertTrue(VDU.open_dxf(self.v, self.write("mucho.dxf", dxf_text(ents))))
        dt = time.perf_counter() - t
        self.assertLess(dt, 60)
        self.assertEqual(VX.counts(VX.drawing_sketch(self.v.doc)[0])["line"], 20000)


if __name__ == "__main__":
    unittest.main()
