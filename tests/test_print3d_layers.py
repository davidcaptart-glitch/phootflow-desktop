"""Impresión 3D · capas de resina como imágenes, comparadas con la pieza, y guardar 3MF y STL."""
import aislar

aislar.activate(temp=True)

import io
import json
import os
import tempfile
import unittest
import zipfile

import cv2
import numpy as np

from print3d import plate as PL
from print3d import raster as R
from print3d import save as SV
from sculpt import mesh as M
from tests.test_print3d_check import bar, box, cup, together
from tests.test_print3d_plan import turned
from tests.test_sculpt_remesh import torus

PR = {"kind": "resin", "x_mm": 40.0, "y_mm": 24.0, "z_mm": 50.0, "px_x": 400, "px_y": 240, "layer_mm": 0.1, "mirror": False}
MAT = {"exposure_s": 2.5, "bottom_exposure_s": 30, "bottom_layers": 5}


def ring(at=(20, 12)):
    m = torus(48, 24, 7, 3)
    p = m["pos"] @ turned().T
    return p - p.min(axis=0) + (at[0] - 9, at[1] - 9, 0), m["tri"]


class Files(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name

    def at(self, name):
        return os.path.join(self.dir, name)


class TestCapas(Files):
    def test_punto_a_punto(self):
        """Contra la cuenta más tonta: cada punto, dentro o fuera por los lados del corte."""
        st = R.Stack(ring(), PR)
        for k in (0, 40, 90, st.count - 1):
            g = st.segments(k)
            y, x = np.mgrid[0:240, 0:400]
            x, y = (x + 0.5) * 0.1, (y + 0.5) * 0.1
            n = np.zeros(x.shape, int)
            for (x1, y1), (x2, y2) in g:
                hit = (np.minimum(y1, y2) <= y) & (y < np.maximum(y1, y2))
                n += hit & (x1 + (y - y1) * (x2 - x1) / ((y2 - y1) or 1) <= x)
            self.assertTrue(np.array_equal(st.image(k)[::-1] > 0, n % 2 == 1), k)

    def test_exacto_con_un_taco(self):
        st = R.Stack(box((3, 5, 0), (13, 11, 10)), PR)
        self.assertEqual(st.count, 100)
        want = np.zeros((240, 400), np.uint8)
        want[240 - 110:240 - 50, 30:130] = 255                    # el fondo de la cama, arriba
        for k in (0, 57, 99):
            self.assertTrue(np.array_equal(st.image(k), want))
            self.assertAlmostEqual(st.area(k), 60)
        self.assertTrue(np.array_equal(R.Stack(box((3, 5, 0), (13, 11, 10)), {**PR, "mirror": True}).image(0), want[:, ::-1]))

    def test_un_punto_de_la_malla_justo_en_el_plano(self):
        """Vértices a media altura de una capa, también con el redondeo en contra: la capa no pierde ningún lado."""
        for h in (4.05, 4.05 * (1 + 1e-15), 4.05 * (1 - 1e-15)):
            p, t = together(box((3, 3, 0), (13, 13, 8)))
            mid = np.array([[8, 3, h], [13, 8, h], [8, 13, h], [3, 8, h]])
            p, t = np.vstack([p, mid]), t.copy()
            faces = []
            for f in t:                                   # cada lado de cuatro esquinas, en abanico desde su centro
                faces.append(f)
            side = {0: (0, 1, 5, 4), 1: (4, 5, 7, 6), 2: (6, 7, 3, 2), 3: (2, 3, 1, 0)}
            faces = [f for f in faces if len(set(p[f][:, 2])) == 1]
            for k, (a, b, c, d) in side.items():
                m = 8 + k
                faces += [[a, d, m], [d, c, m], [c, b, m], [b, a, m]]
            t = np.array(faces)
            if M.volume(p, t) < 700:                      # las caras de los lados miraban al revés que las tapas
                t = np.array([f if len(set(p[f][:, 2])) == 1 else f[::-1] for f in t])
            self.assertTrue(M.closed(t))
            self.assertAlmostEqual(M.volume(p, t), 800)
            st = R.Stack((p, t), PR)
            for k in (39, 40, 41):
                self.assertEqual(int((st.image(k) > 0).sum()), 10_000)

    def test_cuerpos_metidos_uno_en_otro_y_huecos(self):
        a, b = box((3, 3, 0), (13, 13, 5)), box((8, 8, 0), (18, 18, 5))
        self.assertEqual(int((R.Stack([a, b], PR).image(10) > 0).sum()), 17_500)
        st = R.Stack(together(a, box((5, 5, 1), (11, 11, 4), True)), PR)
        self.assertEqual([int((st.image(k) > 0).sum()) for k in (5, 20, 45)], [10_000, 6_400, 10_000])

    def test_bordes_suaves(self):
        m = box((3.025, 5, 0), (13, 11, 1))
        img = R.Stack(m, PR, aa=4).image(3)
        self.assertEqual(sorted(np.unique(img)), [0, 191, 255])
        self.assertAlmostEqual(img.sum() / 255 * 0.01, 59.85, delta=0.02)

    def test_lo_que_no_se_puede(self):
        m = box((3, 5, 0), (13, 11, 10))
        for bad, pr in (((m[0], m[1][1:]), PR), (m, {**PR, "px_x": None}), ((m[0] + (30, 0, 0), m[1]), PR), ((m[0] - (0, 0, 1), m[1]), PR)):
            with self.assertRaises(ValueError):
                R.Stack(bad, pr)
        self.assertEqual(len(R.missing({})), 6)

    def test_mirar_con_las_capas_de_verdad(self):
        p, t = cup()
        r = R.look((p + (2, 2, 0), t), PR, 0.2)
        self.assertEqual((r["islands"], r["trapped"], len(r["cups"])), ([], [], 1))
        self.assertAlmostEqual(r["cups"][0]["mm2"], 256, delta=3)
        hung = [box((2, 2, 0), (22, 6, 20)), box((2, 6, 16), (22, 22, 20)), box((14, 16, 8), (20, 20, 17))]
        r = R.look(hung, PR, 0.2)
        self.assertEqual(len(r["islands"]), 1)
        self.assertAlmostEqual(r["islands"][0]["at"][2], 8, delta=0.06)
        self.assertAlmostEqual(r["islands"][0]["mm2"], 24, delta=0.5)


class TestArchivoDeCapas(Files):
    def test_lo_escrito_contra_la_pieza(self):
        m = ring()
        for aa in (1, 2):
            f = self.at(f"a{aa}.zip")
            w = R.write(f, R.Stack(m, PR, aa=aa), MAT)
            c = R.compare(f, m, samples=4000)
            self.assertTrue(c["ok"], c)
            self.assertLess(abs(c["off"]), 2e-3)
            self.assertAlmostEqual(w["lit_mm3"], c["volume"][1])
            self.assertEqual(w["notes"], [])
        with zipfile.ZipFile(f) as z:
            d = json.loads(z.read("capas.json"))
            self.assertEqual(len(z.namelist()), d["layers"] + 1)
        self.assertEqual((d["exposure_s"], d["bottom_layers"], d["mirror"]), (2.5, 5, False))

    def test_en_espejo_tambien_cuadra(self):
        m = bar([[2, 0], [12, 0], [2, 6]], 9)
        R.write(self.at("a.zip"), R.Stack(m, {**PR, "mirror": True}), MAT)
        self.assertTrue(R.compare(self.at("a.zip"), m, samples=3000)["ok"])

    def test_se_nota_si_falta_o_sobra_algo(self):
        m = ring()
        R.write(self.at("a.zip"), R.Stack(m, PR))
        with zipfile.ZipFile(self.at("a.zip")) as z:
            names = {n: z.read(n) for n in z.namelist()}
        n = "00060.png"
        img = cv2.imdecode(np.frombuffer(names[n], np.uint8), 0)
        other = R.compare(self.at("a.zip"), (m[0] + (0.5, 0, 0), m[1]), samples=4000)
        self.assertFalse(other["ok"])
        self.assertGreater(min(other["missing"]["share"], other["extra"]["share"]), 0.05)
        names[n] = cv2.imencode(".png", np.zeros_like(img))[1].tobytes()
        with zipfile.ZipFile(self.at("b.zip"), "w") as z:
            for k, b in names.items():
                z.writestr(k, b)
        self.assertEqual(R.compare(self.at("b.zip"), m, samples=500)["worst_layer"]["k"], 59)

    def test_un_detalle_mas_fino_que_un_punto_se_pierde_y_se_dice(self):
        m = together(box((3, 3, 0), (13, 13, 5)), box((15.06, 3, 0), (15.09, 13, 5)))
        R.write(self.at("a.zip"), R.Stack(m, PR))
        c = R.compare(self.at("a.zip"), m, samples=4000)
        self.assertFalse(c["ok"])
        self.assertTrue(all(x[0] > 15 for x in c["missing"]["at"]))
        self.assertEqual(c["extra"]["share"], 0)

    def test_sin_datos_no_se_inventan_y_no_se_pisa(self):
        st = R.Stack(box((3, 5, 0), (13, 11, 0.5)), {**PR, "mirror": None})
        w = R.write(self.at("a.zip"), st)
        self.assertEqual(len(w["notes"]), 2)
        with zipfile.ZipFile(self.at("a.zip")) as z:
            self.assertIsNone(json.loads(z.read("capas.json"))["exposure_s"])
        with self.assertRaises(ValueError):
            R.write(self.at("a.zip"), st)

    def test_cancelar_no_deja_nada(self):
        from sculpt import progress as SP

        def stop(v, *_a):
            if v > 0.3:
                raise SP.Cancelled()
        with self.assertRaises(SP.Cancelled), SP.watching(stop):
            R.write(self.at("a.zip"), R.Stack(ring(), PR))
        self.assertEqual(os.listdir(self.dir), [])


class TestGuardar(Files):
    def setUp(self):
        super().setUp()
        self.pieces = [{"id": "a", "name": "Taza <1> & «ñ»", "pos": cup()[0], "tri": cup()[1], "size": [20, 20, 15], "qty": 3},
                       {"id": "b", "name": "Cuña", "pos": bar([[0, 0], [30, 0], [0, 8]], 10)[0], "tri": bar([[0, 0], [30, 0], [0, 8]], 10)[1], "size": [30, 10, 8]}]
        r = PL.arrange(self.pieces, {"x_mm": 80, "y_mm": 60, "z_mm": 50, "margin_mm": 2}, 3)
        self.assertEqual(len(r["trays"]), 1)
        self.tray = r["trays"][0]
        self.items = SV.placed(self.pieces, self.tray)

    def test_cada_copia_en_su_caja(self):
        got = sorted((np.round([*p.min(axis=0), *p.max(axis=0)], 6).tolist()) for p, _t in SV.meshes(self.items))
        want = []
        for o in self.tray["items"]:
            s = next(x["size"] for x in self.pieces if x["id"] == o["id"])
            w, d = (s[1], s[0]) if o["turned"] else s[:2]
            want.append(np.round([o["x"], o["y"], 0, o["x"] + w, o["y"] + d, s[2]], 6).tolist())
        self.assertEqual(got, sorted(want))
        for p, t in SV.meshes([{**self.items[1], "spots": [PL.pose({"x": 5, "y": 5, "turned": True}, np.ptp(self.items[1]["pos"], axis=0))]}]):
            self.assertAlmostEqual(M.volume(p, t), 1200)

    def test_3mf_y_stl(self):
        vol = 3 * M.volume(*cup()) + 1200
        for e in (".3mf", ".stl"):
            r = SV.save(self.at("bandeja" + e), self.items, "Mi bandeja")
            self.assertAlmostEqual(r["volume"], vol)
            self.assertEqual((r["objects"], r["copies"]), (2, 4))
        self.assertEqual(sorted(os.listdir(self.dir)), ["bandeja.3mf", "bandeja.stl"])
        with zipfile.ZipFile(self.at("bandeja.3mf")) as z:
            x = z.read("3D/3dmodel.model").decode("utf-8")
            self.assertEqual({"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"}, set(z.namelist()))
        from xml.etree import ElementTree as ET
        root = ET.parse(io.StringIO(x)).getroot()
        q = "{" + SV.FE.NS + "}"
        self.assertEqual(root.get("unit"), "millimeter")
        self.assertEqual([o.get("name") for o in root.iter(q + "object")], ["Taza <1> & «ñ»", "Cuña"])
        self.assertEqual(len(list(root.iter(q + "item"))), 4)

    def test_lo_que_no_vale(self):
        with self.assertRaises(SV.SaveError):
            SV.save(self.at("a.obj"), self.items)
        with self.assertRaises(SV.SaveError):
            SV.save(self.at("a.stl"), [{"name": "x", "pos": cup()[0], "tri": cup()[1][1:]}])
        SV.save(self.at("a.stl"), self.items)
        with self.assertRaises(SV.SaveError):
            SV.save(self.at("a.stl"), self.items)
        SV.save(self.at("a.stl"), self.items, overwrite=True)

    def test_si_no_se_lee_igual_no_queda_nada(self):
        was = SV._back
        self.addCleanup(setattr, SV, "_back", was)
        SV._back = lambda path, fmt: {**was(path, fmt), "volume": 1.0}
        with self.assertRaises(SV.SaveError):
            SV.save(self.at("a.3mf"), self.items)
        self.assertEqual(os.listdir(self.dir), [])


if __name__ == "__main__":
    unittest.main()
