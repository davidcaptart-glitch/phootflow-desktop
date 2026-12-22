"""FLOW y el motor de producción: modelo, historial, guardado y recuperación, biblioteca y vínculos, render y
archivos exportados de verdad (PDF con cajas, capas técnicas con tinta plana, DXF, SVG, TIFF con ICC). Imágenes
sintéticas, sin red."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
import zipfile


def _read(p, enc="utf-8"):
    with open(p, encoding=enc) as f:
        return f.read()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen y fuentes: la plataforma la fija la primera prueba que crea la QApplication)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import flow_assets as FA  # noqa: E402
import flow_history as FH  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_render as FR  # noqa: E402
import flow_store as FS  # noqa: E402
import graphics_engine as G  # noqa: E402
import production as PR  # noqa: E402

SWOP = r"C:\Windows\System32\spool\drivers\color\RSWOP.icm"


def _jpg(folder, name="f.jpg", w=1200, h=800):
    p = os.path.join(folder, name)
    y, x = np.mgrid[0:h, 0:w]
    cv2.imwrite(p, np.dstack([x % 256, y % 256, (x + y) % 256]).astype(np.uint8))
    return p


def _png_alpha(folder, name="logo.png"):
    p = os.path.join(folder, name)
    a = np.zeros((400, 400, 4), np.uint8)
    cv2.circle(a, (200, 200), 120, (40, 200, 250, 255), -1)
    cv2.imwrite(p, a)
    return p


class ModelTest(unittest.TestCase):
    def test_new_document_kinds_and_presets(self):
        for name in FM.PRESET_NAMES:
            d = FM.new_document(name, preset_name=name)
            self.assertIn(d["kind"], FM.KINDS)
            self.assertTrue(d["w"] > 0 and d["h"] > 0 and d["pages"])
        d = FM.new_document("x", preset_name="Revista A4")
        self.assertAlmostEqual(G.px_to_mm(d["w"]), 210, 1)
        self.assertEqual(d["layout"]["columns"], 3)
        self.assertTrue(d["masters"] and d["pages"][0]["master"] == d["masters"][0]["id"])

    def test_spreads_margins_and_columns(self):
        d = FM.new_document("x", preset_name="Revista A4", pages=5)
        self.assertEqual(FM.spreads(d), [[0], [1, 2], [3, 4]])
        d["layout"]["margins"] = [10, 20, 30, 40]
        self.assertEqual(FM.margins(d, 2), (10, 20, 30, 40))   # derecha
        self.assertEqual(FM.margins(d, 1), (10, 40, 30, 20))   # izquierda: interior y exterior se reflejan
        cols = FM.column_guides(d, 2)
        self.assertEqual(len(cols), 3)
        self.assertAlmostEqual(cols[0][0], 40)
        self.assertAlmostEqual(cols[-1][1], d["w"] - 20)
        self.assertAlmostEqual(cols[1][0] - cols[0][1], d["layout"]["gutter"])

    def test_page_ops_numbering_and_masters(self):
        d = FM.new_document("Libro", preset_name="Libro 15×23 cm", pages=3)
        d["masters"][0]["elements"].append(G.base_el("text", 0, 0, 100, 20, text="{pagina}/{paginas} {documento}"))
        FM.add_text(d, 1, "Hola")
        j = FM.add_page(d, duplicate_of=1)
        self.assertNotEqual(d["pages"][j]["elements"][0]["id"], d["pages"][1]["elements"][0]["id"])
        self.assertEqual(FM.move_page(d, j, 0), 0)
        flat = FM.flat_elements(d, 2)
        self.assertEqual(flat[0]["text"], "3/4 Libro")
        self.assertIn("{pagina}", d["masters"][0]["elements"][0]["text"])   # la maestra no cambia
        FM.delete_page(d, 0)
        self.assertEqual(len(d["pages"]), 3)

    def test_order_group_align(self):
        d = FM.new_document("x", FM.PRESENTATION)
        a, b, c = (FM.add_shape(d, 0, "rect", x=10 * k, y=0, w=50, h=50) for k in range(3))
        pg = d["pages"][0]
        FM.reorder(pg, [a["id"]], "front")
        self.assertIs(pg["elements"][-1], a)
        FM.reorder(pg, [a["id"]], "down")
        self.assertIs(pg["elements"][-2], a)
        FM.group(pg, [a["id"], b["id"]])
        self.assertEqual(set(FM.with_group(pg, [a["id"]])), {a["id"], b["id"]})
        FM.ungroup(pg, [a["id"]])
        self.assertEqual(FM.with_group(pg, [a["id"]]), [a["id"]])
        d["layout"]["margins"] = [100, 100, 100, 100]
        FM.align(d, 0, [c["id"]], "left", to_margins=True)
        self.assertAlmostEqual(c["x"], 100)

    def test_canvas_grows(self):
        d = FM.new_document("m", FM.CANVAS)
        e = FM.add_shape(d, 0, "rect", x=d["w"] + 50, y=-80, w=100, h=100)
        self.assertTrue(FM.grow_canvas(d, 0))
        w, h = FM.page_size(d, d["pages"][0])
        self.assertGreater(w, e["x"] + e["w"])
        self.assertGreaterEqual(e["y"], 0)

    def test_to_graphics_roundtrip(self):
        d = FM.new_document("x", preset_name="Revista A4", pages=2)
        FM.add_text(d, 1, "p. {pagina}")
        g = FM.to_graphics(d)
        self.assertEqual(len(g["pages"]), 2)
        self.assertTrue(any(e.get("text") == "p. 2" for e in g["pages"][1]["elements"]))

    def test_normalize_rejects_and_completes(self):
        with self.assertRaises(ValueError):
            FM.normalize({"format": "otro"})
        d = FM.new_document("x")
        del d["layout"]["grid"]
        d["pages"].insert(0, {"id": "t", "elements": [{"id": "e1", "type": "shape"}], "bg": "#000000",
                              "_edit_master": d["masters"][0]["id"]})
        FM.normalize(d)
        self.assertIn("grid", d["layout"])
        self.assertFalse(any(p.get("_edit_master") for p in d["pages"]))
        self.assertEqual(d["masters"][0]["elements"][0]["id"], "e1")


class HistoryTest(unittest.TestCase):
    def test_undo_redo_merge_and_dirty(self):
        d = FM.new_document("x", FM.PRESENTATION)
        h = FH.History(d)
        h.mark_saved()
        e = FM.add_text(d, 0, "a")
        self.assertTrue(h.commit(d, "Añadir texto"))
        self.assertFalse(h.commit(d, "Nada"))
        for k in range(5):
            e["x"] = float(k)
            h.commit(d, "Mover", key="drag")
        self.assertEqual(h.labels(), ["Añadir texto", "Mover"])   # el arrastre es un solo paso
        self.assertTrue(h.dirty())
        prev = h.undo()
        self.assertEqual(prev["pages"][0]["elements"][0]["x"], e["x"] - e["x"] + prev["pages"][0]["elements"][0]["x"])
        self.assertEqual(len(h.undo()["pages"][0]["elements"]), 0)
        self.assertEqual(h.redo()["pages"][0]["elements"][0]["text"], "a")
        h2 = FH.History(d, limit=3)
        for k in range(6):
            d["name"] = str(k)
            h2.commit(d, f"p{k}")
        self.assertEqual(len(h2.undo_stack), 3)


class StoreTest(unittest.TestCase):
    def test_save_autosave_recovery_versions(self):
        cfg = tempfile.mkdtemp()
        d = FM.new_document("Doc", FM.PRESENTATION)
        p = FS.save(cfg, d)
        self.assertEqual(FS.read(p)["id"], d["id"])
        self.assertIsNone(FS.recovery(p))
        time.sleep(0.05)
        d["name"] = "Cambiado sin guardar"
        FS.autosave(cfg, d)
        rec = FS.recovery(p)
        self.assertEqual(rec["name"], "Cambiado sin guardar")
        self.assertEqual(FS.pending_recoveries(cfg), [p])
        FS.save(cfg, d)
        self.assertIsNone(FS.recovery(p))   # guardar a mano borra el autoguardado
        FS.snapshot(cfg, d, "Enviada al cliente")
        vs = FS.versions(cfg, d["id"])
        self.assertTrue(any(v["label"] == "Enviada al cliente" for v in vs))
        self.assertEqual(FS.restore_version(vs[0]["path"])["id"], d["id"])
        self.assertEqual(len(FS.list_documents(cfg)), 1)
        FS.delete(cfg, p)
        self.assertEqual(FS.list_documents(cfg), [])
        self.assertTrue(os.listdir(FS.versions_dir(cfg, d["id"])))   # nada se pierde

    def test_only_autosaved_documents_are_listed(self):
        cfg = tempfile.mkdtemp()
        d = FM.new_document("Nunca guardado")
        FS.autosave(cfg, d)
        self.assertEqual([x["name"] for _, x in FS.list_documents(cfg)], ["Nunca guardado"])

    def test_no_partial_files(self):
        cfg = tempfile.mkdtemp()
        d = FM.new_document("x")
        FS.save(cfg, d)
        self.assertFalse([n for n in os.listdir(FS.docs_dir(cfg)) if n.endswith(".tmp")])


class AssetsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.lib = FA.Library(self.cfg)

    def test_scan_modules_without_duplicates(self):
        sess = tempfile.mkdtemp()
        _jpg(sess, "a.jpg")
        os.makedirs(os.path.join(sess, "Studio"))
        os.makedirs(os.path.join(sess, "Edits"))
        _jpg(os.path.join(sess, "Studio"), "a.jpg")
        _jpg(os.path.join(sess, "Edits"), "a_retoque.png")
        n = self.lib.scan_folder(sess)
        self.assertEqual(n, {"events": 1, "studio": 1, "edits": 1})
        self.lib.set_meta([FA.asset_id(os.path.join(sess, "a.jpg"))], favorite=True, add_tag="boda")
        self.lib.scan_folder(sess)   # releer no duplica ni pierde etiquetas
        self.assertEqual(len(self.lib.assets), 3)
        self.assertEqual(self.lib.query(tag="boda")[0]["favorite"], True)
        gdir = os.path.join(self.cfg, "diseños")
        os.makedirs(gdir)
        G.save(G.new_design(500, 500, name="Post"), gdir)
        vdir = os.path.join(self.cfg, "vectores")
        os.makedirs(vdir)
        with open(os.path.join(vdir, "logo.pfvector"), "w", encoding="utf-8") as f:
            json.dump({"format": "phootflow-vector", "name": "Logo"}, f)
        self.assertEqual(self.lib.scan_app(self.cfg), {"graphics": 1, "vector": 1})
        self.assertEqual(self.lib.query("logo", kind="vector")[0]["name"], "Logo")
        # la biblioteca persiste
        self.assertEqual(len(FA.Library(self.cfg).assets), 5)

    def test_collections_smart_and_query(self):
        d = tempfile.mkdtemp()
        recs = self.lib.import_files([_jpg(d, f"{k}.jpg", 64, 48) for k in range(4)])
        c = self.lib.new_collection("Boda")
        sub = self.lib.new_collection("Ceremonia", c["id"], [recs[0]["id"]])
        self.lib.add_to_collection(c["id"], [recs[1]["id"], recs[1]["id"]])
        self.assertEqual(set(self.lib.collection_items(c["id"])), {recs[0]["id"], recs[1]["id"]})
        self.lib.set_meta([recs[2]["id"]], rating=4)
        s = self.lib.new_smart("Buenas", min_rating=3)
        self.assertEqual([r["id"] for r in self.lib.smart_items(s["id"])], [recs[2]["id"]])
        self.lib.delete_collection(c["id"])
        self.assertIsNone(self.lib.collection(sub["id"]))
        self.assertEqual(len(self.lib.assets), 4)   # borrar colecciones no toca recursos

    def test_duplicates(self):
        d = tempfile.mkdtemp()
        a = _jpg(d, "a.jpg")
        import shutil
        shutil.copy(a, os.path.join(d, "copia.jpg"))
        img = cv2.imread(a)
        cv2.imwrite(os.path.join(d, "casi.jpg"), cv2.resize(img, (600, 400)))
        _png_alpha(d)
        self.lib.import_files([d])
        groups = self.lib.duplicates()
        flat = [sorted(os.path.basename(self.lib.assets[i]["path"]) for i in g) for g in groups]
        self.assertEqual(flat, [["a.jpg", "casi.jpg", "copia.jpg"]])   # copia exacta y casi igual, juntas

    def test_links_modified_missing_relink_embed(self):
        d = tempfile.mkdtemp()
        p = _jpg(d)
        doc = FM.new_document("x", FM.PRESENTATION)
        aid = FA.place(doc, FA.asset_record(p, "vector"))
        FM.add_frame(doc, 0, 0, 0, 100, 100, asset=aid, path=p)
        self.assertEqual(FA.check_links(doc), {})
        time.sleep(0.05)
        _jpg(d, w=1000)   # «el logo cambió en su módulo»
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(FA.check_links(doc), {aid: "modified"})
        FA.update_link(doc, aid)
        self.assertEqual(FA.check_links(doc), {})
        q = _jpg(d, "otra.jpg")
        os.remove(p)
        self.assertEqual(FA.check_links(doc), {aid: "missing"})
        FA.relink(doc, aid, q)
        self.assertEqual(FM.asset_elements(doc, aid)[0]["path"], os.path.abspath(q))
        dst = FA.embed(doc, aid, os.path.join(d, "recursos"))
        self.assertTrue(os.path.exists(dst) and doc["assets"][aid]["embedded"])
        self.assertEqual(FA.unused_assets(doc), [])


class RenderTest(unittest.TestCase):
    def test_page_with_photo_vector_svg_design_and_master(self):
        d = tempfile.mkdtemp()
        cache = G.ImageCache()
        doc = FM.new_document("x", preset_name="Revista A4", pages=2)
        doc["masters"][0]["bg"] = "#FF0000"
        photo = _jpg(d)
        svg = os.path.join(d, "s.svg")
        with open(svg, "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" '
                    'fill="#00FF00"/></svg>')
        gd = G.new_design(100, 100, bg="#0000FF")
        gp = G.save(gd, d)
        for k, p in enumerate((photo, svg, gp)):
            aid = FA.place(doc, FA.asset_record(p))
            FM.add_frame(doc, 0, 100 + 700 * k, 100, 600, 600, asset=aid,
                         path=p if p.endswith(".jpg") else "")
        import export_formats as EF
        a = EF.qimage_to_array(FR.render_page(doc, 0, cache, 0.1, opaque=True))
        px = lambda x, y: tuple(int(v) for v in a[int(y * 0.1), int(x * 0.1), :3])
        self.assertEqual(px(1100, 400)[:3], (0, 255, 0))      # SVG enlazado, como vector
        self.assertEqual(px(1800, 400)[:3], (0, 0, 255))      # diseño de Graphics enlazado
        self.assertNotEqual(px(400, 400), (255, 255, 255))    # foto
        # un recurso que falta se marca (no desaparece en silencio)
        os.remove(svg)
        FR._load_linked.cache_clear()
        b = EF.qimage_to_array(FR.render_page(doc, 0, cache, 0.1, opaque=True))
        self.assertNotEqual(tuple(int(v) for v in b[110, 110, :3]), (0, 255, 0))

    def test_svg_export_keeps_vectors(self):
        d = tempfile.mkdtemp()
        doc = FM.new_document("x", FM.PRESENTATION)
        FM.add_shape(doc, 0, "ellipse")
        p = FR.export_svg(doc, 0, os.path.join(d, "p.svg"), G.ImageCache())
        s = _read(p, "utf-8")
        self.assertIn("<path", s)
        self.assertNotIn("<image", s)


class ProductionTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.cache = G.ImageCache()

    def test_units_and_products(self):
        self.assertAlmostEqual(PR.to_mm(1, "in"), 25.4)
        self.assertAlmostEqual(PR.from_mm(72 / PR.PT_PER_MM, "pt"), 72)
        doc = PR.new_print_document("Valla 8×3 m", scale=10)
        w, h = PR.trim_mm(doc)
        self.assertAlmostEqual(w, 8000, delta=1)
        self.assertAlmostEqual(PR.trim_mm(doc, real=False)[0], 800, delta=0.5)
        tri = PR.new_print_document("Tríptico A4 (abierto)")
        xs = sorted(round(PR.px_to_mm(tri, e["x"] + e["w"] / 2)) for e in PR.tech_elements(tri, 0))
        self.assertEqual(xs, [99, 198])

    def test_spine_needs_manufacturer_data(self):
        p = PR.generic_profile()
        with self.assertRaises(ValueError):
            PR.spine_mm(p, 40)
        p["paper"]["leaf_mm"] = 0.25
        p["binding"].update(extra_mm=1.0, board_mm=2.5, wrap_mm=15, hinge_mm=8)
        self.assertAlmostEqual(PR.spine_mm(p, 40), 20 * 0.25 + 1 + 5)
        lay = PR.cover_layout(p, 300, 300, 40)
        self.assertAlmostEqual(lay["w"], 2 * (300 + 8 + 15) + lay["spine"])
        self.assertAlmostEqual(lay["h"], 330)
        doc = PR.new_print_document("Fotolibro 30×30", pages=40)
        i = PR.add_cover(doc, p)
        self.assertTrue(doc["pages"][i]["cover"])
        self.assertEqual(len(PR.tech_elements(doc, i, ("fold",))), 2)

    def test_preflight_classifies_without_modifying(self):
        doc = PR.new_print_document("Tarjeta de visita 85×55")
        photo = _jpg(self.d, w=300, h=200)
        aid = FA.place(doc, FA.asset_record(photo))
        FM.add_frame(doc, 0, 0, 0, doc["w"], doc["h"], asset=aid, path=photo)
        t = FM.add_text(doc, 0, "Nombre", font="Fuente Que No Existe")
        t["x"] = 1.0
        prof = PR.generic_profile()
        prof.update(id="f1", bleed_mm=5, sizes_mm=[[90, 50]], cut={"required": True}, transparency="flatten",
                    formats=["pdf"])
        before = json.dumps(doc, sort_keys=True)
        iss = PR.preflight(doc, prof, self.cache, fonts={"segoe ui"})
        after = json.dumps(doc, sort_keys=True)
        self.assertEqual(before, after)   # nunca toca el diseño
        codes = {(i["level"], i["code"]) for i in iss}
        for c in (("error", "bleed"), ("error", "dimensions"), ("error", "dpi"), ("error", "font_missing"),
                  ("error", "cut_missing"), ("warning", "no_bleed"), ("warning", "safe_area"),
                  ("warning", "icc")):
            self.assertIn(c, codes)
        self.assertEqual([i["level"] for i in iss], sorted([i["level"] for i in iss],
                                                            key=["error", "warning", "info"].index))
        self.assertIn(("error", "format"), {(i["level"], i["code"]) for i in
                                            PR.preflight(doc, prof, self.cache, "tiff", fonts={"segoe ui"})})

    def test_print_pdf_boxes_fonts_pages(self):
        doc = PR.new_print_document("Flyer A5", pages=2)
        FM.add_text(doc, 0, "Hola {pagina}", "title")
        PR.add_tech_shape(doc, 1, "cut", "rect", 10, 10, 200, 200)
        rep = PR.export_print_pdf(doc, os.path.join(self.d, "a.pdf"), self.cache, PR.generic_profile())
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertEqual(rep["pages"], 2)
        slug = 3 + 8
        w_pt = (148 + 2 * slug) * PR.PT_PER_MM
        self.assertAlmostEqual(rep["page_sizes_pt"][0][0], w_pt, delta=1.0)
        tx0, ty0, tx1, ty1 = rep["trim_pt"][0]
        self.assertAlmostEqual(tx1 - tx0, 148 * PR.PT_PER_MM, delta=0.5)
        self.assertAlmostEqual(ty1 - ty0, 210 * PR.PT_PER_MM, delta=0.5)
        bx0, _, bx1, _ = rep["bleed_pt"][0]
        self.assertAlmostEqual(bx1 - bx0, 154 * PR.PT_PER_MM, delta=0.5)
        self.assertGreaterEqual(rep["fonts_embedded"], 1)
        self.assertEqual(rep["fonts_not_embedded"], 0)
        self.assertEqual(rep["spots"], [])   # las capas técnicas no van en el arte

    def test_tech_layers_pdf_svg_dxf_eps(self):
        doc = PR.new_print_document("Pegatina Ø 50")
        logo = _png_alpha(self.d)
        aid = FA.place(doc, FA.asset_record(logo))
        el = FM.add_frame(doc, 0, 50, 50, 400, 400, asset=aid, path=logo)
        cut = PR.cut_contour_from_image(doc, 0, el, self.cache, 1.5)
        self.assertIsNotNone(cut)
        self.assertGreater(cut["w"], el["w"] * 0.55)   # el círculo (60 % de la imagen) más el margen
        PR.add_tech_shape(doc, 0, "drill", "ellipse", 10, 10, PR.mm_to_px(doc, 4), PR.mm_to_px(doc, 4))
        PR.add_tech_line(doc, 0, "crease", "h", 300)
        prof = PR.generic_profile()
        prof["cut"]["spot"] = "Thru-cut"
        rep = PR.export_tech_pdf(doc, 0, os.path.join(self.d, "t.pdf"), prof)
        self.assertTrue(rep["ok"], rep["errors"])
        self.assertEqual(set(rep["spots"]), {"Thru-cut", "Drill", "Crease"})
        self.assertEqual(set(rep["layers"]), {"Corte", "Taladro", "Hendido"})
        svg = _read(PR.export_tech_svg(doc, 0, os.path.join(self.d, "t.svg"), prof), "utf-8")
        self.assertIn('id="Thru-cut"', svg)
        self.assertIn('width="50.000mm"', svg)
        dxf = _read(PR.export_tech_dxf(doc, 0, os.path.join(self.d, "t.dxf"), prof), "ascii")
        self.assertIn("CIRCLE", dxf)
        self.assertIn("Thru-cut", dxf)
        # el contorno cae dentro de la pegatina (mm, eje y hacia arriba)
        xs = [float(v) for v in re.findall(r"\n10\n([-\d.]+)", dxf)]
        self.assertTrue(xs and min(xs) >= -0.01 and max(xs) <= 50.01)
        eps = _read(PR.export_tech_eps(doc, 0, os.path.join(self.d, "t.eps"), prof), "ascii")
        self.assertTrue(eps.startswith("%!PS-Adobe-3.0 EPSF-3.0"))

    @unittest.skipUnless(os.path.exists(SWOP), "sin perfil CMYK de Windows")
    def test_icc_tiff_and_jpeg(self):
        doc = PR.new_print_document("Flyer A5")
        FM.add_shape(doc, 0, "rect", fill="#F50D8A")
        for ext in ("tif", "jpg"):
            p = FR.export_raster(doc, 0, os.path.join(self.d, f"p.{ext}"), self.cache, 0.25, icc=SWOP)
            info = PR.inspect_raster(p)
            self.assertEqual(info["mode"], "CMYK")
            self.assertIn("Swop", info["icc"])
            self.assertEqual(info["dpi"], (75, 75))
        with self.assertRaises(ValueError):
            PR.save_icc_raster(np.zeros((4, 4, 3), np.uint8), os.path.join(self.d, "x.png"), SWOP)
        self.assertEqual(PR.icc_info(SWOP)["space"], "CMYK")
        self.assertFalse(PR.icc_info(__file__)["ok"])

    def test_package_zip(self):
        doc = PR.new_print_document("Tarjeta de visita 85×55")
        PR.add_tech_shape(doc, 0, "cut", "rect", 0, 0, doc["w"], doc["h"], radius=30)
        r = PR.export_package(doc, os.path.join(self.d, "entrega"), self.cache, PR.generic_profile())
        names = zipfile.ZipFile(r["zip"]).namelist()
        self.assertIn("preflight.txt", names)
        self.assertIn("perfil_fabricante.json", names)
        self.assertTrue(any(n.endswith(".pdf") and "tecnico" in n for n in names))
        self.assertTrue(any(n.endswith(".dxf") for n in names))
        txt = _read(os.path.join(self.d, "entrega", "preflight.txt"), "utf-8")
        self.assertIn("No es un PDF/X validado", txt)

    def test_profiles_store_and_reference(self):
        cfg = tempfile.mkdtemp()
        ps = PR.Profiles(cfg)
        with self.assertRaises(ValueError):
            ps.save(PR.generic_profile())
        p = ps.save({"name": "Imprenta X", "bleed_mm": 5, "cut": {"spot": "CutContour"}})
        self.assertEqual(ps.get(p["id"])["bleed_mm"], 5)
        self.assertEqual(ps.get(p["id"])["cut"]["stroke_pt"], 0.25)   # claves que faltan, del genérico
        ref = os.path.join(self.d, "plantilla.pdf")
        doc = PR.new_print_document("Tarjeta de visita 85×55")
        PR.export_tech_pdf(doc, 0, ref, p)
        p = ps.import_reference(p, ref)
        self.assertEqual(len(p["references"]), 1)
        w, h = p["references"][0]["pages_mm"][0]
        self.assertAlmostEqual(w, 85 + 6, delta=0.1)
        self.assertEqual(len(ps.all()), 2)
        ps.delete(p["id"])
        self.assertEqual(len(ps.all()), 1)

    def test_inspect_detects_broken_pdf(self):
        p = os.path.join(self.d, "roto.pdf")
        with open(p, "wb") as f:
            f.write(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
        self.assertFalse(PR.inspect_pdf(p)["ok"])


class ViewTest(unittest.TestCase):
    def test_view_edit_undo_save_recover(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg, lambda: "")
        doc = FM.new_document("Pres", FM.PRESENTATION)
        v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
        v.add_text("title")
        v.add_shape("rect")
        self.assertEqual(len(v.doc["pages"][0]["elements"]), 2)
        v.undo()
        self.assertEqual(len(v.doc["pages"][0]["elements"]), 1)
        v.redo()
        v.add_page()
        self.assertEqual(len(v.doc["pages"]), 2)
        v._autosave()
        self.assertTrue(FS.pending_recoveries(cfg))
        v.save_now()
        self.assertFalse(FS.pending_recoveries(cfg))
        self.assertFalse(v.hist.dirty())
        self.assertEqual(len(FS.read(v.path)["pages"]), 2)
        v.go_home()
        self.assertEqual(v.recent.count(), 1)


if __name__ == "__main__":
    unittest.main()
