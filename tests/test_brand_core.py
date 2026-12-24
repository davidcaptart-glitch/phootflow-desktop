"""BRAND STUDIO fase 1: marca única (brand_core), migración de las marcas de Graphics y Flow, aplicar la marca,
desfase de documentos, variantes de logotipo, registro del workspace y la vista. Sin fotos reales ni red."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import flow_model as FM  # noqa: E402
import graphics_engine as G  # noqa: E402
import vector_model as VM  # noqa: E402
import workspaces as W  # noqa: E402
from brand_core import apply as BA  # noqa: E402
from brand_core import color as C  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import logos as BL  # noqa: E402
from brand_core import migrate as MG  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402
from workspaces import registry as R  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class TestColor(unittest.TestCase):
    def test_hex_and_hsl(self):
        self.assertEqual(C.norm_hex("1d3b8a"), "#1D3B8A")
        self.assertEqual(C.norm_hex("#1d3b8a80"), "#1D3B8A")
        self.assertIsNone(C.norm_hex("azul"))
        self.assertEqual(C.hsl_to_rgb(*C.rgb_to_hsl(29, 59, 138)), (29, 59, 138))

    def test_contrast_wcag(self):
        self.assertAlmostEqual(C.contrast("#000000", "#FFFFFF"), 21.0, places=1)
        self.assertEqual(C.wcag(21.0), "AAA")
        self.assertEqual(C.wcag(1.2), "")
        self.assertEqual(C.text_on("#000000"), "#FFFFFF")

    def test_tints_and_delta(self):
        self.assertEqual(C.tint("#000000", 0), "#FFFFFF")
        self.assertEqual(C.tint("#123456", 100), "#123456")
        self.assertEqual(C.delta_e("#FF0000", "#FF0000"), 0)

    def test_cmyk_approx_is_labelled(self):
        cm = C.cmyk_approx("#1D3B8A")
        self.assertEqual(cm["source"], "aprox")
        self.assertIn("aprox", C.cmyk_label(cm).lower())
        self.assertEqual(cm["y"], 0)


class TestModel(unittest.TestCase):
    def test_normalize_keeps_unknown_and_defaults(self):
        b = BM.new_brand("Café", futuro={"x": 1})
        n = BM.normalize(json.loads(json.dumps(b)))
        self.assertEqual(n["futuro"], {"x": 1})
        self.assertEqual(n["status"], "draft")
        self.assertEqual([h["id"] for h in n["typography"]["hierarchy"]], [h[0] for h in BM.DEFAULT_HIERARCHY])

    def test_rejects_newer_or_foreign(self):
        with self.assertRaises(ValueError):
            BM.normalize({"format": "otra-cosa"})
        b = BM.new_brand("X")
        b["version"] = BM.VERSION + 1
        with self.assertRaises(ValueError):
            BM.normalize(b)

    def test_bad_values_are_cleaned(self):
        b = BM.new_brand("X")
        b["colors"] = [{"hex": "nada"}, {"hex": "#ff0000", "role": "inventado"}]
        b["status"] = "???"
        n = BM.normalize(b)
        self.assertEqual(len(n["colors"]), 1)
        self.assertEqual(n["colors"][0]["role"], "primary")
        self.assertEqual(n["status"], "draft")

    def test_fonts_palette_logos(self):
        b = BM.new_brand("X", colors=[BM.new_color("#00FF00", "Verde", "secondary"),
                                      BM.new_color("#FF0000", "Rojo", "primary")])
        self.assertEqual(BM.palette(b), ["#FF0000", "#00FF00"])
        BM.set_fonts(b, "Georgia", "Arial")
        self.assertEqual(BM.fonts_for(b), {"title": "Georgia", "body": "Arial"})
        b["logos"] = [BM.new_logo({"id": "a", "path": "x.png", "name": "x"}, "negativo", "dark"),
                      BM.new_logo({"id": "b", "path": "y.png", "name": "y"}, "principal", "light")]
        self.assertEqual(BM.logo_for(b, "dark")["asset"]["id"], "a")
        self.assertEqual(BM.logo_for(b, "light")["asset"]["id"], "b")

    def test_stale_by_area(self):
        b = BM.new_brand("X", colors=[BM.new_color("#FF0000")])
        r = BM.ref(b)
        self.assertEqual(BM.stale(r, b), [])
        b["colors"][0]["hex"] = "#0000FF"
        self.assertEqual(BM.stale(r, b), ["colors"])
        BM.set_fonts(b, "Georgia", "")
        self.assertEqual(BM.stale(r, b), ["colors", "fonts"])
        self.assertEqual(BM.stale({"id": "otra"}, b), [])

    def test_legacy_round_trip_keeps_id(self):
        old = {"id": "b123", "name": "Vieja", "colors": ["#ff0000", "#FF0000", "#00ff00"],
               "fonts": {"title": "Georgia", "body": "Arial"}, "logos": ["L1"], "notes": "n"}
        b = BM.from_legacy(old, {"L1": {"id": "L1", "path": "logo.png", "name": "Logo"}})
        self.assertEqual(b["id"], "b123")
        self.assertEqual(BM.palette(b), ["#FF0000", "#00FF00"])
        leg = BM.to_legacy(b)
        self.assertEqual(leg["fonts"], {"title": "Georgia", "body": "Arial"})
        self.assertEqual(leg["logos"], ["L1"])


class TestStore(Tmp):
    def test_create_save_revision_duplicate_delete(self):
        b = BS.create(self.cfg, "Uno")
        self.assertEqual(BS.load(self.cfg, b["id"])["revision"], 1)
        b["notes"] = "cambio"
        b = BS.save(self.cfg, b)
        self.assertEqual(b["revision"], 2)
        sub = BS.create(self.cfg, "Hija", parent=b["id"], relation="sub")
        self.assertEqual([c["id"] for c in BS.children(self.cfg, b["id"])], [sub["id"]])
        dup = BS.duplicate(self.cfg, b)
        self.assertNotEqual(dup["id"], b["id"])
        self.assertEqual(dup["revision"], 1)
        BS.delete(self.cfg, b["id"])
        self.assertIsNone(BS.load(self.cfg, b["id"]))
        self.assertEqual(BS.load(self.cfg, sub["id"])["parent"], "")   # la hija se queda sin madre, no se borra
        gone = BS.deleted(self.cfg)
        self.assertEqual(len(gone), 1)
        BS.restore_deleted(self.cfg, gone[0]["folder"])
        self.assertIsNotNone(BS.load(self.cfg, b["id"]))


class TestMigration(Tmp):
    def _old_data(self):
        os.makedirs(os.path.join(self.cfg, "flow"))
        logo = os.path.join(self.dir, "logo.png")
        with open(logo, "wb") as f:
            f.write(b"\x89PNG fake")
        lib = {"assets": {"L1": {"id": "L1", "path": logo, "name": "logo", "kind": "image"}},
               "collections": [], "smart": [],
               "brands": [{"id": "bold1", "name": "Vieja", "colors": ["#112233"], "fonts": {"title": "Georgia",
                                                                                            "body": "Arial"},
                           "logos": ["L1"]}]}
        with open(os.path.join(self.cfg, "flow", "biblioteca.json"), "w", encoding="utf-8") as f:
            json.dump(lib, f)
        G.save_brand(self.cfg, {"colors": ["#FF0000", "#00FF00"], "title_font": "Impact", "body_font": "Verdana",
                                "logos": [logo]})
        return lib

    def test_migrates_once_and_keeps_old(self):
        lib = self._old_data()
        out = MG.migrate(self.cfg)
        self.assertEqual(out["flow"], ["bold1"])
        self.assertTrue(out["graphics"])
        self.assertEqual(BS.load(self.cfg, "bold1")["name"], "Vieja")
        g = BS.load(self.cfg, out["graphics"])
        self.assertEqual(BM.palette(g), ["#FF0000", "#00FF00"])
        self.assertEqual(BM.fonts_for(g), {"title": "Impact", "body": "Verdana"})
        # lo antiguo sigue ahí (compatibilidad) y la segunda vez no hace nada
        with open(os.path.join(self.cfg, "flow", "biblioteca.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["brands"], lib["brands"])
        self.assertEqual(G.load_brand(self.cfg)["title_font"], "Impact")
        self.assertEqual(MG.migrate(self.cfg), {"flow": [], "graphics": ""})
        self.assertEqual(len(BS.list_brands(self.cfg)), 2)

    def test_empty_kit_creates_nothing(self):
        self.assertEqual(MG.migrate(self.cfg), {"flow": [], "graphics": ""})
        self.assertEqual(BS.list_brands(self.cfg), [])


class TestKit(Tmp):
    def test_kit_is_a_view_of_the_active_brand(self):
        G.save_brand(self.cfg, {"colors": ["#FF0000"], "title_font": "Impact", "body_font": "", "logos": []})
        kit = BK.load(self.cfg)
        bid = kit["brand_id"]
        self.assertTrue(bid)
        b = BS.load(self.cfg, bid)
        b["colors"][0]["name"] = "Rojo corporativo"
        BS.save(self.cfg, b)
        kit = BK.load(self.cfg)
        kit["colors"] = ["#FF0000", "#0000FF"]
        kit["body_font"] = "Arial"
        BK.save(self.cfg, kit)
        b = BS.load(self.cfg, bid)
        self.assertEqual(BM.palette(b), ["#FF0000", "#0000FF"])
        self.assertEqual(b["colors"][0]["name"], "Rojo corporativo")    # lo que el kit no conoce se conserva
        self.assertEqual(BM.fonts_for(b)["body"], "Arial")
        other = BS.create(self.cfg, "Otra")
        BK.set_active(self.cfg, other["id"])
        self.assertEqual(BK.load(self.cfg)["brand_id"], other["id"])


class TestApply(Tmp):
    def test_graphics_apply_stores_ref(self):
        d = G.new_design(1080, 1080)
        d["pages"][0]["elements"] += [G.text_el(d, "Título grande", "title", size=120),
                                      G.text_el(d, "Texto", "body", size=20)]
        b = BM.set_fonts(BM.new_brand("M", colors=[BM.new_color("#123456")]), "Georgia", "Arial")
        n = G.apply_brand(d, b)
        self.assertGreaterEqual(n, 2)
        fonts = {e["text"]: e.get("font") for p in d["pages"] for e in p["elements"] if e.get("type") == "text"}
        self.assertEqual(fonts["Título grande"], "Georgia")
        self.assertEqual(fonts["Texto"], "Arial")
        self.assertEqual(d["brand"]["id"], b["id"])
        self.assertEqual(BM.stale(d["brand"], b), [])

    def test_flow_apply_and_stale(self):
        doc = FM.new_document("Doc")
        b = BM.set_fonts(BM.new_brand("M", colors=[BM.new_color("#123456")]), "Georgia", "Arial")
        FM.apply_brand(doc, b)
        self.assertEqual(doc["brand"]["id"], b["id"])
        self.assertIn("fp", doc["brand"])
        b["colors"][0]["hex"] = "#654321"
        self.assertEqual(BM.stale(doc["brand"], b), ["colors"])

    def test_parts_accepts_old_shapes(self):
        pal, fonts, ref = BA.parts({"colors": ["#FF0000"], "title_font": "A", "body_font": "B"})
        self.assertEqual((pal, fonts["title"], ref), (["#FF0000"], "A", None))
        pal, fonts, ref = BA.parts({"id": "x", "name": "n", "colors": ["#00FF00"], "fonts": {"title": "T"}})
        self.assertEqual(pal, ["#00FF00"])


class TestLogos(Tmp):
    def test_new_document_and_variants(self):
        b = BS.create(self.cfg, "Logos & Co", colors=[BM.new_color("#F50D8A")])
        path = BL.new_logo_document(self.cfg, b, "Principal")
        self.assertTrue(path.endswith(VM.EXT) and os.path.isfile(path))
        doc = VM.load(path)
        self.assertIn("#F50D8A", json.dumps(doc["swatches"]))
        layer = doc["root"]["children"][0]
        layer["children"].append(VM.rect(0, 0, 100, 50, st=VM.style(fill="#F50D8A", stroke="#112233")))
        VM.save(doc, path)
        neg, rep = BL.derive_variant(path, "negativo")
        self.assertNotEqual(neg, path)
        colors = [n.get("style", {}) for n, *_ in VM.walk(VM.load(neg)["root"]) if n.get("type") == "rect"]
        self.assertEqual((colors[0]["fill"], colors[0]["stroke"]), ("#FFFFFF", "#FFFFFF"))
        # el original no cambia
        orig = [n.get("style", {}) for n, *_ in VM.walk(VM.load(path)["root"]) if n.get("type") == "rect"]
        self.assertEqual(orig[0]["fill"], "#F50D8A")
        mono, _ = BL.derive_variant(path, "monocromo", "#123456")
        self.assertNotEqual(mono, neg)
        with self.assertRaises(ValueError):
            BL.derive_variant(os.path.join(self.dir, "x.png"), "negativo")


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        self.ws = R.get("brand")

    def test_registered_in_development(self):
        self.assertIsNotNone(self.ws)
        self.assertEqual(self.ws.product, "WS-BRAND")
        self.assertEqual(self.ws.grant, D.WS_BRAND_ACCESS)
        self.assertEqual(self.ws.status, R.DEVELOPMENT)
        self.assertTrue(self.ws.functional)

    def test_access_needs_grant_and_environments(self):
        base = {D.GRAPHICS: None, D.VECTOR: None}
        self.assertTrue(W.access(self.ws, EN.Entitlements(None)).ok)      # token v1 = todo
        self.assertFalse(W.access(self.ws, EN.Entitlements(base)).ok)
        self.assertTrue(W.access(self.ws, EN.Entitlements(dict(base, **{D.WS_BRAND_ACCESS: None}))).ok)
        self.assertFalse(W.access(self.ws, EN.Entitlements({D.WS_BRAND_ACCESS: None, D.GRAPHICS: None})).ok)

    def test_catalog_rule(self):
        # aprobado por David (15/12/2026): añadido de PF-CRV y PF-DES, incluido en PF-ALL; aún no se vende
        row = next(p for p in D.CATALOGO_V1["productos"] if p[0] == "WS-BRAND")
        self.assertFalse(row[3])
        self.assertEqual(sorted(D.CATALOGO_V1["compatibles"]["WS-BRAND"]), ["PF-CRV", "PF-DES"])
        self.assertIn(D.WS_BRAND_ACCESS, D.CATALOGO_V1["composiciones"]["PF-ALL"])
        self.assertNotIn(D.WS_BRAND_ACCESS, D.CATALOGO_V1["composiciones"]["PF-DES"])
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "servidor_licencias",
                               "migraciones", "003_catalogo.sql"), encoding="utf-8") as f:
            sql = f.read()
        self.assertIn("('WS-BRAND', 'PF-CRV')", sql)
        self.assertIn("('WS-BRAND', 'PF-DES')", sql)


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        import brand_studio.view as BV
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))

        self.v = BV.BrandStudioView(self.cfg, Host(),
                                    QSettings(os.path.join(self.dir, "b.ini"), QSettings.IniFormat))

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_empty_state(self):
        self.assertIsNone(self.v.b)
        self.assertIs(self.v.pages.currentWidget(), self.v.empty)
        self.assertEqual(self.v.frame.current(), "empty")
        self.assertFalse(self.v.name.isEnabled())
        self.assertFalse(self.v.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin marca, Identidad apagada

    def test_built_with_common_kit(self):
        import workspaces.view_kit as VK
        f = self.v.frame
        self.assertIsInstance(f, VK.WorkspaceFrame)
        self.assertEqual(f.keys()[:7], ["panel", "identity", "logos", "colors", "type", "assets", "guidelines"])
        planned = [w for w, _n, s in R.get("brand").workflows if s == "planned"]
        self.assertTrue(all(f.is_locked(k) for k in planned))
        self.assertNotIn("guidelines", planned)
        self.assertNotIn("mockups", planned)          # D-326: ya es una sección
        self.assertIn("mockups", f.keys())
        self.assertIsInstance(self.v.designer, VK.BorrowBand)
        self.assertEqual(self.v.name.objectName(), "wsTitle")
        b = BS.create(self.cfg, "Kit")
        self.v._fill_pick(b["id"])
        self.v._open_selected()
        self.assertEqual(f.current(), "panel")
        f.go("colors")
        self.assertEqual(f.current(), "colors")
        for k in planned:                         # con candado: no se entra
            f.go(k)
            self.assertEqual(f.current(), "colors")

    def test_no_own_styles(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("brand_studio/view.py", "brand_studio/workspace.py"):
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("setStyleSheet", src, rel)
            code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                             for line in src.splitlines())
            self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code), rel)
            self.assertNotRegex(src, r"\bbr(Bar|Nav|Name|Title|Warn|Empty|Band)\b", rel)

    def test_edit_colors_type_assets_undo_save(self):
        b = BS.create(self.cfg, "Estudio")
        self.v._fill_pick(b["id"])
        self.v._open_selected()
        self.assertEqual(self.v.name.text(), "Estudio")
        c = BM.new_color("#F50D8A", "Magenta")
        self.v.b["colors"].append(c)
        self.v._changed("Añadir color")
        self.v._fill_colors(c["id"])
        self.v._color_approx()
        self.assertEqual(self.v.b["colors"][0]["cmyk"]["source"], "aprox")
        self.v.add_family()
        self.assertTrue(self.v.b["typography"]["families"])
        self.assertEqual(self.v.b["typography"]["hierarchy"][0]["family"],
                         self.v.b["typography"]["families"][0]["id"])
        p = os.path.join(self.dir, "foto.png")
        with open(p, "wb") as f:
            f.write(b"\x89PNG fake")
        import flow_assets as FA
        self.v.b["assets"].append(BM.new_resource(FA.asset_record(p, "file"), "photo"))
        self.v._changed("Añadir recursos")
        self.v._fill_assets()
        self.v._asset_set("status", "approved")
        self.v.save_now()
        saved = BS.load(self.cfg, b["id"])
        self.assertEqual(saved["assets"][0]["status"], "approved")
        self.assertEqual(saved["colors"][0]["name"], "Magenta")
        self.assertGreater(saved["revision"], 1)
        self.v.undo()
        self.assertEqual(self.v.b["assets"][0]["status"], "draft")
        self.assertTrue(self.v.warnings())          # sin logotipos, CMYK aproximado, licencia sin comprobar

    def test_new_logo_and_variant(self):
        b = BS.create(self.cfg, "Logos", colors=[BM.new_color("#112233")])
        self.v._fill_pick(b["id"])
        self.v._open_selected()
        path = BL.new_logo_document(self.cfg, self.v.b, "Logo")
        import flow_assets as FA
        lg = self.v._add_logo_record(FA.asset_record(path, "vector"))
        self.v._changed("Nuevo logotipo")
        self.v._fill_logos(lg["id"])
        self.assertEqual(self.v.l_list.count(), 1)
        # tira y propiedades (docs/estilo_comun.md §6): el logotipo elegido manda, y a la derecha lo que toca
        self.v.frame.go("logos")
        self.v._refresh_side()
        self.assertEqual(self.v.strip.current(), self.v.b["logos"][0]["id"])
        self.assertIsNotNone(self.v._cur_logo())
        self.assertFalse(self.v.props.b_next.isHidden())
        self.assertEqual(self.v.props.rows["brand"][1].text(), f"revisión {self.v.b['revision']}")
        self.v.l_bg.setCurrentIndex(self.v.l_bg.findData("dark"))
        self.v._logo_set("background", "dark")
        self.assertEqual(self.v.l_stage.bg.name(), "#14161b")
        self.assertEqual(lg["variant"], "principal")
        self.v._logo_set("background", "light")
        self.v.edit_logo()                         # sin Shell que preste la vista: se abre en Vector
        self.assertEqual(self.opened[0][0], "vector")
        self.v.save_now()
        self.assertEqual(BS.load(self.cfg, b["id"])["logos"][0]["background"], "light")

    def test_use_in_graphics(self):
        b = BS.create(self.cfg, "Activa")
        self.v._fill_pick(b["id"])
        self.v._open_selected()
        self.v.use_in_graphics()
        self.assertEqual(BK.active_id(self.cfg), b["id"])
        self.assertFalse(self.v.b_active.isEnabled())


if __name__ == "__main__":
    unittest.main()
