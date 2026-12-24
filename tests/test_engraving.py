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
from engraving import materials as MT  # noqa: E402
from engraving import model as EM  # noqa: E402
from engraving import operations as OP  # noqa: E402
from engraving import products as PR  # noqa: E402
from engraving import store as ES  # noqa: E402
from engraving import testgrid as TG  # noqa: E402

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
        with open(other, "rb") as f:
            before = f.read()
        mine = EM.use_design(doc, self.pdir(doc), other)
        EM.set_product(doc, doc["product"])
        self.assertNotEqual(mine, other)
        self.assertAlmostEqual(VM.load(mine)["artboards"][0]["w"] / K, 50, places=3)
        with open(other, "rb") as f:
            self.assertEqual(f.read(), before)                     # el dibujo del usuario, tal cual
        self.assertEqual(EM.source_status(doc), "ok")
        VM.save(VM.new_document(700, 300, "Logo nuevo"), other)
        self.assertEqual((EM.source_status(doc), EM.design_status(doc)), ("modified", "ok"))
        EM.keep_copy(doc)
        self.assertEqual(EM.source_status(doc), "ok")
        os.remove(other)
        self.assertEqual((EM.source_status(doc), EM.design_status(doc)), ("missing", "ok"))
        with self.assertRaises(ValueError):
            EM.use_design(doc, self.pdir(doc), os.path.join(self.dir, "no.svg"))

    def test_las_pinturas_de_la_copia_son_suyas(self):
        import vector_raster as VRA
        tiles = os.path.join(self.dir, "recursos", "raster")
        vd = VM.new_document(300, 300, "Pintado")
        n = VRA.make(0, 0, 64, 64)
        n["src"] = os.path.join(tiles, n["id"])
        os.makedirs(n["src"])
        with open(os.path.join(n["src"], "0_0.png"), "wb") as f:
            f.write(b"x")
        vd["root"]["children"] = [VM.group(name="Capa", layer=True)]
        vd["root"]["children"][0]["children"] = [n]
        other = os.path.join(self.dir, "pintado.pfvector")
        VM.save(vd, other)
        doc = self.project()
        EM.use_design(doc, self.pdir(doc), other)
        c = VRA.raster_nodes(EM.load_design(doc))[0]
        self.assertNotEqual(c["id"], n["id"])
        self.assertTrue(os.path.isfile(os.path.join(c["src"], "0_0.png")))
        self.assertFalse(os.path.normcase(c["src"]).startswith(os.path.normcase(tiles)))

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
        self.assertEqual(steps["material"], "todo")
        self.assertEqual(steps["laser"], "todo")
        EM.create_design(doc, self.pdir(doc))
        self.assertEqual({s["key"]: s["state"] for s in EM.pipeline(doc)}["material"], "next")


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

    def test_deshacer_y_versiones_traen_el_dibujo(self):
        """Repaso como usuario nuevo: deshacer una importación decía que sí y la imagen seguía en el dibujo."""
        from unittest import mock
        from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
        v = self.v
        v.open_project(self.project()["id"])
        v.create_design()
        v.close_designer()
        many = lambda: len(IP.image_nodes(EM.load_design(v.doc)))  # noqa: E731
        src = _photo(os.path.join(self.dir, "f.png"))
        with mock.patch.object(QInputDialog, "getText", return_value=("limpia", True)):
            v.save_version()
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(src, "")):
            v.import_file()
        self.assertEqual(many(), 1)
        v.undo()
        self.assertEqual((many(), EM.design_status(v.doc)), (0, "ok"))
        v.redo()
        self.assertEqual(many(), 1)
        pid = v.doc["id"]
        v.save_now()
        v.open_project(pid)                                       # otra sesión: ya no hay pasos, pero la versión sigue entera
        with mock.patch.object(QInputDialog, "getItem", side_effect=lambda *a, **k: (a[3][0], True)), \
                mock.patch.object(QMessageBox, "information") as said:
            v.open_versions()
        self.assertEqual((many(), said.called), (0, False))
        self.assertTrue(os.path.isfile(src))
        self.assertEqual(v.frame.go_export(), "")                 # el Exportar del carril lleva a su página
        self.assertEqual(v.frame.current(), "export")

    def test_trabajo_antiguo_pasa_a_una_copia(self):
        """Los guardados antes apuntaban al dibujo del usuario: se abren igual, y desde entonces no se le toca."""
        from unittest import mock
        from PySide6.QtWidgets import QMessageBox
        out = os.path.join(self.dir, "logo.pfvector")
        VM.save(VM.new_document(500, 500, "Logo"), out)
        doc = self.project()
        EM.set_design_file(doc, out)
        ES.save(self.cfg, doc)
        with open(out, "rb") as f:
            before = f.read()
        v = self.v
        v.open_project(doc["id"])
        self.assertEqual(EM.design_status(v.doc), "ok")
        self.assertTrue(EM.design_path(v.doc).startswith(self.pdir(doc)))
        self.assertEqual(EM.design_path(ES.load(self.cfg, doc["id"])), EM.design_path(v.doc))     # ya guardado así
        v.k_w.setValue(60)
        v.open_design()
        v.close_designer()
        with open(out, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertIn("Copia de tu dibujo «logo»", v.d_source.text())
        self.assertTrue(v.b_bring.isHidden())
        VM.save(VM.new_document(900, 900, "Otro logo"), out)
        v._refresh_design()
        self.assertFalse(v.b_bring.isHidden())
        self.assertIn("Has cambiado", v.d_source.text())
        name = EM.load_design(v.doc)["name"]
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            v._bring_source()
        self.assertEqual((EM.load_design(v.doc)["name"], EM.source_status(v.doc)), ("Otro logo", "ok"))
        v.undo()
        self.assertEqual((EM.load_design(v.doc)["name"], EM.source_status(v.doc)), (name, "modified"))

    def test_un_dibujo_de_fuera_no_se_cambia_al_deshacer(self):
        doc = self.project()
        out = os.path.join(self.dir, "logo.pfvector")
        VM.save(VM.new_document(500, 500, "Logo"), out)
        EM.set_design_file(doc, out)
        EM.keep_design(doc, self.pdir(doc))
        self.assertNotIn("design_rev", doc)
        self.assertFalse(EM.bring_design(dict(doc, design_rev="0" * 16), self.pdir(doc)))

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
        self.assertTrue(btns[2].isEnabled())    # Material
        self.assertTrue(btns[4].isEnabled())    # Láser: vista previa, revisión y archivo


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


def _design_with(doc, nodes):
    vd = EM.load_design(doc)
    lay = next(n for n in VM.layers(vd) if not PR.is_guide(n))
    lay["children"] = nodes
    EM.save_design(doc, VM.normalize(vd))
    return EM.load_design(doc)


class TestMaterials(Tmp):
    def test_catalogo_sin_valores_y_con_seguridad(self):
        tys = MT.types()
        self.assertGreater(len(tys), 20)
        for t in tys:
            self.assertIn(t["laser"], MT.LASER)
            self.assertIn(t["family"], MT.catalog()["families"])
            self.assertFalse({"power", "speed", "recipes"} & set(t), t["id"])   # nunca valores de fábrica
        self.assertEqual(MT.type_of("pvc")["laser"], "no")
        self.assertEqual(MT.type_of("acrilico_transparente")["laser"], "caution")
        self.assertEqual(MT.type_of("no_existe")["laser"], "caution")

    def test_nuevo_material_sin_recetas(self):
        m = MT.new_material("Abedul 3 mm", "contrachapado", 3)
        self.assertEqual(m["recipes"], {})
        self.assertFalse(MT.complete(m["recipes"].get("fill"), "fill"))
        self.assertEqual(MT.recipe_text(None, "fill"), "sin ajustar")

    def test_recetas_saneadas(self):
        m = MT.new_material("x")
        r = MT.set_recipe(m, "fill", {"power": 140, "speed": "2000", "passes": 0, "interval_mm": 0.1})
        self.assertEqual((r["power"], r["speed"], r["passes"], r["interval_mm"]), (100.0, 2000.0, 1, 0.1))
        self.assertTrue(MT.complete(r, "fill"))
        r = MT.set_recipe(m, "line", {"power": 30, "interval_mm": 0.1})
        self.assertIsNone(r["speed"])
        self.assertIsNone(r["interval_mm"])          # la línea no usa intervalo
        self.assertFalse(MT.complete(r, "line"))
        self.assertFalse(MT.complete(MT.clean_recipe({"power": 30, "speed": 900}, "fill"), "fill"))  # sin intervalo
        MT.set_recipe(m, "line", None)
        self.assertNotIn("line", m["recipes"])
        with self.assertRaises(ValueError):
            MT.set_recipe(m, "soldar", {})

    def test_biblioteca(self):
        lib = MT.Library(self.cfg)
        m = MT.new_material("Cuero", "cuero_vegetal")
        m["mio"] = {"x": 1}
        lib.save(m)
        self.assertEqual([x["name"] for x in lib.all()], ["Cuero"])
        self.assertEqual(lib.get(m["id"])["mio"], {"x": 1})        # conserva lo que no conoce
        c = lib.duplicate(lib.get(m["id"]))
        self.assertNotEqual(c["id"], m["id"])
        self.assertEqual(len(lib.all()), 2)
        with open(os.path.join(lib.dir, "roto.json"), "w", encoding="utf-8") as f:
            f.write("{no es json")
        self.assertEqual(len(lib.all()), 2)
        self.assertTrue(os.path.isfile(os.path.join(lib.dir, "roto.dañado")))
        self.assertTrue(lib.delete(m["id"]))
        self.assertIsNone(lib.get(m["id"]))
        self.assertTrue(os.listdir(os.path.join(lib.dir, "eliminados")))   # apartado, no borrado
        self.assertIsNone(lib.get("../fuera"))


class TestOperations(Tmp):
    def setUp(self):
        super().setUp()
        self.doc = self.project()
        EM.create_design(self.doc, self.pdir(self.doc))

    def test_por_colores(self):
        vd = _design_with(self.doc, [
            VM.rect(0, 0, 10, 10, st=VM.style(fill="#ff0000", stroke=None)),
            VM.rect(20, 0, 10, 10, st=VM.style(fill="#FF0000", stroke="#0000FF", stroke_w=1)),
            VM.line(0, 0, 5, 5, st=VM.style(fill=None, stroke="#0000ff", stroke_w=1)),
            dict(VM.rect(0, 0, 5, 5), visible=False),
            VM.image("x.png", 0, 0, 10, 10)])
        keys = [(e["key"], e["count"]) for e in OP.collect(vd)]
        self.assertEqual(keys, [("fill:#FF0000", 2), ("line:#0000FF", 2), ("image", 1)])   # sin la guía ni lo oculto
        r = OP.sync(self.doc, vd)
        self.assertEqual(len(r["added"]), 3)
        self.assertEqual([o["kind"] for o in self.doc["operations"]], ["image", "fill", "line"])
        self.assertTrue(all(o["power"] is None and o["speed"] is None for o in self.doc["operations"]))

    def test_sync_conserva_y_marca(self):
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#112233"))])
        OP.sync(self.doc, vd)
        o = self.doc["operations"][0]
        OP.update(self.doc, o["id"], power=40, speed=1200, interval_mm=0.1)
        self.assertEqual(o["source"], "manual")
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#445566"))])
        r = OP.sync(self.doc, vd)
        self.assertEqual(r["missing"], ["fill:#112233"])
        self.assertEqual(len(self.doc["operations"]), 2)          # nada se borra
        self.assertTrue(OP.ready(self.doc["operations"][0]))       # lo que falta no se graba
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#112233"))])
        OP.sync(self.doc, vd)
        back = OP.by_key(self.doc, "fill:#112233")
        self.assertFalse(back["missing"])
        self.assertEqual((back["power"], back["speed"]), (40.0, 1200.0))

    def test_tipo_permitido_y_orden(self):
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill=None, stroke="#000000", stroke_w=1)),
                                     VM.rect(0, 0, 10, 10, st=VM.style(fill="#00FF00"))])
        OP.sync(self.doc, vd)
        line = OP.by_key(self.doc, "line:#000000")
        OP.update(self.doc, line["id"], kind="cut")
        self.assertEqual(line["kind"], "cut")
        OP.update(self.doc, line["id"], kind="image")              # una línea no puede ser imagen
        self.assertEqual(line["kind"], "line")
        OP.update(self.doc, line["id"], kind="cut")
        self.assertTrue(OP.move(self.doc, line["id"], -1))
        self.assertEqual(self.doc["operations"][0]["kind"], "cut")
        OP.sort_default(self.doc)
        self.assertEqual([o["kind"] for o in self.doc["operations"]], ["fill", "cut"])   # el corte, al final

    def test_material_en_el_trabajo(self):
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#000000", stroke="#FF0000",
                                                                       stroke_w=1))])
        OP.sync(self.doc, vd)
        lib = MT.Library(self.cfg)
        m = MT.new_material("Abedul", "contrachapado")
        MT.set_recipe(m, "fill", {"power": 50, "speed": 2000, "interval_mm": 0.1})
        MT.set_recipe(m, "line", {"power": 70})                     # incompleta: no se usa
        lib.save(m)
        line = OP.by_key(self.doc, "line:#FF0000")
        OP.update(self.doc, line["id"], power=12, speed=300)
        done = OP.apply_material(self.doc, lib.get(m["id"]), overwrite=False)
        self.assertEqual(done, ["fill:#000000"])
        self.assertEqual(OP.by_key(self.doc, "fill:#000000")["source"], "material")
        self.assertEqual((line["power"], line["speed"]), (12.0, 300.0))        # lo escrito a mano se queda
        self.assertFalse(OP.material_stale(self.doc, lib))
        m = lib.get(m["id"])
        MT.set_recipe(m, "fill", {"power": 55, "speed": 2000, "interval_mm": 0.1})
        lib.save(m)
        self.assertTrue(OP.material_stale(self.doc, lib))
        self.assertEqual(self.doc["material"]["recipes"]["fill"]["power"], 50.0)   # el trabajo guarda su copia
        lib.delete(m["id"])
        self.assertIsNone(OP.material_stale(self.doc, lib))
        # un color nuevo toma el material al aparecer
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#00AA00"))])
        OP.sync(self.doc, vd)
        self.assertEqual(OP.by_key(self.doc, "fill:#00AA00")["power"], 50.0)

    def test_avisos_y_csv(self):
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#000000"))])
        OP.sync(self.doc, vd)
        texts = [i["text"] for i in OP.issues(self.doc, vd)]
        self.assertTrue(any("Sin material" in t for t in texts))
        self.assertTrue(any("falta potencia, velocidad, intervalo" in t for t in texts))
        OP.apply_material(self.doc, MT.new_material("Vinilo", "pvc"))
        self.assertEqual(OP.issues(self.doc, vd)[0]["level"], "error")
        o = self.doc["operations"][0]
        OP.update(self.doc, o["id"], power=35.5, speed=1500, interval_mm=0.08)
        path = os.path.join(self.dir, "ops.csv")
        OP.export_csv(self.doc, path)
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0].split(";")[0], "orden")
        self.assertEqual(lines[1].split(";")[4:], ["35,5", "1500", "1", "0,08"])
        OP.update(self.doc, o["id"], enabled=False)
        self.assertEqual(OP.table(self.doc), [])
        self.assertTrue(any("ninguna operación activa" in i["text"] for i in OP.issues(self.doc)))

    def test_pipeline(self):
        steps = {s["key"]: s for s in EM.pipeline(self.doc)}
        self.assertEqual(steps["material"]["state"], "next")
        self.assertNotEqual(steps["operations"]["state"], "unavailable")
        vd = _design_with(self.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#000000"))])
        OP.sync(self.doc, vd)
        self.assertFalse({s["key"]: s for s in EM.pipeline(self.doc)}["operations"]["state"] == "done")
        OP.update(self.doc, self.doc["operations"][0]["id"], power=30, speed=1000, interval_mm=0.1)
        self.assertEqual({s["key"]: s for s in EM.pipeline(self.doc)}["operations"]["state"], "done")
        doc = EM.normalize(self.doc)
        self.assertEqual(doc["operations"][0]["power"], 30.0)


class TestTestGrid(Tmp):
    def spec(self, **kw):
        s = {"kind": "fill", "powers": TG.steps(20, 100, 5, True), "speeds": TG.steps(1000, 3000, 3, True),
             "interval_mm": 0.1, "passes": 2}
        s.update(kw)
        return s

    def test_pasos_y_validar(self):
        self.assertEqual(TG.steps(20, 100, 5, True), [20.0, 40.0, 60.0, 80.0, 100.0])
        self.assertEqual(TG.steps(10, 10, 1), [10.0])
        self.assertEqual(len(TG.steps(1, 2, 99)), TG.MAX_STEPS)
        self.assertEqual(TG.validate(self.spec()), [])
        self.assertTrue(TG.validate(self.spec(speeds=[])))           # sin valores propuestos
        self.assertTrue(TG.validate(self.spec(powers=[0, 50])))
        self.assertTrue(TG.validate(self.spec(interval_mm=None)))
        self.assertEqual(TG.validate(self.spec(kind="line", interval_mm=None, labels=False)), [])
        cols = TG.colors(100)
        self.assertEqual(len(set(cols)), 100)
        self.assertNotIn(TG.LABEL_COLOR, cols)

    def test_trabajo_de_prueba_y_elegir(self):
        lib = MT.Library(self.cfg)
        m = lib.save(MT.new_material("Abedul", "contrachapado", 3))
        job = TG.create_job(self.cfg, m, self.spec())
        lib.save(m)
        self.assertTrue(TG.is_test(job))
        self.assertEqual(lib.get(m["id"])["tests"][0]["job"], job["id"])
        L = TG.layout(self.spec())
        self.assertEqual((job["product"]["w_mm"], job["product"]["h_mm"]), (L["w"], L["h"]))
        cells = [o for o in job["operations"] if o["key"] in job["test"]["cells"]]
        self.assertEqual(len(cells), 15)
        self.assertEqual({(o["power"], o["speed"]) for o in cells},
                         {(p, s) for p in job["test"]["powers"] for s in job["test"]["speeds"]})
        self.assertTrue(all(o["passes"] == 2 and o["interval_mm"] == 0.1 and o["source"] == "test" for o in cells))
        lab = OP.by_key(job, job["test"]["labels"])
        self.assertEqual((lab["power"], lab["speed"]), (60.0, 2000.0))   # la celda del medio
        self.assertEqual(job["operations"][-1]["key"], lab["key"])
        self.assertEqual({s["key"]: s["state"] for s in EM.pipeline(job)}["operations"], "done")
        again = ES.load(self.cfg, job["id"])
        self.assertEqual(again["test"]["cells"], job["test"]["cells"])
        svg = os.path.join(self.dir, "prueba.svg")
        EM.export_svg(job, svg)
        with open(svg, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn(f'width="{L["w"]:g}mm"', txt)
        m2 = TG.choose(job, 3, 2, lib)
        r = m2["recipes"]["fill"]
        self.assertEqual((r["power"], r["speed"], r["passes"], r["interval_mm"]), (80.0, 3000.0, 2, 0.1))
        self.assertEqual((r["source"], r["test"], r["cell"]), ("test", job["id"], [3, 2]))
        self.assertEqual(job["test"]["chosen"], [3, 2])
        with self.assertRaises(ValueError):
            TG.choose(job, 9, 0, lib)
        lib.delete(m["id"])
        with self.assertRaises(ValueError):
            TG.choose(job, 0, 0, lib)

    def test_lineas_sin_etiquetas(self):
        m = MT.new_material("Cuero", "cuero_vegetal")
        job = TG.create_job(self.cfg, m, self.spec(kind="cut", interval_mm=None, labels=False,
                                                    powers=[80, 100], speeds=[200, 300]))
        self.assertIsNone(job["test"]["labels"])
        self.assertEqual({o["kind"] for o in job["operations"]}, {"cut"})
        self.assertTrue(all(o["key"].startswith("line:") for o in job["operations"]))
        with self.assertRaises(ValueError):
            TG.create_job(self.cfg, m, self.spec(speeds=[]))


class TestMaterialPages(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        from engraving import view as EV
        self.v = EV.EngravingView(self.cfg, None)
        self.v.qs = QSettings(os.path.join(self.dir, "e.ini"), QSettings.IniFormat)   # nunca el de PhootFlow

    def tearDown(self):
        self.v.save_timer.stop()
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_material_operaciones_y_prueba(self):
        v = self.v
        lib = MT.Library(self.cfg)
        m = lib.save(MT.new_material("Abedul", "contrachapado"))
        doc = self.project()
        v.open_project(doc["id"])
        v.create_design()
        v.close_designer()
        _design_with(v.doc, [VM.rect(0, 0, 10, 10, st=VM.style(fill="#000000"))])
        v.show_section("material")
        mp = v.material_page
        mp.refresh(select=m["id"])
        self.assertEqual(mp.mat["id"], m["id"])
        self.assertFalse(mp.res_card.isVisibleTo(mp))
        w = mp.rec["fill"]
        w["power"].setValue(45)
        w["speed"].setValue(1800)
        w["interval_mm"].setValue(0.1)
        r = lib.get(m["id"])["recipes"]["fill"]
        self.assertEqual((r["power"], r["speed"], r["interval_mm"], r["source"]), (45.0, 1800.0, 0.1, "manual"))
        mp.use_in_job()
        self.assertEqual(v.doc["material"]["id"], m["id"])
        self.assertEqual(v.doc["operations"][0]["power"], 45.0)
        v.show_section("operations")
        op = v.ops_page
        self.assertEqual(op.table.rowCount(), 1)
        op.table.cellWidget(0, 3).setValue(50)
        self.assertEqual(v.doc["operations"][0]["power"], 50.0)
        self.assertEqual(v.doc["operations"][0]["source"], "manual")
        v.undo()
        self.assertEqual(v.doc["operations"][0]["power"], 45.0)
        # rejilla de prueba desde la página
        v.show_section("material")
        mp.refresh(select=m["id"])
        mp.t_p0.setValue(20)
        mp.t_p1.setValue(60)
        mp.t_pn.setValue(3)
        mp.t_s0.setValue(1000)
        mp.t_s1.setValue(2000)
        mp.t_sn.setValue(2)
        mp.t_interval.setValue(0.1)
        self.assertTrue(mp.b_test.isEnabled())
        mp.create_test()
        self.assertTrue(TG.is_test(v.doc))
        self.assertEqual(v.frame.current(), "operations")
        self.assertEqual(op.table.rowCount(), 7)
        v.show_section("material")
        self.assertTrue(mp.res_card.isVisibleTo(mp))
        mp.choose(1, 1)
        self.assertEqual(lib.get(m["id"])["recipes"]["fill"]["power"], 40.0)
        self.assertEqual(lib.get(m["id"])["recipes"]["fill"]["source"], "test")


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
            pages = ["panel", "piece", "design", "image", "material", "operations", "preview", "laser", "export"]
            self.assertEqual(keys[:9], pages)
            planned = [w for w, _, st in WR.get("engraving").workflows if st == "planned"]
            self.assertEqual(keys[9:], planned)
            self.assertIn("usb", planned)                 # manejar la máquina: más adelante (D-341)
            self.assertNotIn("material_profiles", planned)   # ya existe: «Material» y «Operaciones»
            self.assertTrue(all(v.frame.is_locked(k) for k in planned))
            self.assertNotIn("photo_engrave", planned)    # ya existe: es «Imagen»
            self.assertEqual(v.frame.current(), "panel")
            self.assertFalse(v.nav.item(1).flags() & Qt.ItemIsEnabled)   # sin trabajo, Pieza apagada
            self.assertIsInstance(v.designer, VK.BorrowBand)
            self.assertNotIn("designer", keys)
            for key in pages:
                page = v.frame.page(key)
                if key != "laser":                            # dos pantallas: revisión y archivo
                    self.assertIsInstance(page, VK.Page, key)
                prim = [b for b in page.findChildren(QWidget) if b.objectName() == "primary"]
                self.assertLessEqual(len(prim), 2 if key == "laser" else 1, key)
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

    def test_capas_y_propiedades(self):
        """Barra izquierda, las capas del diseño en la tira y las propiedades a la derecha (docs/estilo_comun.md §6)."""
        import engraving.design_stage as EDS
        import vector_model as VM
        from engraving.view import EngravingView
        v = EngravingView(self.cfg, None)
        try:
            v.open_project(self.project()["id"])
            v.show_section("design")
            v._refresh_side()
            self.assertEqual(v.strip.list.count(), 0)
            self.assertEqual(v.props.b_next.text(), "")              # aquí mismo se crea
            EM.create_design(v.doc, v._pdir())
            vd = EM.load_design(v.doc)
            layer = next(n for n in VM.layers(vd) if not n.get("pf_role"))
            for i in range(3):
                layer["children"].append(VM.rect(5 + 8 * i, 5, 6, 6, name=f"Pieza {i}"))
            EM.save_design(v.doc, vd)
            with open(EM.design_path(v.doc), "rb") as fh:
                before = fh.read()
            v._refresh_all()
            v._refresh_side()
            names = [v.strip.list.item(i).text() for i in range(v.strip.list.count())]
            self.assertEqual(names, ["Pieza 2", "Pieza 1", "Pieza 0"])        # la de arriba, primero; sin la guía
            pid = EDS.parts(v._design_doc())[1]["id"]
            v.strip.set_current(pid)
            v._refresh_side()
            self.assertEqual((v.strip.current(), v.d_stage.focus), (pid, pid))
            self.assertIsNotNone(EDS.thumb(v._design_doc(), pid))
            v.d_stage.resize(400, 300)
            self.assertFalse(v.d_stage.grab().isNull())
            with open(EM.design_path(v.doc), "rb") as fh:
                self.assertEqual(fh.read(), before)                  # mirar no cambia el diseño
            self.assertIn("Elegir el material", v.props.b_next.text())
            v.props._run_next()
            self.assertEqual(v.frame.current(), "material")
            v.show_section("operations")
            v.ops_page.table.selectRow(0)
            v._refresh_side()
            self.assertIn("faltan valores", v.props.facts["operation"].text())
        finally:
            v.close()
            v.deleteLater()

    def test_sin_estilos_ni_colores_propios(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("engraving/view.py", "engraving/designer.py", "engraving/image_page.py",
                    "engraving/material_page.py", "engraving/laser_page.py"):
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("setStyleSheet", src, rel)
            code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                             for line in src.splitlines())
            self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code), rel)
            self.assertNotRegex(src, r"\beng(Bar|Nav|Name|Title|Warn|Empty|Band|BandTitle)\b", rel)


if __name__ == "__main__":
    unittest.main()
