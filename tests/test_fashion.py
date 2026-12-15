"""FASHION: catálogo, patrones, malla 3D desde el patrón, materiales y proyectos (sin fotos reales ni red)."""
import copy
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_materials as MA  # noqa: E402
import fashion_mesh as FM  # noqa: E402
import fashion_pattern as P  # noqa: E402
import fashion_sim as FS  # noqa: E402

CAT = FG.catalog()
_MESH: dict = {}


def mesh(gid: str, size: str = "M") -> dict:
    if (gid, size) not in _MESH:
        _MESH[gid, size] = FM.build(CAT[gid], size, spacing=12)
    return _MESH[gid, size]


class Catalog(unittest.TestCase):
    def test_builtin(self):
        self.assertEqual(set(CAT), {"tee-classic", "tee-oversize", "tee-longsleeve", "sweat-crew", "hoodie", "polo",
                                    "tee-sport"})
        for d in CAT.values():
            FG.validate(d)

    def test_user_override_and_broken(self):
        with tempfile.TemporaryDirectory() as cfg:
            os.makedirs(FG.user_dir(cfg), exist_ok=True)
            mine = copy.deepcopy(CAT["tee-classic"])
            mine["name"] = "Mi camiseta"
            with open(os.path.join(FG.user_dir(cfg), "mia.json"), "w", encoding="utf-8") as f:
                json.dump(mine, f)
            with open(os.path.join(FG.user_dir(cfg), "rota.json"), "w", encoding="utf-8") as f:
                f.write("{no es json")
            cat = FG.catalog(cfg)
            self.assertEqual(cat["tee-classic"]["name"], "Mi camiseta")
            self.assertEqual(len(cat), len(CAT))

    def test_validate_rejects(self):
        bad = copy.deepcopy(CAT["polo"])
        del bad["measures"]["chest"]
        with self.assertRaises(ValueError):
            FG.validate(bad)

    def test_grading(self):
        s = FG.measures(CAT["tee-classic"], "S")["chest"]
        m = FG.measures(CAT["tee-classic"], "M")["chest"]
        xl = FG.measures(CAT["tee-classic"], "XL")["chest"]
        self.assertLess(s, m)
        self.assertLess(m, xl)


class Pattern(unittest.TestCase):
    def test_pieces_closed_and_ccw(self):
        for gid, d in CAT.items():
            for p in FG.pieces(d, "M"):
                o = P.outline(p)
                self.assertGreater(P.area(o), 0, f"{gid}/{p['id']} no es antihoraria")
                # bordes consecutivos unidos
                es = [np.asarray(e) for _, e in p["edges"]]
                for a, b in zip(es, es[1:] + es[:1]):
                    self.assertLess(np.linalg.norm(a[-1] - b[0]), 0.5, f"{gid}/{p['id']} abierto")

    def test_sleeve_cap_matches_armhole(self):
        for gid, d in CAT.items():
            pcs = {p["id"]: p for p in FG.pieces(d, "M")}
            arm = P.length(P.edge(pcs["front"], "armhole_r")) + P.length(P.edge(pcs["back"], "armhole_l"))
            cap = P.length(P.edge(pcs["sleeve_l"], "cap"))
            self.assertLess(abs(cap - arm), 2.0, gid)


class Mesh(unittest.TestCase):
    def test_seams_meet(self):
        for gid in CAT:
            for name, gap in FM.seam_report(mesh(gid)):
                self.assertLess(gap, 1.0, f"{gid}: {name} separada {gap:.2f} mm")

    def test_orientation(self):
        for gid in CAT:
            for pid, v in FM.orientation(mesh(gid)).items():
                if pid in ("collar", "label_in"):
                    continue      # la vuelta del cuello mira hacia dentro a propósito; la etiqueta va dentro
                self.assertGreater(v, 0.8, f"{gid}/{pid}")

    def test_distortion(self):
        for gid in CAT:
            dist = FM.distortion(mesh(gid))
            for pid in ("front", "back", "sleeve_l", "sleeve_r"):
                med = dist[pid][0]
                self.assertTrue(0.85 < med < 1.2, f"{gid}/{pid}: mediana {med:.2f}")

    def test_vertex_data(self):
        m = mesh("hoodie")
        for pid, pc in m["pieces"].items():
            n = len(pc["pos"])
            self.assertEqual(pc["nrm"].shape, (n, 3))
            self.assertEqual(pc["edge_d"].shape, (n, 2))
            self.assertEqual(pc["ao"].shape, (n, 2))
            self.assertTrue(np.all((pc["ao"] >= 0) & (pc["ao"] <= 1)), pid)
            self.assertTrue(np.isfinite(pc["pos"]).all(), pid)
        # el centro del delantero no está ocluido; la axila de la manga sí
        f = m["pieces"]["front"]
        self.assertGreater(np.median(f["ao"][:, 0]), 0.9)
        self.assertLess(np.percentile(m["pieces"]["sleeve_l"]["ao"][:, 0], 5), 0.7)

    def test_sizes_change_geometry(self):
        a = mesh("tee-classic", "S")["bbox"]
        b = mesh("tee-classic", "XL")["bbox"]
        self.assertGreater((b[1] - b[0])[0], (a[1] - a[0])[0])

    def test_deterministic(self):
        a = FM.build(CAT["polo"], "M", spacing=16)
        b = FM.build(CAT["polo"], "M", spacing=16)
        np.testing.assert_allclose(a["pieces"]["front"]["pos"], b["pieces"]["front"]["pos"])

    def test_pick(self):
        m = mesh("tee-classic")
        hit = FM.pick(m, np.array([0.0, (m["bbox"][0][1] + m["bbox"][1][1]) / 2, 2000.0]), np.array([0, 0, -1.0]))
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], "front")

    def test_mannequin(self):
        m = mesh("tee-classic")
        mn = FM.mannequin(m, CAT["tee-classic"])
        self.assertLess(mn["floor"], m["bbox"][0][1])


class Materials(unittest.TestCase):
    def test_resolve(self):
        d = CAT["hoodie"]
        g = FD.new_garment(d, color="#1D2840")
        g["pieces"]["hood_l"] = {"color": "#B71F2A"}
        self.assertEqual(MA.resolve(g, d, "front", "fleece")["color"], "#1D2840")
        self.assertEqual(MA.resolve(g, d, "hood_l", "fleece")["color"], "#B71F2A")
        self.assertIn("roughness", MA.resolve(g, d, "cuff_l", "rib")["visual"])

    def test_tech_sheet_is_separate(self):
        for mid in MA.MATERIALS:
            self.assertIsInstance(MA.tech_sheet(mid), list)


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_ops(self):
        doc = FD.new_project("Colección")
        g = FD.add_garment(doc, CAT["tee-classic"])
        FD.set_color(g, "#1d2840")
        self.assertEqual(g["material"]["color"], "#1D2840")
        FD.set_visual(g, "roughness", 99)
        lo, hi = next((a, b) for k, _, a, b in MA.VISUAL_KEYS if k == "roughness")
        self.assertEqual(g["material"]["visual"]["roughness"], hi)
        v = FD.duplicate_garment(doc, g["id"])
        self.assertEqual(v["variant_of"], g["id"])
        FD.remove_garment(doc, g["id"])
        self.assertIsNone(v["variant_of"])
        with self.assertRaises(ValueError):
            FD.set_size(v, CAT["tee-classic"], "XXXXL")
        with self.assertRaises(ValueError):
            FD.set_color(v, "rojo")

    def test_store_roundtrip_versions_trash(self):
        doc = FD.new_project("A")
        FD.add_garment(doc, CAT["polo"])
        p = FD.save(self.cfg, doc)
        self.assertEqual(FD.read(p)["garments"][0]["garment"], "polo")
        FD.snapshot(self.cfg, doc, "con nombre")
        self.assertTrue(any(v["label"] == "con nombre" for v in FD.versions(self.cfg, doc["id"])))
        self.assertEqual([r["id"] for r in FD.list_projects(self.cfg)], [doc["id"]])
        FD.delete_project(self.cfg, doc["id"])
        self.assertEqual(FD.list_projects(self.cfg), [])
        self.assertEqual(FD.deleted_projects(self.cfg)[0]["id"], doc["id"])
        FD.restore_deleted(self.cfg, doc["id"])
        self.assertEqual(len(FD.list_projects(self.cfg)), 1)

    def test_corrupt_recovers_last_version(self):
        doc = FD.new_project("B")
        FD.add_garment(doc, CAT["hoodie"])
        p = FD.save(self.cfg, doc)
        with open(p, "w", encoding="utf-8") as f:
            f.write("{roto")
        got, warn = FD.load(self.cfg, doc["id"])
        self.assertTrue(warn)
        self.assertEqual(got["garments"][0]["garment"], "hoodie")

    def test_check_catalog(self):
        doc = FD.new_project()
        g = FD.add_garment(doc, CAT["tee-sport"])
        self.assertEqual(FD.check_catalog(doc, CAT), [])
        g["garment"] = "ya-no-existe"
        self.assertEqual(len(FD.check_catalog(doc, CAT)), 1)


class Render(unittest.TestCase):
    def test_offscreen_render(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSize
        QApplication.instance() or QApplication([])
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            m = FM.build(CAT["tee-classic"], "M", spacing=16)
            g = FD.new_garment(CAT["tee-classic"], color="#B71F2A")
            img = r.render(m, FD.looks(g, CAT["tee-classic"], m), None, "front", QSize(160, 200), {"bg": "#5A5C61"})
            c = img.pixelColor(80, 100)
            self.assertGreater(c.red(), c.blue() + 40, "el centro debería ser la camiseta roja")
            self.assertEqual(img.pixelColor(2, 2).name().upper(), "#5A5C61")
        finally:
            r.close()


class Drape(unittest.TestCase):
    """La prenda cosida cae sobre el cuerpo (fashion_sim)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.d = CAT["tee-classic"]
        cls.m = FS.drape(cls.d, "M", spacing=16, cache_dir=cls.tmp)

    def test_body_pushes_out(self):
        b = FS.BodyShape("M", 720, 42)
        pts = np.array([[0.0, 450.0, 0.0], [0.0, 450.0, 600.0]])
        out, hit = b.project(pts)
        self.assertTrue(hit[0])
        self.assertFalse(hit[1])
        a, bb, c = b.section(np.array([450.0]))
        self.assertGreaterEqual(((out[0, 0] / a[0]) ** 2 + ((out[0, 2] - c[0]) / bb[0]) ** 2), 0.99)

    def test_self_seams_are_sewn(self):
        """El bajo brazo y los cierres cosen una pieza consigo misma (no solo con otras)."""
        c = FM.build(self.d, "M", FS.SIM_SPACING, folds=False, finish=False)
        pids = [p for p, pc in c["pieces"].items() if FS._simulated(pc)]
        st, nbs, xs, off = [], [], [], 0
        for p in pids:
            st.append(off)
            nbs.append(FS._nb(c["pieces"][p]))
            xs.append(c["pieces"][p]["pos"])
            off += len(c["pieces"][p]["pos"])
        sew = FS._sewing(st, nbs, np.concatenate(xs), pids, set())
        k = pids.index("sleeve_l")
        lo, hi = st[k], st[k] + len(c["pieces"]["sleeve_l"]["pos"])
        both = [(lo <= r[0] < hi) and (lo <= r[1] < hi) for r in sew]
        self.assertTrue(any(both), "la manga debería coserse consigo misma por el bajo brazo")

    def test_draped_garment_holds_and_seams_close(self):
        m = self.m
        self.assertLess(max(g for _, g in FM.seam_report(m)), 3.0)
        self.assertLess(m["sim_seam_gap"], 30.0)
        # cuelga de los hombros: el cuello sigue arriba y el bajo no se ha ido al suelo
        self.assertGreater(m["bbox"][1][1], 650.0)
        self.assertGreater(m["bbox"][0][1], -120.0)
        # la tela no queda dentro del cuerpo (salvo algún punto del valle de una arruga)
        _, hit = m["body"].project(np.concatenate([pc["pos"] for pc in m["pieces"].values()]), thick=-4.0)
        self.assertLess(hit.mean(), 0.03)
        # sigue llevando el punto del patrón de cada vértice
        for pc in m["pieces"].values():
            self.assertEqual(len(pc["uv"]), len(pc["pos"]))
            self.assertTrue(np.isfinite(pc["pos"]).all())

    def test_cache_roundtrip(self):
        files = [f for f in os.listdir(self.tmp) if f.endswith(".npz")]
        self.assertEqual(len(files), 1)
        m2 = FS.drape(self.d, "M", spacing=16, cache_dir=self.tmp)
        for pid, pc in self.m["pieces"].items():
            self.assertLess(np.abs(m2["pieces"][pid]["pos"] - pc["pos"]).max(), 0.05)
        self.assertAlmostEqual(m2["sim_seam_gap"], self.m["sim_seam_gap"], places=2)
        # otra talla, otra clave
        self.assertNotEqual(FS.cache_key(self.d, "M", 16), FS.cache_key(self.d, "L", 16))

    def test_mannequin_is_the_body(self):
        man = FS.mannequin(self.m)
        self.assertEqual(man["pos"].shape[1], 3)
        self.assertLess(man["floor"], self.m["bbox"][0][1])

    def test_backdrop_geometry(self):
        import fashion_gl as GL
        pos, nrm, uv, tri = GL.backdrop_geometry(np.zeros(3), 500.0, -100.0)
        self.assertTrue(np.allclose(np.linalg.norm(nrm, axis=1), 1.0))
        self.assertAlmostEqual(pos[:, 1].min(), -100.0)
        self.assertLess(pos[:, 2].min(), -500.0)                  # la pared queda detrás
        self.assertLess(tri.max(), len(pos))
        self.assertEqual(FD.VIEW_DEFAULT["bg"] in GL.SCENES, True)
        self.assertIn("Ninguna", GL.GOBOS)


class SceneRender(unittest.TestCase):
    def test_scene_and_gobo_change_the_image(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSize
        QApplication.instance() or QApplication([])
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            m = FM.build(CAT["tee-classic"], "M", spacing=16)
            g = FD.new_garment(CAT["tee-classic"], color="#F4F4F1")
            lk = FD.looks(g, CAT["tee-classic"], m)

            def arr(opts):
                img = r.render(m, lk, None, "front", QSize(120, 150), opts)
                return np.array([[img.pixelColor(x, y).value() for x in range(0, 120, 4)] for y in range(0, 150, 4)])
            plain = arr({"scene": "Arena", "gobo": "Ninguna"})
            blinds = arr({"scene": "Arena", "gobo": "Persiana", "gobo_strength": 0.9})
            self.assertGreater(np.abs(plain.astype(int) - blinds.astype(int)).mean(), 3.0)
            corner = r.render(m, lk, None, "front", QSize(120, 150), {"scene": "Terracota"}).pixelColor(2, 140)
            self.assertGreater(corner.red(), corner.blue() + 30, "el fondo terracota debería verse")
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
