"""FASHION: catálogo, patrones, malla 3D desde el patrón, materiales y proyectos (sin fotos reales ni red)."""
import copy
import json
import os
import sys
import tempfile
import unittest

import numpy as np
from PySide6.QtCore import Qt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen; los 7 del visor OpenGL, con QT_QPA_PLATFORM=windows)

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
    def test_viewer_survives_a_new_window(self):
        """Al pasar a otro panel u otra ventana Qt estrena contexto: se vuelve a subir la prenda (antes se cerraba el programa)."""
        from PySide6.QtGui import QImage
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QVBoxLayout, QWidget
        import fashion_gl as GL
        a, b = QWidget(), QWidget()
        for w in (a, b):
            QVBoxLayout(w)
            w.resize(400, 400)
        vw = GL.GarmentViewer()
        vw.setAttribute(Qt.WA_DontShowOnScreen, False)
        a.layout().addWidget(vw)
        for w in (a, b):
            w.setAttribute(Qt.WA_DontShowOnScreen, True)
            w.show()
        QTest.qWait(80)
        if not vw.r.ok:
            self.assertTrue(vw.grab_image(1.0).isNull())                 # sin pintar aún: nada, en vez de cerrarse
            self.skipTest("sin OpenGL 3.3 en pantalla")
        tri = {"pos": np.array([[0, 0, 0], [100, 0, 0], [0, 100, 0]], float), "nrm": np.tile([0, 0, 1.0], (3, 1)), "uv": np.zeros((3, 2)),
               "tri": np.array([[0, 1, 2]])}
        look = {"front": {"color": "#FF0000", "visual": {}}}
        im = QImage(8, 8, QImage.Format_RGBA8888)
        im.fill(Qt.blue)
        vw._pending = ({"pieces": {"front": tri}, "bbox": ([0, 0, 0], [100, 100, 1])}, look, None)
        vw._pending_art = [({"front": (im, (0, 0, 1, 1))}, False)]
        vw.r.draw = lambda *_a: None
        vw.update()
        QTest.qWait(80)
        old, tex = vw.r.items[0]["vao"], vw.r.art["front"]["tex"]
        self.assertTrue(tex.isCreated())
        b.layout().addWidget(vw)
        QTest.qWait(120)
        self.assertEqual((len(vw.r.items), list(vw.r.art)), (1, ["front"]))
        self.assertIsNot(vw.r.items[0]["vao"], old)
        self.assertFalse(tex.isCreated() or old.isCreated())             # soltados con su contexto aún vivo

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
            # sobre blanco (hoja de la colección, fotos de producto): el suelo es gris o blanco, sin franjas de colores
            img = r.render(m, FD.looks(g, CAT["tee-classic"], m), None, "front", QSize(160, 200), {"bg": "#FFFFFF", "floor": True, "shadows": True})
            self.assertEqual({img.pixelColor(x, y).alpha() for x in range(0, 160, 4) for y in range(0, 200, 4)}, {255})
            for y in range(100, 200):
                c = img.pixelColor(4, y)
                self.assertLess(max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()), 6, (y, c.name()))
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


def _qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _two_tone_png(path: str, top="#FF0000", bottom="#0000FF", margin=0) -> None:
    """PNG de 200×200: mitad de arriba roja y de abajo azul, con un borde transparente opcional."""
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtCore import Qt
    img = QImage(200, 200, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.fillRect(margin, margin, 200 - 2 * margin, 100 - margin, QColor(top))
    p.fillRect(margin, 100, 200 - 2 * margin, 100 - margin, QColor(bottom))
    p.end()
    img.save(path)


class DrapeQuality(unittest.TestCase):
    """Fase 3: choque de la tela consigo misma, arrugas por compresión, brazos por la manga y postura colgada."""

    def test_close_pairs_matches_brute_force(self):
        rng = np.random.default_rng(3)
        x = rng.uniform(0, 300, (1500, 3))
        p = FS._close_pairs(x, 18.0)
        d = np.linalg.norm(x[:, None] - x[None], axis=2)
        i, j = np.nonzero(np.triu(d < 18.0, 1))
        self.assertEqual({tuple(r) for r in p.tolist()}, set(zip(i.tolist(), j.tolist())))

    def test_strain_and_wrinkles_follow_compression(self):
        g = np.stack(np.meshgrid(np.arange(0, 200, 10.0), np.arange(0, 200, 10.0)), -1).reshape(-1, 2)
        tri = FM._grid(20, 20)
        flat = np.c_[g, np.zeros(len(g))]
        C = FS.strain(g, tri, flat)
        self.assertTrue(np.allclose(C, np.eye(2), atol=1e-9))
        squeezed = flat * [0.85, 1.0, 1.0]                      # 15 % más corta en x
        C2 = FS.strain(g, tri, squeezed)
        self.assertAlmostEqual(float(np.median(C2[:, 0, 0])), 0.85 ** 2, places=6)
        self.assertEqual(np.abs(FS.wrinkle_height(g, C, "cotton", 1)).max(), 0.0, "sin compresión, sin arrugas")
        h = FS.wrinkle_height(g, C2, "cotton", 1)
        self.assertGreater(np.abs(h).max(), 1.0)
        # crestas perpendiculares a la compresión: la altura cambia a lo largo de x, no de y
        H = h.reshape(20, 20)
        self.assertGreater(np.abs(np.diff(H, axis=1)).mean(), 2 * np.abs(np.diff(H, axis=0)).mean())

    def test_arms_follow_the_sleeves(self):
        c = FM.build(CAT["sweat-crew"], "M", FS.SIM_SPACING, folds=False, finish=False)
        b = FS.BodyShape("M", c["measures"]["length"], 68)
        b.fit_arms(c)
        for pid in ("cuff_l", "cuff_r"):
            p = c["pieces"][pid]["pos"]
            J, d = next(a for a in b.arms if np.sign(a[1][0]) == np.sign(p[:, 0].mean()))
            ctr = p.mean(axis=0)
            s = (ctr - J) @ d
            self.assertLess(np.linalg.norm(ctr - J - s * d), 15.0, "el puño, centrado en el brazo")
            self.assertGreater(b.arm_len, s + 50.0, "el brazo pasa del puño")

    def test_wrinkle_levels_and_hanging_pose(self):
        tmp = tempfile.mkdtemp()
        d = CAT["tee-classic"]
        m = FS.drape(d, "M", spacing=16, cache_dir=tmp, pose="hanging")
        self.assertEqual(m["pose"], "hanging")
        top, bottom = m["bbox"][1][1], m["bbox"][0][1]
        hps = m["measures"]["length"]
        self.assertGreater(top, hps - 120, "cuelga de la percha, no se ha caído")
        self.assertLess(top, hps + 20)
        self.assertGreater(bottom, -150)
        z = np.concatenate([pc["pos"][:, 2] for pc in m["pieces"].values()])
        self.assertLess(z.max() - z.min(), 260, "sin cuerpo, delantero y espalda se juntan")
        self.assertTrue(FS.mannequin(m)["hanger"])
        self.assertNotEqual(FS.cache_key(d, "M", 16), FS.cache_key(d, "M", 16, "hanging"))
        self.assertEqual(d["view"]["arm_angle"], 42, "la postura no toca la definición del catálogo")
        self.assertEqual([k for k, _ in FS.POSES], ["worn", "relaxed", "hanging"])
        self.assertEqual(len({FS.cache_key(d, "M", 16, k) for k, _ in FS.POSES}), 3)
        # el nivel de arrugas cambia sin volver a simular y «Ninguna» es la caída base
        pid = "front"
        FS.rewrinkle(m, "none")
        base = m["pieces"][pid]["pos"].copy()
        self.assertTrue(np.allclose(base, m["pieces"][pid]["base"]))
        FS.rewrinkle(m, "strong")
        moved = np.linalg.norm(m["pieces"][pid]["pos"] - base, axis=1)
        self.assertGreater(moved.max(), 1.0)
        FS.rewrinkle(m, "soft")
        soft = np.linalg.norm(m["pieces"][pid]["pos"] - base, axis=1)
        self.assertLess(soft.max(), moved.max())
        m2 = FS.drape(d, "M", spacing=16, cache_dir=tmp, pose="hanging", wrinkles_level="soft")
        self.assertLess(np.abs(m2["pieces"][pid]["pos"] - m["pieces"][pid]["pos"]).max(), 0.05)


class Design(unittest.TestCase):
    """Fase 2: capas de arte sobre las piezas del patrón (fashion_design)."""

    @classmethod
    def setUpClass(cls):
        _qapp()
        import fashion_design as DZ
        cls.DZ = DZ
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = cls.tmp.name
        cls.src = os.path.join(cls.cfg, "dos_tonos.png")
        _two_tone_png(cls.src)
        cls.pcs = FG.pieces(CAT["hoodie"], "M")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def layer(self, piece="front", **kw):
        return self.DZ.new_layer("image", piece, **self.DZ.import_asset(self.cfg, self.src), **kw)

    def test_import_copies_and_detects_changes(self):
        L = self.layer()
        self.assertTrue(os.path.isfile(L["src"]))
        self.assertNotEqual(os.path.dirname(L["src"]), os.path.dirname(self.src))
        self.assertFalse(self.DZ.original_changed(L))
        other = os.path.join(self.cfg, "otro.png")
        _two_tone_png(other, top="#00FF00")
        L2 = self.DZ.new_layer("image", "front", **self.DZ.import_asset(self.cfg, other))
        _two_tone_png(other, top="#FFFF00")
        os.utime(other, (L2["orig_mtime"] + 10, L2["orig_mtime"] + 10))
        self.assertTrue(self.DZ.original_changed(L2))
        old = L2["src"]
        self.DZ.update_from_original(self.cfg, L2)
        self.assertNotEqual(L2["src"], old)
        self.assertTrue(os.path.isfile(old), "la copia anterior se conserva (deshacer)")
        self.assertFalse(self.DZ.original_changed(L2))

    def test_placements_are_on_the_right_piece(self):
        ids = dict(self.DZ.placements(self.pcs))
        for k in ("chest", "logo_l", "logo_r", "back_center", "sleeve_l", "sleeve_r"):
            self.assertIn(k, ids)
        L = self.layer()
        self.assertTrue(self.DZ.place(L, "chest", self.pcs))
        self.assertEqual(L["piece"], "front")
        self.assertAlmostEqual(L["x"], 0.0)
        left = self.layer()
        self.DZ.place(left, "logo_l", self.pcs)
        self.assertGreater(left["x"], 50, "el pecho izquierdo de quien la lleva es +x del delantero")
        self.assertLess(left["w"], L["w"])
        s = self.layer()
        self.DZ.place(s, "sleeve_r", self.pcs)
        self.assertEqual(s["piece"], "sleeve_r")
        front = next(p for p in self.pcs if p["id"] == "front")
        o = np.asarray(P.outline(front))
        for c in self.DZ.corners(L):
            self.assertTrue(o[:, 1].min() <= c[1] <= o[:, 1].max())

    def test_transform_hit_and_rotation(self):
        L = self.layer(x=0.0, y=400.0, w=200.0)
        h = self.DZ.height_mm(L)
        self.assertAlmostEqual(h, 200.0, delta=1)
        self.assertTrue(self.DZ.hit(L, (90, 490)))
        self.assertFalse(self.DZ.hit(L, (110, 400)))
        c = self.DZ.corners(L)
        self.assertGreater(c[0][1], 400, "la primera esquina es la de arriba a la izquierda")
        self.assertLess(c[0][0], 0)
        L["rot"] = 90.0                       # en el sentido de las agujas: lo de arriba pasa a la derecha
        top = np.mean(self.DZ.corners(L)[:2], axis=0)
        self.assertGreater(top[0], 50)
        self.assertAlmostEqual(top[1], 400, delta=1)
        u = self.DZ.to_local(L, [top])[0]
        self.assertAlmostEqual(u[1], -0.5, places=3)

    def test_copy_back_mirror_and_trim(self):
        g = {}
        L = self.DZ.add_layer(g, self.layer())
        self.DZ.place(L, "logo_l", self.pcs)
        back = self.DZ.copy_to_back(g, L["id"], self.pcs)
        self.assertEqual(back["piece"], "back")
        self.assertAlmostEqual(back["x"], -L["x"], msg="mismo lado del cuerpo visto desde detrás")
        sl = self.DZ.add_layer(g, self.layer("sleeve_l"))
        tw = self.DZ.mirror_to_twin(g, sl["id"])
        self.assertEqual(tw["piece"], "sleeve_r")
        self.assertAlmostEqual(tw["x"], -sl["x"])
        self.assertEqual(bool(tw.get("flip_h")), bool(sl.get("flip_h")), "el texto se sigue leyendo en la otra manga")
        self.assertEqual(len(self.DZ.layers(g)), 4)
        self.DZ.move_layer(g, tw["id"], -1)
        self.assertEqual(self.DZ.layers(g)[2]["id"], tw["id"])
        self.DZ.remove_layer(g, tw["id"])
        self.assertIsNone(self.DZ.find(g, tw["id"]))
        # recortar el borde transparente sin mover el diseño
        padded = os.path.join(self.cfg, "con_borde.png")
        _two_tone_png(padded, margin=50)
        T = self.DZ.new_layer("image", "front", x=10.0, y=300.0, w=200.0, **self.DZ.import_asset(self.cfg, padded))
        before = self.DZ.corners(T)
        self.assertTrue(self.DZ.trim(T))
        self.assertAlmostEqual(T["w"], 100.0, delta=1.5)
        after = self.DZ.corners(T)
        self.assertAlmostEqual(np.mean(after, 0)[0], np.mean(before, 0)[0], delta=1.5)
        self.assertFalse(self.DZ.trim(T), "una segunda vez no hay nada que recortar")

    def test_texture_orientation_and_clip(self):
        L = self.layer(x=0.0, y=400.0, w=200.0)
        front = next(p for p in self.pcs if p["id"] == "front")
        res = self.DZ.render_piece(front, [L], ppm=1.0)
        self.assertIsNotNone(res)
        img, (x0, y0, x1, y1) = res

        def at(x, y):
            return img.pixelColor(int(round(x - x0)), int(round(y1 - y)))
        self.assertGreater(at(0, 460).red(), 200, "arriba del diseño = hacia el escote")
        self.assertGreater(at(0, 340).blue(), 200)
        self.assertEqual(at(0, 600).alpha(), 0)
        L["visible"] = False
        self.assertIsNone(self.DZ.render_piece(front, [L], ppm=1.0))

    def test_text_layer_and_dpi(self):
        t = self.DZ.new_layer("text", "front", text="HOLA\nMUNDO", w=200.0)
        self.assertGreater(self.DZ.height_mm(t), 40)
        self.assertIsNone(self.DZ.effective_dpi(t))
        L = self.layer(w=254.0)               # 200 px en 10 pulgadas = 20 ppp
        self.assertAlmostEqual(self.DZ.effective_dpi(L), 20.0, delta=0.5)

    def test_project_keeps_layers_and_drops_broken(self):
        with tempfile.TemporaryDirectory() as cfg:
            doc = FD.new_project("Arte")
            g = FD.add_garment(doc, CAT["tee-classic"])
            self.DZ.add_layer(g, self.layer())
            g["layers"].append({"type": "image", "id": "x"})       # dañada
            FD.save(cfg, doc)
            back, _ = FD.load(cfg, doc["id"])
            self.assertEqual(len(back["garments"][0]["layers"]), 1)


class DesignCanvas(unittest.TestCase):
    def test_roundtrip_and_drag(self):
        _qapp()
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        import fashion_canvas as FC
        import fashion_design as DZ
        pcs = FG.pieces(CAT["tee-classic"], "M")
        L = DZ.new_layer("text", "front", text="PF", x=0.0, y=400.0, w=150.0)
        cv = FC.PatternCanvas()
        cv.resize(900, 700)
        cv.set_garment(pcs, {}, [L], refit=True)
        cv.fit()
        q = cv.to_pattern("front", __import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(
            *cv.to_screen("front", [(12.0, 345.0)])[0]))
        self.assertAlmostEqual(q[0], 12.0, places=6)
        self.assertAlmostEqual(q[1], 345.0, places=6)
        edits = []
        cv.layerEdited.connect(lambda lid, fin: edits.append(fin))
        a = cv.to_screen("front", [(0.0, 400.0)])[0]
        b = cv.to_screen("front", [(60.0, 380.0)])[0]
        QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(a[0]), int(a[1])))
        QTest.mouseMove(cv, QPoint(int(b[0]), int(b[1])))
        QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(b[0]), int(b[1])))
        self.assertEqual(cv.sel, L["id"])
        self.assertAlmostEqual(L["x"], 60.0, delta=2 / cv.zoom + 1)
        self.assertAlmostEqual(L["y"], 380.0, delta=2 / cv.zoom + 1)
        self.assertEqual(edits[-1], True, "al soltar se pide guardar el paso")

    def test_several_layers_move_scale_and_turn_together(self):
        _qapp()
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        import fashion_canvas as FC
        import fashion_design as DZ
        pcs = FG.pieces(CAT["tee-classic"], "M")
        A = DZ.new_layer("text", "front", text="A", x=-80.0, y=400.0, w=60.0)
        B = DZ.new_layer("text", "front", text="B", x=80.0, y=400.0, w=60.0)
        C = DZ.new_layer("text", "front", text="C", x=0.0, y=250.0, w=60.0)
        cv = FC.PatternCanvas()
        cv.resize(900, 700)
        cv.set_garment(pcs, {}, [A, B, C], refit=True)
        cv.fit()
        sels = []
        cv.selectionChanged.connect(sels.append)
        pa = cv.to_screen("front", [(A["x"], A["y"])])[0]
        pb = cv.to_screen("front", [(B["x"], B["y"])])[0]
        QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(pa[0]), int(pa[1])))
        QTest.mouseClick(cv, Qt.LeftButton, Qt.ControlModifier, QPoint(int(pb[0]), int(pb[1])))
        self.assertEqual(cv.selection(), [A["id"], B["id"]])
        self.assertEqual(sels[-1], [A["id"], B["id"]])
        dst = cv.to_screen("front", [(A["x"] + 40, A["y"] - 30)])[0]
        QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(pa[0]), int(pa[1])))
        QTest.mouseMove(cv, QPoint(int(dst[0]), int(dst[1])))
        QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(dst[0]), int(dst[1])))
        tol = 2 / cv.zoom + 1
        self.assertAlmostEqual(B["x"] - A["x"], 160.0, delta=tol, msg="se mueven juntas")
        self.assertAlmostEqual(B["y"], 370.0, delta=tol)
        self.assertEqual((C["x"], C["y"]), (0.0, 250.0), "la no elegida se queda")
        QTest.keyClick(cv, Qt.Key_Right)
        self.assertAlmostEqual(B["x"] - A["x"], 160.0, delta=tol)
        # escalar y girar el conjunto alrededor de la principal
        st = DZ.snapshot_many([A, B])
        DZ.transform_many([B], st, "front", (A["x"], A["y"]), k=2.0, dang=90.0)
        self.assertAlmostEqual(B["w"], 120.0)
        self.assertAlmostEqual(B["rot"], 90.0)
        self.assertAlmostEqual(B["x"], A["x"], delta=1e-6)
        self.assertAlmostEqual(B["y"], A["y"] - 320.0, delta=1e-6, msg="a la derecha, girado 90° a favor del reloj")


class ArtRender(unittest.TestCase):
    def test_art_on_the_3d_garment(self):
        _qapp()
        from PySide6.QtCore import QSize
        import fashion_design as DZ
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            with tempfile.TemporaryDirectory() as cfg:
                src = os.path.join(cfg, "a.png")
                _two_tone_png(src, top="#FF0000", bottom="#FF0000")
                d = CAT["tee-classic"]
                m = FM.build(d, "M", spacing=16)
                gm = FD.new_garment(d, color="#F4F4F1")
                lk = FD.looks(gm, d, m)
                g = {}
                L = DZ.add_layer(g, DZ.new_layer("image", "front", **DZ.import_asset(cfg, src)))
                DZ.place(L, "front_full", FG.pieces(d, "M"))
                art = {k: v for k, v in DZ.art_textures(g, FG.pieces(d, "M"), 1.0).items() if v}
                opts = {"bg": "#5A5C61"}
                plain = r.render(m, lk, None, "front", QSize(160, 200), opts).pixelColor(80, 95)
                inked = r.render(m, lk, None, "front", QSize(160, 200), opts, art=art).pixelColor(80, 95)
                back = r.render(m, lk, None, "back", QSize(160, 200), opts, art=art).pixelColor(80, 95)
            self.assertLess(abs(plain.red() - plain.blue()), 30)
            self.assertGreater(inked.red(), inked.blue() + 80, "el diseño rojo debe verse en el pecho")
            self.assertLess(abs(back.red() - back.blue()), 30, "la espalda no lleva el arte del delantero")
        finally:
            r.close()


class Kit(unittest.TestCase):
    """Fase 4: formas, rayas, texturas, ribetes, texto en arco, dorsal, combinaciones de color, lavado y forro."""

    @classmethod
    def setUpClass(cls):
        _qapp()
        import fashion_design as DZ
        cls.DZ = DZ
        cls.pcs = FG.pieces(CAT["hoodie"], "M")
        cls.front = next(p for p in cls.pcs if p["id"] == "front")

    def px(self, layers, piece, x, y, ppm=2.0):
        img, (x0, y0, x1, y1) = self.DZ.render_piece(piece, layers, ppm)
        c = img.pixelColor(int((x - x0) * ppm), int((y1 - y) * ppm))
        return c.red(), c.green(), c.blue(), c.alpha()

    def test_vector_layers_paint_clipped_to_the_piece(self):
        DZ = self.DZ
        o = np.asarray(P.outline(self.front))
        cx, cy = float(o[:, 0].mean()), float((o[:, 1].min() + o[:, 1].max()) / 2)
        st = DZ.new_layer("stripes", "front", colors=["#FF0000", "#0000FF"], count=4, x=cx, y=cy, w=2000, h=400)
        a = self.px([st], self.front, cx, cy + 150)       # franja de arriba: roja
        b = self.px([st], self.front, cx, cy + 50)        # la segunda: azul
        self.assertGreater(a[0], 200)
        self.assertLess(a[2], 60)
        self.assertGreater(b[2], 200)
        out = self.DZ.render_piece(self.front, [st], 2.0)[0]
        self.assertEqual(out.pixelColor(0, 0).alpha(), 0, "fuera de la pieza no se pinta (recortado al panel)")
        sh = DZ.new_layer("shape", "front", shape="ellipse", color="#00FF00", x=cx, y=cy, w=100, h=60)
        self.assertGreater(self.px([sh], self.front, cx, cy)[1], 200)
        self.assertEqual(self.px([sh], self.front, cx + 48, cy + 28)[3], 0, "la esquina de la caja no es elipse")
        for k, _ in DZ.PATTERNS:
            pt = DZ.new_layer("pattern", "front", pattern=k, color="#000000", color2="#FFFFFF", x=cx, y=cy, w=200,
                              h=200, scale=10)
            img = DZ.render_piece(self.front, [pt], 2.0)[0]
            self.assertFalse(img.isNull(), k)
        gr = DZ.new_layer("shape", "front", color="#FF0000", color2="#0000FF", grad="linear", grad_angle=90.0, x=cx,
                          y=cy, w=200, h=200)
        top, bot = self.px([gr], self.front, cx, cy + 90), self.px([gr], self.front, cx, cy - 90)
        self.assertGreater(top[0], top[2], "el degradado va de arriba (rojo) abajo (azul)")
        self.assertGreater(bot[2], bot[0])

    def test_size_and_place_keep_proportion(self):
        DZ = self.DZ
        sh = DZ.new_layer("shape", "front", w=200, h=100)
        DZ.set_width(sh, 300)
        self.assertAlmostEqual(sh["h"], 150)
        self.assertTrue(DZ.place(sh, "chest", self.pcs))
        self.assertAlmostEqual(sh["h"] / sh["w"], 0.5, places=6)
        self.assertIsNone(DZ.effective_dpi(sh))

    def test_trim_follows_its_edge(self):
        DZ = self.DZ
        tr = DZ.new_layer("trim", "front", edge="hem", offset=5, width=20, color="#FF0000")
        self.assertFalse(DZ.movable(tr))
        hem_y = float(np.asarray(P.edge(self.front, "hem"))[:, 1].mean())
        self.assertTrue(DZ.hit(tr, (0.0, hem_y + 15), self.front))
        self.assertFalse(DZ.hit(tr, (0.0, hem_y + 60), self.front))
        self.assertFalse(DZ.hit(tr, (0.0, hem_y + 15)), "sin la pieza no se puede saber dónde está")
        c = DZ.corners(tr, self.front)
        self.assertAlmostEqual(c[:, 1].min(), hem_y + 5, delta=1.0)
        self.assertAlmostEqual(c[:, 1].max(), hem_y + 25, delta=1.0)
        self.assertGreater(self.px([tr], self.front, 0.0, hem_y + 15)[0], 200)
        self.assertEqual(self.px([tr], self.front, 0.0, hem_y + 40)[3], 0)
        for m, _ in DZ.TRIM_MOTIFS:
            self.assertFalse(DZ.render_piece(self.front, [dict(tr, motif=m, color2="#FFFFFF")], 2.0)[0].isNull(), m)
        cuff = next(p for p in self.pcs if p["id"] == "cuff_l")
        self.assertIn("top", dict(DZ.trim_edges(cuff)))
        self.assertIn("Bajo", DZ.size_text(tr))

    def test_text_arc_and_outline(self):
        DZ = self.DZ
        flat = DZ.new_layer("text", "front", text="CLUB DEPORTIVO", w=200)
        arc = dict(flat, arc=60.0)
        self.assertGreater(DZ.height_mm(arc), DZ.height_mm(flat) * 1.3, "el arco hace el texto más alto")
        ol = dict(flat, outline="#FFFFFF", outline_w=8.0)
        self.assertGreater(DZ.source_size(ol)[1], DZ.source_size(flat)[1], "el contorno abraza las letras")
        self.assertFalse(DZ.layer_image(dict(arc, outline="#000000", outline_w=5, outline2="#FFFF00", outline2_w=4),
                                        300).isNull())

    def test_jersey(self):
        g = {"layers": []}
        new = self.DZ.add_jersey(g, self.pcs, "Captart", "10", outline="#FFFFFF", outline_w=6)
        self.assertEqual([L["piece"] for L in new], ["back", "back", "front"])
        name, num, small = new
        self.assertGreater(name["y"], num["y"], "el nombre va encima del número")
        self.assertGreater(name["arc"], 0)
        self.assertGreater(self.DZ.height_mm(num), 150)
        self.assertLess(small["w"], num["w"])
        self.assertEqual(self.DZ.add_jersey({"layers": []}, [self.front], "A", "1"), [], "sin espalda no hay dorsal")

    def test_project_keeps_new_layers_and_old_files_open(self):
        d = CAT["hoodie"]
        doc = FD.new_project()
        g = FD.add_garment(doc, d)
        DZ = self.DZ
        good = [DZ.new_layer(k, "front") for k in ("shape", "stripes", "pattern", "trim", "text")]
        bad = [dict(DZ.new_layer("shape", "front"), h=0), {k: v for k, v in DZ.new_layer("trim", "front").items()
                                                            if k != "edge"}]
        g["layers"] = good + bad
        for k in ("wash", "lining", "colorways"):
            g.pop(k)
        out = FD.normalize(json.loads(json.dumps(doc)))["garments"][0]
        self.assertEqual([L["type"] for L in out["layers"]], ["shape", "stripes", "pattern", "trim", "text"])
        self.assertEqual(out["wash"], {"id": "none", "amount": 0.6})
        self.assertIsNone(out["lining"])
        self.assertEqual(out["colorways"], [])

    def test_colorways(self):
        d = CAT["hoodie"]
        g = FD.new_garment(d, color="#111111")
        st = self.DZ.add_layer(g, self.DZ.new_layer("stripes", "front", colors=["#FF0000", "#FFFFFF"]))
        FD.set_color(g, "#00FF00", "cuff_l")
        FD.set_lining(g, "#E8B04A")
        cw = FD.add_colorway(g, "Local")
        self.assertEqual(FD.colorway_swatches(cw)[:3], ["#111111", "#00FF00", "#E8B04A"])
        FD.set_color(g, "#FFFFFF")
        FD.set_color(g, "#0000FF", "hemband")
        FD.set_lining(g, None)
        st["colors"] = ["#000000", "#000000"]
        self.assertTrue(FD.apply_colorway(g, cw["id"]))
        self.assertEqual(g["material"]["color"], "#111111")
        self.assertEqual(g["pieces"]["cuff_l"]["color"], "#00FF00")
        self.assertNotIn("color", g["pieces"].get("hemband", {}), "lo que no estaba en la combinación sigue a la prenda")
        self.assertEqual(g["lining"], "#E8B04A")
        self.assertEqual(st["colors"], ["#FF0000", "#FFFFFF"])
        FD.rename_colorway(g, cw["id"], "Visitante")
        self.assertEqual(g["colorways"][0]["name"], "Visitante")
        FD.remove_colorway(g, cw["id"])
        self.assertFalse(FD.apply_colorway(g, cw["id"]))

    def test_wash_and_lining_in_the_looks(self):
        d = CAT["hoodie"]
        m = mesh("hoodie")
        g = FD.new_garment(d, color="#202020")
        FD.set_wash(g, "acid", 0.8)
        FD.set_lining(g, "#e8b04a")
        lk = FD.looks(g, d, m)
        self.assertEqual(lk["front"]["wash"], (FD.WASH_ID["acid"], 0.8))
        self.assertEqual(lk["label_in"]["wash"][0], 0, "la etiqueta no se lava")
        self.assertEqual(lk["hood_l"]["inside"], "#E8B04A")
        self.assertIsNone(lk["front"]["inside"])
        with self.assertRaises(ValueError):
            FD.set_wash(g, "lejia")

    def test_wash_renders_lighter(self):
        from PySide6.QtCore import QSize
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            d = CAT["sweat-crew"]
            m = FM.build(d, "M", spacing=16)
            g = FD.new_garment(d, color="#1A1A1A")
            opts = {"bg": "#5A5C61"}

            def lum():
                img = r.render(m, FD.looks(g, d, m), None, "front", QSize(120, 150), opts)
                return np.mean([img.pixelColor(x, y).lightness() for x in range(45, 76, 3) for y in range(50, 100, 4)])
            plain = lum()
            FD.set_wash(g, "faded", 1.0)
            self.assertGreater(lum(), plain + 25, "desteñido aclara la prenda")
        finally:
            r.close()


class SendToDtf(unittest.TestCase):
    """Fase 5: las zonas de impresión, compuestas desde las capas a tamaño real, a un trabajo de WS-DTF."""

    @classmethod
    def setUpClass(cls):
        _qapp()
        import fashion_design as DZ
        import fashion_dtf as FX
        cls.DZ, cls.FX = DZ, FX

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.defn = CAT["tee-sport"]
        self.doc = FD.new_project("Club")
        self.g = FD.add_garment(self.doc, self.defn)
        self.pcs = FG.pieces(self.defn, self.g["size"])
        DZ = self.DZ
        self.chest = DZ.add_layer(self.g, DZ.new_layer("shape", "front", shape="rect", color="#FF0000", w=100, h=60))
        DZ.place(self.chest, "chest", self.pcs)
        near = DZ.add_layer(self.g, DZ.new_layer("shape", "front", shape="round", color="#00FF00", w=40, h=40))
        near["x"], near["y"] = self.chest["x"] + 60, self.chest["y"]               # se toca con el del pecho
        far = DZ.add_layer(self.g, DZ.new_layer("shape", "front", shape="rect", color="#0000FF", w=50, h=50))
        far["x"], far["y"] = self.chest["x"], self.chest["y"] - 350                 # lejos: otra zona
        hidden = DZ.add_layer(self.g, DZ.new_layer("shape", "back", w=80, h=80))
        hidden["visible"] = False

    def test_zones_group_near_layers_and_skip_hidden(self):
        zs = self.FX.zones(self.g, self.pcs)
        self.assertEqual([z["piece"] for z in zs], ["front", "front"])
        self.assertEqual(len(zs[0]["layers"]), 2)              # pecho + el redondo de al lado
        self.assertEqual(len(zs[1]["layers"]), 1)
        self.assertGreater(zs[0]["bbox"][3], zs[1]["bbox"][3])  # de arriba abajo

    def test_zone_png_is_real_size_with_its_dpi(self):
        from PIL import Image
        out = self.FX.export_zones(self.cfg, self.doc, self.g, self.pcs, dpi=300)
        z = out[1]                                              # el cuadrado azul de 50 mm, solo
        self.assertAlmostEqual(z["size_mm"][0], 50, delta=0.5)
        with Image.open(z["path"]) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertAlmostEqual(im.size[0], 50 / 25.4 * 300, delta=3)
            self.assertAlmostEqual(float(im.info["dpi"][0]), 300, delta=0.5)
            a = np.asarray(im)
        self.assertGreater(a[a.shape[0] // 2, a.shape[1] // 2, 2], 200)   # azul en el centro
        self.assertEqual(int(a[a.shape[0] // 2, a.shape[1] // 2, 3]), 255)
        self.assertIn("escote", z["where"])

    def test_zone_is_clipped_to_the_seam(self):
        front = next(p for p in self.pcs if p["id"] == "front")
        big = self.DZ.add_layer(self.g, self.DZ.new_layer("shape", "back", w=3000, h=3000))
        back = next(p for p in self.pcs if p["id"] == "back")
        z = next(z for z in self.FX.zones(self.g, self.pcs) if big["id"] in z["layers"])
        x0, y0, x1, y1 = P.bbox(back)
        self.assertGreaterEqual(z["bbox"][0], x0 - 0.01)
        self.assertLessEqual(z["bbox"][2], x1 + 0.01)
        img = self.FX.render_zone(self.g, back, z, 20)
        self.assertEqual(img.pixelColor(0, 0).alpha(), 0)   # esquina fuera de la pieza (hombro): transparente
        self.assertIsNotNone(front)

    def test_send_creates_a_job_and_resend_updates_it(self):
        import dtf.model as DM
        from dtf.store import STORE
        job, zs = self.FX.send(self.cfg, self.doc, self.g, self.defn, qty=2)
        self.assertEqual(len(job["designs"]), 2)
        d = job["designs"][0]
        self.assertEqual(d["origin"]["kind"], "fashion")
        self.assertEqual(d["origin"]["garment"], self.g["id"])
        self.assertEqual(d["qty"], 2)
        self.assertEqual(STORE.load(self.cfg, job["id"])["designs"][0]["asset"], d["asset"])
        self.assertIn(job["id"], [j["id"] for j in self.FX.open_jobs(self.cfg)])
        # mover el arte y reenviar solo una zona al mismo trabajo: no duplica y el vínculo queda al día
        self.DZ.set_width(self.chest, self.chest["w"] + 40)
        job2, _ = self.FX.send(self.cfg, self.doc, self.g, self.defn, selected=[zs[0]["id"]], job_id=job["id"], qty=5)
        self.assertEqual(len(job2["designs"]), 2)
        d2 = DM.design(job2, d["id"])
        self.assertGreater(d2["size_mm"][0], d["size_mm"][0])
        self.assertEqual(d2["qty"], 5)
        self.assertEqual(set(DM.links(job2).values()), {"ok"})

    def test_nothing_to_print(self):
        g = FD.add_garment(self.doc, self.defn)
        with self.assertRaises(ValueError):
            self.FX.send(self.cfg, self.doc, g, self.defn)

    def test_dialog_sends_the_checked_zones(self):
        from PySide6.QtCore import Qt
        import fashion_dtf_ui as XU
        dlg = XU.SendDialog(self.cfg, self.doc, self.g, self.defn)
        self.assertEqual(dlg.list.count(), 2)
        dlg.list.item(1).setCheckState(Qt.Unchecked)
        dlg._send()
        self.assertEqual(len(dlg.result_job["designs"]), 1)
        dlg.close()


class SvgDrop(unittest.TestCase):
    """Un SVG soltado en el patrón entra como arte, y saneado: lo de fuera no se guarda tal cual."""
    SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="200" '
           'height="100" viewBox="0 0 200 100" onload="alert(1)"><script>alert(2)</script>'
           '<image xlink:href="http://example.com/x.png" width="10" height="10"/>'
           '<rect x="10" y="10" width="180" height="80" fill="#C8102E"/></svg>')

    def test_import_keeps_a_clean_copy(self):
        _qapp()
        import fashion_design as DZ
        with tempfile.TemporaryDirectory() as cfg:
            src = os.path.join(cfg, "logo.svg")
            with open(src, "w", encoding="utf-8") as f:
                f.write(self.SVG)
            L = DZ.new_layer("image", "front", **DZ.import_asset(cfg, src))
            with open(L["src"], encoding="utf-8") as f:
                kept = f.read()
            for bad in ("<script", "onload", "example.com"):
                self.assertNotIn(bad, kept)
            self.assertIn("#C8102E".lower(), kept.lower())
            self.assertEqual(L["orig"], os.path.abspath(src), "recuerda el original para «cambió»")
            img = DZ.layer_image(L, 200)
            self.assertFalse(img.isNull())
            self.assertGreater(img.pixelColor(img.width() // 2, img.height() // 2).red(), 150)
            bad = os.path.join(cfg, "malo.svg")
            with open(bad, "w", encoding="utf-8") as f:
                f.write('<!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>')
            with self.assertRaises(ValueError):
                DZ.import_asset(cfg, bad)

    def test_canvas_accepts_svg_drop(self):
        _qapp()
        from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
        from PySide6.QtGui import QDropEvent
        import fashion_canvas as FC
        with tempfile.TemporaryDirectory() as cfg:
            src = os.path.join(cfg, "logo.svg")
            with open(src, "w", encoding="utf-8") as f:
                f.write(self.SVG)
            cv = FC.PatternCanvas()
            cv.resize(900, 700)
            cv.set_garment(FG.pieces(CAT["tee-classic"], "M"), {}, [], refit=True)
            cv.fit()
            got = []
            cv.filesDropped.connect(lambda paths, pid, x, y: got.append((paths, pid)))
            md = QMimeData()
            md.setUrls([QUrl.fromLocalFile(src)])
            at = QPointF(*cv.to_screen("front", [(0.0, 400.0)])[0])
            cv.dropEvent(QDropEvent(at, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
            self.assertEqual([([os.path.normpath(p) for p in ps], pid) for ps, pid in got], [([src], "front")])


class OpenPath(unittest.TestCase):
    """`FashionView.open_path`: el punto de entrada para abrir un .pffashion desde el Shell, Library o Windows."""
    def test_resolve_never_overwrites(self):
        with tempfile.TemporaryDirectory() as cfg:
            d = FD.new_project("Club")
            FD.save(cfg, d, version=False)
            self.assertEqual(FD.resolve_path(cfg, FD.path_of(cfg, d["id"])), (d["id"], ""))
            out = os.path.join(cfg, "fuera")
            os.makedirs(out)
            same = os.path.join(out, "club.pffashion")
            with open(same, "w", encoding="utf-8") as f:
                json.dump(FD.read(FD.path_of(cfg, d["id"])), f)
            self.assertEqual(FD.resolve_path(cfg, same)[0], d["id"], "la misma: se abre la tuya")
            other = copy.deepcopy(FD.read(same))
            other["name"], other["modified"] = "Club (de otro PC)", other["modified"] + 60
            with open(same, "w", encoding="utf-8") as f:
                json.dump(other, f)
            pid, note = FD.resolve_path(cfg, same)
            self.assertNotEqual(pid, d["id"], "otra con el mismo id entra como copia")
            self.assertTrue(note)
            self.assertEqual(FD.read(FD.path_of(cfg, d["id"]))["name"], "Club", "la tuya no se toca")
            new = FD.new_project("Nueva")
            p = os.path.join(out, "nueva.pffashion")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(new, f)
            self.assertEqual(FD.resolve_path(cfg, p), (new["id"], ""))
            self.assertTrue(os.path.exists(FD.path_of(cfg, new["id"])), "se trae a tus proyectos")
            bad = os.path.join(out, "roto.pffashion")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("{no")
            with self.assertRaises(ValueError):
                FD.resolve_path(cfg, bad)

    def test_view_opens_a_file(self):
        _qapp()
        import fashion as F
        with tempfile.TemporaryDirectory() as cfg:
            v = F.FashionView(cfg)
            d = FD.new_project("Fuera")
            p = os.path.join(cfg, "fuera.pffashion")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f)
            self.assertTrue(v.open_path(p, quiet=True))
            self.assertEqual(v.doc["id"], d["id"])
            self.assertFalse(v.open_path(os.path.join(cfg, "no.pffashion"), quiet=True))
            self.assertEqual(v.doc["id"], d["id"], "si falla, sigue lo que había")


class VectorizedSource(unittest.TestCase):
    """La capa de «Vector…» guarda de qué foto sale (`vectorized`), como Vector, Graphics y Edits: Library la
    enlaza como «sale de»."""
    def test_add_vectorized_records_the_photo(self):
        _qapp()
        from unittest import mock
        import fashion as F
        import vectorize_ui as VU
        from ai_core import vectorize as AV
        with tempfile.TemporaryDirectory() as cfg:
            photo = os.path.join(cfg, "logo.png")
            from PySide6.QtGui import QColor, QImage
            im = QImage(64, 64, QImage.Format_ARGB32)
            im.fill(QColor("#C8102E"))
            im.save(photo)
            svg = os.path.join(cfg, "logo.svg")
            with open(svg, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
                        '<rect width="64" height="64" fill="#C8102E"/></svg>')
            eng = mock.Mock()
            eng.import_as.return_value = {"path": svg}
            eng.record.return_value = {"profile": "logo"}
            v = F.FashionView(cfg)
            v.set_doc(FD.new_project("Club"), new=True)
            g = FD.new_garment(CAT["tee-classic"])
            v.doc["garments"].append(g)
            v.cur = lambda: g
            with mock.patch.object(F.QFileDialog, "getOpenFileName", return_value=(photo, "")), \
                    mock.patch.object(VU, "convert_to_vector", return_value=("place", "job1")), \
                    mock.patch.object(AV, "get_engine", return_value=eng):
                v.add_vectorized()
            L = g["layers"][-1]
            self.assertEqual(L["vectorized"], {"job": "job1", "source": os.path.abspath(photo), "profile": "logo"})
            FD.save(cfg, v.doc, version=False)
            again = FD.read(FD.path_of(cfg, v.doc["id"]))
            self.assertEqual(again["garments"][-1]["layers"][-1]["vectorized"]["source"], os.path.abspath(photo),
                             "se guarda con el proyecto")


class GraphicsArt(unittest.TestCase):
    """Un diseño de Graphics como arte enlazado de una prenda (enlace_modulos R3): se pinta a 300 ppp sin el fondo
    de la página, avisa solo si cambia lo que se ve y «Actualizar» lo vuelve a pintar."""

    @staticmethod
    def _design(folder, fill="#C8102E", bg="#FFFFFF"):
        import graphics_engine as G
        d = G.new_design(400, 200, name="Escudo del club", bg=bg)
        d["elements"].append({"id": G.new_id(), "type": "shape", "shape": "rect", "x": 100, "y": 50, "w": 200,
                              "h": 100, "fill": fill})
        return G, d, G.save(d, folder)

    @staticmethod
    def _px(src, fx, fy):
        from PySide6.QtGui import QImage
        im = QImage(src)
        return im.width(), im.pixelColor(int(im.width() * fx), int(im.height() * fy))

    def test_render_link_and_update(self):
        _qapp()
        import fashion_design as DZ
        with tempfile.TemporaryDirectory() as cfg:
            G, d, path = self._design(cfg)
            f = DZ.import_design(cfg, path, vector=False)
            self.assertEqual((f["design"]["page"], f["design"]["format"]), (0, "png"))
            self.assertEqual(f["sha"], DZ.design_sig(path))
            w, c = self._px(f["src"], 0.5, 0.5)
            self.assertEqual(w, round(400 * 300 / 96))
            self.assertEqual(c.name(), "#c8102e")
            self.assertEqual(self._px(f["src"], 0.05, 0.05)[1].alpha(), 0, "el fondo de la página no se estampa")
            self.assertEqual(f["design"]["w_mm"], round(400 / 96 * 25.4, 2))
            L = DZ.new_layer("image", "front", name=DZ.design_name(path), **f)
            self.assertEqual(L["name"], "Escudo del club")
            self.assertFalse(DZ.original_changed(L))
            # guardarlo otra vez sin cambiar lo que se ve (fecha, página activa) no avisa
            d["page"] = 0
            G.save(d, cfg)
            os.utime(path, (L["orig_mtime"] + 5, L["orig_mtime"] + 5))
            self.assertFalse(DZ.original_changed(L))
            # cambiar el diseño en Graphics sí
            d["elements"][0]["fill"] = "#1040C0"
            G.save(d, cfg)
            os.utime(path, (L["orig_mtime"] + 10, L["orig_mtime"] + 10))
            self.assertTrue(DZ.original_changed(L))
            old = L["src"]
            DZ.update_from_original(cfg, L)
            self.assertNotEqual(L["src"], old)
            im = DZ.layer_image(L, 400)     # al actualizar vuelve a elegir: ahora es todo vector → SVG
            self.assertEqual((L["design"]["format"], im.pixelColor(200, 100).name()), ("svg", "#1040c0"))
            self.assertFalse(DZ.original_changed(L))
            self.assertTrue(os.path.exists(old), "la copia de antes sigue (otro proyecto puede usarla)")

    def test_all_vector_page_goes_as_svg(self):
        """Formas y textos lisos → SVG con los textos en contornos (DTF y la ficha lo escriben en vectores); con una
        foto o un efecto de texto, PNG."""
        _qapp()
        import fashion_design as DZ
        with tempfile.TemporaryDirectory() as cfg:
            G, d, path = self._design(cfg)
            d["elements"].append(dict(G.base_el("text", 20, 10, 300, 40), text="CLUB", size=30, color="#112233",
                                      font="Arial"))
            G.save(d, cfg)
            f = DZ.import_design(cfg, path)
            self.assertEqual(f["design"]["format"], "svg")
            self.assertTrue(f["src"].endswith(".svg"))
            with open(f["src"], encoding="utf-8") as fh:
                svg = fh.read()
            self.assertIn('width="400" height="200"', svg, "la proporción exacta de la página")
            self.assertNotIn("<text", svg, "textos en contornos")
            L = DZ.new_layer("image", "front", **f)
            self.assertTrue(DZ.is_vector(L))
            self.assertEqual(DZ.source_size(L), (512.0, 256.0))
            im = DZ.layer_image(L, 400)
            self.assertEqual(im.pixelColor(im.width() // 2, im.height() * 6 // 10).name(), "#c8102e")
            self.assertEqual(im.pixelColor(2, im.height() - 2).alpha(), 0)
            # un efecto de texto o una foto → PNG; lo oculto no cuenta
            d["elements"][-1]["tfx"] = {"type": "neon"}
            G.save(d, cfg)
            self.assertEqual(DZ.import_design(cfg, path)["design"]["format"], "png")
            d["elements"][-1].pop("tfx")
            d["elements"].append(G.base_el("image", 0, 0, 50, 50, path=""))
            G.save(d, cfg)
            self.assertEqual(DZ.import_design(cfg, path)["design"]["format"], "png")
            d["elements"][-1]["hidden"] = True
            G.save(d, cfg)
            self.assertEqual(DZ.import_design(cfg, path)["design"]["format"], "svg")

    def test_keep_background_and_not_a_design(self):
        _qapp()
        import fashion_design as DZ
        with tempfile.TemporaryDirectory() as cfg:
            _, _, path = self._design(cfg, bg="#00FF00")
            f = DZ.import_design(cfg, path, keep_bg=True)
            self.assertEqual(self._px(f["src"], 0.05, 0.05)[1].name(), "#00ff00")
            self.assertTrue(f["design"]["keep_bg"])
            bad = os.path.join(cfg, "otro.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write('{"a": 1}')
            with self.assertRaises(ValueError):
                DZ.import_design(cfg, bad)

    def test_open_path_adds_to_garment(self):
        _qapp()
        import fashion as F
        with tempfile.TemporaryDirectory() as cfg:
            _, _, path = self._design(cfg)
            v = F.FashionView(cfg)
            v.set_doc(FD.new_project("Club"), new=True)
            g = FD.new_garment(CAT["tee-classic"])
            v.doc["garments"].append(g)
            v.cur = lambda: g
            self.assertTrue(v.open_path(path, quiet=True))
            L = g["layers"][-1]
            self.assertEqual((L["type"], L["piece"], L["orig"]), ("image", "front", os.path.abspath(path)))
            self.assertIn("design", L)
            v.cur = lambda: None
            self.assertFalse(v.open_path(path, quiet=True), "sin prenda no se añade")

    def test_graphics_to_garment_goes_through_the_shell(self):
        _qapp()
        import graphics
        import graphics_engine as G
        calls = []
        with tempfile.TemporaryDirectory() as cfg:
            d = G.new_design(400, 200)
            d["elements"].append({"id": G.new_id(), "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 10,
                                  "h": 10, "fill": "#000000"})

            class Fake:
                ddir = cfg

                def __init__(self):
                    self.d = d

                def save_now(self):
                    G.save(self.d, cfg)

                def open_in(self, *a):
                    calls.append(a)
                    return True

            self.assertTrue(graphics.GraphicsView.to_garment(Fake()))
            self.assertEqual(calls, [("fashion", os.path.join(cfg, d["id"] + ".json"), "graphics", True)])
            from actions import registry as R
            R.load_builtin()
            self.assertEqual(R.get("graphics.file.to_garment").env, "graphics")


if __name__ == "__main__":
    unittest.main()


class ToMobile(unittest.TestCase):
    """Fase 6: la prenda caída a `.pfgarment` para PhootFlow Pro y lo cambiado allí de vuelta."""

    @classmethod
    def setUpClass(cls):
        _qapp()
        import fashion_design as DZ
        import fashion_mobile as MO
        cls.DZ, cls.MO = DZ, MO
        cls.defn = CAT["hoodie"]
        cls.mesh = FM.build(cls.defn, "M", spacing=16)

    def setUp(self):
        DZ = self.DZ
        self.cfg = tempfile.mkdtemp()
        self.doc = FD.new_project("Colección")
        self.g = FD.add_garment(self.doc, self.defn)
        pcs = FG.pieces(self.defn, self.g["size"])
        self.text = DZ.add_layer(self.g, DZ.new_layer("text", "front", text="CLUB", arc=20, color="#C8102E"))
        DZ.place(self.text, "chest", pcs)
        self.text["rot"] = 15.0
        self.star = DZ.add_layer(self.g, DZ.new_layer("shape", "back", shape="star", w=120, h=80, color="#1D3557"))
        self.trim = DZ.add_layer(self.g, DZ.new_layer("trim", "cuff_l", edge="top", width=10))
        FD.add_colorway(self.g, "Original")
        self.data = self.MO.export_garment(self.doc, self.g, self.defn, self.mesh)

    def test_file_holds_the_mesh_and_the_art(self):
        MO = self.MO
        h, blob = MO.unpack(self.data)
        self.assertEqual(h["garment"]["id"], self.g["id"])
        self.assertEqual(len(h["pieces"]), len(self.mesh["pieces"]))
        for p in h["pieces"]:
            n = p["count"]
            self.assertEqual(p["pos"][1], n * 12)
            self.assertEqual(p["uv"][1], n * 8)
            self.assertEqual(p["edge"][1], n * 2)
            self.assertEqual(p["tri"][1], p["tris"] * 3 * (2 if p["index"] == "u16" else 4))
            self.assertEqual(p["pos"][0] % 4, 0)                         # alineado para Float32Array
            pos = np.frombuffer(MO.chunk(blob, p["pos"]), np.float32).reshape(-1, 3)
            self.assertTrue(np.allclose(pos, self.mesh["pieces"][p["id"]]["pos"], atol=1e-3))
        pocket = next(p for p in h["pieces"] if p["id"] == "pocket")
        self.assertEqual(set(pocket["levels"]), set(FS.WRINKLE))     # los bolsillos van ya colocados
        by = {L["id"]: L for L in h["layers"]}
        self.assertEqual(set(by), {self.text["id"], self.star["id"], self.trim["id"]})
        self.assertTrue(by[self.trim["id"]]["fixed"])
        star = by[self.star["id"]]
        self.assertFalse(star["fixed"])
        self.assertEqual(star["box"], [-60.0, -40.0, 60.0, 40.0])     # su marco, sin girar ni mover
        from PySide6.QtGui import QImage
        img = QImage.fromData(MO.chunk(blob, star["png"]), "PNG")
        self.assertAlmostEqual(img.width() / img.height(), 1.5, delta=0.03)
        self.assertEqual(h["state"]["layers"][self.text["id"]]["rot"], 15.0)

    def test_changes_from_the_phone_come_back(self):
        MO = self.MO
        h, blob = MO.unpack(self.data)
        h["state"]["color"] = "#1d3557"
        h["state"]["pieces"] = {"hood_l": "#FFFFFF"}
        h["state"]["wash"] = {"id": "vintage", "amount": 0.5}
        h["state"]["lining"] = "#C8102E"
        h["state"]["wrinkles"] = "strong"
        st = h["state"]["layers"]
        st[self.text["id"]].update(x=st[self.text["id"]]["x"] + 25, rot=0)
        st[self.star["id"]]["visible"] = False
        st[self.trim["id"]]["x"] = 999                                  # los ribetes no se mueven
        st["no-existe"] = {"x": 1}
        png = MO.chunk(blob, h["layers"][0]["png"])
        extra = bytearray(blob)
        extra += b"\0" * (-len(extra) % 4)
        h["added"] = [{"piece": "back", "name": "Logo", "img": [len(extra), len(png)], "x": 0, "y": 300, "w": 90, "rot": 0},
                      {"piece": "back", "name": "Roto", "img": [0, 4], "x": 0, "y": 0, "w": 10, "rot": 0}]
        extra += png
        x0 = self.text["x"]
        g, done = MO.apply_changes(self.cfg, self.doc, MO.pack(h, bytes(extra)))
        self.assertIs(g, self.g)
        self.assertEqual(g["material"]["color"], "#1D3557")
        self.assertEqual(g["pieces"]["hood_l"]["color"], "#FFFFFF")
        self.assertEqual(g["wash"], {"id": "vintage", "amount": 0.5})
        self.assertEqual(g["lining"], "#C8102E")
        self.assertEqual(g["view"]["wrinkles"], "strong")
        self.assertAlmostEqual(self.text["x"], x0 + 25)
        self.assertEqual(self.text["rot"], 0.0)
        self.assertFalse(self.star["visible"])
        self.assertNotEqual(self.trim.get("x"), 999)
        added = [L for L in self.DZ.layers(g) if L["name"] == "Logo"]
        self.assertEqual(len(added), 1)                                  # la dañada no entra
        self.assertTrue(os.path.exists(added[0]["src"]))
        self.assertEqual((added[0]["piece"], added[0]["w"]), ("back", 90.0))
        self.assertIn("1 imagen nueva", done)
        # traerlo otra vez no cambia nada más que volver a añadir: lo ya puesto no se repite como cambio
        _, again = MO.apply_changes(self.cfg, self.doc, self.MO.export_garment(self.doc, g, self.defn, self.mesh))
        self.assertEqual(again, [])

    def test_colorway_and_wrong_files(self):
        MO = self.MO
        FD.set_color(self.g, "#00FF00")
        h, blob = MO.unpack(self.data)
        h["colorway"] = self.g["colorways"][0]["id"]
        _, done = MO.apply_changes(self.cfg, self.doc, MO.pack(h, blob))
        self.assertEqual(self.g["material"]["color"], "#F4F4F1")
        self.assertTrue(done[0].startswith("Combinación «Original»"))
        with self.assertRaises(ValueError):
            MO.unpack(b"no es una prenda")
        other = FD.new_project("Otro")
        with self.assertRaises(ValueError):
            MO.apply_changes(self.cfg, other, self.data)
        h["version"] = MO.VERSION + 1
        with self.assertRaisesRegex(ValueError, "más nueva"):
            MO.unpack(MO.pack(h, blob))


class GroupedUndo(unittest.TestCase):
    def test_typing_in_a_field_is_one_step(self):
        import time as _t
        from fashion import GroupedHistory
        doc = {"w": 1}
        h = GroupedHistory(doc)
        h.hold = "w-a"
        for v in (12, 120, 1200):
            doc["w"] = v
            h._last_t -= 5            # más de merge_s entre tecla y tecla
            h.commit(doc, "Ancho", "w-a")
        self.assertEqual(len(h.undo_stack), 1)
        h.hold = None
        doc["w"] = 7
        h._last_t -= 5
        h.commit(doc, "Ancho", "w-a")
        self.assertEqual(len(h.undo_stack), 2)
        self.assertEqual(h.undo()["w"], 1200)
        self.assertIsNone(h.hold)


class LabelShape(unittest.TestCase):
    def test_shape_cuts_the_label_everywhere_but_the_mesh(self):
        import fashion_pattern as P
        d = CAT["hoodie"]
        g = FD.new_garment(d)
        plain = {p["id"]: p for p in FD.garment_pieces(g, d)}
        rect = FD.label_rect(plain["label_in"])
        for shape, _n in FD.LABEL_SHAPES:
            poly = np.array(FD.label_poly(shape, rect))
            u = (poly[:, 0] - rect[0]) / (rect[2] - rect[0])
            t = (rect[3] - poly[:, 1]) / (rect[3] - rect[1])
            self.assertTrue(FD.inside_label(shape, u, t).all(), shape)
            self.assertTrue(FD.inside_label(shape, 0.5, 0.05), shape + ": la costura de arriba sigue")
        self.assertFalse(FD.inside_label("pennant", 0.5, 0.9))
        self.assertFalse(FD.inside_label("oval", 0.02, 0.02))
        with self.assertRaises(ValueError):
            FD.set_label_shape(g, "estrella")
        FD.set_label_shape(g, "pennant")
        shaped = {p["id"]: p for p in FD.garment_pieces(g, d)}
        self.assertTrue(np.allclose(P.outline(shaped["front"]), P.outline(plain["front"])))
        a0, a1 = abs(P.area(P.outline(plain["label_in"]))), abs(P.area(P.outline(shaped["label_in"])))
        self.assertAlmostEqual(a1 / a0, 0.85, delta=0.01)
        self.assertGreater(P.area(P.outline(shaped["label_in"])), 0, "antihoraria, como las demás")
        m = FM.build(d, "M", spacing=16)
        lk = FD.looks(g, d, m)
        self.assertEqual(lk["label_in"]["cut"][0], FD.LABEL_ID["pennant"])
        self.assertNotIn("cut", lk["front"])

    def test_viewer_draws_the_cut_label(self):
        _qapp()
        from PySide6.QtCore import QSize
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            d = CAT["tee-classic"]
            m = FM.build(d, "M", spacing=16)
            g = FD.new_garment(d)
            FD.set_label_shape(g, "oval")
            img = r.render(m, FD.looks(g, d, m), None, "back", QSize(120, 150), {"bg": "#5A5C61"})
            self.assertFalse(img.isNull())
        finally:
            r.close()


class Gobos(unittest.TestCase):
    def test_spot_shows_on_a_dark_plain_background(self):
        _qapp()
        from PySide6.QtCore import QSize
        import fashion_gl as GL
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            d = CAT["tee-classic"]
            m = FM.build(d, "M", spacing=16)
            lk = FD.looks(FD.new_garment(d), d, m)
            size = QSize(160, 200)
            base = r.render(m, lk, None, "front", size, {"bg": "#16171A"})
            spot = r.render(m, lk, None, "front", size, {"bg": "#16171A", "gobo": "Foco"})
            for name in ("Palmera", "Ramas"):
                self.assertFalse(r.render(m, lk, None, "front", size, {"gobo": name, "scene": "Papel blanco"}).isNull())
        finally:
            r.close()
        gain = []                                      # fondo (oscuro sin foco) cerca del centro
        for y in range(0, 200, 4):
            for x in range(0, 160, 4):
                if base.pixelColor(x, y).lightness() < 40 and (x - 80) ** 2 + (y - 90) ** 2 < 70 ** 2:
                    gain.append(spot.pixelColor(x, y).lightness() - base.pixelColor(x, y).lightness())
        self.assertTrue(gain)
        self.assertGreater(sum(gain) / len(gain), 10, "el charco de luz del foco se ve sobre el fondo oscuro")


class WrapAcrossSeams(unittest.TestCase):
    """Fleco de la fase 2: un arte que pasa por el costado sigue en la espalda (y sale en su zona de DTF)."""

    def test_art_follows_the_side_seam(self):
        _qapp()
        import fashion_design as DZ
        import fashion_dtf as FX
        import fashion_pattern as P
        d = CAT["tee-classic"]
        pcs = FG.pieces(d, "M")
        by = {p["id"]: p for p in pcs}
        side = np.asarray(P.edge(by["front"], "side_r"), float)
        x_side, y_mid = float(side[:, 0].mean()), float(side[:, 1].mean())
        g = {}
        L = DZ.add_layer(g, DZ.new_layer("shape", "front", x=x_side, y=y_mid, w=120.0, h=80.0, color="#C8102E"))
        self.assertIsNone(DZ.art_textures(g, pcs)["back"], "sin «seguir», la espalda no lleva nada")
        self.assertEqual([z["piece"] for z in FX.zones(g, pcs)], ["front"])
        L["wrap"] = True
        self.assertEqual(DZ.affected_pieces(L, pcs), {"front", "back"})
        tex = DZ.art_textures(g, pcs)
        img, rect = tex["back"]
        # lo que sobresale del costado derecho del delantero cae junto al costado izquierdo de la espalda
        bs = np.asarray(P.edge(by["back"], "side_l"), float)
        ppm = img.width() / (rect[2] - rect[0])
        px = int((float(bs[:, 0].mean()) + 20.0 * np.sign(-float(bs[:, 0].mean())) - rect[0]) * ppm)
        py = int((rect[3] - y_mid) * ppm)
        self.assertGreater(img.pixelColor(px, py).alpha(), 200)
        zs = FX.zones(g, pcs)
        self.assertEqual(sorted(z["piece"] for z in zs), ["back", "front"])
        zb = next(z for z in zs if z["piece"] == "back")
        self.assertIn(L["id"], zb["wrap"])
        out = FX.render_zone(g, by["back"], zb, 100)
        self.assertGreater(out.width(), 5)
        w_back = zb["bbox"][2] - zb["bbox"][0]
        zf = next(z for z in zs if z["piece"] == "front")
        FX.render_zone(g, by["front"], zf, 100)
        w_front = zf["bbox"][2] - zf["bbox"][0]
        self.assertAlmostEqual(w_back + w_front, 120.0, delta=4.0, msg="las dos mitades suman el ancho")
        self.assertIn(("sleeve_l", "under_r", "sleeve_l", "under_l"), DZ.seam_pairs(pcs))
        hood = FG.pieces(CAT["hoodie"], "M")
        self.assertFalse([s for s in DZ.seam_pairs(hood) if s[1] == "seam"], "la costura curva de la capucha no")


class VectorZones(unittest.TestCase):
    def test_vector_zone_also_goes_out_as_svg_and_pdf(self):
        _qapp()
        import re
        import fashion_design as DZ
        import fashion_dtf as FX
        d = CAT["tee-classic"]
        pcs = FG.pieces(d, "M")
        with tempfile.TemporaryDirectory() as cfg:
            doc = FD.new_project("Vectores")
            g = FD.add_garment(doc, d)
            DZ.add_layer(g, DZ.new_layer("shape", "front", x=0.0, y=380.0, w=160.0, h=90.0, shape="star"))
            DZ.add_layer(g, DZ.new_layer("text", "front", text="PF", x=0.0, y=300.0, w=80.0))
            src = os.path.join(cfg, "logo.svg")
            with open(src, "w", encoding="utf-8") as f:
                f.write('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50" viewBox="0 0 100 50">'
                        '<rect width="100" height="50" fill="#1D3557"/></svg>')
            DZ.add_layer(g, DZ.new_layer("image", "back", x=0.0, y=380.0, w=120.0, **DZ.import_asset(cfg, src)))
            png = os.path.join(cfg, "foto.png")
            _two_tone_png(png)
            DZ.add_layer(g, DZ.new_layer("image", "back", x=0.0, y=100.0, w=100.0, **DZ.import_asset(cfg, png)))
            zs = {z["id"]: z for z in FX.export_zones(cfg, doc, g, pcs, folder=os.path.join(cfg, "out"))}
            front = zs["front-1"]
            self.assertTrue(os.path.exists(front["svg"]) and os.path.exists(front["pdf"]))
            with open(front["svg"], encoding="utf-8") as f:
                svg = f.read()
            self.assertNotIn("<image", svg, "todo en trazados")
            self.assertIn('clip-path="url(#pf-seam)"', svg)
            wmm = float(re.search(r'width="([0-9.]+)mm"', svg).group(1))
            self.assertAlmostEqual(wmm, front["size_mm"][0], delta=0.2)
            with open(front["pdf"], "rb") as f:
                pdf = f.read()
            self.assertTrue(pdf.startswith(b"%PDF"))
            self.assertNotIn(b"/Subtype /Image", pdf)
            logo = next(z for z in zs.values() if z["piece"] == "back" and z["bbox"][3] > 300)
            with open(logo["svg"], encoding="utf-8") as f:
                self.assertNotIn("<image", f.read(), "el SVG sigue siendo vectorial")
            photo = next(z for z in zs.values() if z["piece"] == "back" and z["bbox"][3] < 300)
            self.assertNotIn("svg", photo, "con una foto, solo PNG")


class Shots(unittest.TestCase):
    def test_product_shots_and_4k_view(self):
        _qapp()
        import fashion_design as DZ
        import fashion_gl as GL
        import fashion_shots as SH
        r = GL.OffscreenRenderer()
        if not r.ok:
            self.skipTest("sin OpenGL 3.3: " + str(r.err))
        try:
            d = CAT["tee-classic"]
            m = FM.build(d, "M", spacing=16)
            pcs = FG.pieces(d, "M")
            g = FD.new_garment(d, color="#1D3557")
            DZ.add_layer(g, DZ.new_layer("shape", "front", x=0.0, y=380.0, w=160.0, h=90.0, color="#C8102E"))
            self.assertGreaterEqual(SH.art_ppm(m, 3840), 4.0)
            self.assertEqual(SH.art_ppm(m, 100), DZ.PPM_VIEW)
            shots = SH.product_shots(r, g, d, m, pcs, long_side=500)
            self.assertEqual([n for n, _ in shots], ["frente", "perfil", "espalda"])
            img = shots[0][1]
            self.assertEqual((img.width(), img.height()), (400, 500))
            self.assertGreater(img.pixelColor(4, 4).lightness(), 240, "fondo blanco")
            cam = GL.Camera()
            cam.yaw, cam.pitch = GL.VIEWS["three_quarter"]
            cam.fit(m["bbox"])
            v = SH.view_shot(r, g, d, m, pcs, cam, (300, 200), {"bg": "#16171A"}, long_side=600)
            self.assertEqual((v.width(), v.height()), (600, 400))
            with tempfile.TemporaryDirectory() as tmp:
                a = SH.save_all(shots[:1], tmp, "Camiseta")
                b = SH.save_all(shots[:1], tmp, "Camiseta")
                self.assertNotEqual(a, b, "no pisa lo que ya había")
        finally:
            r.close()


class TechPack(unittest.TestCase):
    def test_sheet_per_technique(self):
        _qapp()
        import fashion_design as DZ
        import fashion_techpack as TP
        d = CAT["tee-classic"]
        doc = FD.new_project("Club")
        g = FD.add_garment(doc, d)
        g["material"]["color"] = "#1D3557"
        DZ.add_layer(g, DZ.new_layer("shape", "front", x=60.0, y=420.0, w=70.0, h=70.0, color="#FFD166"))
        DZ.add_layer(g, DZ.new_layer("text", "back", text="10", x=0.0, y=330.0, w=180.0, color="#FFFFFF",
                                     outline="#C8102E", outline_w=6.0))
        DZ.add_layer(g, DZ.new_layer("text", "back", text="GARCÍA", x=0.0, y=470.0, w=200.0, color="#FFFFFF"))
        DZ.add_layer(g, DZ.new_layer("text", "back", text="club", x=0.0, y=150.0, w=12.0, color="#FFFFFF"))
        scr = TP.summary(doc, g, d, "screen")
        num = next(z for z in scr["zones"] if "#C8102E" in z["colors"])
        self.assertEqual(num["screens"], 3, "blanco, rojo y la base blanca en prenda oscura")
        emb = TP.summary(doc, g, d, "embroidery")
        self.assertTrue(all(z["stitches"] > 0 for z in emb["zones"]))
        self.assertTrue(any("5 mm" in w for w in emb["warnings"]), "texto demasiado pequeño para bordar")
        sub = TP.summary(doc, g, d, "sublimation")
        self.assertTrue(any("poliéster" in w for w in sub["warnings"]))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ficha.pdf")
            s = TP.export(path, doc, g, d, "dtf")
            with open(path, "rb") as f:
                pdf = f.read()
            self.assertTrue(pdf.startswith(b"%PDF"))
            import re
            self.assertEqual(len(re.findall(rb"/Type\s*/Page(?!s)", pdf)), 3 + len(s["zones"]))
        pages = TP.preview(doc, g, d, "dtf", width=200)
        self.assertEqual(len(pages), 3 + len(s["zones"]))
        with self.assertRaises(ValueError):
            TP.summary(doc, g, d, "vinilo")

    def test_technique_chosen_per_art(self):
        """La técnica elegida en la barra de arte (`L["tech"]`, FashionMezcla) manda en su zona: la ficha mezcla
        técnicas y «Enviar a DTF» deja sin marcar lo que no es DTF."""
        _qapp()
        import fashion_design as DZ
        import fashion_dtf as FX
        import fashion_dtf_ui as FXU
        import fashion_techpack as TP
        d = CAT["tee-classic"]
        doc = FD.new_project("Club")
        g = FD.add_garment(doc, d)
        DZ.add_layer(g, DZ.new_layer("shape", "front", x=60.0, y=420.0, w=70.0, h=70.0, color="#FFD166",
                                     tech="embroidery"))
        DZ.add_layer(g, DZ.new_layer("text", "back", text="10", x=0.0, y=330.0, w=180.0, color="#C8102E"))
        s = TP.summary(doc, g, d, "dtf")
        self.assertEqual(sorted(z["technique"] for z in s["zones"]), ["dtf", "embroidery"])
        self.assertEqual(s["techniques"], ["dtf", "embroidery"])
        self.assertTrue(all(z["stitches"] > 0 for z in s["zones"] if z["technique"] == "embroidery"))
        self.assertEqual(TP.summary(doc, g, d, "screen")["techniques"], ["screen", "embroidery"])
        with tempfile.TemporaryDirectory() as tmp:
            TP.export(os.path.join(tmp, "ficha.pdf"), doc, g, d, "dtf")
        try:
            import dtf.model  # noqa: F401  («Enviar a DTF» necesita el workspace DTF)
        except ImportError:
            self.skipTest("sin dtf/")
        with tempfile.TemporaryDirectory() as cfg:
            dlg = FXU.SendDialog(cfg, doc, g, d)
            checked = {dlg.list.item(i).data(FXU.Qt.UserRole): dlg.list.item(i).checkState() == FXU.Qt.Checked
                       for i in range(dlg.list.count())}
            tech = {z["id"]: FX.zone_tech(g, z) for z in dlg.zones}
            self.assertEqual(checked, {k: t is None for k, t in tech.items()})
            self.assertFalse(dlg.all.isChecked())
