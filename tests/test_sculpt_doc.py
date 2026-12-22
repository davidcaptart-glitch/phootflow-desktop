"""SCULPT: del dibujo por capas al documento, y qué se rehace al cambiar una parte."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtGui import QGuiApplication

import vector_model as VM
from sculpt import doc as D
from sculpt import mesh as M
from sculpt import source as S
from sculpt.outline import clean, fill
from tests import sculpt_drawing as SD

APP = QGuiApplication.instance() or QGuiApplication([])


class TestPersonaje(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.m, cls.d = SD.model(cls.tmp.name, 2.6)
        cls.ids = SD.ids(cls.m)
        cls.mesh = {n: cls.m.mesh(i) for n, i in cls.ids.items()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_una_parte_por_capa_en_orden(self):
        self.assertEqual([p["name"] for p in self.m.doc["parts"]], [L["name"] for L in SD.character()["root"]["children"]])
        self.assertEqual(self.d["skipped"], [])

    def test_todas_cerradas_y_sin_autocortes(self):
        for n, q in self.mesh.items():
            with self.subTest(n):
                r = M.report(q["pos"], q["tri"])
                self.assertTrue(r["closed"])
                self.assertEqual(r["cuts"], 0)
                self.assertEqual(r["holes"], 1 if n == "Broche" else 0)
                self.assertEqual(r["pieces"], 2 if D.get(self.m.doc, self.ids[n])["mirror"] is not None else 1)

    def test_silueta_del_personaje(self):
        """§9.2: la figura entera, de frente, frente al dibujo: ≥ 0,95."""
        allr = [self.m._rings(p) for p in self.m.doc["parts"]]
        pts = np.vstack([r for rs in allr for r in rs])
        q = float(np.ptp(pts, axis=0).max()) / 1200
        org, size = pts.min(axis=0) - 5 * q, tuple((np.ceil(np.ptp(pts, axis=0) / q) + 10).astype(int))
        want = np.max([fill(rs, org, q, size) for rs in allr], axis=0)
        got = np.max([M.silhouette(m["pos"], m["tri"], org, q, size) for m in self.mesh.values()], axis=0)
        self.assertGreater(M.overlap(want, got), 0.98)

    def test_lo_de_la_cara_se_posa_en_la_cabeza(self):
        head = self.mesh["Cabeza"]
        for n in ("Ojo", "Ceja", "Nariz", "Boca", "Mejilla"):
            p = D.get(self.m.doc, self.ids[n])
            self.assertEqual((p["seat"], p["on"]), ("wrap", self.ids["Cabeza"]), n)
            q = self.mesh[n]
            z = D.heights(head["pos"], head["tri"], q["xy"])
            front = np.zeros(len(q["pos"]), bool)
            front[np.unique(q["tri"][q["side"] == 0])] = True
            self.assertGreater((q["pos"][front, 2] >= z[front] - 0.8).mean(), 0.95, n)      # nada enterrado

    def test_el_dibujo_en_el_frente(self):
        """El color de la textura en la UV de cada punto es el del dibujo en ese sitio."""
        import cv2
        import vector_render as VR
        pid = self.ids["Cuerpo"]
        sha, box = self.m.paint(pid)
        img = cv2.imdecode(np.frombuffer(self.m.textures[sha], np.uint8), cv2.IMREAD_COLOR)[..., ::-1]
        uv, m = self.m.uv(pid), self.mesh["Cuerpo"]
        self.assertTrue((uv > 0).all() and (uv < 1).all())
        doc = SD.character()
        for L in doc["root"]["children"]:
            L["visible"] = L["name"] == "Cuerpo"
        q = VR.render_image(doc, 0, 1.0)
        n = 0
        for (u, v), (x, y) in list(zip(uv, m["xy"]))[::23]:
            px, py = x / SD.SCALE + SD.W / 2, SD.H - y / SD.SCALE
            around = [q.pixelColor(int(px + a), int(py + b)) for a in (-4, 0, 4) for b in (-4, 0, 4)]
            if len({c.rgb() for c in around}) > 1:
                continue                                  # en una orilla
            c = img[int(v * img.shape[0]), int(u * img.shape[1])]
            self.assertLess(max(abs(int(a) - b) for a, b in zip(c, around[0].getRgb()[:3])), 6)
            n += 1
        self.assertGreater(n, 60)


class TestCambios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        rows = [("Base", VM.ellipse(200, 200, 120, 120, SD.fill("#88AA22"))), ("Botón", VM.ellipse(200, 200, 30, 30, SD.fill("#FF0000"))),
                ("Suelta", VM.rect(330, 180, 60, 60, st=SD.fill("#0000FF")))]
        self.draw = VM.new_document(400, 400, "d")
        self.draw["root"]["children"] = [SD.layer(n, k) for n, k in rows]
        self.path = os.path.join(self.tmp.name, "d.pfvector")
        VM.save(self.draw, self.path)
        doc, tex = D.from_drawing(S.read(self.path))
        doc["detail"] = 3.0
        self.m = D.Model(doc, tex)
        self.base, self.button, self.loose = (p["id"] for p in doc["parts"])
        for p in doc["parts"]:
            self.m.mesh(p["id"])

    def test_solo_se_rehace_lo_que_toca(self):
        made, loose = dict(self.m.made), self.m.mesh(self.loose)["pos"]
        button = self.m.mesh(self.button)["pos"].copy()
        self.assertEqual(self.m.change(self.base, thickness=100), [])
        self.assertEqual(self.m.made, {"plan": made["plan"], "base": made["base"] + 1})
        self.assertIs(self.m.mesh(self.loose)["pos"], loose)
        moved = self.m.mesh(self.button)["pos"] - button        # el botón sigue posado en la base, ahora más gruesa
        self.assertGreater(moved[:, 2].min(), 10)
        made = dict(self.m.made)
        self.m.change(self.loose, depth=12, color="#123456")
        self.assertEqual(self.m.made, made)
        self.assertAlmostEqual(self.m.mesh(self.loose)["pos"][:, 2].mean(), 12, delta=0.5)

    def test_apoyos(self):
        z = {}
        for seat in D.SEATS:
            self.m.change(self.button, seat=seat)
            z[seat] = self.m.mesh(self.button)["pos"][:, 2].mean()
        self.assertAlmostEqual(z["plane"], 0, delta=0.1)
        self.assertGreater(z["surface"], 20)
        self.assertGreater(z["wrap"], 20)
        with self.assertRaises(ValueError):
            self.m.change(self.base, on=self.button)
        self.m.move(self.button, 0)                             # ahora va detrás: no puede apoyarse en ella
        self.m.mesh(self.button)
        self.assertIn("se queda en su plano", self.m.notes[-1])

    def test_simetria_que_cruza_el_eje(self):
        self.m.change(self.base, mirror=10.0)
        q = self.m.mesh(self.base)
        self.assertEqual(M.report(q["pos"], q["tri"])["pieces"], 1)
        self.assertEqual(M.report(q["pos"], q["tri"])["cuts"], 0)
        self.assertAlmostEqual(q["pos"][:, 0].min() + q["pos"][:, 0].max(), 20, delta=0.1)

    def test_lo_esculpido_no_se_pierde(self):
        q = self.m.mesh(self.base)
        top = q["pos"][:, 2] > 20
        q["pos"][top] += [0, 0, 5.0]
        self.m.touched(self.base)
        for kw, same in (({"depth": 4}, True), ({"thickness": 50}, None), ({"detail": 2.2}, False)):
            notes = self.m.change(self.base, **kw)
            self.assertIn("se ha vuelto a poner", notes[0])
            n = self.m.mesh(self.base)
            d = n["pos"] - n["rest"]
            self.assertAlmostEqual(d[np.argmax(n["rest"][:, 2]), 2], 5.0, delta=0.01)
            self.assertAlmostEqual(np.abs(d[n["rest"][:, 2] < 0]).max(), 0, delta=0.01)
            if same is not None:
                self.assertEqual(len(n["pos"]) == len(q["pos"]), same)

    def _redraw(self, fn):
        fn({L["name"]: L for L in self.draw["root"]["children"]})
        VM.save(self.draw, self.path)
        return S.read(self.path)

    def test_el_dibujo_cambia(self):
        def edit(by):
            by["Botón"]["children"][0]["style"]["fill"] = "#00FF00"
            by["Suelta"]["children"][0]["w"] = 50.0
            self.draw["root"]["children"].remove(by["Base"])
            self.draw["root"]["children"].append(SD.layer("Nueva", VM.rect(20, 20, 40, 40, st=SD.fill("#777777"))))
        d = self._redraw(edit)
        ch = D.changes(self.m.doc, d)
        self.assertEqual((ch["color"], ch["shape"], ch["gone"], len(ch["new"])), ([self.button], [self.loose], [self.base], 1))
        self.m.refresh(d)
        self.assertEqual(D.get(self.m.doc, self.button)["color"], "#00FF00")
        self.assertAlmostEqual(np.ptp(self.m.mesh(self.loose)["pos"][:, 0]), 50 * S.PX_MM, delta=0.1)
        self.assertEqual(len(self.m.doc["parts"]), 3)
        ch = D.changes(self.m.doc, d)
        self.assertEqual((ch["color"], ch["shape"]), ([], []))

    def test_un_contorno_nuevo_no_pisa_lo_esculpido(self):
        self.m.change(self.loose, color="#ABCDEF")
        q = self.m.mesh(self.loose)
        q["pos"][0] += 1
        before = q["pos"].copy()
        d = self._redraw(lambda by: by["Suelta"]["children"][0].update(w=50.0))
        self.assertIn("no se ha tocado", self.m.refresh(d)[0])
        np.testing.assert_array_equal(self.m.mesh(self.loose)["pos"], before)
        self.m.refresh(d, sculpted="copy")
        self.assertEqual([p["name"] for p in self.m.doc["parts"]], ["Base", "Botón", "Suelta", "Suelta (nueva)"])
        self.assertEqual(D.get(self.m.doc, self.loose)["color"], "#ABCDEF")
        np.testing.assert_array_equal(self.m.mesh(self.loose)["pos"], before)


class TestLeer(unittest.TestCase):
    def read(self, body, **kw):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "a.svg")
            with open(f, "w", encoding="utf-8") as h:
                h.write('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">' + body + "</svg>")
            return S.read(f, 1.0, **kw)

    def test_svg_no_fiable(self):
        with self.assertRaises(ValueError), tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "a.svg")
            with open(f, "w") as h:
                h.write('<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>')
            S.read(f)

    def test_agujeros_trazos_y_degradado(self):
        d = self.read('<defs><linearGradient id="g"><stop offset="0" stop-color="#f00"/><stop offset="1" stop-color="#00f"/></linearGradient></defs>'
                      '<g id="aro"><path fill-rule="evenodd" d="M20 20h100v100h-100z M50 50h40v40h-40z" fill="url(#g)"/></g>'
                      '<g id="linea"><path d="M20 180 H180" stroke="#0a0" stroke-width="10" fill="none"/></g>')
        ring, line = d["layers"]
        self.assertEqual(len(ring["rings"]), 2)
        self.assertIsNotNone(ring["tex"])
        self.assertIsNone(line["tex"])
        self.assertEqual(line["color"], "#00AA00")
        np.testing.assert_allclose(np.ptp(clean(line["rings"])[0], axis=0), [160, 10], atol=0.1)

    def test_capa_pintada_sale_de_su_mancha(self):
        import base64
        import cv2
        a = np.zeros((100, 100, 4), np.uint8)
        cv2.circle(a, (50, 50), 40, (20, 60, 200, 255), -1, cv2.LINE_AA)
        uri = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", a)[1].tobytes()).decode()
        L = self.read(f'<g id="foto"><image x="50" y="50" width="100" height="100" href="{uri}"/></g>')["layers"][0]
        self.assertTrue(L["from_paint"])
        np.testing.assert_allclose(np.ptp(np.vstack(L["rings"]), axis=0), [80.5, 80.5], atol=1.2)

    def test_por_objetos(self):
        body = '<rect x="10" y="10" width="50" height="50" fill="#f00"/><rect x="90" y="10" width="50" height="50" fill="#0f0"/>'
        self.assertEqual([len(self.read(body, by=b)["layers"]) for b in ("layer", "object")], [1, 2])


if __name__ == "__main__":
    unittest.main()
