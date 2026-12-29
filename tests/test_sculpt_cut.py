"""SCULPT: separar una zona, y unir o restar partes."""
import math
import unittest
from unittest import mock

import numpy as np

from sculpt import cut as CT
from sculpt import doc as D
from sculpt import exact as EX
from sculpt import mesh as M
from sculpt import shapes as SH
from tests.test_sculpt_view import Base


def figure(*parts):
    """Partes puestas en su sitio: (forma, tamaño, color, dónde, estirada)."""
    d, ids = D.Model(D.new_doc()), []
    for k, size, color, by, scale in parts:
        ids += d.add_models({"layers": [{"name": k, "color": color, "mesh": SH.shape(k, size, 6000), "tex": None}]})
        m = d.mesh(ids[-1])
        c = (m["pos"].min(axis=0) + m["pos"].max(axis=0)) / 2
        p = (m["pos"] - c) * scale + by
        d.set_mesh(ids[-1], {**m, "pos": p, "rest": p.copy()}, {"kind": "model"})
    return d, ids


def volume(m):
    return M.volume(m["pos"], m["tri"])


class Zona(unittest.TestCase):
    def good(self, m):
        self.assertTrue(M.closed(m["tri"]))
        self.assertGreater(volume(m), 0)
        self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)

    def test_dos_trozos_que_encajan(self):
        d, (a,) = figure(("sphere", 60, "#C8C8C8", 0, 1))
        m = d.mesh(a)
        whole = volume(m)
        for mask in (m["pos"][:, 1] > 10, abs(m["pos"][:, 1]) < 8, abs(m["pos"][:, 0]) > 15):       # un casquete, una faja y dos a la vez
            p, q = CT.split({**m, "mask": mask.astype(float)})
            self.good(p)
            self.good(q)
            self.assertAlmostEqual((volume(p) + volume(q)) / whole, 1, delta=1e-6)
            self.assertFalse(p["mask"].any() or q["mask"].any())
            self.assertLess(len(p["tri"]) + len(q["tri"]), 2.2 * len(m["tri"]))

    def test_con_grosor(self):
        d, (a,) = figure(("sphere", 60, "#C8C8C8", 0, 1))
        m = {**d.mesh(a)}
        m["mask"] = (m["pos"][:, 1] > 0).astype(float)
        s = CT.peel(m, 3.0)
        self.good(s)
        r = np.linalg.norm(s["pos"], axis=1)
        self.assertAlmostEqual(r.max(), 33, delta=0.2)
        self.assertGreater(r.min(), 29)

    def test_sin_mascara_o_entera_se_dice(self):
        d, (a,) = figure(("cube", 40, "#C8C8C8", 0, 1))
        for v in (0.0, 1.0):
            with self.assertRaises(ValueError):
                CT.split({**d.mesh(a), "mask": np.full(len(d.mesh(a)["pos"]), v)})

    def test_en_la_figura(self):
        d, (a, _b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cube", 10, "#FF0000", [0, 60, 0], 1))
        m = d.mesh(a)
        m["mask"][m["pos"][:, 1] > 10] = 1
        n = CT.apart(d, a)
        self.assertEqual([p["id"] for p in d.doc["parts"]][:2], [a, n])
        self.assertLess(d.mesh(a)["pos"][:, 1].max(), 11.5)
        self.assertGreater(d.mesh(n)["pos"][:, 1].min(), 8.5)
        was = d.mesh(a)["pos"]
        d.mesh(a)["mask"][d.mesh(a)["pos"][:, 1] < -10] = 1
        k = CT.apart(d, a, 2.0)
        self.assertIs(d.mesh(a)["pos"], was)
        self.assertEqual(D.get(d.doc, k)["name"], "sphere · encima")


class Dos(unittest.TestCase):
    def test_volumenes_y_piel(self):
        r, h = 10, math.sqrt(900 - 100)
        cap = math.pi * (30 - h) ** 2 * (90 - (30 - h)) / 3
        common = math.pi * r * r * 2 * h + 2 * cap
        ball = 4 / 3 * math.pi * 27000
        for op, want in (("add", ball + math.pi * r * r * 88 - common), ("cut", ball - common), ("common", common)):
            d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.5, 2.2, 0.5])))
            CT.combine(d, a, b, op, keep=op == "cut", exact=False)
            m = d.mesh(a)
            self.assertTrue(M.closed(m["tri"]), op)
            self.assertEqual(M.components(m["tri"], len(m["pos"]))[0], 1)
            self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)
            self.assertAlmostEqual(volume(m) / want, 1, delta=0.015)
            self.assertEqual(len(d.doc["parts"]), 2 if op == "cut" else 1)
            self.assertEqual(M.genus_holes(m["tri"]), 1 if op == "cut" else 0)
            if op == "add":                                                                         # cada una con su color
                from sculpt import skin as SK
                p = m["pos"][m["tri"]].mean(axis=1)
                f = np.array([np.argmax(p[:, 1]), np.argmax(p[:, 0])])
                c = SK.rgb_at(d, a, f, np.full((2, 3), 1 / 3)) * 255
                np.testing.assert_allclose(c, [[0xD0, 0x40, 0x40], [0xC8] * 3], atol=6)

    def test_lo_que_no_se_toca_se_dice(self):
        d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#C8C8C8", [50, 0, 0], 1))
        s, touch = CT.touching(d.mesh(a), d.mesh(b))
        self.assertEqual((len(s), touch), (0, False))
        for op in ("cut", "common"):
            with self.assertRaises(ValueError):
                CT.merge(d.mesh(a), d.mesh(b), op)

    def test_la_costura(self):
        d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.5, 2.2, 0.5])))
        s, touch = CT.touching(d.mesh(a), d.mesh(b))
        self.assertTrue(touch)
        np.testing.assert_allclose(np.linalg.norm(s.reshape(-1, 3), axis=1), 30, atol=0.15)
        np.testing.assert_allclose(np.hypot(*s.reshape(-1, 3)[:, [0, 2]].T), 10, atol=0.15)


@unittest.skipUnless(EX.available(), "sin manifold3d")
class Exacto(unittest.TestCase):
    """Con `manifold3d`: el canto justo, lo demás igual, y sin arreglar nada a escondidas."""

    def test_los_volumenes_cuadran(self):
        got = {}
        for op in ("add", "cut", "common"):
            d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#D04040", [10, 10, 10], 1))
            va, vb = volume(d.mesh(a)), volume(d.mesh(b))
            CT.combine(d, a, b, op)
            m = d.mesh(a)
            got[op] = volume(m)
            self.assertTrue(M.closed(m["tri"]))
            self.assertEqual(len(M.self_cuts(m["pos"], m["tri"])), 0)
        self.assertAlmostEqual((got["add"] + got["common"]) / (va + vb), 1, delta=1e-9)
        self.assertAlmostEqual((got["cut"] + got["common"]) / va, 1, delta=1e-9)

    def test_el_canto_esta_en_las_dos_y_lo_demas_no_cambia(self):
        d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.5, 2.2, 0.5])))
        old = {k: v.copy() for k, v in d.mesh(a).items() if isinstance(v, np.ndarray)}
        old["mask"][:] = d.mesh(a)["mask"][:] = (old["pos"][:, 0] > 0) * 1.0
        m, of, face = EX.merge(d.mesh(a), d.mesh(b), "cut")
        far = np.hypot(m["pos"][:, 0], m["pos"][:, 2]) > 12                                     # lejos del agujero, los puntos de siempre
        kept = set(map(tuple, old["pos"].round(9).tolist()))
        self.assertTrue(all(tuple(p) in kept for p in m["pos"][far].round(9).tolist()))
        rim = np.intersect1d(m["tri"][of == 0], m["tri"][of == 1])
        self.assertGreater(len(rim), 40)
        np.testing.assert_allclose(np.linalg.norm(m["pos"][rim], axis=1), 30, atol=0.15)
        np.testing.assert_allclose(np.hypot(*m["pos"][rim][:, [0, 2]].T), 10, atol=0.1)
        self.assertTrue((m["mask"][far] == (m["pos"][far][:, 0] > 0)).all())                    # la máscara sigue en su sitio
        self.assertLess(face[of == 0].max(), len(old["tri"]))
        self.assertFalse(D.Model.sculpted(m))                                                   # cortar no es esculpir

    def test_cada_una_con_su_color(self):
        from sculpt import skin as SK
        d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#D04040", [0, 15, 0], 1))
        _m, of, _face = EX.merge(d.mesh(a), d.mesh(b), "add")
        CT.combine(d, a, b, "add")
        c = SK.rgb_at(d, a, np.arange(len(of)), np.full((len(of), 3), 1 / 3)) * 255              # en todos, también en los del canto
        np.testing.assert_allclose(c, np.where(of[:, None] == 1, [0xD0, 0x40, 0x40], [0xC8] * 3), atol=4)

    def bored(self):
        """Un cubo con un agujero, y los puntos del canto de delante."""
        d, (a, b) = figure(("cube", 40, "#C8C8C8", 0, 1), ("cylinder", 40, "#D04040", 0, np.array([0.4, 2, 0.4])))
        CT.combine(d, a, b, "cut")
        m = d.mesh(a)
        t0, t1 = (m["tri"][m["patch"] == k] for k in (0, 1))
        return d, a, m, np.intersect1d(t0, t1)

    def test_la_luz_se_parte_en_el_corte_y_solo_ahi(self):
        from sculpt import scene as SS
        d, a, m, rim = self.bored()
        whole, of = M.parted(m)
        self.assertEqual(len(of), len(m["pos"]) + 2 * len(rim))
        n = M.normals(whole["pos"], whole["tri"])[whole["tri"]]
        on = np.isin(m["tri"], rim) & (np.abs(m["pos"][m["tri"]][..., 1]) > 19.9)
        flat, wall = n[on & (m["patch"] == 0)[:, None]], n[on & (m["patch"] == 1)[:, None]]
        self.assertGreater(np.abs(flat[:, 1]).min(), 0.999)                                     # la cara de arriba, llana hasta el borde
        self.assertLess(np.abs(wall[:, 1]).max(), 0.05)
        self.assertEqual(len(SS.scene(d)["nodes"]), 1)
        d2, (c,) = figure(("cube", 40, "#C8C8C8", 0, 1))                                        # sin corte, la misma malla de siempre
        self.assertIs(M.parted(d2.mesh(c))[0], d2.mesh(c))

    def test_esculpir_en_el_canto_da_la_misma_luz_que_rehacerla(self):
        from sculpt import brush as B
        from sculpt.live import Live
        d, a, m, rim = self.bored()
        live = Live()
        live.scene(d)
        s = B.Sculptor(d, a)
        ids = np.unique(m["tri"][np.isin(m["tri"], rim[:3]).any(axis=1)])
        s.pos[ids] += [0.3, 0.5, 0.2]
        ids = s.moved(ids)
        got = live.moved(a, s, ids)
        prim = got[0][0]
        new = Live()
        fresh = new.scene(d)
        again = next(iter(fresh["meshes"].values()))["prims"][0]
        np.testing.assert_allclose(prim["nrm"][prim["tri"]], again["nrm"][again["tri"]], atol=1e-5)
        np.testing.assert_allclose(prim["pos"][prim["tri"]], again["pos"][again["tri"]], atol=1e-6)
        _p, faces, data = got[0]
        np.testing.assert_allclose(data[..., 3:6], again["nrm"][again["tri"][faces]], atol=1e-5)

    def test_se_guarda_se_subdivide_y_se_corta_otra_vez(self):
        from sculpt import remesh as RM
        from sculpt import store as ST
        d, a, m, _rim = self.bored()
        np.testing.assert_array_equal(ST.unpack(ST.pack(m))["patch"], m["patch"])
        self.assertEqual(len(RM.subdivide(m)["patch"]), 4 * len(m["tri"]))
        b = d.add_models({"layers": [{"name": "otro", "color": "#C8C8C8", "mesh": SH.shape("sphere", 20, 3000), "tex": None}]})[0]
        q = d.mesh(b)
        by = np.array([20, 0, 0]) - q["pos"].mean(axis=0)
        d.set_mesh(b, {**q, "pos": q["pos"] + by, "rest": q["pos"] + by}, {"kind": "model"})
        CT.combine(d, a, b, "cut")
        self.assertEqual(len(np.unique(d.mesh(a)["patch"])), 3)                                 # el agujero de antes sigue teniendo su arista

    def test_las_formas_basicas_nunca_dan_el_aviso(self):
        for k in SH.SHAPES:
            for size in (0.5, 60, 1000):
                self.assertEqual(EX.why(SH.shape(k, size, 6000)), "", (k, size))

    def test_partir_da_dos_que_encajan(self):
        d, (a, b) = figure(("sphere", 60, "#C8C8C8", 0, 1), ("cube", 30, "#D04040", [0, 30, 0], 1))
        whole = volume(d.mesh(a))
        CT.combine(d, a, b, "split")
        ps = d.doc["parts"]
        self.assertEqual((len(ps), ps[1]["name"], ps[1]["color"]), (2, ps[0]["name"] + " · trozo", ps[0]["color"]))
        self.assertAlmostEqual((volume(d.mesh(a)) + volume(d.mesh(ps[1]["id"]))) / whole, 1, delta=1e-9)

    def test_lo_que_no_se_toca_se_dice(self):
        d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#C8C8C8", [50, 0, 0], 1))
        for op in ("cut", "common", "split"):
            with self.assertRaises(ValueError):
                CT.combine(d, a, b, op)
        self.assertEqual(len(d.doc["parts"]), 2)

    def test_sin_cerrar_o_del_reves_se_dice(self):
        d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#C8C8C8", [10, 0, 0], 1))
        m = d.mesh(a)
        self.assertEqual(EX.why(m), "")
        self.assertEqual(EX.why({**m, "tri": m["tri"][:, ::-1]}), EX.OPEN)
        d._mesh[a] = {**m, "tri": m["tri"][:-1], "side": m["side"][:-1]}
        with self.assertRaisesRegex(ValueError, "tiene huecos.*Aristas exactas"):
            CT.combine(d, a, b, "cut")
        self.assertEqual(len(d.doc["parts"]), 2)                                                # no se ha tocado nada


class Sin(unittest.TestCase):
    def test_sin_la_libreria_sigue_lo_de_antes(self):
        with mock.patch.dict("sys.modules", {"manifold3d": None}):
            EX._lib.cache_clear()
            try:
                self.assertFalse(EX.available())
                d, (a, b) = figure(("cube", 20, "#C8C8C8", 0, 1), ("cube", 20, "#C8C8C8", [10, 10, 10], 1))
                CT.combine(d, a, b, "cut", exact=True)
                self.assertAlmostEqual(volume(d.mesh(a)) / 7000, 1, delta=0.02)
            finally:
                EX._lib.cache_clear()


class Ventana(Base):
    def test_separar_y_restar_se_deshacen(self):
        w = self.w
        w.new_doc()
        self.wait()
        w.add_basic("sphere")
        self.wait()
        a = w.sel
        w.split_zone()                                                                              # sin máscara: se dice y no pasa nada
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        m = w.model.mesh(a)
        y = np.median(m["pos"][:, 1])
        m["mask"][m["pos"][:, 1] > y] = 1
        w.split_zone()
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), self.names()[-1]), (2, "Separar la zona"))
        self.assertNotEqual(w.sel, a)
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 1)
        w.set_mask("clear")
        w.add_basic("cube")
        self.wait()
        b = w.sel
        w.model.mesh(b)["pos"] += w.model.mesh(a)["pos"].mean(axis=0) - w.model.mesh(b)["pos"].mean(axis=0) + [0, 25, 0]
        w.select(a)
        self.assertFalse(w.ui.join.isHidden())
        w.join_start()
        self.assertEqual(w.joining["with"], b)
        for _ in range(60):                                                                         # con el equipo cargado tarda más
            self.wait(500)
            if w.viewer.seam is not None:
                break
        self.assertGreater(len(w.viewer.seam), 20)
        self.assertTrue(w.ui.join.ops["cut"].isEnabled())
        self.assertEqual(w.joining["bad"], [])                                                      # dos formas sin tocar: ningún aviso
        if EX.available():                                                                          # con un hueco se dice, y se ofrece lo de siempre
            card = w.ui.join
            w.joining["bad"] = [b]
            card.sync()
            self.assertFalse(card.ops["cut"].isEnabled())
            self.assertIn("tiene huecos", card.what.text())
            card.exact.click()
            self.assertTrue(card.ops["cut"].isEnabled())
            card.exact.click()
            w.joining["bad"] = []
            card.sync()
        w.join("cut")
        self.assertIsNone(w.viewer.seam)
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), self.names()[-1]), (1, "Restar"))
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), 2)


if __name__ == "__main__":
    unittest.main()
