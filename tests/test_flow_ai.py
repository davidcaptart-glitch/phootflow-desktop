"""Las herramientas de FLOW para la IA (`flow_ai_core`, `flow_ai`): leer, comprobar con su arreglo y cambiar
elementos con las de Graphics, sin cambiar nada si fallan. Documentos sintéticos, sin red."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_ai_core as C  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_templates as FTP  # noqa: E402
import flow_text as FT  # noqa: E402
import graphics_engine as G  # noqa: E402
import production as PR  # noqa: E402


def snap(doc):
    return json.dumps(doc, sort_keys=True, default=str)


def rules(out, sev=("error", "warn")):
    return [x["rule"] for x in out["issues"] if x["severity"] in sev]


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.ctx = C.Ctx(cfg_dir=self.cfg)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def call(self, doc, tool, **p):
        return C.apply(tool, doc, self.ctx, **p)


class ReadTest(Base):
    def test_read_template(self):
        d = FTP.create("revista_boda")
        out = self.call(d, "flow.doc.read")["document"]
        self.assertEqual(out["unit"], "mm")
        self.assertEqual((out["width"], out["height"]), (210.0, 297.0))
        self.assertEqual(len(out["pages"]), 4)
        self.assertEqual(out["layout"]["columns"], 2)
        self.assertIn("titulo", [s["id"] for s in out["styles"]["para"]])
        self.assertEqual(len(out["stories"]), 1)
        self.assertEqual(out["pages"][3]["empty_frames"], 4)
        doc1 = self.call(d, "flow.doc.read", page=1)["document"]
        self.assertNotIn("elements", doc1["pages"][0])                    # con page, solo los de esa página
        one = doc1["pages"][1]["elements"]
        self.assertTrue(any(e.get("story") for e in one))
        self.assertTrue(any(e.get("style") == "titulo" for e in one))

    def test_templates_list(self):
        out = self.call(None, "flow.templates.list")
        self.assertIn("cartel_evento", [t["id"] for t in out["templates"]])
        self.assertIn("Álbum 30×30 cm", [p["name"] for p in out["presets"]])

    def test_bad_page(self):
        d = FTP.create("menu")
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.doc.read", page=7)


class CheckTest(Base):
    def test_templates_are_clean(self):
        """Las plantillas de Flow pasan su propia comprobación (sin errores ni avisos)."""
        for t in FTP.TEMPLATES:
            d = FTP.create(t[0])
            FM.normalize(d)
            out = self.call(d, "flow.doc.check")
            self.assertEqual(rules(out), [], t[0])

    def test_check_changes_nothing(self):
        d = FTP.create("cartel_evento")
        before = snap(d)
        self.call(d, "flow.doc.check")
        self.assertEqual(snap(d), before)

    def test_bleed_and_safe_area_fixes(self):
        d = PR.new_print_document("Póster A3", name="Prueba")
        w, h = d["w"], d["h"]
        band = FM.add_shape(d, 0, "rect", x=0, y=h * .8, w=w, h=h * .2, fill="#203060")
        t = FM.add_text(d, 0, "Al borde", "body")
        t.update(x=1.0, y=h * .4, color="#05070F")
        out = self.call(d, "flow.doc.check")
        fixes = {x["rule"]: x["fix"] for x in out["issues"] if x.get("fix")}
        self.assertEqual(fixes["no_bleed"], {"tool": "flow.el.to_bleed", "params": {"id": band["id"]}})
        self.assertEqual(fixes["safe_area"]["tool"], "flow.el.set_box")
        for f in fixes.values():
            self.call(d, f["tool"], **f["params"])
        self.assertLess(band["x"], 0)
        self.assertGreater(band["y"] + band["h"], h)
        again = rules(self.call(d, "flow.doc.check"))
        self.assertNotIn("no_bleed", again)
        self.assertNotIn("safe_area", again)

    def test_overset_fix_continues_story(self):
        d = FTP.create("revista_boda")
        sid = next(iter(d["stories"]))
        FT.set_story_text(d, d["stories"][sid], FTP.SAMPLE * 60)
        FT.reflow(d)
        out = self.call(d, "flow.doc.check")
        fix = next(x["fix"] for x in out["issues"] if x["rule"] == "overset")
        self.assertEqual(fix, {"tool": "flow.text.continue", "params": {"story": sid}})
        n = len(d["pages"])
        res = self.call(d, fix["tool"], **fix["params"])
        self.assertGreater(res["added_pages"], 0)
        self.assertEqual(len(d["pages"]), n + res["added_pages"])
        self.assertFalse(res["overflow"])
        self.assertNotIn("overset", rules(self.call(d, "flow.doc.check")))

    def test_contrast_measured_on_page_with_fix(self):
        d = PR.new_print_document("Póster A3", name="Contraste")
        FM.add_shape(d, 0, "rect", x=-50, y=-50, w=d["w"] + 100, h=d["h"] + 100, fill="#14142A")
        t = FM.add_text(d, 0, "Oscuro sobre oscuro", "title")
        t.update(x=d["w"] * .2, y=d["h"] * .4, w=d["w"] * .6, color="#202040", size=G.mm_to_px(20))
        out = self.call(d, "flow.doc.check")
        fix = next(x["fix"] for x in out["issues"] if x["rule"] == "text_contrast")
        self.assertEqual(fix["tool"], "flow.el.set_color")
        self.call(d, fix["tool"], **fix["params"])
        self.assertNotIn("text_contrast", rules(self.call(d, "flow.doc.check")))

    def test_screen_document_has_no_print_checks(self):
        d = FTP.create("propuesta")
        self.assertEqual([r for r in rules(self.call(d, "flow.doc.check"), ("error", "warn", "info"))
                          if r in ("bleed", "no_bleed", "icc", "dpi")], [])

    def test_text_on_empty_frame_waits_for_photo(self):
        d = FTP.create("cartel_evento")
        out = self.call(d, "flow.doc.check")
        self.assertIn("empty_frame", rules(out, ("info",)))
        self.assertNotIn("text_contrast", rules(out))


class ElementTest(Base):
    def test_graphics_tool_on_its_page(self):
        d = FTP.create("revista_boda")
        title = next(e for e in d["pages"][1]["elements"] if e.get("type") == "text" and not e.get("story"))
        out = self.call(d, "flow.el.set_color", id=title["id"], color="#8A1538")
        self.assertEqual(out["page"], 1)
        self.assertEqual(title["color"], "#8A1538")
        self.assertEqual(self.ctx.page, 1)
        out = self.call(d, "flow.el.set_box", id=title["id"], x=30, y=20)
        self.assertAlmostEqual(out["element"]["x"], 30.0)
        self.assertAlmostEqual(title["x"], G.mm_to_px(30))

    def test_failure_changes_nothing(self):
        d = FTP.create("revista_boda")
        before = snap(d)
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.el.set_color", id="nope", color="#000000")
        with self.assertRaises(Exception):
            self.call(d, "flow.el.set_color", id=d["pages"][0]["elements"][1]["id"], color="azulito")
        self.assertEqual(snap(d), before)

    def test_master_element_is_not_changed_from_a_page(self):
        d = FTP.create("revista_boda")
        m = d["masters"][0]
        el = G.text_el(C.page_view(d, 0, []), "Folio", "body")
        m["elements"].append(el)
        with self.assertRaises(C.ToolError) as cm:
            self.call(d, "flow.el.set_color", id=el["id"], color="#000000")
        self.assertIn("maestra", str(cm.exception))

    def test_group_across_pages_refused(self):
        d = FTP.create("revista_boda")
        a = d["pages"][0]["elements"][1]["id"]
        b = d["pages"][1]["elements"][0]["id"]
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.el.group", ids=f"{a},{b}")


def photos(folder, n, big=False):
    """Fotos sintéticas en Subidos con su hora (dos pausas largas = tres capítulos)."""
    import time
    import cv2
    import numpy as np
    os.makedirs(folder, exist_ok=True)
    rng = np.random.default_rng(3)
    out = []
    t0 = time.time() - 86400
    for k in range(n):
        w, h = ((1500, 1000) if k % 3 else (1000, 1500)) if not big else ((3600, 2400) if k % 3 else (2400, 3600))
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = rng.integers(60, 200, 3)
        cv2.circle(img, (w // 2, h // 2), min(w, h) // 4, tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
        name = f"foto{k:02d}.jpg"
        path = os.path.join(folder, name)
        cv2.imwrite(path, img)
        t = t0 + (k * 3 // n) * 7200 + k * 60
        os.utime(path, (t, t))
        out.append("subidos:" + name)
    return out


class CreateTest(Base):
    def setUp(self):
        super().setUp()
        self.up = os.path.join(self.cfg, "subidos")
        self.ctx = C.Ctx(cfg_dir=self.cfg, uploads_dir=self.up)

    def test_new_documents(self):
        a = C.new_document(self.ctx, template="menu", brand=False)
        self.assertEqual(a["unit"], "mm")
        b = C.new_document(self.ctx, preset="Álbum 30×30 cm", pages=3, brand=False)
        self.assertEqual(len(b["pages"]), 3)
        c = C.new_document(self.ctx, product="Lona PVC 300×100", width=400, height=100, view_m=6, brand=False)
        self.assertEqual(c["production"]["view_m"], 6.0)
        self.assertEqual([round(v) for v in PR.trim_mm(c, 0)], [400, 100])
        with self.assertRaises(C.ToolError):
            C.new_document(self.ctx, product="Póster A3", width=400, height=500)    # de norma: no se cambia
        with self.assertRaises(C.ToolError):
            C.new_document(self.ctx, template="menu", preset="Revista A4")
        with self.assertRaises(C.ToolError):
            C.new_document(self.ctx, template="no_existe")

    def test_pages_and_sections(self):
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        out = self.call(d, "flow.page.insert", after=0, count=2)
        self.assertEqual((out["pages"], out["count"]), ([1, 2], 3))
        self.call(d, "flow.page.section", section="Entrevista", page=2)
        self.assertEqual(d["pages"][2]["section"], "Entrevista")
        first = d["pages"][0]["id"]
        out = self.call(d, "flow.page.insert", after=0, before=True)          # una portada delante
        self.assertEqual(out["pages"], [0])
        self.assertEqual(d["pages"][1]["id"], first)

    def test_text_styles_survive(self):
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        t = self.call(d, "flow.text.add", text="Portada", style="titulo", align="center", color="#7A2E3A")
        el = FM.find(d, t["id"])[1]
        self.assertEqual(el["pstyle"], "titulo")
        FT.apply_styles(d)
        self.assertEqual((el["align"], el["color"]), ("center", "#7A2E3A"))   # cambios sobre el estilo
        b = self.call(d, "flow.text.add", text="Texto de cuerpo", y=80)
        out = self.call(d, "flow.text.style_set", style="cuerpo", color="#334455", size=4)
        self.assertGreaterEqual(out["used_by"], 1)
        self.assertEqual(FM.find(d, b["id"])[1]["color"], "#334455")
        new = self.call(d, "flow.text.style_set", style="destacado_p", name="Destacado", based_on="cuerpo",
                        bold=True)
        self.assertTrue(new["created"])
        self.call(d, "flow.text.style", id=b["id"], style="destacado_p")
        self.assertTrue(FM.find(d, b["id"])[1]["bold"])
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.text.add", text="x", style="no_hay")

    def test_article_continues(self):
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        out = self.call(d, "flow.text.article", text=("Párrafo de prueba con varias palabras. " * 40 + "\n\n") * 30)
        self.assertGreater(out["added_pages"], 0)
        self.assertFalse(out["overflow"])
        self.assertEqual(len(d["pages"]), 1 + out["added_pages"])

    def test_place_photos_story(self):
        names = photos(self.up, 12)
        d = C.new_document(self.ctx, preset="Álbum 30×30 cm", brand=False)
        before = snap(d)
        with self.assertRaises(C.ToolError):                     # una que no está: no se pone ninguna
            self.call(d, "flow.photos.place", photos=",".join(names + ["subidos:no.jpg"]))
        self.assertEqual(snap(d), before)
        out = self.call(d, "flow.photos.place", photos=",".join(names), after=0, names="Ceremonia|Banquete|Fiesta")
        self.assertEqual(out["photos"], 12)
        self.assertEqual(out["chapters"], 3)
        self.assertEqual([d["pages"][j]["section"] for j in out["pages"] if d["pages"][j]["section"]][:1],
                         ["Ceremonia"])
        frames = [e for pg in d["pages"] for e in pg["elements"] if e.get("type") == "image" and e.get("path")]
        self.assertEqual(len(frames), 12)
        self.assertTrue(all(e["asset"] in d["assets"] for e in frames))
        toc = self.call(d, "flow.toc.add", page=0, levels="section", title="Capítulos")
        self.assertEqual(toc["entries"], 3)
        self.assertNotIn("overlap", rules(self.call(d, "flow.doc.check", page=0)))

    def test_frames_and_photo(self):
        names = photos(self.up, 2)
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        f = self.call(d, "flow.el.add_frame", x=20, y=20, w=100, h=80)
        self.assertTrue(f["element"]["empty"])
        out = self.call(d, "flow.el.put_photo", id=f["id"], photo=names[0])
        self.assertFalse(out["element"]["empty"])
        g = self.call(d, "flow.el.add_frame", field="Foto", photo=names[1])
        self.assertEqual(FM.find(d, g["id"])[1]["field"], "Foto")

    def test_table_reads_and_prints(self):
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        out = self.call(d, "flow.table.add", rows="Hora;Momento\n12:00;Ceremonia\n14:00;Banquete", w=120)
        self.assertEqual((out["rows"], out["cols"]), (3, 2))
        FT.apply_styles(d)
        head = [e for e in d["pages"][0]["elements"] if e.get("table") and e.get("cell") == [0, 0]
                and e["type"] == "text"][0]
        self.assertEqual(head["color"], "#FFFFFF")                    # la cabecera sigue en claro
        bad = rules(self.call(d, "flow.doc.check"))
        self.assertNotIn("text_contrast", bad)
        self.assertNotIn("thin_line", bad)

    def test_brand(self):
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.brand.apply")
        from tests.test_graphics_ai import make_brand
        make_brand(self.cfg)
        ctx = C.Ctx(cfg_dir=self.cfg, uploads_dir=self.up)
        self.call(d, "flow.text.add", text="Con marca", style="titulo")
        out = C.apply("flow.brand.apply", d, ctx)
        self.assertTrue(out["brand"])
        self.assertTrue(d.get("brand"))
        e = C.new_document(ctx, template="menu")
        self.assertTrue(e.get("brand"))

    def test_table_takes_brand_colors(self):
        from tests.test_graphics_ai import make_brand
        import brand_core.model as BM
        import brand_core.store as BS
        b = make_brand(self.cfg)
        b["colors"] = [BM._norm_color({"hex": h, "role": r}) for h, r in
                       (("#2F4A3A", "primary"), ("#F4EFE6", "neutral"))]
        BS.save(self.cfg, b)
        ctx = C.Ctx(cfg_dir=self.cfg, uploads_dir=self.up)
        d = C.new_document(ctx, preset="Revista A4")
        C.apply("flow.table.add", d, ctx, rows="Pieza;Precio\nTaza;18 €")
        out = C.apply("flow.doc.check", d, ctx)
        self.assertNotIn("colors_only_palette", rules(out))           # sin colores fuera de la paleta
        plain = C.new_document(ctx, preset="Revista A4", brand=False)
        C.apply("flow.table.add", plain, ctx, rows="Pieza;Precio\nTaza;18 €")
        self.assertNotIn("colors_only_palette", rules(C.apply("flow.doc.check", plain, ctx)))   # sin marca, ni se mira

    def test_graphics_tools_on_a_page(self):
        names = photos(self.up, 1)
        d = C.new_document(self.ctx, preset="Revista A4", brand=False)
        self.call(d, "flow.page.insert", after=0)
        f = self.call(d, "flow.el.add_frame", page=1, photo=names[0])
        t = self.call(d, "flow.text.add", text="Sobre la foto", style="titulo", page=1, y=200, color="#FFFFFF")
        sh = self.call(d, "flow.photo.shade", id=t["id"], kind="box", color="#000000", opacity=0.6)
        self.assertEqual(sh["page"], 1)
        els = d["pages"][1]["elements"]
        self.assertLess(els.index(FM.find(d, sh["id"])[1]), els.index(FM.find(d, t["id"])[1]))
        r = self.call(d, "flow.el.add_shape", shape="rect", page=1, x=10, y=10, w=20, h=20, fill="#C02040")
        self.assertEqual(r["page"], 1)
        self.call(d, "flow.photo.adjust", id=f["id"], bright=10)
        self.assertEqual(FM.find(d, f["id"])[1]["adj"]["bright"], 10)

    def test_merge_catalog(self):
        names = photos(self.up, 3)
        d = C.new_document(self.ctx, preset="Catálogo A4 horizontal", brand=False)
        self.call(d, "flow.el.add_frame", x=12, y=12, w=120, h=160, field="Foto")
        self.call(d, "flow.text.add", text="{{Nombre}}", style="titulo", x=150, y=30, w=120)
        self.call(d, "flow.text.add", text="{{Precio}} €", style="subtitulo", x=150, y=150, w=120)
        before = snap(d)
        data = "Nombre;Precio;Foto\n" + "\n".join(f"Taza {k};{10 + k};{names[k]}" for k in range(3))
        out = C.NEW["flow.data.merge"](d, self.ctx, data=data)
        self.assertEqual(snap(d), before)                           # el de partida no cambia
        new = out["document"]
        self.assertEqual((out["records"], len(new["pages"])), (3, 3))
        texts = [e["text"] for e in new["pages"][2]["elements"] if e.get("type") == "text"]
        self.assertIn("Taza 2", texts)
        self.assertTrue(any(e.get("path") for e in new["pages"][2]["elements"] if e.get("type") == "image"))
        with self.assertRaises(C.ToolError):
            C.NEW["flow.data.merge"](d, self.ctx, data="Nombre;Foto\nTaza;" + names[0])   # falta Precio


class SignageTest(Base):
    def test_products_and_reading(self):
        out = self.call(None, "flow.signage.products")
        rows = [r for g in out["groups"].values() for r in g]
        lona = next(r for r in rows if r["name"] == "Lona PVC 300×100")
        self.assertTrue(lona["orientative"])
        self.assertEqual(lona["scale"], 10.0)
        d = FTP.create("cartel_evento")
        r = self.call(d, "flow.signage.reading")
        self.assertEqual(r["view_m"], 1.5)
        self.assertEqual(r["photo_ppi"], round(PR.distance_ppi(1.5)))
        far = self.call(d, "flow.signage.reading", view_m=6)
        self.assertGreater(far["min_text_size"], r["min_text_size"])

    def test_view_distance_and_text_fix(self):
        d = PR.new_print_document("Póster 50×70", name="Lejos")
        t = FM.add_text(d, 0, "LETRA PEQUEÑA", "body")
        t.update(x=G.mm_to_px(40), y=G.mm_to_px(300), w=G.mm_to_px(400), size=G.mm_to_px(8), color="#05070F")
        before = rules(self.call(d, "flow.doc.check"))
        self.assertNotIn("view_text", before)                         # sin distancia no se sabe
        out = self.call(d, "flow.signage.view", view_m=8)
        self.assertEqual(d["production"]["view_m"], 8.0)
        fix = next(x["fix"] for x in self.call(d, "flow.doc.check")["issues"] if x["rule"] == "view_text")
        self.assertEqual(fix["tool"], "flow.el.set_font")
        self.assertGreaterEqual(fix["params"]["size"], out["min_text_size"])
        self.call(d, fix["tool"], **fix["params"])
        self.assertNotIn("view_text", rules(self.call(d, "flow.doc.check")))
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.signage.view", view_m=0)

    def test_campaign(self):
        import flow_store as FS
        d = FTP.create("cartel_evento")
        FM.normalize(d)
        path = FS.doc_path(self.cfg, d["id"])
        FS.save(self.cfg, d, path)
        ctx = C.Ctx(cfg_dir=self.cfg, path=path)
        with self.assertRaises(C.ToolError):
            C.apply("flow.signage.campaign", d, ctx, sizes="Póster A3@100×100")       # de norma
        with self.assertRaises(C.ToolError):
            C.apply("flow.signage.campaign", d, ctx, sizes="No existe")
        out = C.apply("flow.signage.campaign", d, ctx, sizes="Póster A3 | Lona PVC 300×100@400×100")
        self.assertEqual([x["product"] for x in out["documents"]], ["Póster A3", "Lona PVC 300×100"])
        self.assertEqual(out["documents"][1]["size_mm"], [400.0, 100.0])
        self.assertEqual(len(d["production"]["campaign_sizes"]), 2)
        a3, lona = (x for x, _p in out["made"])
        self.assertNotIn("campaign_outdated", rules(C.apply("flow.doc.check", a3, ctx)))
        d["pages"][0]["elements"][2]["text"] = "OTRO NOMBRE"
        FS.save(self.cfg, d, path)
        self.assertIn("campaign_outdated", rules(C.apply("flow.doc.check", a3, ctx)))


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flow
        import flow_store as FS
        cls.cfg = tempfile.mkdtemp()
        cls.v, cls.FS = flow.FlowView(cls.cfg), FS

    def setUp(self):
        doc = FTP.create("revista_boda")                               # cada prueba, el suyo: otras abren otro
        FM.normalize(doc)
        self.v.load_doc(doc, self.FS.doc_path(self.cfg, doc["id"]))

    @classmethod
    def tearDownClass(cls):
        cls.v.close()
        cls.v.deleteLater()
        APP.processEvents()
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def test_run_is_one_undo_step(self):
        from actions import bind as AB
        import flow_ai
        v = self.v
        title = next(e for e in v.doc["pages"][1]["elements"] if e.get("type") == "text" and not e.get("story"))
        before = copy.deepcopy(title)
        self.assertIsNotNone(AB.handler("flow.el.set_color"))           # enlazada con las demás de Flow
        out = flow_ai.run(v, "flow.el.set_color", id=title["id"], color="#8A1538")
        self.assertEqual(v.page, 1)
        self.assertEqual(FM.find(v.doc, title["id"])[1]["color"], "#8A1538")
        self.assertIn("element", out)
        v.undo()
        self.assertEqual(FM.find(v.doc, title["id"])[1]["color"], before["color"])

    def test_new_and_merge_open_a_document(self):
        import flow_ai
        v = self.v
        out = flow_ai.handlers(v)["flow.doc.new"](template="cartel_evento", brand=False)
        self.assertEqual(v.doc["name"], "Cartel de evento 50×70")
        self.assertEqual(out["document"]["id"], v.doc["id"])
        self.assertTrue(os.path.exists(v.path))                      # guardado al abrirlo
        first = v.doc["id"]
        flow_ai.run(v, "flow.text.add", text="{{Nombre}}", style="titulo", y=40)
        out = flow_ai.handlers(v)["flow.data.merge"](data="Nombre\nUno\nDos")
        self.assertEqual(out["records"], 2)
        self.assertNotEqual(v.doc["id"], first)

    def test_campaign_saves_the_sizes(self):
        import flow_ai
        import flow_store as FS
        v = self.v
        flow_ai.handlers(v)["flow.doc.new"](template="cartel_evento", brand=False)
        out = flow_ai.run(v, "flow.signage.campaign", sizes="Póster A3")
        self.assertNotIn("made", out)
        new = FS.doc_path(v.cfg_dir, out["documents"][0]["id"])
        self.assertTrue(os.path.exists(new))
        self.assertEqual(FS.read(new)["production"]["campaign"]["source_path"], v.path)
        self.assertEqual(len(v.doc["production"]["campaign_sizes"]), 1)

    def test_read_needs_no_undo(self):
        import flow_ai
        n = self.v.hist.can_undo()
        out = flow_ai.run(self.v, "flow.doc.read")
        self.assertIn("document", out)
        self.assertEqual(self.v.hist.can_undo(), n)


if __name__ == "__main__":
    unittest.main()
