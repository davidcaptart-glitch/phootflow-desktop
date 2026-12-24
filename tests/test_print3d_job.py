"""Impresión 3D · el trabajo: piezas que no cambian, postura, vaciado, bandejas y dibujos."""
import aislar

aislar.activate(temp=True)

import json
import os
import tempfile
import unittest

import numpy as np

from print3d import clash as CL
from print3d import hollow as H
from print3d import job as J
from print3d import picture as PI
from print3d import plate as PL
from sculpt import mesh as M
from tests.test_print3d_check import bar, box

PR = {"kind": "resin", "x_mm": 60, "y_mm": 40, "z_mm": 80, "layer_mm": 0.05, "lift_s": 6}
MAT = {"kind": "resin", "density": 1.1, "price": 35, "per": "l", "exposure_s": 2, "bottom_exposure_s": 20, "bottom_layers": 4}
TILT = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name
        self.doc = J.new("Hoy")


class TestTrabajo(Base):
    def test_la_original_no_cambia(self):
        x = J.add(self.cfg, self.doc, "Bloque", *box((0, 0, 0), (30, 20, 10)))
        src = J.stored(self.cfg, self.doc, x["src"])[0].copy()
        J.set_turn(self.cfg, self.doc, x, TILT, "A mano")
        self.assertEqual(np.round(x["size"], 6).tolist(), [30, 10, 20])
        J.set_spin(self.cfg, self.doc, x, 90)
        self.assertEqual(np.round(x["size"], 6).tolist(), [10, 30, 20])
        self.assertAlmostEqual(x["mm3"], 6000)
        self.assertTrue(np.array_equal(J.stored(self.cfg, self.doc, x["src"])[0], src))
        self.assertAlmostEqual(J.mesh(self.cfg, self.doc, x)[0][:, 2].min(), 0)

    def test_vaciar_girar_y_quitar(self):
        x = J.add(self.cfg, self.doc, "Bloque", *box((0, 0, 0), (30, 20, 20)))
        got = H.make(*J.base(self.cfg, self.doc, x), {"wall_mm": 2, "hole_mm": 3})
        J.set_hollow(self.cfg, self.doc, x, {"wall_mm": 2, "hole_mm": 3}, got)
        self.assertLess(x["mm3"], 6000)
        was = J.signature(x)
        self.assertTrue(J.set_turn(self.cfg, self.doc, x, TILT, "Más rápida"))
        self.assertIsNone(x["hollow"])
        self.assertAlmostEqual(x["mm3"], 12000)
        self.assertNotEqual(J.signature(x), was)

    def test_con_resina_atrapada_no(self):
        x = J.add(self.cfg, self.doc, "Bloque", *box((0, 0, 0), (30, 20, 20)))
        got = H.make(*J.base(self.cfg, self.doc, x), {"wall_mm": 2, "holes": []})
        self.assertFalse(got["ok"])
        with self.assertRaises(ValueError):
            J.set_hollow(self.cfg, self.doc, x, {}, got)
        self.assertIsNone(x["hollow"])

    def test_dejar_macizo_un_hueco(self):
        from tests.test_print3d_check import together
        m = together(box((0, 0, 0), (20, 20, 20)), box((30, 0, 0), (50, 20, 20)))
        a = H.make(*m, {"wall_mm": 2, "holes": []})
        self.assertEqual(len(a["trapped"]), 2)
        b = H.make(*m, {"wall_mm": 2, "hole_mm": 3, "solid": [a["trapped"][0]["at"]]})
        self.assertTrue(b["ok"])
        self.assertEqual((b["rooms"], len(b["holes"])), (1, 2))
        self.assertAlmostEqual(b["saved"], a["saved"] / 2, delta=60)

    def test_guardar_abrir_y_duplicar(self):
        x = J.add(self.cfg, self.doc, "Bloque", *box((0, 0, 0), (30, 20, 10)), qty=3, no_hollow="Lo pide Joyería")
        J.place(self.doc, PR)
        J.STORE.save(self.cfg, self.doc)
        d = J.STORE.load(self.cfg, self.doc["id"])
        self.assertEqual({k: d[k] for k in ("pieces", "trays", "gap_mm")}, {k: self.doc[k] for k in ("pieces", "trays", "gap_mm")})
        e = J.STORE.duplicate(self.cfg, d)
        self.assertEqual(len(J.mesh(self.cfg, e, e["pieces"][0])[1]), 12)
        self.assertEqual(e["pieces"][0]["no_hollow"], x["no_hollow"])

    def test_un_archivo_raro_no_rompe(self):
        d = J.normalize({"pieces": [3, {"src": "x", "qty": "mil", "turn": [[1, 0], [0, 1]], "spin": "a", "hollow": 4, "fill": []}, {}], "trays": [7, [{"id": "nada", "copy": 0}, None]], "gap_mm": -4})
        self.assertEqual((len(d["pieces"]), d["pieces"][0]["qty"], d["pieces"][0]["turn"], d["trays"], d["gap_mm"]), (1, 1, None, [], J.GAP))


class TestBandejas(Base):
    def setUp(self):
        super().setUp()
        self.a = J.add(self.cfg, self.doc, "A", *box((0, 0, 0), (25, 15, 10)), qty=2)
        self.b = J.add(self.cfg, self.doc, "B", *box((0, 0, 0), (10, 10, 30)))

    def test_no_mover_se_queda(self):
        J.place(self.doc, PR)
        o = self.doc["trays"][0][0]
        o.update(x=33.0, y=22.0, turned=False, locked=True)
        J.place(self.doc, PR)
        same = [q for tr in self.doc["trays"] for q in tr if (q["id"], q["copy"]) == (o["id"], o["copy"])][0]
        self.assertEqual((same["x"], same["y"], same["locked"]), (33.0, 22.0, True))
        self.assertEqual(sum(q["locked"] for tr in self.doc["trays"] for q in tr), 1)

    def test_lo_nuevo_no_mueve_lo_puesto(self):
        J.place(self.doc, PR)
        self.doc["trays"][0][0]["x"] += 0.5
        was = [dict(o) for o in self.doc["trays"][0]]
        J.set_qty(self.doc, self.b, 9)
        self.assertEqual(len(J.unplaced(self.doc)), 8)
        got = J.put_new(self.doc, PR)
        self.assertEqual((J.unplaced(self.doc), got["left"]), ([], []))
        for o in was:
            self.assertIn(o, self.doc["trays"][0])
        J.set_qty(self.doc, self.b, 1)
        self.assertEqual(sum(map(len, self.doc["trays"])), 3)

    def test_cuentas(self):
        J.place(self.doc, PR)
        r = J.totals(self.doc, 0, PR, MAT)
        self.assertAlmostEqual(r["cm3"], 10.5)
        self.assertAlmostEqual(r["total"], 10.5 / 1000 * 35)
        self.assertEqual((r["layers"], r["tallest"]), (600, self.b["id"]))
        fil = {**PR, "kind": "filament"}
        self.assertTrue(J.totals(self.doc, 0, fil, MAT, {})["waiting"])
        self.assertAlmostEqual(J.totals(self.doc, 0, fil, {}, {self.a["id"]: 1000, self.b["id"]: 500})["cm3"], 2.5)

    def test_lo_grave_no_deja_guardar(self):
        J.place(self.doc, PR)
        self.assertEqual(J.blocked(self.doc, 0, lambda x: {"issues": [{"level": "stop" if x is self.b else "risk", "text": "Hueco"}]}), [(self.b["id"], "Hueco")])

    def test_girar_y_subir_una_copia(self):
        J.place(self.doc, PR)
        o = next(o for o in self.doc["trays"][0] if o["id"] == self.b["id"])
        o.update(x=20.0, y=20.0)
        p = J.mesh(self.cfg, self.doc, self.b)[0]
        J.pose_copy(self.b, o, p, TILT)
        self.assertEqual(np.round(PL.extent(o, self.b["size"]), 6).tolist(), [10, 30, 10])
        self.assertAlmostEqual(o["y"] + 15, 25)                    # gira sobre su centro
        J.pose_copy(self.b, o, z=7.5)
        self.assertAlmostEqual(J.height(self.doc, 0), 17.5)
        self.assertEqual(J.totals(self.doc, 0, PR, MAT)["layers"], 350)
        d = J.normalize(json.loads(json.dumps(self.doc)))
        self.assertEqual(d["trays"], self.doc["trays"])
        J.pose_copy(self.b, o, z=0)
        J.pose_copy(self.b, o, p, np.eye(3))
        self.assertEqual(set(o), {"id", "copy", "x", "y", "turned", "locked"})
        J.pose_copy(self.b, o, p, TILT, 5)
        J.set_spin(self.cfg, self.doc, self.b, 30)                 # otra postura de la pieza: la copia vuelve a la cama
        J.tidy(self.doc)
        self.assertNotIn("rot", o)
        self.assertNotIn("z", o)

    def test_lo_que_se_pisa_no_se_manda_a_imprimir(self):
        J.place(self.doc, PR)
        solid = {x["id"]: CL.Solid(*J.mesh(self.cfg, self.doc, x)) for x in self.doc["pieces"]}
        ok = lambda: J.stops(self.doc, 0, PR, lambda x: None, J.found(self.doc, 0, lambda x: solid[x["id"]]))  # noqa: E731
        self.assertEqual(ok(), [])
        a, b = self.doc["trays"][0][:2]
        b.update(x=a["x"] + 2, y=a["y"] + 2)
        self.assertEqual(len(ok()), 1)
        self.assertIn("se atraviesan: sepáralas", ok()[0])
        J.STORE.save(self.cfg, self.doc)
        self.assertEqual(J.STORE.load(self.cfg, self.doc["id"])["trays"], self.doc["trays"])

    def test_enganchadas_a_proposito(self):
        from tests.test_print3d_clash import STAND, ring
        doc = J.new("Cadena")
        x = J.add(self.cfg, doc, "Aro", *ring(), qty=2)
        s = CL.Solid(*J.mesh(self.cfg, doc, x))
        J.place(doc, {**PR, "x_mm": 120})
        a, b = doc["trays"][0]
        J.pose_copy(x, b, s.p, STAND)
        a["z"], a["base"] = 10.0, J.stand(x)
        b.update(x=a["x"] + 11, y=a["y"] + 10)
        doc["gap_mm"] = 2.0
        got = J.found(doc, 0, lambda x: s)
        self.assertEqual((got["clash"], len(got["stuck"])), ([], 1))
        self.assertIn("no hemos encontrado", J.stops(doc, 0, PR, lambda x: None, got)[0])
        doc["meant"] = [got["stuck"][0]["key"]]
        self.assertTrue(J.found(doc, 0, lambda x: s)["stuck"][0]["meant"])
        b["x"] += 1
        self.assertFalse(J.found(doc, 0, lambda x: s)["stuck"][0]["meant"])

    def test_colocar_solas_de_las_dos_formas(self):
        J.set_qty(self.doc, self.a, 14)
        J.place(self.doc, PR)
        self.doc["trays"][0][0]["locked"] = True
        fixed, was = dict(self.doc["trays"][0][0]), json.dumps(self.doc)
        solid = {x["id"]: CL.Solid(*J.mesh(self.cfg, self.doc, x)) for x in self.doc["pieces"]}
        look = lambda x: solid[x["id"]]  # noqa: E731
        got = J.compare(self.doc, PR, MAT, look)
        self.assertEqual(json.dumps(self.doc), was)
        self.assertEqual((got["flat"]["count"], got["high"]["count"]), (15, 15))
        self.assertLess(got["high"]["trays"], got["flat"]["trays"])
        self.assertTrue(got["say"]["gain"] and got["say"]["cost"])
        J.use(self.doc, got["high"])
        self.assertIn(fixed, self.doc["trays"][0])
        self.assertEqual(J.stops(self.doc, 0, PR, lambda x: None, J.found(self.doc, 0, look)), [])
        self.assertEqual(J.normalize(json.loads(json.dumps(self.doc)))["trays"], self.doc["trays"])
        json.dumps(got["say"])

    def test_meter_en_un_hueco_y_torres(self):
        from tests.test_print3d_check import cup
        big = J.add(self.cfg, self.doc, "Vaso", *cup())
        self.doc["pieces"] = [big, self.a]
        p, t = box((0, 0, 0), (9, 9, 9))
        self.doc["pieces"].append(J.make(self.cfg, self.doc, "Dado", p, t))
        self.doc["gap_mm"] = 1.0
        J.place(self.doc, {**PR, "x_mm": 120})
        solid = {x["id"]: CL.Solid(*J.mesh(self.cfg, self.doc, x)) for x in self.doc["pieces"]}
        look = lambda x: solid[x["id"]]  # noqa: E731
        got = J.hollows(self.doc, 0, {**PR, "x_mm": 120}, look)
        self.assertEqual([(h["host"], len(h["items"])) for h in got], [((big["id"], 0), 1)])
        J.put_in(self.doc, 0, got[0]["items"])
        self.assertAlmostEqual(got[0]["up"], 3, delta=0.02)
        r = J.found(self.doc, 0, look)
        self.assertEqual((r["clash"], r["close"], r["stuck"]), ([], [], []))
        up = J.tower_step(self.a, 0.2, look)
        J.stack(self.doc, PR, {self.a["id"]: (2, up)})
        self.assertAlmostEqual(max(o.get("z", 0) for o in self.doc["trays"][0] if o["id"] == self.a["id"]), 10.2, delta=0.03)
        self.assertEqual(J.found(self.doc, 0, look)["close"], [])       # en la torre vale su separación

    def test_salida(self):
        J.place(self.doc, PR)
        items = J.output(self.cfg, self.doc, 0)
        self.assertEqual({i["name"]: len(i["spots"]) for i in items}, {"A": 2, "B": 1})


class TestDibujo(unittest.TestCase):
    def test_de_frente(self):
        i = PI.draw(*box((0, 0, 0), (20, 20, 20)), 100, 100, yaw=0, pitch=0)
        on = i[..., 3] > 128
        self.assertAlmostEqual(on.sum() / 86 ** 2, 1, delta=0.03)
        self.assertLess(np.ptp(i[on][:, 0].astype(int)), 10)

    def test_corte(self):
        from tests.test_print3d_check import together
        m = together(box((0, 0, 0), (20, 20, 20)), box((5, 5, 5), (15, 15, 15), True))
        i = PI.draw(*m, 200, 200, cut=True, color="#FF0000")
        red = (i[..., 0] > 250) & (i[..., 1] < 5)
        self.assertAlmostEqual(red.sum() / (172 ** 2 * 0.75), 1, delta=0.02)
        self.assertGreater(i[100, 100, 1], 40)                     # detrás se ve el fondo del hueco
        self.assertEqual(i[2, 2, 3], 0)

    def test_arriba_es_arriba(self):
        p, t = bar([[0, 0], [30, 0], [0, 20]], 10)                 # cuña en x-z, más alta a la izquierda
        i = PI.draw(p, t, 120, 100, cut=True)[..., 3] > 128
        self.assertTrue(i[:50, :60].sum() > 5 * i[:50, 60:].sum())


if __name__ == "__main__":
    unittest.main()
