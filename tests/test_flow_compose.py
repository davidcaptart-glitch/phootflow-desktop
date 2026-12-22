"""Flow: conectores de diagrama, marca, entrega para pantalla, presentación y abrir recursos en su módulo."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_assets as FA     # noqa: E402
import flow_model as FM      # noqa: E402
import flow_render as FR     # noqa: E402
import flow_store as FS      # noqa: E402
import graphics_engine as G  # noqa: E402
import production as PR      # noqa: E402


def _diagram():
    d = FM.new_document("Diagrama", FM.DIAGRAM)
    a = FM.add_shape(d, 0, "rect", x=100, y=100, w=200, h=120)
    b = FM.add_shape(d, 0, "rect", x=600, y=500, w=200, h=120)
    return d, a, b


class ConnectorTest(unittest.TestCase):
    def test_geometry_follow_and_render(self):
        d, a, b = _diagram()
        c = FM.add_connector(d, 0, a["id"], b["id"], "elbow", label="sí")
        byid = {e["id"]: e for e in d["pages"][0]["elements"]}
        pts = FM.connector_points(byid, c)
        self.assertEqual(len(pts), 4)
        # sale del borde derecho de a y entra por el izquierdo de b (con el hueco)
        self.assertAlmostEqual(pts[0][0], 300 + 6)
        self.assertAlmostEqual(pts[-1][0], 600 - 6)
        self.assertEqual(pts[1][0], pts[2][0])      # tramo vertical del codo
        ids = [e["id"] for e in FM.flat_elements(d, 0)]
        for suf in ("~linea", "~fin", "~fondo", "~etiqueta"):
            self.assertIn(c["id"] + suf, ids)
        self.assertNotIn(c["id"], ids)              # el conector no llega a los pintores: solo sus piezas
        # mover un extremo: el conector lo sigue
        b["x"] += 300
        FM.refresh_connectors(d["pages"][0])
        self.assertAlmostEqual(FM.connector_points(byid, c)[-1][0], 900 - 6)
        self.assertGreater(c["x"] + c["w"], 800)
        self.assertLess(FM.distance_to_connector(byid, c, *FM.connector_points(byid, c)[0]), 1e-6)

    def test_styles_lanes_cascade_and_copies(self):
        d, a, b = _diagram()
        c1 = FM.add_connector(d, 0, a["id"], b["id"], "straight")
        c2 = FM.add_connector(d, 0, b["id"], a["id"], "straight", arrow_start=True, dash=True)
        byid = {e["id"]: e for e in d["pages"][0]["elements"]}
        p1, p2 = FM.connector_points(byid, c1), FM.connector_points(byid, c2)
        self.assertNotAlmostEqual(p1[0][0] + p1[0][1], p2[-1][0] + p2[-1][1], places=1)   # carriles distintos
        flat = {e["id"]: e for e in FM.flat_elements(d, 0)}
        self.assertEqual(flat[c2["id"] + "~linea"]["paths"][0]["dash"], [3, 2])
        self.assertIn(c2["id"] + "~inicio", flat)
        curve = FM.add_connector(d, 0, a["id"], b["id"], "curve")
        self.assertEqual(len(FM.connector_points(byid | {curve["id"]: curve}, curve)), 4)
        self.assertIn(" C ", {e["id"]: e for e in FM.flat_elements(d, 0)}[curve["id"] + "~linea"]["paths"][0]["d"])
        with self.assertRaises(ValueError):
            FM.add_connector(d, 0, a["id"], a["id"])
        # duplicar la página: los conectores apuntan a las copias
        j = FM.add_page(d, duplicate_of=0)
        els = d["pages"][j]["elements"]
        ids = {e["id"] for e in els}
        for e in els:
            if e["type"] == "connector":
                self.assertIn(e["from"], ids)
                self.assertIn(e["to"], ids)
        # borrar un extremo borra sus conectores
        FM.remove_elements(d, [a["id"]])
        self.assertFalse([e for e in d["pages"][0]["elements"] if e["type"] == "connector"])

    def test_exports_as_vectors(self):
        d, a, b = _diagram()
        FM.add_connector(d, 0, a["id"], b["id"], "elbow", label="Entrega")
        tmp = tempfile.mkdtemp()
        cache = G.ImageCache()
        svg = os.path.join(tmp, "d.svg")
        FR.export_svg(d, 0, svg, cache)
        with open(svg, encoding="utf-8") as f:
            self.assertIn("<path", f.read())
        r = PR.export_print_pdf(d, os.path.join(tmp, "d.pdf"), cache, PR.generic_profile())
        self.assertTrue(r["ok"])
        g = FM.to_graphics(d)
        self.assertFalse([e for e in g["pages"][0]["elements"] if e["type"] == "connector"])


class BrandTest(unittest.TestCase):
    def test_apply_fonts_and_palette(self):
        d = FM.new_document("Revista", FM.MULTIPAGE, "Revista A4", pages=2)
        t = FM.add_text(d, 0, "Gran título", "title")
        body = FM.add_text(d, 0, "Texto corrido", "body")
        old = FM.add_text(d, 1, "Sin rol", "body", bold=True, size=80)
        old.pop("role")
        s = FM.add_shape(d, 0, "rect", fill="#E01010", stroke="#00000000")
        photo = FM.add_frame(d, 0, 0, 0, 100, 100, asset="aX", path="x.jpg")
        brand = FA.new_brand("Estudio")
        brand.update(colors=["#FF0000", "#111111", "#FFFFFF"], fonts={"title": "Georgia", "body": "Verdana"})
        n = FM.apply_brand(d, brand, recolor=True)
        self.assertGreaterEqual(n, 4)
        self.assertEqual((t["font"], body["font"], old["font"]), ("Georgia", "Verdana", "Georgia"))
        self.assertEqual(s["fill"], "#FF0000")
        self.assertEqual(s["stroke"], "#00000000")          # lo transparente sigue transparente
        self.assertNotIn("fill", photo)                     # los recursos no se tocan
        self.assertEqual(d["brand"]["name"], "Estudio")
        self.assertEqual(FM.nearest_color("#EEEEEE80", ["#000000", "#FFFFFF"]), "#FFFFFF80")
        # solo una página
        d2 = FM.new_document("x", FM.MULTIPAGE, "Revista A4", pages=2)
        a0 = FM.add_text(d2, 0, "a", "title")
        a1 = FM.add_text(d2, 1, "b", "title")
        FM.apply_brand(d2, brand, pages=[1])
        self.assertNotEqual(a0["font"], "Georgia")
        self.assertEqual(a1["font"], "Georgia")

    def test_brand_from_graphics_kit(self):
        cfg = tempfile.mkdtemp()
        logo = os.path.join(cfg, "logo.png")
        with open(logo, "wb") as f:
            f.write(b"png")
        os.makedirs(os.path.dirname(G.brand_path(cfg)), exist_ok=True)
        with open(G.brand_path(cfg), "w", encoding="utf-8") as f:
            json.dump({"colors": ["#123456"], "title_font": "Georgia", "body_font": "Verdana", "logos": [logo]}, f)
        b = FA.brand_from_graphics(cfg)
        self.assertEqual(b["fonts"], {"title": "Georgia", "body": "Verdana"})
        self.assertEqual(b["colors"], ["#123456"])
        self.assertEqual(b["_logo_paths"], [logo])
        self.assertEqual(b["logos"], [FA.asset_id(logo)])


class DeliveryTest(unittest.TestCase):
    def test_profiles_sizes_icc_and_weight(self):
        from PIL import Image
        d = FM.new_document("Presentación", FM.PRESENTATION)
        FM.add_text(d, 0, "Hola", "title")
        FM.add_shape(d, 0, "ellipse", fill="#1F6FEB")
        tmp = tempfile.mkdtemp()
        out = FR.export_delivery_set(d, [0], tmp, G.ImageCache(), ["web", "ig_post", "story", "email"])
        self.assertEqual(len(out), 4)
        by = {r["profile"]: r for r in out}
        with Image.open(by["ig_post"]["path"]) as im:
            self.assertEqual(im.size, (1080, 1350))
            self.assertEqual(im.format, "JPEG")
            self.assertTrue(im.info.get("icc_profile"))     # sRGB incrustado
            # encajada entera: la franja de arriba es el fondo blanco de la página
            self.assertGreater(min(im.getpixel((540, 5))), 245)
        with Image.open(by["web"]["path"]) as im:
            self.assertEqual(max(im.size), 2048)
            self.assertAlmostEqual(im.size[0] / im.size[1], 16 / 9, places=2)
        self.assertLessEqual(by["email"]["kb"], 400)
        self.assertTrue(os.path.basename(by["story"]["path"]).startswith("Presentación_p001"))
        r = FR.export_delivery(d, 0, os.path.join(tmp, "c.jpg"), G.ImageCache(), FR.DELIVERY["ig_square"], "cover")
        with Image.open(r["path"]) as im:
            self.assertEqual(im.size, (1080, 1080))


class ViewTest(unittest.TestCase):
    def _view(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg, lambda: "")
        return v, cfg

    def test_presenter_navigation_and_autoadvance(self):
        import flow
        v, cfg = self._view()
        doc = FM.new_document("Pres", FM.PRESENTATION)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        v.add_page()
        v.add_page()
        v.doc["pages"][0]["advance"] = 2
        v.doc["pages"][1]["notes"] = "Saludar"
        pr = flow.Presenter(v, 0)
        pr.resize(800, 450)
        self.assertTrue(pr.timer.isActive())                # la 1.ª pasa sola
        self.assertFalse(pr._image(0).isNull())
        pr.next()
        self.assertEqual(pr.i, 1)
        self.assertFalse(pr.timer.isActive())
        pr.next()
        pr.next()                                           # no pasa de la última
        self.assertEqual(pr.i, 2)
        pr.go(0)
        self.assertEqual(pr.i, 0)
        pr.close()
        self.assertEqual(v.page, 0)

    def test_connect_selected_and_open_asset(self):
        v, cfg = self._view()
        doc = FM.new_document("Diag", FM.DIAGRAM)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        a = FM.add_shape(v.doc, 0, "rect", x=10, y=10, w=100, h=100)
        b = FM.add_shape(v.doc, 0, "rect", x=400, y=10, w=100, h=100)
        c = FM.add_shape(v.doc, 0, "rect", x=800, y=10, w=100, h=100)
        v.canvas.sel = [a["id"], b["id"], c["id"]]
        v.connect_selected(chain=True)
        conns = [e for e in v.doc["pages"][0]["elements"] if e["type"] == "connector"]
        self.assertEqual([(x["from"], x["to"]) for x in conns], [(a["id"], b["id"]), (b["id"], c["id"])])
        self.assertEqual(v.p_title.text(), "CONECTOR")
        v.undo()
        self.assertFalse([e for e in v.doc["pages"][0]["elements"] if e["type"] == "connector"])
        # doble clic en un recurso → su módulo
        calls = []
        v.open_in = lambda env, path: calls.append((env, path))
        p = os.path.join(cfg, "foto.jpg")
        from PIL import Image
        Image.new("RGB", (40, 30), "red").save(p)
        aid = FA.place(v.doc, FA.asset_record(p, "events"))
        el = FM.add_frame(v.doc, 0, 0, 0, 100, 100, asset=aid, path=p)
        v.open_asset(el)
        self.assertEqual(calls, [("studio", os.path.abspath(p))])
        import flow
        self.assertEqual(flow.open_targets({"kind": "vector"}), [("vector", "Vector")])
        self.assertEqual(flow.open_targets({"kind": "photo", "module": "edits"})[0][0], "edits")


if __name__ == "__main__":
    unittest.main()
