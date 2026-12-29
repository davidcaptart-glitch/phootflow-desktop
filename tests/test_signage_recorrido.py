"""ROTULACIÓN de punta a punta con la ventana real (Shell y GRAPHICS prestado): docs/signage_cierre.md. Sin fotos reales ni red."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import app as A  # noqa: E402
import entitlements as EN  # noqa: E402
from PIL import Image  # noqa: E402
from signage import client as CL  # noqa: E402
from signage import model as SM  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage import store as SS  # noqa: E402
from signage.view import SignageView  # noqa: E402
from tests import signage_norte as N  # noqa: E402

VAN = N.VAN


class Recorrido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):                                     # una sola ventana para todas: abrirla es lo que tarda
        cls.dir = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.dir, "cfg")
        os.makedirs(cls.cfg)
        for p in (mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda *a, **k: None),
                  mock.patch.object(A.Main, "check_update", lambda *a, **k: None), mock.patch.object(A.Shell, "remember_start", False)):
            p.start()
            cls.addClassCleanup(p.stop)
        cls.app = A.make_app()
        cls.sh = A.Shell()
        cls.sh._ent = EN.Entitlements(None)
        cls.sh.apply_rights()
        cls.sh.resize(1500, 900)
        cls.sh.show()
        cls.sh.switch("ws:signage", quiet=True)
        cls.v = cls.sh.findChild(SignageView)
        cls.v.ask = False

    @classmethod
    def tearDownClass(cls):
        cls.sh.close()
        cls.app.processEvents()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.said = []
        self.v._warn = self.said.append
        self.sh.switch("ws:signage", quiet=True)
        self.pump()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def pump(self, n=6):
        for _ in range(n):
            self.app.processEvents()

    # --- piezas
    def start(self, art=True):
        v = self.v
        v.new_project("Furgoneta")
        SM.set_vehicle(v.doc, v.catalog.get(VAN))
        v._changed("Vehículo")
        self.assertEqual(len(v.create_sheet()), 5)
        self.pid, self.vid = v.doc["id"], v.doc["active_variant"]
        if art:
            for f in ("left", "right", "rear"):
                d = self.face(f)
                d["elements"] = N.art(d, f) + d["elements"]
                SH.save_face(self.cfg, self.pid, self.vid, d)
            v._refresh_design()

    def face(self, f="left"):
        return SH.load_face(self.cfg, self.pid, self.vid, f)

    def change(self, f="left"):
        d = self.face(f)
        SH.art_elements(d)[0]["x"] += 50
        SH.save_face(self.cfg, self.pid, self.vid, d)

    def break_face(self, f="left"):
        with open(SH.face_path(self.cfg, self.pid, self.vid, f), "w") as h:
            h.write('{"mal')
        self.v._refresh_design()

    def var(self):
        return SM.active_variant(self.v.doc)

    # --- el camino bueno
    def test_graphics_y_volver(self):
        self.start(art=False)
        self.assertTrue(self.v.open_face("left"))
        self.pump()
        g = self.v.gband.view
        g.add_text("title")
        self.v.close_face()
        self.pump()
        self.assertIsNone(self.v.gband.view)
        self.assertEqual(len(SH.art_elements(self.face())), 1)
        self.assertNotIn("laminas", g.ddir)                          # GRAPHICS vuelve a lo suyo
        self.assertEqual(self.v._row("left")["art"], 1)

    def test_salir_de_graphics_por_otro_modulo_guarda_la_cara(self):
        self.start(art=False)
        self.v.open_face("left")
        self.v.gband.view.add_text("title")
        self.sh.switch("events", quiet=True)
        self.pump()
        self.assertEqual(len(SH.art_elements(self.face())), 1)

    def test_exportar_la_lamina_desde_graphics_avisa(self):
        import graphics_view_tools as GT
        self.start()
        self.v.open_face("left")
        with mock.patch.object(GT.QMessageBox, "question", return_value=GT.QMessageBox.No) as q, \
                mock.patch.object(GT, "ExportDialog") as dlg:
            self.v.gband.view.export()
        self.assertIn("NO APTO PARA PRODUCCIÓN", q.call_args[0][2])
        dlg.assert_not_called()

    # --- las fotos del vehículo y el estado
    def test_fotos_del_vehiculo_movidas(self):
        self.start(art=False)
        a, b = os.path.join(self.dir, "lado.jpg"), os.path.join(self.dir, "detras.jpg")
        for p in (a, b):
            Image.new("RGB", (60, 40), "#556677").save(p)
        self.v.add_references([a, b])
        self.assertTrue(self.v.refs_lost.isHidden())
        new = os.path.join(self.dir, "Obra", "fotos")
        os.makedirs(new)
        shutil.move(a, new)
        shutil.move(b, new)
        self.v._refresh_project()
        self.assertFalse(self.v.refs_lost.isHidden())
        self.assertEqual(self.v.find_references(os.path.join(self.dir, "Obra")), 2)
        self.assertTrue(self.v.refs_lost.isHidden())
        self.assertNotIn("⚠", self.v.refs.item(0).text())
        self.v.undo()
        self.assertFalse(self.v.refs_lost.isHidden())

    def test_pasar_a_produccion_sin_nada_aprobado_pregunta(self):
        self.start(art=False)
        with mock.patch.object(self.v, "_confirm", return_value=False) as ask:
            self.v.set_status("production")
        self.assertIn("Ninguna propuesta está aprobada", ask.call_args[0][0])
        self.assertNotEqual(self.v.doc["status"], "production")
        with mock.patch.object(self.v, "_confirm", return_value=True):
            self.v.set_status("production")
        self.assertEqual(self.v.doc["status"], "production")

    def test_el_aviso_del_3d_se_lee_entero(self):
        from signage.look_page import Tag
        self.start(art=False)
        x = Tag(self.v)
        x.show()
        x.setFont(self.app.font())
        self.v.setStyleSheet("QLabel { font-weight: 900; letter-spacing: 1px; }")
        self.pump()
        self.assertGreaterEqual(x.width(), x.sizeHint().width())
        self.v.setStyleSheet("")
        x.deleteLater()

    # --- lo aprobado es lo aprobado
    def test_deshacer_el_desbloqueo_no_da_por_aprobado_lo_cambiado(self):
        self.start()
        self.v._approve()
        self.assertTrue(SM.is_locked(self.var()))
        self.assertFalse(self.v.open_face("left"))
        self.v.unlock_variant()
        self.v.undo()
        self.assertTrue(SM.is_locked(self.var()))                    # sin cambios, sigue siendo la aprobada
        self.v.unlock_variant()
        self.change()
        self.said.clear()
        self.v.undo()
        self.assertFalse(SM.is_locked(self.var()))
        self.assertIn("ha cambiado después de aprobarse", self.said[0])

    def test_volver_a_la_version_aprobada_trae_su_dibujo(self):
        self.start()
        self.v._approve()
        x = SH.art_elements(self.face())[0]["x"]
        self.v.unlock_variant()
        self.change()
        ver = next(i for i in SS.STORE.versions(self.cfg, self.pid) if i["label"].startswith("Aprobada"))
        self.assertTrue(self.v.restore_version(ver["path"]))
        self.assertEqual(SH.art_elements(self.face())[0]["x"], x)
        self.assertTrue(SM.is_locked(self.var()))
        back = next(i for i in SS.STORE.versions(self.cfg, self.pid) if i["label"].startswith("Antes de volver"))
        self.assertTrue(self.v.restore_version(back["path"]))        # y lo de después tampoco se pierde
        self.assertEqual(SH.art_elements(self.face())[0]["x"], x + 50)
        self.assertFalse(SM.is_locked(self.var()))

    def test_duplicar_nace_sin_aprobar_ni_archivos(self):
        self.start()
        self.v._approve()
        self.v.doc["exports"].append({"variant": self.vid, "folder": "x", "faces": {}})
        self.v._changed("Archivos para el taller")
        self.v.duplicate_project()
        self.assertNotEqual(self.v.doc["id"], self.pid)
        self.assertEqual((self.v.doc["status"], self.v.doc["exports"], SM.is_locked(self.var())), ("design", [], False))
        self.assertEqual(self.v._row("left")["art"], len(SH.art_elements(self.face())))
        self.v.open_project(self.pid)
        self.assertTrue(SM.is_locked(self.var()))

    def test_ctrl_z_no_olvida_lo_guardado_para_el_taller(self):
        self.start()
        self.v._set_client("name", "Norte")
        self.v.doc["exports"].append({"variant": self.vid, "folder": "x", "faces": {}})
        self.v._changed("Archivos para el taller")
        self.v.undo()
        self.assertEqual(len(self.v.doc["exports"]), 1)

    # --- cerrar, abrir, mover, romper
    def test_cerrar_y_abrir_da_lo_mismo(self):
        self.start()
        sig = CL.art_sig(self.cfg, self.v.doc, self.var())
        self.v._approve()
        self.v.save_now()
        w = SignageView(self.cfg, ask=False, settings=self.v.qs)
        w.open_project(self.pid)
        self.assertEqual(CL.art_sig(self.cfg, w.doc, SM.active_variant(w.doc)), sig)
        self.assertTrue(SM.is_locked(SM.active_variant(w.doc)))
        w.shutdown()
        w.deleteLater()

    def test_de_otro_sitio_con_sus_laminas_y_sin_ellas(self):
        self.start()
        self.v.save_now()
        usb = os.path.join(self.dir, "usb")
        shutil.copytree(SS.STORE.project_dir(self.cfg, self.pid), usb)
        file = os.path.join(usb, os.path.basename(SS.STORE.path_of(self.cfg, self.pid)))
        self.assertTrue(self.v.open_path(file))
        self.assertNotEqual(self.v.doc["id"], self.pid)
        self.assertTrue(all(r["exists"] for r in self.v._rows))
        self.assertEqual(self.said, [])
        shutil.rmtree(os.path.join(usb, "laminas"))
        self.v.open_path(file)
        self.assertIn("sin sus láminas", self.said[-1])

    def test_foto_movida(self):
        self.start()
        a = os.path.join(self.dir, "logo.jpg")
        Image.new("RGB", (400, 300), "red").save(a)
        d = self.face()
        d["elements"].insert(0, {**SH.art_elements(d)[0], "id": "foto", "type": "image", "path": a, "name": "Logo"})
        SH.save_face(self.cfg, self.pid, self.vid, d)
        new = os.path.join(self.dir, "otra", "dentro")
        os.makedirs(new)
        os.rename(a, os.path.join(new, "logo.jpg"))
        self.v._refresh_design()
        self.assertEqual(self.v._row("left")["lost"], [a])
        self.v.show_section("review")
        c = next(c for c in self.v.review.cards if "logo.jpg" in c["title"])
        self.v.show_section("panel")
        self.v.review.go(*c["go"])                                    # el aviso lleva adonde se puede buscar
        self.assertEqual((self.v.frame.current(), self.v._cur_face()), ("design", "left"))
        self.v._approve()                                            # no se aprueba ni se enseña algo que saldría incompleto
        self.assertFalse(SM.is_locked(self.var()))
        self.assertIn("«logo.jpg»", self.said[-1])
        self.assertFalse(self.v.offer.prepare())
        pdf = self.v.export_proof(os.path.join(self.dir, "p.pdf"))
        self.assertTrue(pdf)
        self.assertIn("sin 1 que no se encuentra", self.v.saved_lbl.text())
        self.assertEqual(self.v.find_photos(os.path.join(self.dir, "otra")), 1)
        self.assertEqual(self.v._row("left")["lost"], [])
        self.v._approve()
        self.assertTrue(SM.is_locked(self.var()))

    def test_cara_danada_ninguna_pagina_se_cae_y_se_recupera(self):
        self.start()
        self.v.open_face("left")
        self.v.close_face()                                          # al entrar en GRAPHICS queda una copia
        self.break_face()
        for k in ("design", "project", "look3d", "move3d", "client", "production", "review", "measure"):
            self.v.show_section(k)
            self.pump()
            page = self.v.current_page()
            if hasattr(page, "lack_text"):
                self.assertIn("dañada", page.lack_text.text(), k)
        self.assertFalse(self.v.open_face("left"))
        self.assertFalse(self.v.sync_face("left"))
        self.assertIsNone(self.v.export_proof(os.path.join(self.dir, "p.pdf")))
        self.v._approve()
        self.assertFalse(SM.is_locked(self.var()))
        self.v.show_section("design")
        self.assertIn("Recuperar la cara dañada", self.v.b_sheet.text())
        self.assertEqual(self.v.create_sheet(), ["left"])
        self.assertGreater(self.v._row("left")["art"], 0)
        self.assertTrue([n for n in os.listdir(SH.sheet_dir(self.cfg, self.pid, self.vid)) if n.endswith(".dañado")])

    def test_cara_danada_sin_copia_empieza_vacia_y_lo_dice(self):
        self.start()
        self.break_face("rear")
        self.v.create_sheet()
        self.assertEqual(self.v._row("rear")["art"], 0)
        self.assertIn("no había ninguna copia", self.said[-1])

    def test_proyecto_danado(self):
        self.start()
        self.v.save_version("Buena")
        self.v.new_project("Otro")
        with open(SS.STORE.path_of(self.cfg, self.pid), "w") as h:
            h.write('{"mal')
        self.v._fill_projects()
        self.assertTrue(any("Furgoneta · dañado" in self.v.proj_list.item(i).text() for i in range(self.v.proj_list.count())))
        self.v.open_project(self.pid)
        self.assertEqual((self.v.doc["id"], self.v.doc["name"]), (self.pid, "Furgoneta"))
        self.assertGreater(self.v._row("left")["art"], 0)
        self.assertEqual(SS.STORE.damaged(self.cfg), [])

    # --- lo que no vale para fabricar lo dice siempre
    def test_todo_lo_que_no_es_del_taller_lo_dice(self):
        self.start()
        png = self.v.export_face_png(os.path.join(self.dir, "a.png"), "left")
        clean = SH.render_face(self.face(), self.v._project_vehicle(), "left", 2.0)
        self.assertNotEqual(clean, SH_image(png))
        svg = os.path.join(self.dir, "p.svg")
        self.v._refresh_vehicle()
        for i in range(self.v.cat_tree.topLevelItemCount()):
            top = self.v.cat_tree.topLevelItem(i)
            for j in range(top.childCount()):
                if top.child(j).data(0, 0x100) == VAN:
                    self.v.cat_tree.setCurrentItem(top.child(j))
        self.assertEqual(self.v.export_template(svg), svg)
        with open(svg, encoding="utf-8") as h:
            self.assertIn("NO APTA PARA PRODUCCIÓN", h.read())
        self.v.show_section("review")
        self.assertFalse(self.v.review.b_make.isEnabled())
        self.assertFalse(self.v.review.make(self.dir))

    def test_una_prueba_abierta_en_otro_programa_no_se_da_por_guardada(self):
        self.start()
        pdf = os.path.join(self.dir, "p.pdf")
        with open(pdf, "wb") as h:
            h.write(b"antes")
        with open(pdf, "rb"):                                        # como lo tiene abierto un lector de PDF en Windows
            got = self.v.export_proof(pdf)
        if os.name == "nt":
            self.assertIsNone(got)
            self.assertIn("abierto en otro programa", self.said[-1])
            self.assertNotIn(".parte", self.said[-1])
            with open(pdf, "rb") as h:
                self.assertEqual(h.read(), b"antes")
        self.assertFalse(os.path.exists(pdf + ".parte"))

    def test_arte_sobre_un_cristal_se_dice(self):
        self.start()
        d, v = self.face("rear"), self.v._project_vehicle()
        z = next(z for z in v["zones"] if z["face"] == "rear" and z["kind"] == "glass")
        u0, _a, _b, v1 = SH._box(v, "rear")
        us, vs = [p[0] for p in z["poly_mm"]], [p[1] for p in z["poly_mm"]]
        self.v._refresh_design()
        self.assertFalse(self.v._row("left")["hits"] and any(h["name"].startswith(("Fondo", "Franja")) for h in self.v._row("left")["hits"]))
        e = next(e for e in SH.art_elements(d) if e["type"] == "text")
        e.update(x=min(us) - u0, y=v1 - max(vs), w=max(us) - min(us), h=max(vs) - min(vs), rot=0)
        SH.save_face(self.cfg, self.pid, self.vid, d)
        self.v._refresh_design()
        self.v.pick_face("rear")
        self.assertIn("cae sobre un cristal", self.v.d_warn.text())


def SH_image(path):
    from PySide6.QtGui import QImage
    return QImage(path).convertToFormat(QImage.Format_ARGB32_Premultiplied)


if __name__ == "__main__":
    unittest.main()
