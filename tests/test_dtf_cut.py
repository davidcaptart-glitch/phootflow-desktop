"""DTF PRODUCTION · Corte: contorno desde el alfa en mm, trazos y huecos finos, la plancha y los archivos SVG, DXF y
PDF leídos de vuelta. Sin fotos reales ni red."""
import os
import re
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_dtf as T  # noqa: E402

import dtf.cut as DC  # noqa: E402
import dtf.model as DM  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import production as PR  # noqa: E402


def box_of(paths):
    a = np.concatenate([np.asarray(p, float) for p in paths])
    return [*a.min(0), *a.max(0)]


def plate(w=400, h=300):
    """40 × 30 mm a 10 px/mm: un bloque de 30 × 20 mm con un hueco de 10 × 8 mm."""
    a = np.zeros((h, w), np.uint8)
    a[50:250, 50:350] = 255
    a[110:190, 150:250] = 0
    return a


class TestOutline(unittest.TestCase):
    def test_medida_y_distancia(self):
        for off in (0.0, 1.0, 3.0):
            paths, k = DC.outline(plate(), (40, 30), {"offset_mm": off})
            self.assertEqual((len(paths), k), (1, 20.0))
            for got, want in zip(box_of(paths), (5 - off, 5 - off, 35 + off, 25 + off)):
                self.assertAlmostEqual(got, want, delta=0.11)
        x0, y0, x1, y1 = box_of(DC.outline(plate(), (40, 30), {"mode": "box", "offset_mm": 2})[0])
        self.assertTrue(np.allclose((x0, y0, x1, y1), (3, 3, 37, 27), atol=0.06))

    def test_el_tamano_manda_no_los_pixeles(self):
        small = cv2.resize(plate(), (100, 75), interpolation=cv2.INTER_AREA)
        a, b = (box_of(DC.outline(x, (40, 30), {"offset_mm": 2})[0]) for x in (plate(), small))
        self.assertTrue(np.allclose(a, b, atol=0.3))
        big = DC.outline(plate(), (400, 300), {"offset_mm": 2})
        self.assertAlmostEqual(box_of(big[0])[0], 48, delta=0.6)     # cada píxel de ese archivo mide 1 mm
        self.assertEqual(big[1], 10.0)                          # el diseño grande baja la resolución de trabajo

    def test_huecos_y_simplificar(self):
        self.assertEqual(len(DC.outline(plate(), (40, 30), {"holes": True, "offset_mm": 1})[0]), 2)
        yy, xx = np.mgrid[0:400, 0:400]
        disc = ((np.hypot(xx - 200, yy - 200) < 150) * 255).astype(np.uint8)
        fine = DC.outline(disc, (40, 40), {"simplify_mm": 0.0, "offset_mm": 2})[0][0]
        soft = DC.outline(disc, (40, 40), {"simplify_mm": 0.3, "offset_mm": 2})[0][0]
        self.assertLess(len(soft), len(fine) / 2)
        r = np.hypot(*(np.asarray(soft) - 20).T)
        self.assertLess(abs(r - 17).max(), 0.35)                 # 15 mm de radio + 2, a menos de lo pedido

    def test_finos(self):
        a = np.zeros((300, 400), np.uint8)
        a[50:250, 50:200] = 255
        a[140:145, 200:350] = 255                               # saliente de 0,5 mm
        a[100:104, 50:150] = 0                                  # entrada de 0,4 mm
        c = DC.measure(a, (40, 30), {"offset_mm": 0})
        kinds = {m["kind"]: m for m in c.marks}
        self.assertEqual(set(kinds), {"line", "gap"})
        self.assertAlmostEqual(kinds["line"]["width_mm"], 0.5, delta=0.12)
        self.assertAlmostEqual(kinds["gap"]["width_mm"], 0.4, delta=0.12)
        self.assertTrue(20 <= kinds["line"]["x"] <= 35 and abs(kinds["line"]["y"] - 14.25) < 0.3, kinds["line"])
        iss = DC.issues({"id": "d", "name": "x"}, c)
        self.assertEqual({i["code"] for i in iss}, {"cut_thin", "cut_gap"})
        self.assertTrue(all(i["where"] == "x" and i["why"] and i["fix"] and i["at"] for i in iss))
        self.assertEqual(DC.measure(a, (40, 30), {"offset_mm": 2}).marks, [])   # con distancia se arreglan
        self.assertEqual(DC.measure(plate(), (40, 30), {"offset_mm": 0}).marks, [])   # las esquinas vivas no cuentan
        lim = {"dtf": {"cut_min_line_mm": 0.3, "cut_min_gap_mm": 0.3}}                # y manda el límite del taller
        self.assertEqual(DC.measure(a, (40, 30), {"offset_mm": 0}, lim).marks, [])

    def test_piezas_y_vacio(self):
        a = np.zeros((300, 400), np.uint8)
        a[20:200, 20:200] = a[250:280, 350:380] = 255
        c = DC.measure(a, (40, 30), {"offset_mm": 1, "holes": True})
        self.assertEqual((c.pieces, c.small), (2, 1))
        self.assertIn("cut_pieces", {i["code"] for i in DC.issues({}, c)})
        e = DC.measure(np.zeros((30, 40), np.uint8), (40, 30), {})
        self.assertEqual([i["code"] for i in DC.issues({}, e)], ["cut_empty"])

    def test_ajustes(self):
        self.assertEqual(DC.clean({"offset_mm": 999, "mode": "x", "on": 1, "raro": 2}, True), {"on": True, "offset_mm": 50.0})
        prof = {"dtf": {"cut_offset_mm": 3}, "cut": {"required": True}}
        job = DM.new_job()
        job["designs"].append({"id": "d", "asset": "a"})
        self.assertFalse(DM.cut_settings(job, None)["on"])
        self.assertEqual((DM.cut_settings(job, None, prof)["on"], DM.cut_settings(job, None, prof)["offset_mm"]),
                         (True, 3.0))
        DM.set_cut(job, "d", on=False)
        DM.set_cut(job, None, offset_mm=1)
        s = DM.cut_settings(job, job["designs"][0], prof)
        self.assertEqual((s["on"], s["offset_mm"]), (False, 1.0))
        self.assertEqual(DM.normalize(job)["cut"], {"offset_mm": 1.0})


class TestSheetCut(T.Tmp):
    def job(self, **item):
        doc = DM.new_job()
        doc["designs"].append(DM._design({"id": "d", "asset": "a", "name": "logo", "size_mm": [40, 30], "qty": 2,
                                          **{k: item.pop(k) for k in ("mirror", "rotation") if k in item}}))
        s = DM.add_sheet(doc, width_mm=200, margin_mm=5, gap_mm=3)
        s["items"].append(dict({"id": "i1", "design": "d", "x": 10, "y": 20, "rot": 0, "locked": False}, **item))
        return doc, s

    def test_colocar_como_se_ve(self):
        """La cuenta del corte es la misma que girar y reflejar la imagen."""
        a = np.zeros((300, 400), np.uint8)
        a[20:120, 30:90] = 255                                  # descentrado: no hay simetría que lo disimule
        c = DC.measure(a, (40, 30), {"offset_mm": 0})
        for mirror in (False, True):
            for rot in (0, 90, 180, 270):
                doc, s = self.job(mirror=mirror, rot=rot)
                got = box_of(DC.sheet_paths(doc, s, {"d": c})[0][1])
                img = np.rot90(a[:, ::-1] if mirror else a, -rot // 90)
                ys, xs = np.nonzero(img)
                want = (10 + xs.min() / 10, 20 + ys.min() / 10, 10 + (xs.max() + 1) / 10, 20 + (ys.max() + 1) / 10)
                self.assertTrue(np.allclose(got, want, atol=0.11), (mirror, rot, got, want))
        doc, s = self.job()
        x0, _, x1, _ = box_of(DC.sheet_paths(doc, s, {"d": c}, mirror=True)[0][1])
        self.assertTrue(np.allclose((x0, x1), (200 - 19, 200 - 13), atol=0.11))

    def test_cortes_que_se_pisan_o_se_salen(self):
        c = DC.measure(plate(), (40, 30), {"offset_mm": 6})    # 1 mm fuera de la caja del diseño por cada lado
        doc, s = self.job()
        s["items"].append({"id": "i2", "design": "d", "x": 51, "y": 20, "rot": 0, "locked": False})
        iss = DC.sheet_issues(doc, s, DC.sheet_paths(doc, s, {"d": c}))
        self.assertEqual([i["code"] for i in iss], ["cut_cross"])
        self.assertEqual(iss[0]["items"], ["i1", "i2"])
        s["items"][1]["x"] = 52.5
        self.assertEqual(DC.sheet_issues(doc, s, DC.sheet_paths(doc, s, {"d": c})), [])
        s["items"][0]["x"] = 0
        self.assertEqual([i["code"] for i in DC.sheet_issues(doc, s, DC.sheet_paths(doc, s, {"d": c}))], ["cut_outside"])

    def test_archivos_a_su_medida(self):
        c = DC.measure(plate(), (40, 30), {"offset_mm": 2})
        doc, s = self.job()
        placed = DC.sheet_paths(doc, s, {"d": c})
        want = box_of(placed[0][1])
        prof = {"name": "Taller", "cut": {"spot": "Kiss"}}
        out = {k: DC.write(placed, 200, 120, os.path.join(self.dir, "c." + k), prof, "Pedido ñ") for k in DC.FORMATS}
        data = {}
        for k, p in out.items():
            with open(p, "rb") as f:
                data[k] = f.read()
        svg = data["svg"].decode("utf-8")
        self.assertIn('width="200.000mm" height="120.000mm" viewBox="0 0 200.000 120.000"', svg)
        self.assertIn('id="Kiss"', svg)
        pts = [tuple(map(float, m)) for m in re.findall(r"(-?[\d.]+),(-?[\d.]+)", svg)]
        self.assertTrue(np.allclose(box_of([pts]), want, atol=0.002))
        from sketch2d import dxf as SD
        sk, rep = SD.read(out["dxf"])
        self.assertIsNotNone(sk, rep)
        raw = data["dxf"].decode("ascii").splitlines()
        self.assertEqual(raw[raw.index("$INSUNITS") + 2], "4")                 # mm
        ent = raw[raw.index("ENTITIES"):]
        xy = [(float(ent[i + 4]), 120 - float(ent[i + 6])) for i, t in enumerate(ent) if t == "VERTEX"]
        self.assertTrue(np.allclose(box_of([xy]), want, atol=0.002))
        info = PR.inspect_pdf(out["pdf"])
        w, h = info["page_sizes_pt"][0]
        self.assertAlmostEqual(w / PR.PT_PER_MM, 200, places=2)
        self.assertAlmostEqual(h / PR.PT_PER_MM, 120, places=2)
        self.assertIn(b"/Separation /Kiss", data["pdf"])
        with self.assertRaises(ValueError):
            DC.write(placed, 200, 6000, os.path.join(self.dir, "largo.pdf"), prof)
        with self.assertRaises(ValueError):
            DC.write([], 200, 120, os.path.join(self.dir, "nada.svg"), prof)
        self.assertFalse([f for f in os.listdir(self.dir) if f.endswith(".part") or f in ("largo.pdf", "nada.svg")])


class TestCutView(T.ViewCase):
    def test_pagina(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        v.show_section("cut")
        self.assertIn("todavía no tiene diseños", v.cut.info.text())
        path = T.logo(os.path.join(self.dir, "l.png"))
        before = T.sha(path)
        v.add_paths([path])
        d = v.doc["designs"][0]
        d["steps"] = [T.DP.new_step("remove_bg", method="color")]
        v.show_section("cut")
        cp = v.cut
        self.assertIn("1 pieza(s)", cp.info.text())
        self.assertIn("no lleva corte", cp.info.text())
        self.assertIn("punto de partida", cp.source.text())
        cp.offset.setValue(4)
        self.assertEqual(v.doc["cut"], {"offset_mm": 4.0})
        v.undo()
        self.assertEqual((v.doc["cut"], cp.offset.value()), ({}, 2.0))
        v.sheets.refresh()
        v.sheets.auto(False)
        self.assertIsNone(cp.export_cut(os.path.join(self.dir, "c.svg")))        # nada lleva corte: se dice
        self.assertIn("Marca «Lleva corte»", self.said[-1])
        cp.on.setChecked(True)
        out = cp.export_cut(os.path.join(self.dir, "c.svg"))
        self.assertTrue(os.path.getsize(out) > 200)
        self.assertIn("1 de 1 copias con corte", cp.info.text())
        self.assertEqual(T.sha(path), before)


if __name__ == "__main__":
    unittest.main()
