"""DTF PRODUCTION fases 1 a 4: catálogo y puerta de derechos, trabajo, almacenamiento, panel, preparación
no destructiva (pasos, avisos, recetas, vectores), tinta blanca, planchas y la vista.
Sin fotos reales ni red."""
import os
import shutil
import sys
import tempfile
import hashlib
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
if os.path.isdir(_fonts):          # sin esto, Qt offscreen no ve las fuentes y los PDF de Flow salen sin ellas
    os.environ.setdefault("QT_QPA_FONTDIR", _fonts)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import dtf.model as DM  # noqa: E402
import dtf.prep as DP  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import dtf.white as DW  # noqa: E402
import dtf.store as DS  # noqa: E402
import entitlements as EN  # noqa: E402
import workspaces as W  # noqa: E402

DTF_RULE = {"PF-PHO": None, "PF-DES": "opcional", "PF-FSH": "opcional", "PF-CRV": None, "PF-ALL": "incluido"}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def png(self, name="logo.png", size=(1181, 591), dpi=None, mode="RGBA"):
        p = os.path.join(self.dir, name)
        kw = {"dpi": (dpi, dpi)} if dpi else {}
        Image.new(mode, size, (200, 30, 30, 255) if mode == "RGBA" else (200, 30, 30)).save(p, **kw)
        return p

    def svg(self, name="forma.svg", size=""):
        p = os.path.join(self.dir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" {size}><rect width="10" height="10"/></svg>')
        return p


class TestCatalogAndAccess(unittest.TestCase):
    def test_catalogo(self):
        cat = D.catalog_v1()
        p = cat["productos"]["WS-DTF"]
        self.assertEqual((p["categoria"], p["vendible"], p["requiere"]), (D.WORKSPACE, False, [D.GRAPHICS, D.VECTOR]))
        self.assertIn(D.WS_DTF_ACCESS, {g for g, _, _ in D.GRANTS})
        self.assertNotIn("dtf", D.ENVIRONMENTS)
        oferta = D.workspace_offer(cat, "WS-DTF")
        for prod, modo in DTF_RULE.items():
            self.assertEqual(oferta.get(prod), modo, prod)

    def test_resolucion_con_cada_producto(self):
        cat, ahora = D.catalog_v1(), 1000.0

        def con(*prods):
            cs = [{"id": f"c{i}", "producto": pr, "composicion_id": f"{pr}@1", "estado": "activa", "inicio": 0,
                   "fin_periodo": None} for i, pr in enumerate(prods)]
            return D.resolve({"estado": "activa"}, cs, [], cat, ahora)
        for prod, modo in DTF_RULE.items():
            r = con(prod, "WS-DTF") if modo != "incluido" else con(prod)
            self.assertEqual(D.WS_DTF_ACCESS in r["derechos"], modo is not None, prod)
        self.assertEqual(con("WS-DTF")["latentes"], [D.WS_DTF_ACCESS])   # sin producto compatible, nada

    def test_registro_y_puerta(self):
        w = W.get("dtf")
        self.assertIsNotNone(w)
        self.assertIs(W.get("ws:dtf"), w)
        self.assertEqual((w.grant, w.product, w.file_ext), (D.WS_DTF_ACCESS, "WS-DTF", DM.EXT))
        self.assertEqual(w.view_class().__name__, "DtfView")
        no = W.access(w, EN.Entitlements({}))
        self.assertFalse(no.ok)
        self.assertIn("DTF PRODUCTION", no.message)
        self.assertIn("a la venta", no.message)
        self.assertEqual(no.offer, {"PF-DES": "opcional", "PF-FSH": "opcional", "PF-ALL": "incluido"})
        solo_ws = W.access(w, EN.Entitlements({D.WS_DTF_ACCESS: None}))
        self.assertFalse(solo_ws.ok)   # sin Graphics y Vector no se entra
        self.assertIn("GRAPHICS", solo_ws.message)
        self.assertTrue(W.access(w, EN.Entitlements({D.WS_DTF_ACCESS: None, D.GRAPHICS: None,
                                                     D.VECTOR: None})).ok)
        self.assertTrue(W.access(w, EN.Entitlements(None)).ok)   # token v1: acceso completo


class TestModel(Tmp):
    def test_nuevo_y_normalizar(self):
        d = DM.new_job("Pedido 12", client="Tienda")
        self.assertEqual((d["status"], d["profile"], d["client"]["name"]), ("draft", "generico", "Tienda"))
        bad = DM.normalize({"name": "x", "status": "raro", "designs": [{"asset": "no-existe"}, 5],
                            "log": [{"to": "nada"}], "sheets": "no", "assets": {"a": {"nopath": 1}}})
        self.assertEqual((bad["status"], bad["designs"], bad["log"], bad["sheets"], bad["assets"]),
                         ("draft", [], [], [], {}))
        with self.assertRaises(ValueError):
            DM.normalize({"format": "otra-cosa"})
        with self.assertRaises(ValueError):
            DM.normalize({"version": DM.VERSION + 1})

    def test_tamano_desde_los_ppp(self):
        d = DM.new_job()
        a = DM.add_design(d, self.png(dpi=300))                     # 1181 px a 300 ppp ≈ 100 mm
        self.assertAlmostEqual(a["size_mm"][0], 100.0, delta=0.1)
        self.assertAlmostEqual(DM.effective_dpi(d, a), 300.0, delta=0.5)
        b = DM.add_design(d, self.png("sin_ppp.png", size=(600, 600)))  # sin ppp: se supone 300
        self.assertAlmostEqual(b["size_mm"][0], 600 / 300 * 25.4, delta=0.1)
        DM.set_design(d, b["id"], size_mm=[254, 254])                # ampliar a 25,4 cm → 60 ppp
        self.assertAlmostEqual(DM.effective_dpi(d, b), 60.0, delta=0.5)
        v = DM.add_design(d, self.svg())
        self.assertIsNone(v["size_mm"])          # un SVG sin medidas no tiene tamaño hasta que se le da
        self.assertIsNone(DM.effective_dpi(d, v))
        w = DM.add_design(d, self.svg("medido.svg", 'width="5cm" height="2cm"'))
        self.assertEqual(w["size_mm"], [50.0, 20.0])               # el que trae medidas, con ellas
        self.assertIsNone(DM.effective_dpi(d, w))                  # un vector no tiene ppp
        self.assertIs(DM.add_design(d, self.png(dpi=300)), a)       # el mismo archivo no entra dos veces
        with self.assertRaises(ValueError):
            DM.add_design(d, os.path.join(self.dir, "no.png"))
        txt = os.path.join(self.dir, "nota.txt")
        open(txt, "w").close()
        with self.assertRaises(ValueError):
            DM.add_design(d, txt)

    def test_original_intacto_duplicar_quitar(self):
        p = self.png(dpi=300)
        with open(p, "rb") as f:
            before = f.read()
        d = DM.new_job()
        a = DM.add_design(d, p, qty=3)
        DM.set_design(d, a["id"], mirror=True, rotation=90, qty=0, size_mm=[-5, 10])
        self.assertEqual((a["mirror"], a["rotation"], a["qty"], a["size_mm"]), (True, 90, 1, None))
        c = DM.duplicate_design(d, a["id"])
        self.assertEqual((c["asset"], c["origin"]["kind"], len(d["designs"])), (a["asset"], "duplicate", 2))
        d["sheets"].append({"items": [{"design": a["id"]}, {"design": c["id"]}]})
        DM.remove_design(d, a["id"])
        self.assertIn(c["asset"], d["assets"])            # la copia sigue usando el archivo
        self.assertEqual(d["sheets"][0]["items"], [{"design": c["id"]}])
        DM.remove_design(d, c["id"])
        self.assertEqual(d["assets"], {})
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertTrue(os.path.exists(p))

    def test_estado_y_registro(self):
        d = DM.new_job()
        self.assertFalse(DM.set_status(d, "draft"))
        self.assertTrue(DM.set_status(d, "layout", "montando"))
        self.assertTrue(DM.set_status(d, "preparation"))    # se puede volver atrás
        self.assertEqual([(e["from"], e["to"]) for e in d["log"]], [("draft", "layout"), ("layout", "preparation")])
        with self.assertRaises(ValueError):
            DM.set_status(d, "inventado")

    def test_vinculos(self):
        p = self.png(dpi=300)
        d = DM.new_job()
        a = DM.add_design(d, p)
        self.assertEqual(DM.links(d)[a["id"]], "ok")
        time.sleep(0.02)
        Image.new("RGBA", (50, 50)).save(p)
        os.utime(p, (time.time() + 5, time.time() + 5))
        self.assertEqual(DM.links(d)[a["id"]], "modified")
        DM.accept_change(d, a["id"])
        self.assertEqual(DM.links(d)[a["id"]], "ok")
        q = os.path.join(self.dir, "movido.png")
        shutil.move(p, q)
        self.assertEqual(DM.links(d)[a["id"]], "missing")
        DM.relink(d, a["id"], q)
        self.assertEqual(DM.links(d)[a["id"]], "ok")

    def test_resumen_y_panel(self):
        d = DM.new_job()
        DM.add_design(d, self.png(dpi=300), qty=4)          # 100 × 50 mm × 4 = 200 cm²
        DM.add_design(d, self.svg())
        s = DM.summary(d)
        self.assertEqual((s["designs"], s["units"], s["no_size"]), (2, 5, 1))
        self.assertAlmostEqual(s["area_cm2"], 200.0, delta=0.5)
        jobs = [dict(s, id="a", status="draft", modified=1), dict(s, id="b", status="completed", modified=3),
                dict(s, id="c", status="production", modified=2, broken_links=1)]
        dash = DM.dashboard(jobs)
        self.assertEqual((dash["total"], dash["pending"], dash["by_status"]["completed"]), (3, 2, 1))
        self.assertEqual([j["id"] for j in dash["recent"]], ["b", "c", "a"])
        self.assertEqual([j["id"] for j in dash["broken"]], ["c"])


class TestStore(Tmp):
    def test_guardar_listar_versiones_papelera(self):
        d = DM.new_job("Uno", client="Cli")
        DM.add_design(d, self.png(dpi=300))
        DS.STORE.save(self.cfg, d)
        rows = DS.STORE.list_projects(self.cfg)
        self.assertEqual((rows[0]["name"], rows[0]["designs"], rows[0]["client"], rows[0]["status"]),
                         ("Uno", 1, "Cli", "draft"))
        self.assertTrue(DS.STORE.path_of(self.cfg, d["id"]).endswith("proyecto" + DM.EXT))
        self.assertEqual(DS.STORE.load(self.cfg, d["id"])["designs"][0]["size_mm"], d["designs"][0]["size_mm"])
        DS.STORE.snapshot(self.cfg, d, "aprobado")
        self.assertEqual(DS.STORE.versions(self.cfg, d["id"])[0]["label"], "aprobado")
        DS.STORE.delete(self.cfg, d["id"])
        self.assertEqual(DS.STORE.list_projects(self.cfg), [])
        gone = DS.STORE.deleted_projects(self.cfg)
        DS.STORE.restore_deleted(self.cfg, gone[0]["folder"])
        self.assertEqual(len(DS.STORE.list_projects(self.cfg)), 1)

    def test_importar_archivo_de_fuera(self):
        d = DM.new_job("Fuera")
        DS.STORE.save(self.cfg, d)
        src = os.path.join(self.dir, "copia" + DM.EXT)
        shutil.copy(DS.STORE.path_of(self.cfg, d["id"]), src)
        e = DS.STORE.import_file(self.cfg, src)
        self.assertNotEqual(e["id"], d["id"])      # nunca pisa otro trabajo
        self.assertEqual(len(DS.STORE.list_projects(self.cfg)), 2)


class TestPaste(Tmp):
    def test_copiar_entre_planchas(self):
        doc = DM.new_job()
        doc["designs"].append(DM._design({"id": "d", "asset": "a", "name": "x", "size_mm": [40, 30]}))
        D = DM.designs_by_id(doc)
        a, b = (DM.add_sheet(doc, width_mm=200, margin_mm=5, gap_mm=3) for _ in range(2))
        for x in (5, 60):
            DSH.add_item(a, "d", x, 5, designs=D)
        a["items"][0]["locked"] = True
        got = DSH.copy_items(a, [i["id"] for i in a["items"]])
        new = DSH.paste_items(b, got, D)
        self.assertEqual([(i["x"], i["y"], i["locked"]) for i in new], [(5, 5, False), (60, 5, False)])
        again = DSH.paste_items(b, got, D)                       # el sitio está ocupado: debajo, sin pisarse
        self.assertEqual([(i["x"], i["y"]) for i in again], [(5, 38), (60, 38)])
        self.assertEqual(len({i["id"] for i in a["items"] + b["items"]}), 6)
        self.assertEqual(DSH.conflicts(b, D)["overlap"], [])
        self.assertEqual(DSH.paste_items(b, [dict(got[0], design="borrado")], D), [])


class ViewCase(Tmp):
    """La ventana de DTF sin avisos modales ni registro real (la usan también las pruebas de las fases 5 a 7)."""

    def setUp(self):
        super().setUp()
        import dtf.sheet_ui as DSU
        import dtf.view as DV
        from PySide6.QtWidgets import QInputDialog
        self.DV, self.DSU = DV, DSU
        self._get = QInputDialog.getText
        QInputDialog.getText = staticmethod(lambda *a, **k: ("Pedido camisetas", True))
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))
        self.ini = os.path.join(self.dir, "dtf.ini")   # nunca el registro real (lo comparten las sesiones)
        self.v = DV.DtfView(self.cfg, Host(), DV.QSettings(self.ini, DV.QSettings.IniFormat))
        self.said = []                                # ningún aviso modal en las pruebas
        self.v._warn = self.v._info = self.said.append
        self.v._ask = lambda text: self.said.append(text) or True

    def tearDown(self):
        from PySide6.QtWidgets import QInputDialog
        QInputDialog.getText = self._get
        self.v.shutdown()
        self.v.deleteLater()
        super().tearDown()


class TestView(ViewCase):
    def test_guardar_png_con_el_boton_y_planchas_en_una_ventana_estrecha(self):
        """Repaso como usuario nuevo: el botón daba «False» como ruta y fallaba; en 1366 px la acción principal de Planchas se
        salía, y sin plancha se veían medidas que no eran de nadie."""
        from PySide6.QtWidgets import QApplication, QFileDialog
        v = self.v
        v.new_job()
        v.add_paths([self.png(dpi=300)])
        v.resize(1240, 640)
        v.show()
        v.frame.go("prep")
        out, old = os.path.join(self.dir, "listo.png"), QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (out, ""))
        try:
            v.prep.b_png.click()
        finally:
            QFileDialog.getSaveFileName = old
        self.assertTrue(os.path.isfile(out))
        v.frame.go("gang_sheet")
        QApplication.processEvents()
        self.assertFalse(v.sheets.form.isVisible())
        v.sheets.new_sheet()
        QApplication.processEvents()
        self.assertTrue(v.sheets.form.isVisible())
        self.assertEqual(v.frame.pages.currentWidget().horizontalScrollBar().maximum(), 0)
        v.hide()

    def test_flujo_basico(self):
        v = self.v
        self.assertFalse(v.frame.is_locked("cut"))
        v.new_job()
        self.assertEqual(v.doc["name"], "Pedido camisetas")
        added = v.add_paths([self.png(dpi=300), self.svg(size='width="40mm" height="40mm"')])
        self.assertEqual(len(added), 2)
        v.d_list.setCurrentRow(0)
        self.assertIn("300 ppp", v.d_dpi.text())
        v.d_w.setValue(190)
        v._set_size("w")                                   # proporción fija: 190 × 95 mm, ≈158 ppp
        self.assertEqual(v.doc["designs"][0]["size_mm"], [190.0, 95.0])
        self.assertEqual((v.d_dpi_level, v.d_dpi.objectName()), ("low", "warn"))
        v._set_status("approved")
        self.assertEqual(v.doc["log"][-1]["to"], "approved")
        v.undo()
        self.assertEqual(v.doc["status"], "draft")
        v.redo()
        v.open_design()
        self.assertEqual(self.opened[0][0], "edits")
        v.save_now()
        v._refresh_dashboard()
        self.assertEqual(v.cards["approved"].text(), "1")
        self.assertEqual(v.cards["pending"].text(), "1")
        self.assertEqual(v.cards["designs"].text(), "2")
        self.assertGreaterEqual(int(v.cards["profiles"].text()), 1)
        loaded = DS.STORE.load(self.cfg, v.doc["id"])
        self.assertEqual((loaded["status"], len(loaded["designs"])), ("approved", 2))

    def test_tira_y_propiedades(self):
        """Propuesta C: el diseño se elige en la tira y manda en todas las páginas; a la derecha, sus datos."""
        v = self.v
        v.sync_render = True
        v._refresh_side()
        self.assertTrue(v.props.b_next.isHidden())
        v.new_job()
        v._refresh_side()
        self.assertEqual(v.props.b_next.text().strip(" →"), "Añadir diseños")
        v.add_paths([logo(os.path.join(self.dir, "a.png")), logo(os.path.join(self.dir, "b.png"))])
        a, b = (d["id"] for d in v.doc["designs"])
        v.frame.go("prep")
        v.d_list.setCurrentRow(0)
        self.assertEqual((v.strip.current(), v.prep.did), (a, a))
        v.d_list.setCurrentRow(1)
        self.assertEqual(v.prep.did, b)
        for key, page in (("white", v.white), ("cut", v.cut)):      # al cambiar de página sigue el mismo
            v.frame.go(key)
            self.assertEqual(page.did, b)
        v.cut._pick(a)                                              # y si lo cambia la página, la tira la sigue
        self.assertEqual((v.strip.current(), v._cur_design()["id"]), (a, a))
        v._refresh_side()
        self.assertIn("Umbral 128", v.props.facts["white"].text())
        self.assertIn("mm", v.props.facts["size"].text())
        self.assertTrue(v.props.rows["designs"][1].text().startswith("2 · 2 copias"))
        v._run = v.props._run_next
        v.props._run_next()
        self.assertEqual(v.frame.current(), "preflight")
        v.prep.did = None
        v.frame.go("prep")
        n = len(v.prep.design()["steps"])
        v.prep.quick[1].click()                                     # un paso de los de siempre, a un clic
        self.assertEqual([s["type"] for s in v.prep.design()["steps"][n:]], ["trim"])

    def test_preparar(self):
        import graphics_engine as G
        v = self.v
        v.sync_render = True
        v.new_job()
        p = logo(os.path.join(self.dir, "logo.png"))
        before = sha(p)
        v.add_paths([p])
        v.d_list.setCurrentRow(0)
        v.prepare_design()
        self.assertIs(v.pages.currentWidget(), v.prep)
        pg = v.prep
        app.processEvents()
        self.assertIsNotNone(pg.result)
        pg.add_step("remove_bg")
        pg.steps.setCurrentRow(0)
        pg._set_param("method", "color")
        pg.add_step("trim")
        pg.render()
        app.processEvents()
        self.assertEqual(pg.result.full_px, (400, 300))
        self.assertIn("400 × 300 px", pg.info.text())
        pg.fit_size()
        self.assertAlmostEqual(v.doc["designs"][0]["size_mm"][1], v.doc["designs"][0]["size_mm"][0] * 0.75, delta=0.02)
        out = pg.export_png(os.path.join(self.dir, "listo.png"))
        with Image.open(out) as im:
            self.assertEqual((im.size, im.mode), ((400, 300), "RGBA"))
        self.assertIsNone(pg.export_png(p))                     # nunca encima del original
        self.assertEqual(sha(p), before)
        v.undo()                                                # deshacer el ajuste de tamaño
        v.undo()                                                # y el paso «recortar»
        self.assertEqual([s["type"] for s in v.doc["designs"][0]["steps"]], ["remove_bg"])
        self.assertEqual(pg.steps.count(), 1)
        gp = G.save(G.new_design(80, 40, "mm"), G.designs_dir(self.cfg))
        self.assertIn(gp, [x[1] for x in v.sources()["graphics"]])
        g = v.add_from(gp, "graphics", "graphics")
        self.assertEqual(g["origin"]["kind"], "graphics")
        pg.save_recipe = None
        DP.save_recipe(self.cfg, "R", v.doc["designs"][0]["steps"])
        pg.did = g["id"]
        pg.refresh()
        pg.apply_recipe(DP.recipes(self.cfg)[0])
        self.assertEqual([s["type"] for s in g["steps"]], ["remove_bg"])

    def test_tinta_blanca(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        p = os.path.join(self.dir, "arte.png")
        Image.fromarray(art()).save(p, dpi=(254, 254))          # 400 px a 254 ppp = 40 mm
        v.add_paths([p])
        v.show_section("white")
        wp = v.white
        self.assertIs(v.pages.currentWidget(), wp)
        self.assertIsNotNone(wp.white)
        self.assertIn("cm²", wp.info.text())
        wp.fields["choke_mm"].setValue(0.3)                     # trabajo entero
        self.assertEqual(v.doc["white"]["choke_mm"], 0.3)
        self.assertGreater(wp.issues.count(), 0)
        wp.r_design.setChecked(True)
        wp.fields["density"].setValue(60)                       # solo este diseño
        d = v.doc["designs"][0]
        self.assertEqual(d["white"], {"density": 60})
        self.assertIn("Densidad", wp.own.text())
        wp.brush.setCurrentIndex(2)
        wp._brush()
        wp.add_stroke([(0.5, 0.25), (0.6, 0.25)])
        self.assertEqual(d["white"]["edits"][0]["mode"], "sub")
        self.assertEqual(wp.white.mask[75, 220], 0)
        out = wp.export_mask(os.path.join(self.dir, "blanco.png"))
        with Image.open(out) as im:
            self.assertEqual((im.size, im.mode), ((400, 300), "L"))
        self.assertIsNone(wp.export_mask(p))                    # nunca encima del original
        v.undo()
        self.assertFalse(DM.design(v.doc, d["id"])["white"].get("edits"))
        wp.reset_design()
        self.assertEqual(DM.design(v.doc, d["id"])["white"], {})

    def test_hecha_con_el_kit_comun(self):
        import workspaces.view_kit as VK
        from workspaces import registry as R
        v = self.v
        self.assertIsInstance(v.frame, VK.WorkspaceFrame)
        self.assertEqual(v.frame.keys()[:9], ["panel", "job", "designs", "prep", "white", "gang_sheet", "cut",
                                                "preflight", "export"])
        planned = [w for w, _, st in R.get("dtf").workflows if st == "planned"]
        self.assertEqual(v.frame.keys()[9:], planned)                    # las pendientes, del catálogo
        self.assertTrue(all(v.frame.is_locked(k) for k in planned))
        self.assertEqual(v.frame.current(), "panel")
        self.assertIsInstance(v.prep, VK.Page)
        self.assertIsInstance(v.white, VK.Page)
        v.show_section("white")
        self.assertEqual(v.frame.current(), "white")
        v.show_section("dashboard")
        self.assertEqual(v.frame.current(), "panel")
        self.assertEqual(v.name.objectName(), "wsTitle")

    def test_sin_estilos_propios(self):
        """Sin QSS ni colores sueltos en las vistas (docs/estilo_comun.md §1); los colores salen de theme.py.
        Lo que se pinta en la vista previa (cuadros, color de prenda, pincel) es contenido y va en RGB."""
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("dtf/view.py", "dtf/prep_ui.py", "dtf/white_ui.py", "dtf/profile_ui.py", "dtf/cut_ui.py",
                    "dtf/preflight_ui.py", "dtf/export_ui.py"):
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("setStyleSheet", src, rel)
            code = "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith(("\"", "'")) else line
                             for line in src.splitlines())
            self.assertIsNone(re.search(r"[\"']#[0-9A-Fa-f]{6}", code), rel)
            self.assertNotRegex(src, r"\bdtf(Bar|Nav|Name|Title|Num|Card|Warn|Bad|Empty)\b", rel)

    def test_planchas(self):
        v = self.v
        v.sync_render = True
        v.new_job()
        v.add_paths([self.png(dpi=300, size=(591, 591)), self.png("b.png", dpi=300, size=(1181, 591))])   # 50 y 100×50
        v.doc["designs"][0]["qty"] = 3
        v.show_section("sheets")
        sp = v.sheets
        self.assertIs(v.pages.currentWidget(), sp)
        self.assertGreater(sp.missing.count(), 0)
        res = sp.auto(False)
        self.assertEqual(res["placed"], 4)
        sh = v.doc["sheets"][0]
        self.assertEqual(len(sh["items"]), 4)
        self.assertIn("m de film", sp.info.text())
        self.assertIn("con tinta", sp.info.text())               # con miniaturas: cuenta los píxeles con tinta
        self.assertEqual(sp.problems.text(), "")
        g = next(x for x in sp.scene.items() if isinstance(x, self.DSU.ItemGfx))
        g.setSelected(True)
        sp.rotate()
        sp.toggle_lock()
        self.assertTrue(DSH.item(sh, g.iid)["locked"])
        sp.duplicate()
        self.assertEqual(len(v.doc["sheets"][0]["items"]), 5)
        v.undo()
        self.assertEqual(len(v.doc["sheets"][0]["items"]), 4)
        sp.w_mm.setValue(330)
        self.assertEqual(v.doc["sheets"][0]["width_mm"], 330)
        n = sp.new_sheet()
        self.assertEqual((n["width_mm"], len(v.doc["sheets"])), (330, 2))
        sp.delete_sheet()
        self.assertEqual(len(v.doc["sheets"]), 1)

    def test_reabre_el_ultimo(self):
        self.v.new_job()
        pid = self.v.doc["id"]
        self.v.save_now()
        w = self.DV.DtfView(self.cfg, None, self.DV.QSettings(self.ini, self.DV.QSettings.IniFormat))
        app.processEvents()
        self.assertEqual(w.doc["id"], pid)
        w.deleteLater()


def logo(path, size=(800, 600), dpi=300, soft=False):
    """Rectángulo rojo sobre fondo blanco (y, con `soft`, un degradado de alfa: semitransparencias)."""
    a = np.full((size[1], size[0], 4), 255, np.uint8)
    h, w = size[1], size[0]
    a[h // 4:3 * h // 4, w // 4:3 * w // 4, :3] = (200, 30, 30)
    if soft:
        a[..., 3] = np.tile(np.linspace(0, 255, w).astype(np.uint8), (h, 1))
    Image.fromarray(a).save(path, dpi=(dpi, dpi))
    return path


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestPrep(Tmp):
    def test_pasos_sanear(self):
        s = DP.clean_step({"id": "x!", "type": "alpha", "p": {"threshold": 999, "raro": 1}})
        self.assertEqual(s["p"]["threshold"], 254)
        self.assertNotIn("raro", s["p"])
        self.assertNotEqual(s["id"], "x!")
        self.assertIsNone(DP.clean_step({"type": "formatear_disco"}))
        self.assertEqual(DP.clean_step({"type": "crop", "p": {"box": [0.5, 0.5, 0.5, 0.9]}})["p"]["box"],
                         [0.0, 0.0, 1.0, 1.0])                 # caja vacía → entera
        self.assertEqual(len(DP.clean_steps([DP.new_step("trim")] * 3)), 1)   # ids repetidos fuera
        for kind in DP.STEPS:
            self.assertTrue(DP.describe(DP.new_step(kind)))

    def test_quitar_fondo_recortar_y_original_intacto(self):
        p = logo(os.path.join(self.dir, "logo.png"))
        before = sha(p)
        rec = {"path": p, "kind": "image"}
        d = {"id": "d", "name": "logo", "size_mm": [67.7, 50.8],
             "steps": [DP.new_step("remove_bg", method="color"), DP.new_step("trim"), DP.new_step("alpha"),
                       DP.new_step("edges")]}
        prev = DP.prepare(rec, d, max_side=400)
        full = DP.prepare(rec, d, full=True)
        self.assertEqual(full.img.shape[:2], (300, 400))       # el rectángulo, sin el fondo
        self.assertEqual(prev.full_px, full.full_px)            # la vista previa sabe el tamaño final
        self.assertEqual(sha(p), before)                        # el original no se toca
        d["steps"][0]["on"] = False                              # desactivado = como si no estuviera
        self.assertEqual(DP.prepare(rec, d, full=True).img.shape[:2], (600, 800))

    def test_ampliar_en_la_vista_previa_no_cuesta(self):
        p = logo(os.path.join(self.dir, "logo.png"), (200, 100))
        d = {"size_mm": [20, 10], "steps": [DP.new_step("upscale", factor=2, ai=False)]}
        r = DP.prepare({"path": p, "kind": "image"}, d)
        self.assertEqual(r.img.shape[:2], (100, 200))          # la imagen sigue igual…
        self.assertEqual(r.full_px, (400, 200))                 # …pero cuenta lo ampliado
        self.assertEqual(DP.prepare({"path": p, "kind": "image"}, d, full=True).img.shape[:2], (200, 400))

    def test_avisos(self):
        p = logo(os.path.join(self.dir, "suave.png"), (400, 200), soft=True)
        rec = {"path": p, "kind": "image"}
        d = {"id": "d", "name": "suave", "size_mm": [200, 50], "steps": []}
        codes = {i["code"] for i in DP.issues(d, rec, DP.prepare(rec, d), profile={"min_dpi": 150, "rec_dpi": 300})}
        self.assertTrue({"semi", "low_dpi", "aspect"} <= codes, codes)
        d["steps"] = [DP.new_step("alpha"), DP.new_step("upscale", factor=4, ai=False)]
        d["size_mm"] = [33.9, 16.9]
        iss = DP.issues(d, rec, DP.prepare(rec, d))
        codes = {i["code"] for i in iss}
        self.assertNotIn("semi", codes)
        self.assertIn("upscaled", codes)
        self.assertNotIn("low_dpi", codes)
        self.assertTrue(all(i["where"] == "suave" and i["fix"] for i in iss))
        self.assertEqual(DP.issues(d, rec, None, link="missing")[0]["code"], "missing")
        opaque = logo(os.path.join(self.dir, "opaco.png"), (300, 300))
        o = {"path": opaque, "kind": "image"}
        self.assertIn("opaque", {i["code"] for i in DP.issues({"size_mm": [25.4, 25.4]}, o,
                                                               DP.prepare(o, {"steps": []}))})

    def test_vectores_y_graphics_al_tamano(self):
        import graphics_engine as G
        import vector_model as VM
        svg = self.svg("m.svg", 'width="50mm" height="20mm" viewBox="0 0 50 20"')
        self.assertEqual(DP.natural_size_mm(svg, "vector")[0], [50.0, 20.0])
        r = DP.prepare({"path": svg, "kind": "vector"}, {"size_mm": [50, 20], "steps": []}, dpi=300)
        self.assertEqual(r.full_px, (591, 236))                  # 50 × 20 mm a 300 ppp
        vd = VM.new_document(378, 189)                           # 100 × 50 mm a 96 ppp
        vp = VM.save(vd, os.path.join(self.dir, "dibujo" + VM.EXT))
        self.assertEqual(DP.natural_size_mm(vp, "vector")[0], [100.0, 50.0])
        rv = DP.prepare({"path": vp, "kind": "vector"}, {"size_mm": [100, 50], "steps": []}, dpi=150)
        self.assertEqual(rv.full_px, (DP.PC.px_for_mm(100, 150), DP.PC.px_for_mm(50.0, 150)))
        self.assertEqual(rv.img[..., 3].max(), 0)               # mesa vacía y transparente
        gd = G.new_design(80, 40, "mm")
        gp = G.save(gd, self.dir)
        self.assertAlmostEqual(DP.natural_size_mm(gp, "design")[0][0], 80.0, delta=0.2)
        job = DM.new_job()
        self.assertAlmostEqual(DM.add_design(job, gp)["size_mm"][0], 80.0, delta=0.2)
        self.assertEqual(DM.add_design(job, vp)["size_mm"], [100.0, 50.0])

    def test_recetas(self):
        steps = [DP.new_step("remove_bg"), DP.new_step("alpha", threshold=100)]
        DP.save_recipe(self.cfg, "Logo limpio", steps)
        rs = DP.recipes(self.cfg)
        self.assertEqual([r["name"] for r in rs], ["Logo limpio"])
        new = DP.recipe_steps(rs[0])
        self.assertEqual([s["type"] for s in new], ["remove_bg", "alpha"])
        self.assertEqual(new[1]["p"]["threshold"], 100)
        self.assertNotEqual(new[0]["id"], steps[0]["id"])     # ids nuevos al aplicarla
        with self.assertRaises(ValueError):
            DP.save_recipe(self.cfg, "  ", steps)

    def test_modelo_pasos_y_ajustar(self):
        job = DM.new_job()
        d = DM.add_design(job, self.png(dpi=300))               # 1181 × 591 px ≈ 100 × 50 mm
        DM.set_steps(job, d["id"], [DP.new_step("trim"), {"type": "nada"}], prep_px=[590, 590])
        self.assertEqual(len(d["steps"]), 1)
        self.assertEqual(DM.normalize(job)["designs"][0]["steps"], d["steps"])
        self.assertAlmostEqual(DM.effective_dpi(job, d), 590 / (100 / 25.4), delta=1)  # el resultado, lado más pobre
        DM.fit_size(job, d["id"], (590, 590))
        self.assertEqual(d["size_mm"], [100.0, 100.0])         # mismo ancho, alto de la proporción


def art(ppm=10):
    """Diseño de 40 × 30 mm a 10 px/mm: bloque rojo con un hueco negro, trazo amarillo de 0,3 mm y una banda con
    alfa en degradado."""
    a = np.zeros((300, 400, 4), np.uint8)
    a[50:250, 50:350] = (200, 30, 30, 255)
    a[100:200, 150:250, :3] = 0
    a[260:263, 50:350] = (255, 255, 0, 255)
    a[270:290, 50:350] = (30, 30, 200, 0)
    a[270:290, 50:350, 3] = np.linspace(0, 255, 300).astype(np.uint8)
    return a


class TestWhite(unittest.TestCase):
    def test_ajustes(self):
        s = DW.clean({"lpi": 999, "semi": "raro", "garment": "rojo", "choke_mm": float("nan"),
                      "edits": [{"mode": "add", "pts": [[0.5, 0.5]]}, {"mode": "x", "pts": [[0, 0]]}]})
        self.assertEqual((s["lpi"], s["semi"], s["garment"], s["choke_mm"]), (150.0, "threshold", "#000000", 0.0))
        self.assertEqual(len(s["edits"]), 1)
        self.assertEqual(DW.clean({"density": 40}, partial=True), {"density": 40})
        eff = DW.effective({"choke_mm": 0.2, "edits": [{"mode": "add", "pts": [[0, 0]]}]}, {"density": 50})
        self.assertEqual((eff["choke_mm"], eff["density"], eff["edits"]), (0.2, 50, []))

    def test_umbral_semitono_y_proporcional(self):
        a = art()
        band = (slice(270, 290), slice(50, 350))
        th = DW.build(a, {"alpha_threshold": 128}, 10).mask[band]
        self.assertTrue(set(np.unique(th)) <= {0, 255})
        self.assertAlmostEqual((th > 0).mean(), 0.5, delta=0.02)
        ht = DW.build(a, {"semi": "halftone", "lpi": 30}, 10).mask[band]
        self.assertTrue(set(np.unique(ht)) <= {0, 255})       # binaria: nada a medias
        cov = (ht > 0).mean(axis=0)
        self.assertLess(cov[:60].mean(), cov[-60:].mean())   # más puntos donde hay más alfa
        kp = DW.build(a, {"semi": "keep"}, 10).mask[band]
        self.assertGreater(len(np.unique(kp)), 50)
        h = DW.halftone(np.full((300, 300), 0.3, np.float32), 9, 22.5)
        self.assertAlmostEqual(h.mean(), 0.3, delta=0.02)

    def test_choke_respeta_trazos_finos(self):
        a = art()
        w = DW.build(a, {"choke_mm": 0.3}, 10)
        self.assertEqual(w.mask[261, 200], 0)                  # el trazo de 0,3 mm se quedaba sin blanco
        self.assertEqual(w.mask[150, 51], 0)                    # el borde del bloque encoge 3 px
        self.assertEqual(w.mask[150, 54], 255)
        self.assertIn("thin_lost", {i["code"] for i in DW.issues({"name": "x"}, w)})
        k = DW.build(a, {"choke_mm": 0.3, "min_line_mm": 0.5}, 10)
        self.assertEqual(k.mask[261, 200], 255)                # con «conservar», sigue
        self.assertEqual(k.mask[150, 51], 0)
        sp = DW.build(a, {"choke_mm": -0.3}, 10)
        self.assertEqual(sp.mask[150, 47], 255)                 # spread: sobresale

    def test_sin_tinta_en_el_color_de_la_prenda_retoques_y_densidad(self):
        a = art()
        w = DW.build(a, {"knockout": True, "garment": "#000000"}, 10)
        self.assertEqual((w.mask[150, 200], w.color[150, 200, 3]), (0, 0))   # el hueco negro no lleva nada
        self.assertGreater(w.stats["knocked_mm2"], 99)
        e = DW.build(a, {"edits": [{"mode": "sub", "r_mm": 1, "pts": [[0.5, 0.25]]},
                                   {"mode": "add", "r_mm": 1, "pts": [[0.05, 0.05], [0.1, 0.05]]}]}, 10)
        self.assertEqual((e.mask[75, 200], e.mask[15, 30]), (0, 255))
        d = DW.build(a, {"density": 50}, 10)
        self.assertEqual(d.mask[150, 60], 128)
        for mode in ("mask", "combined", "original"):
            self.assertEqual(DW.view(w, mode).shape, (300, 400, 4))

    def test_guardar_mascara(self):
        tmp = tempfile.mkdtemp()
        try:
            m = DW.build(art(), {}, 10).mask
            p = DW.save_mask(m, os.path.join(tmp, "b.png"), 254, ink_black=True)
            with Image.open(p) as im:
                self.assertEqual((im.mode, round(im.info["dpi"][0])), ("L", 254))
                self.assertEqual(np.asarray(im)[150, 60], 0)    # negro = tinta
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_modelo(self):
        job = DM.new_job()
        job["designs"].append({"id": "d1", "asset": "a", "white": {"density": 70, "raro": 1}})
        job["assets"] = {"a": {"path": "x.png", "kind": "image"}}
        job["white"] = {"choke_mm": 0.1, "edits": [{"mode": "add", "pts": [[0, 0]]}]}
        n = DM.normalize(job)
        self.assertEqual(n["designs"][0]["white"], {"density": 70})
        self.assertEqual(n["white"]["edits"], [])              # los retoques no son del trabajo
        d = n["designs"][0]
        self.assertEqual(DM.white_settings(n, d)["choke_mm"], 0.1)
        DM.set_white(n, None, choke_mm=0.25)
        DM.set_white(n, "d1", edits=[{"mode": "sub", "pts": [[0.5, 0.5]]}])
        eff = DM.white_settings(n, d)
        self.assertEqual((eff["choke_mm"], eff["density"], len(eff["edits"])), (0.25, 70, 1))
        DM.reset_white(n, "d1")
        self.assertEqual(list(d["white"]), ["edits"])           # vuelve al trabajo, con sus retoques


def job_with(sizes):
    """Trabajo en memoria con diseños de tamaño y copias dados: [(ancho, alto, copias)]."""
    return {"designs": [{"id": f"d{i}", "name": f"d{i}", "size_mm": [w, h], "qty": q, "rotation": 0}
                        for i, (w, h, q) in enumerate(sizes)], "sheets": []}


class TestSheet(unittest.TestCase):
    def check_clean(self, sheet, doc):
        D = {d["id"]: d for d in doc["designs"]}
        c = DSH.conflicts(sheet, D)
        self.assertEqual((c["overlap"], c["outside"]), ([], []))
        return D

    def test_sanear(self):
        s = DSH.clean({"width_mm": -5, "gap_mm": "x", "length_mm": 0, "items": [
            {"design": "d0", "rot": 95, "x": float("inf")}, {"nada": 1}]})
        self.assertEqual((s["width_mm"], s["gap_mm"], s["length_mm"]), (20.0, DSH.DEFAULT["gap_mm"], None))
        self.assertEqual(len(s["items"]), 1)
        self.assertEqual((s["items"][0]["rot"], s["items"][0]["x"]), (90, 0.0))

    def test_colocar_todo_sin_solapes(self):
        import random
        random.seed(7)
        doc = job_with([(random.uniform(20, 250), random.uniform(20, 200), random.randint(1, 5)) for _ in range(30)])
        sh = DSH.new_sheet(gap_mm=3, margin_mm=5)
        doc["sheets"].append(sh)
        r = DSH.auto_layout(doc, sh)
        self.assertEqual(r["left"], {})
        self.assertEqual(r["placed"], sum(d["qty"] for d in doc["designs"]))
        self.assertEqual(DSH.missing(doc), {})
        D = self.check_clean(sh, doc)
        m = DSH.metrics(sh, D)
        self.assertGreater(m["box_efficiency"], 0.75)            # propuesta razonable, no «óptima»
        self.assertAlmostEqual(m["length_mm"], DSH.used_length(sh, D))

    def test_cuadrados_exactos_y_giro(self):
        doc = job_with([(100, 100, 6)])                          # 6 de 100 en 300 de ancho: 2 filas
        sh = DSH.new_sheet(width_mm=300, margin_mm=0, gap_mm=0)
        doc["sheets"].append(sh)
        DSH.auto_layout(doc, sh)
        self.assertAlmostEqual(DSH.used_length(sh, {"d0": doc["designs"][0]}), 200)
        doc2 = job_with([(200, 50, 1)])                          # no cabe tumbado en 100: girado sí
        sh2 = DSH.new_sheet(width_mm=100, margin_mm=0, gap_mm=0)
        doc2["sheets"].append(sh2)
        DSH.auto_layout(doc2, sh2)
        self.assertEqual(sh2["items"][0]["rot"], 90)
        sh2["rotate"] = False
        self.assertEqual(DSH.auto_layout(doc2, sh2)["left"], {"d0": 1})

    def test_candado_y_largo_fijo(self):
        doc = job_with([(80, 60, 10)])
        sh = DSH.new_sheet(width_mm=300, length_mm=200, margin_mm=5, gap_mm=2)
        sh["items"].append({"id": "fijo", "design": "d0", "x": 110, "y": 70, "rot": 0, "locked": True})
        doc["sheets"].append(sh)
        r = DSH.auto_layout(doc, sh)
        self.assertEqual(DSH.item(sh, "fijo")["x"], 110)          # lo bloqueado no se mueve
        self.assertEqual(r["kept"], 1)
        self.assertEqual(r["placed"] + sum(r["left"].values()), 9)
        self.assertTrue(r["left"])                               # en 200 mm no cabe todo
        self.check_clean(sh, doc)

    def test_edicion(self):
        doc = job_with([(50, 30, 3), (40, 40, 1)])
        D = {d["id"]: d for d in doc["designs"]}
        sh = DSH.new_sheet(width_mm=300, margin_mm=5, gap_mm=2)
        a = DSH.add_item(sh, "d0", designs=D)
        b = DSH.add_item(sh, "d0", designs=D)
        self.assertEqual((a["x"], a["y"], b["y"]), (5, 5, 37))   # debajo, a la separación
        self.check_clean(sh, {"designs": doc["designs"]})
        c = DSH.duplicate_items(sh, [a["id"]], D)[0]
        self.assertEqual((c["x"], c["y"]), (57, 5))
        DSH.rotate_items(sh, [c["id"]], D)
        self.assertEqual(DSH.rects(sh, D)[c["id"]][2:], (30, 50))
        DSH.set_locked(sh, [b["id"]], True)
        DSH.move_items(sh, [a["id"], b["id"]], 10, 0)
        self.assertEqual((DSH.item(sh, a["id"])["x"], DSH.item(sh, b["id"])["x"]), (15, 5))
        DSH.align(sh, [a["id"], c["id"]], D, "top")
        self.assertEqual(DSH.rects(sh, D)[c["id"]][1], DSH.rects(sh, D)[a["id"]][1])
        DSH.set_locked(sh, [b["id"]], False)
        DSH.distribute(sh, [a["id"], b["id"], c["id"]], D, "h")
        sh["items"].append({"id": "z", "design": "d0", "x": 20, "y": 10, "rot": 0, "locked": False})
        self.assertTrue(DSH.conflicts(sh, D)["overlap"])        # solape detectado
        sh["items"].append({"id": "f", "design": "d1", "x": 290, "y": 5, "rot": 0, "locked": False})
        self.assertIn("f", DSH.conflicts(sh, D)["outside"])
        self.assertEqual(DSH.remove_items(sh, ["z", "f"]), 2)
        self.assertEqual(DSH.snap(12.4, 1), 12.0)

    def test_cifras(self):
        doc = job_with([(100, 50, 2)])
        sh = DSH.new_sheet(width_mm=200, margin_mm=0, gap_mm=0)
        doc["sheets"].append(sh)
        DSH.auto_layout(doc, sh)
        D = {"d0": doc["designs"][0]}
        m = DSH.metrics(sh, D, {"d0": 0.5}, price_per_m=10)
        self.assertAlmostEqual(m["length_mm"], 50)
        self.assertAlmostEqual(m["box_efficiency"], 1.0)
        self.assertAlmostEqual(m["efficiency"], 0.5)            # solo cuenta lo que lleva tinta
        self.assertAlmostEqual(m["cost"], 0.5)
        self.assertFalse(DSH.metrics(sh, D)["opaque_known"])

    def test_modelo(self):
        job = DM.new_job()
        job["designs"].append({"id": "d1", "asset": "a", "size_mm": [10, 10]})
        job["assets"] = {"a": {"path": "x.png", "kind": "image"}}
        job["sheets"] = [{"id": "s1", "items": [{"design": "d1"}, {"design": "borrado"}]}, "basura"]
        n = DM.normalize(job)
        self.assertEqual([len(x["items"]) for x in n["sheets"]], [1])   # sin diseños que ya no están
        s2 = DM.add_sheet(n, like=n["sheets"][0], width_mm=330)
        self.assertEqual((s2["width_mm"], s2["gap_mm"], s2["name"]), (330, n["sheets"][0]["gap_mm"], "Plancha 2"))
        DM.remove_design(n, "d1")
        self.assertEqual(n["sheets"][0]["items"], [])
        self.assertTrue(DM.remove_sheet(n, s2["id"]))


if __name__ == "__main__":
    unittest.main()
