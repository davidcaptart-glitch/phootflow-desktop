"""ENGRAVING STUDIO fase 1: registro y puerta de derechos, plantillas de pieza, proyecto, almacén, diseño en Vector a
tamaño real, importar, SVG en mm y la vista con el Designer prestado. Sin fotos reales ni red."""
import math
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_svg as VS  # noqa: E402
import workspaces.registry as WR  # noqa: E402
from engraving import imageprep as IP  # noqa: E402
from engraving import model as EM  # noqa: E402
from engraving import products as PR  # noqa: E402
from engraving import store as ES  # noqa: E402

K = 96 / 25.4


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def project(self, template="llavero_rect", name="Llavero"):
        doc = EM.new_project(name, template, self.cfg)
        ES.save(self.cfg, doc)
        return doc

    def pdir(self, doc):
        return ES.project_dir(self.cfg, doc["id"])


class TestRegistry(unittest.TestCase):
    def test_registrado_y_funcional(self):
        w = WR.get("ws:engraving")
        self.assertIsNotNone(w)
        self.assertTrue(w.functional)
        self.assertEqual((w.grant, w.product, w.requires), (D.WS_ENGRAVING_ACCESS, "WS-ENGRAVING", ("vector",)))
        self.assertEqual(w.view_class().__name__, "EngravingView")
        self.assertEqual(w.file_ext, ".pfengrave")
        self.assertIn(w, WR.all_workspaces())

    def test_puerta_de_derechos(self):
        w = WR.get("engraving")
        self.assertFalse(WR.access(w, EN.Entitlements({})).ok)
        self.assertTrue(WR.access(w, EN.Entitlements(None)).ok)   # token v1: acceso completo
        ok = EN.Entitlements({D.WS_ENGRAVING_ACCESS: None, D.VECTOR: None})
        self.assertTrue(WR.access(w, ok).ok)
        sin_vector = WR.access(w, EN.Entitlements({D.WS_ENGRAVING_ACCESS: None}))
        self.assertFalse(sin_vector.ok)
        self.assertIn("VECTOR", sin_vector.message)

    def test_catalogo_no_vendible_y_sin_decision_comercial(self):
        cat = D.catalog_v1()
        self.assertFalse(cat["productos"]["WS-ENGRAVING"]["vendible"])
        self.assertEqual(cat["productos"]["WS-ENGRAVING"]["categoria"], D.WORKSPACE)
        # compatibilidades e inclusión en COMPLETE: pendientes de aprobar
        self.assertEqual(D.workspace_offer(cat, "WS-ENGRAVING"), {})


class TestProducts(Tmp):
    def test_plantillas_incluidas_validas(self):
        ids = [t["id"] for t in PR.BUILTIN]
        self.assertEqual(len(ids), len(set(ids)))
        for t in PR.BUILTIN:
            n = PR.normalize(t)
            self.assertEqual(n["id"], t["id"])
            self.assertIn(n["group"], PR.GROUPS)
            w, h = PR.flat_size_mm(n)
            for hx, hy, hd in n["holes"]:   # los agujeros caen dentro de la pieza
                self.assertTrue(0 < hx < w and 0 < hy < h, t["id"])
        self.assertIn(PR.DEFAULT, ids)

    def test_cilindro_desarrollado(self):
        p = PR.normalize(PR.by_id("vaso_75"))
        self.assertTrue(PR.rotary(p))
        w, h = PR.flat_size_mm(p)
        self.assertAlmostEqual(w, math.pi * 75, places=2)
        self.assertEqual(h, 80)
        zx, zy, zw, zh = PR.zone_rect_mm(p)
        self.assertEqual((zx, zw), (0.0, w))   # el margen no recorta el perímetro
        self.assertEqual((zy, zh), (3.0, 74.0))

    def test_circulo_y_saneado(self):
        p = PR.normalize({"id": "x", "shape": "circle", "w_mm": 40, "h_mm": 99, "radius_mm": 5,
                          "holes": [[1, 2, 3], ["a", 2, 3], [1, 2]], "margin_mm": -3})
        self.assertEqual((p["w_mm"], p["h_mm"], p["radius_mm"], p["margin_mm"]), (40, 40, 0.0, 0.0))
        self.assertEqual(p["holes"], [[1.0, 2.0, 3.0]])
        self.assertEqual(PR.normalize(None)["id"], "libre")

    def test_plantillas_propias(self):
        p = PR.normalize(dict(PR.by_id("placa_id"), w_mm=91))
        t = PR.save_user_template(self.cfg, p, "Placa del bar")
        mine = [x for x in PR.all_templates(self.cfg) if x.get("user")]
        self.assertEqual([(x["id"], x["w_mm"]) for x in mine], [(t["id"], 91)])
        with open(os.path.join(PR.user_dir(self.cfg), "rota.json"), "w") as f:
            f.write("{no es json")
        self.assertEqual(len(PR.all_templates(self.cfg)), len(PR.BUILTIN) + 1)   # la dañada se salta
        self.assertTrue(PR.delete_user_template(self.cfg, t["id"]))
        self.assertEqual(len(PR.all_templates(self.cfg)), len(PR.BUILTIN))

    def test_capa_guia(self):
        p = PR.normalize(PR.by_id("placa_caract"))
        lay = PR.guide_layer(p)
        self.assertTrue(PR.is_guide(lay) and lay["locked"] and lay["layer"])
        names = [c["name"] for c in lay["children"]]
        self.assertEqual(names[:2], ["Pieza", "Zona de grabado"])
        self.assertEqual(sum(n.startswith("Agujero") for n in names), 4)
        self.assertAlmostEqual(lay["children"][0]["w"], 100 * K, places=3)


class TestModel(Tmp):
    def test_nuevo_y_normalize(self):
        doc = self.project()
        self.assertEqual(doc["product"]["id"], "llavero_rect")
        self.assertIsNone(doc["design"])
        n = EM.normalize(dict(doc, futuro={"x": 1}, exports=[1, {"path": "a"}], design="no-existe"))
        self.assertEqual(n["futuro"], {"x": 1})          # lo desconocido se conserva
        self.assertEqual(n["exports"], [{"path": "a"}])
        self.assertIsNone(n["design"])
        with self.assertRaises(ValueError):
            EM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            EM.normalize(dict(doc, version=99))

    def test_crear_diseno_a_tamano_real(self):
        doc = self.project()
        path = EM.create_design(doc, self.pdir(doc))
        self.assertEqual(EM.design_status(doc), "ok")
        vd = VM.load(path)
        ab = vd["artboards"][0]
        self.assertAlmostEqual(ab["w"] / K, 50, places=3)
        self.assertAlmostEqual(ab["h"] / K, 30, places=3)
        self.assertTrue(PR.is_guide(vd["root"]["children"][0]))
        self.assertEqual(vd["root"]["children"][1]["name"], "Diseño")
        self.assertEqual(vd["view"]["stroke_unit"], "mm")

    def test_cambiar_pieza_ajusta_mesa_y_guia_sin_tocar_el_dibujo(self):
        doc = self.project()
        path = EM.create_design(doc, self.pdir(doc))
        vd = VM.load(path)
        vd["root"]["children"][1]["children"].append(VM.rect(10, 10, 20, 20))
        VM.save(vd, path)
        EM.accept_change(doc)
        EM.set_product(doc, dict(doc["product"], w_mm=70, holes=[]))
        vd = VM.load(path)
        self.assertAlmostEqual(vd["artboards"][0]["w"] / K, 70, places=3)
        guides = [n for n in vd["root"]["children"] if PR.is_guide(n)]
        self.assertEqual(len(guides), 1)
        self.assertFalse(any(c["name"].startswith("Agujero") for c in guides[0]["children"]))
        self.assertEqual(vd["root"]["children"][1]["children"][0]["x"], 10)
        self.assertEqual(EM.design_status(doc), "ok")   # el cambio es del trabajo, no «de fuera»

    def test_estado_del_enlace(self):
        doc = self.project()
        path = EM.create_design(doc, self.pdir(doc))
        with open(path, "a", encoding="utf-8") as f:
            f.write(" ")
        self.assertEqual(EM.design_status(doc), "modified")
        EM.accept_change(doc)
        self.assertEqual(EM.design_status(doc), "ok")
        moved = path + ".bak.pfvector"
        os.rename(path, moved)
        self.assertEqual(EM.design_status(doc), "missing")
        EM.relink(doc, moved)
        self.assertEqual(EM.design_status(doc), "ok")

    def test_usar_un_pfvector_existente(self):
        doc = self.project()
        other = os.path.join(self.dir, "logo.pfvector")
        VM.save(VM.new_document(500, 500, "Logo"), other)
        EM.set_design_file(doc, other)
        EM.set_product(doc, doc["product"])
        self.assertAlmostEqual(VM.load(other)["artboards"][0]["w"] / K, 50, places=3)
        with self.assertRaises(ValueError):
            EM.set_design_file(doc, os.path.join(self.dir, "no.svg"))

    def test_importar_imagen_con_ppp_y_sin(self):
        doc = self.project("placa_puerta", "Placa")
        src = os.path.join(self.dir, "logo.png")
        Image.new("RGB", (400, 100), "black").save(src, dpi=(254, 254))   # 40 × 10 mm
        before = os.path.getmtime(src)
        r = EM.import_into_design(doc, self.pdir(doc), src)
        self.assertEqual(EM.design_status(doc), "ok")
        self.assertAlmostEqual(r["size_mm"][0], 40, places=3)
        self.assertFalse(r["fitted"])
        self.assertEqual(os.path.getmtime(src), before)   # el original no se toca
        img = EM.load_design(doc)["root"]["children"][-1]["children"][0]
        self.assertTrue(img["href"].startswith(os.path.join(self.pdir(doc), EM.ASSETS_DIR)))
        # centrada en la zona de grabado (150 × 50, margen 3)
        self.assertAlmostEqual((img["x"] + img["w"] / 2) / K, 75, places=2)
        self.assertAlmostEqual((img["y"] + img["h"] / 2) / K, 25, places=2)
        nodpi = os.path.join(self.dir, "foto.jpg")
        Image.new("RGB", (1000, 1000), "gray").save(nodpi)   # sin ppp: se encaja en la zona
        r = EM.import_into_design(doc, self.pdir(doc), nodpi)
        self.assertTrue(r["fitted"])
        self.assertAlmostEqual(r["size_mm"][1], 44, places=3)

    def test_importar_svg_a_su_tamano(self):
        doc = self.project("placa_puerta", "Placa")
        src = os.path.join(self.dir, "c.svg")
        with open(src, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" viewBox="0 0 200 100">'
                    '<g id="Texto"><rect x="0" y="0" width="200" height="100"/></g></svg>')
        r = EM.import_into_design(doc, self.pdir(doc), src)
        self.assertAlmostEqual(r["size_mm"][0], 20, places=2)
        vd = EM.load_design(doc)
        _, _, w, _ = [round(v / K, 2) for v in VS.content_bbox(PR.strip_guides(vd))]
        self.assertAlmostEqual(w, 20, places=1)
        with self.assertRaises(ValueError):
            EM.import_into_design(doc, self.pdir(doc), os.path.join(self.dir, "x.pdf"))

    def test_pipeline(self):
        doc = self.project()
        steps = {s["key"]: s["state"] for s in EM.pipeline(doc)}
        self.assertEqual(steps["design"], "next")
        self.assertEqual(steps["material"], "unavailable")
        EM.create_design(doc, self.pdir(doc))
        self.assertEqual({s["key"]: s["state"] for s in EM.pipeline(doc)}["export"], "next")


class TestSvgMm(Tmp):
    def test_vector_svg_con_unidades(self):
        d = VM.new_document(100 * K, 50 * K, "A")
        d["root"]["children"][0]["children"].append(VM.rect(0, 0, 10 * K, 10 * K))
        px = VS.to_svg(d)
        mm = VS.to_svg(d, units="mm")
        self.assertRegex(px, r'width="377\.95\d*" height="188\.97\d*"')   # por defecto, como siempre
        self.assertIn('width="100mm" height="50mm"', mm)
        vb = re.search(r'viewBox="([^"]+)"', px).group(1)
        self.assertEqual(vb, re.search(r'viewBox="([^"]+)"', mm).group(1))
        g, rep = VS.parse_svg(mm)   # y se vuelve a leer al mismo tamaño
        self.assertAlmostEqual(rep.width / K, 100, places=2)
        with self.assertRaises(ValueError):
            VS.to_svg(d, units="furlong")

    def test_exportar_trabajo(self):
        doc = self.project()
        EM.create_design(doc, self.pdir(doc))
        vd = EM.load_design(doc)
        vd["root"]["children"][1]["children"].append(VM.text("Ana", 5 * K, 20 * K))
        EM.save_design(doc, vd)
        out = os.path.join(self.dir, "llavero.svg")
        rec = EM.export_svg(doc, out)
        with open(out, encoding="utf-8") as f:
            svg = f.read()
        self.assertIn('width="50mm" height="30mm"', svg)
        self.assertNotIn("guía", svg)              # la pieza no va a la máquina
        self.assertNotIn("<text", svg)             # texto en contornos
        self.assertEqual(rec["size_mm"], [50.0, 30.0])
        self.assertEqual(doc["exports"][-1]["path"], os.path.abspath(out))
        EM.export_svg(doc, out, outline_text=False)
        with open(out, encoding="utf-8") as f:
            self.assertIn("<text", f.read())


class TestStore(Tmp):
    def test_guardar_listar_versiones_papelera(self):
        doc = self.project()
        ES.snapshot(self.cfg, doc, "primera")
        self.assertEqual([p["id"] for p in ES.list_projects(self.cfg)], [doc["id"]])
        self.assertEqual(ES.list_projects(self.cfg)[0]["product"], "Llavero 50×30")
        self.assertEqual(ES.versions(self.cfg, doc["id"])[0]["label"], "primera")
        EM.create_design(doc, self.pdir(doc))
        ES.save(self.cfg, doc)
        ES.delete(self.cfg, doc["id"])
        self.assertEqual(ES.list_projects(self.cfg), [])
        gone = ES.deleted_projects(self.cfg)[0]
        ES.restore_deleted(self.cfg, gone["folder"])
        back = ES.load(self.cfg, doc["id"])
        self.assertEqual(EM.design_status(back), "ok")   # el diseño viaja con su carpeta

    def test_duplicar_apunta_a_la_copia(self):
        doc = self.project()
        src = os.path.join(self.dir, "a.png")
        Image.new("RGB", (100, 100)).save(src, dpi=(300, 300))
        EM.import_into_design(doc, self.pdir(doc), src)
        ES.save(self.cfg, doc)
        dup = ES.duplicate(self.cfg, doc)
        self.assertNotEqual(EM.design_path(dup), EM.design_path(doc))
        self.assertTrue(EM.design_path(dup).startswith(self.pdir(dup)))
        img = EM.load_design(dup)["root"]["children"][-1]["children"][0]
        self.assertTrue(img["href"].startswith(self.pdir(dup)))
        self.assertTrue(os.path.isfile(img["href"]))
        self.assertEqual(EM.design_status(ES.load(self.cfg, dup["id"])), "ok")

    def test_recuperar_autoguardado(self):
        doc = self.project()
        doc["notes"] = "sin guardar"
        ES.autosave(self.cfg, doc)
        os.utime(ES.path_of(self.cfg, doc["id"]), (1, 1))
        self.assertEqual(ES.recovery(self.cfg, doc["id"])["notes"], "sin guardar")


class FakeVectorView(QWidget):
    def __init__(self):
        super().__init__()
        self.opened, self.saved = [], 0

    def open_path(self, p, quiet=False):
        self.opened.append(p)
        return True

    def save_now(self):
        self.saved += 1


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        from engraving import view as EV
        self.vv = FakeVectorView()
        outer = self

        class Host:
            lent = None

            def borrow_view(host, env, holder):
                host.lent = holder
                return outer.vv if env == "vector" else None

            def return_views(host):
                host.lent.release_view("vector", outer.vv)

        self.host = Host()
        self.v = EV.EngravingView(self.cfg, self.host)
        self.v.qs = QSettings(os.path.join(self.dir, "e.ini"), QSettings.IniFormat)

    def tearDown(self):
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_vacio(self):
        self.assertIsNone(self.v.doc)
        from PySide6.QtCore import Qt
        self.assertFalse(self.v.nav.item(1).flags() & Qt.ItemIsEnabled)
        self.assertGreater(self.v.t_combo.count(), len(PR.BUILTIN))   # con los títulos de grupo

    def test_trabajo_pieza_diseno_designer_exportar(self):
        doc = self.project()
        self.v.open_project(doc["id"])
        self.assertEqual(self.v.name.text(), "Llavero")
        # medidas de la pieza desde el formulario, con deshacer
        self.v.k_w.setValue(60)
        self.assertEqual(self.v.doc["product"]["w_mm"], 60)
        self.v.undo()
        self.assertEqual(self.v.doc["product"]["w_mm"], 50)
        self.v.redo()
        # crear el diseño abre el Designer con la VectorView prestada
        self.v.create_design()
        self.assertIs(self.v.designer.view, self.vv)
        self.assertEqual(self.vv.opened, [EM.design_path(self.v.doc)])
        self.assertIs(self.v.pages.currentWidget(), self.v.designer)
        self.assertIn("60 × 30 mm", self.v.designer.meta.text())
        self.v.close_designer()
        self.assertIsNone(self.v.designer.view)
        self.assertEqual(self.vv.saved, 1)
        self.assertEqual(self.v.pages.currentIndex(), 2)
        # la mesa del diseño sigue a la pieza
        self.v._apply_piece(dict(self.v.doc["product"], w_mm=80), "Medidas")
        self.assertAlmostEqual(EM.load_design(self.v.doc)["artboards"][0]["w"] / K, 80, places=3)
        out = os.path.join(self.dir, "x.svg")
        EM.export_svg(self.v.doc, out)
        self.v._changed("Exportar")
        self.v.save_now()
        saved = ES.load(self.cfg, doc["id"])
        self.assertEqual(saved["product"]["w_mm"], 80)
        self.assertEqual(len(saved["exports"]), 1)

    def test_cambiar_plantilla_y_pasos(self):
        doc = self.project()
        self.v.open_project(doc["id"])
        self.v.t_combo.setCurrentIndex(self.v.t_combo.findData("vaso_75"))
        self.v._pick_template()
        self.assertEqual(self.v.doc["product"]["shape"], "cylinder")
        self.assertEqual(self.v.lbl_w.text(), "Diámetro")
        self.assertIn("rotativo", self.v.k_note.text())
        btns = [self.v.steps_row.itemAt(i).widget() for i in range(self.v.steps_row.count())]
        btns = [b for b in btns if b is not None and b.metaObject().className() == "QPushButton"]
        self.assertEqual(len(btns), len(EM.STEPS))
        self.assertEqual(btns[0].objectName(), "stepNext")
        self.assertFalse(btns[2].isEnabled())   # Material: aún no existe


def _photo(path, w=400, h=200, dpi=254):
    import numpy as np
    Image.fromarray(np.tile(np.linspace(0, 255, w).astype(np.uint8), (h, 1))).save(path, dpi=(dpi, dpi))
    return path


class TestImagePrep(Tmp):
    def setUp(self):
        super().setUp()
        self.doc = self.project("placa_puerta", "Placa")
        self.src = _photo(os.path.join(self.dir, "f.png"))   # 40 × 20 mm
        EM.import_into_design(self.doc, self.pdir(self.doc), self.src)

    def node(self):
        return IP.image_nodes(EM.load_design(self.doc))[0]

    def test_fotos_del_diseno_a_tamano_real(self):
        n = self.node()
        self.assertAlmostEqual(n["size_mm"][0], 40, places=3)
        self.assertFalse(n["rotated"] or n["flipped"])
        vd = EM.load_design(self.doc)   # escalada ×1,5 y reflejada en Vector: lo dice
        img, _, _ = VM.find(vd, n["id"])
        img["transform"] = [-1.5, 0, 0, 1.5, 0, 0]
        n2 = IP.image_nodes(vd)[0]
        self.assertAlmostEqual(n2["size_mm"][0], 60, places=3)
        self.assertTrue(n2["flipped"])
        self.assertTrue(any("reflejada" in w for w in IP.warnings(n2)))
        img["transform"] = [0.8, 0.6, -0.6, 0.8, 0, 0]
        self.assertTrue(IP.image_nodes(vd)[0]["rotated"])

    def test_ajustes_en_el_trabajo_y_paso_del_flujo(self):
        n = self.node()
        state = lambda: {s["key"]: s for s in EM.pipeline(self.doc)}["image"]   # noqa: E731
        self.assertEqual(state()["state"], "next")
        self.assertEqual(IP.prep_of(self.doc, n["id"])["method"], "jarvis")
        IP.set_prep(self.doc, n["id"], {"method": "atkinson", "dpi": 318}, n["name"])
        self.assertEqual(state()["state"], "done")
        r = IP.render(self.doc, n)
        self.assertEqual(r.px, (round(40 / 25.4 * 318), round(20 / 25.4 * 318)))
        before = os.path.getmtime(n["href"])
        out = os.path.join(self.dir, "g.png")
        IP.export_png(self.doc, n, out)
        with Image.open(out) as im:
            self.assertEqual(im.mode, "1")
        self.assertEqual(os.path.getmtime(n["href"]), before)   # la foto no se toca
        self.assertTrue(IP.forget(self.doc, n["id"]))
        self.assertEqual(self.doc["images"], [])

    def test_svg_con_las_fotos_tramadas(self):
        import base64
        import io
        n = self.node()
        IP.set_prep(self.doc, n["id"], {"method": "floyd", "dpi": 127})
        out = os.path.join(self.dir, "t.svg")
        rec = EM.export_svg(self.doc, out)
        self.assertEqual(rec["images"][0]["px"], [200, 100])
        with open(out, encoding="utf-8") as f:
            svg = f.read()
        data = re.search(r'href="data:image/png;base64,([^"]+)"', svg).group(1)
        with Image.open(io.BytesIO(base64.b64decode(data))) as im:
            self.assertEqual((im.mode, im.size), ("1", (200, 100)))
        self.assertIn('width="150mm"', svg)
        self.assertEqual(VM.find(EM.load_design(self.doc), n["id"])[0]["href"], n["href"])   # diseño intacto
        rec = EM.export_svg(self.doc, out, processed=False)
        self.assertNotIn("images", rec)


class TestImagePage(Tmp):
    def test_pagina_imagen(self):
        from PySide6.QtCore import QSettings
        from engraving import view as EV
        v = EV.EngravingView(self.cfg, None)
        v.qs = QSettings(os.path.join(self.dir, "e.ini"), QSettings.IniFormat)
        try:
            doc = self.project("placa_puerta", "Placa")
            v.open_project(doc["id"])
            v.show_section("image")
            p = v.image_page
            self.assertTrue(p.empty.isVisibleTo(v) and "no tiene diseño" in p.empty.text())
            EM.create_design(v.doc, v._pdir())
            EM.import_into_design(v.doc, v._pdir(), _photo(os.path.join(self.dir, "f.png")))
            v._changed("Importar")
            p.refresh()
            self.assertEqual(p.combo.count(), 1)
            self.assertIn("40,0 × 20,0 mm", p.combo.currentText())
            p.preset.setCurrentIndex(p.preset.findData("inverted"))
            p._apply_preset()
            self.assertTrue(p.invert.isChecked())
            self.assertEqual(IP.prep_of(v.doc, p.node["id"])["method"], "atkinson")
            p.sl["contrast"].s.setValue(40)
            self.assertEqual(IP.prep_of(v.doc, p.node["id"])["contrast"], 40)
            p.compute_now()
            self.assertEqual(p.result.px, (400, 200))
            self.assertIn("se graba", p.info.text())
            self.assertTrue(p.combo.currentText().startswith("✓"))
            v.undo()                                         # el contraste
            self.assertEqual(p.sl["contrast"].value(), 20)
            v.undo()                                         # el punto de partida
            self.assertIsNone(IP.entry(v.doc, p.node["id"]))
            self.assertFalse(p.invert.isChecked())
        finally:
            v.close()
            v.deleteLater()


class TestKit(Tmp):
    """La vista sigue el estilo común (docs/estilo_comun.md §2) con workspaces.view_kit, como Tattoo."""

    def test_hecha_con_el_kit(self):
        from PySide6.QtCore import QSettings, Qt
        import workspaces.view_kit as VK
        from engraving import view as EV
        v = EV.EngravingView(self.cfg, None)
        v.qs = QSettings(os.path.join(self.dir, "e.ini"), QSettings.IniFormat)   # nunca el de PhootFlow
        try:
            self.assertIsInstance(v.frame, VK.WorkspaceFrame)
            keys = v.frame.keys()
            self.assertEqual(keys[:5], ["panel", "piece", "design", "image", "export"])
            planned = [w for w, _, st in WR.get("engraving").workflows if st == "planned"]
            self.assertEqual(keys[5:], planned)
            self.assertTrue(all(v.frame.is_locked(k) for k in planned))
            self.assertNotIn("photo_engrave", planned)    # ya existe: es «Imagen»
            self.assertEqual(v.frame.current(), "panel")
            self.assertFalse(v.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin trabajo, Pieza apagada
            self.assertIsInstance(v.designer, VK.BorrowBand)
            self.assertNotIn("designer", keys)
            for key in ("panel", "piece", "design", "image", "export"):
                page = v.frame.page(key)
                self.assertIsInstance(page, VK.Page, key)
                prim = [b for b in page.findChildren(QWidget) if b.objectName() == "primary"]
                self.assertLessEqual(len(prim), 1, key)
            doc = self.project()
            v.open_project(doc["id"])
            v.show_section("project")
            self.assertEqual(v.frame.current(), "panel")
            v.show_section("image")
            self.assertEqual(v.frame.current(), "image")
            self.assertEqual(v.b_main.text().strip(), "Crear el diseño")
            EM.create_design(v.doc, v._pdir())
            v._refresh_design()
            self.assertEqual(v.b_main.text().strip(), "Abrir en el Designer")
        finally:
            v.close()
            v.deleteLater()

    def test_sin_estilos_ni_colores_propios(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("engraving/view.py", "engraving/designer.py", "engraving/image_page.py"):
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("setStyleSheet", src, rel)
            code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                             for line in src.splitlines())
            self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code), rel)
            self.assertNotRegex(src, r"\beng(Bar|Nav|Name|Title|Warn|Empty|Band|BandTitle)\b", rel)


if __name__ == "__main__":
    unittest.main()
