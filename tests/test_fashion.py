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


if __name__ == "__main__":
    unittest.main()
