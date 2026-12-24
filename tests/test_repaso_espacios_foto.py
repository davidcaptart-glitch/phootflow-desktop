"""Repaso como usuario nuevo de los espacios de foto (PORTRAIT, CELEBRATION, NIGHTLIFE, SPORTS y PRODUCT): lo arreglado."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QToolButton  # noqa: E402


def session(root, n, name="sesion"):
    """Carpeta de fotos sintéticas ya analizada por Events."""
    import cv2
    folder = os.path.join(root, name)
    work = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(work)
    data = cv2.imencode(".jpg", np.full((60, 90, 3), 120, np.uint8))[1].tobytes()
    rows = {}
    for i in range(n):
        nm = f"DSC{i:05d}.jpg"
        for p in (os.path.join(folder, nm), os.path.join(work, nm + ".thumb.jpg")):
            with open(p, "wb") as f:
                f.write(data)
        rows[nm] = {"data": {"when": f"2026-11-14T{18 + i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d}", "sharp": 0.05,
                             "eyes_open": 1.0, "dhash": (i + 1) * 0x9E3779B97F4A7C15 % 2 ** 62, "faces": 1, "meta": {}}}
    with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    return folder


def button(root, text):
    return next(b for b in root.findChildren(QPushButton) if b.text().strip() == text)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.qs = QSettings(os.path.join(self.d, "s.ini"), QSettings.IniFormat)

    def keep(self, w):
        self.addCleanup(w.deleteLater)
        return w


class PortraitTest(Base):
    def view(self):
        import portrait.view as V
        v = self.keep(V.PortraitView(os.path.join(self.d, "cfg"), settings=self.qs))
        v._info = v._warn = lambda t: self.said.append(t)
        v._confirm = lambda t: True
        self.said = []
        return v

    def test_link_button(self):
        """«Enlazar una carpeta…» daba un error: el botón pasaba su «pulsado» como si fuera la carpeta."""
        v = self.view()
        v.create_project("Ana")
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=session(self.d, 3)):
            button(v, "Enlazar una carpeta…").click()
        self.assertEqual(len(v.doc["sessions"]), 1)
        self.assertEqual(self.said, [])

    def test_undo_stays_in_its_session(self):
        """Ctrl+Z no toca las fotos de la sesión que había abierta antes, y volver a la página no lo olvida."""
        import ratings as RT
        import portrait.model as RM
        v = self.view()
        a = session(self.d, 4, "a")
        v.create_project("Una")
        RM.link_session(v.doc, a)
        v._set_doc(v.doc)
        v.frame.go("selection")
        v.apply_marks(None, rating=4)
        photo = os.path.join(a, "DSC00000.jpg")
        self.assertEqual(RT.read(photo)["rating"], 4)
        v.frame.go("photos")
        v.frame.go("selection")
        self.assertTrue(v.b_undo.isEnabled())
        v.create_project("Otra")
        RM.link_session(v.doc, session(self.d, 2, "b"))
        v._refresh_stats()
        v.frame.go("selection")
        self.assertFalse(v.b_undo.isEnabled())
        v.undo()
        self.assertEqual(RT.read(photo)["rating"], 4)

    def test_buttons_without_choice(self):
        """Sin nada elegido los botones están en gris y dicen por qué; antes se pulsaban y no pasaba nada."""
        v = self.view()
        self.assertFalse(button(v, "Usar en esta sesión").isEnabled())
        v.create_project("Ana")
        for text in ("Leer expresiones", "⚑ Elegida", "Aplicar el retoque", "Leer la luz", "Revisar las fotos", "Ver carpeta"):
            b = button(v, text)
            self.assertFalse(b.isEnabled(), text)
            self.assertTrue(b.toolTip(), text)
        v.link_folder(session(self.d, 3))
        v.frame.go("selection")
        for text in ("Leer expresiones", "⚑ Elegida", "Ver carpeta"):
            self.assertTrue(button(v, text).isEnabled(), text)
        v.apply_marks(None, flag=1)
        v.frame.go("retouch")
        self.assertTrue(button(v, "Aplicar el retoque").isEnabled())

    def test_many_chosen_photos(self):
        """Volver a «Selección» con todo elegido tardaba un minuto con 2000 fotos (una miniatura y un detalle por foto)."""
        v = self.view()
        v.create_project("Ana")
        v.link_folder(session(self.d, 300))
        v.frame.go("selection")
        v.s_grid.selectAll()
        asked = []
        with mock.patch.object(v, "_sel_detail", side_effect=lambda: asked.append(1)):
            v._sel_fill()
        self.assertEqual(len(v.s_grid.selectedItems()), 300)
        self.assertLessEqual(len(asked), 2)


class CelebrationTest(Base):
    def view(self):
        import celebration.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.CelebrationView(os.path.join(self.d, "cfg")))
        self.said = []
        v._info = lambda t: self.said.append(t)
        return v

    def test_tables_say_what_is_missing(self):
        """Editar, quitar y mover en gris sin una fila elegida; en la cronología, por qué no se mueve lo que tiene hora."""
        import celebration.model as CM
        v = self.view()
        doc = CM.new_project("Boda", "boda", "2026-11-14")
        a = CM.add(doc, "moments", name="Ceremonia", start="12:00")
        CM.add(doc, "moments", name="Cena", start="21:00")
        v._set_doc(doc)
        v.frame.go("timeline")
        t = v.tables["moments"][0]
        up, down = (b for b in t.findChildren(QToolButton) if b.toolTip().startswith("Elige antes una fila que no"))
        self.assertFalse(t.b_edit.isEnabled())
        self.assertFalse(button(v, "Marcar hecho").isEnabled())
        t.t.selectRow(0)
        self.assertTrue(t.b_edit.isEnabled())
        self.assertFalse(up.isEnabled())
        self.assertTrue(down.isEnabled())
        down.click()
        self.assertEqual([m["id"] for m in v.doc["moments"]][0], a["id"])
        self.assertIn("cambia su hora", self.said[-1])

    def test_strip_of_moments(self):
        """Los momentos en la tira: elegir uno lo elige en la cronología y filtra sus fotos; la ventana no crece."""
        import celebration.model as CM
        v = self.view()
        doc = CM.new_project("Boda", "boda", "2026-11-14")
        CM.add(doc, "moments", name="Ceremonia", start="18:00")
        b = CM.add(doc, "moments", name="Banquete", start="21:00")
        CM.link_source(doc, session(self.d, 12))
        v._set_doc(doc)
        v.frame.go("photos")
        self.assertEqual(v.strip.list.count(), 2)
        v.strip.list.setCurrentRow(1)
        self.assertEqual(v.current_moment(), b["id"])
        self.assertEqual(v.photos.f_moment.currentData(), b["id"])
        self.assertTrue(v.props.b_next.text().startswith("Completar el evento"))
        v.frame.go("timeline")
        v._set_moment_status("hecho")
        self.assertEqual(v.strip.current(), b["id"])                      # sigue elegido tras cambiar
        self.assertLess(v.minimumSizeHint().width(), 1200)

    def test_photos_open_thumbs_when_seen(self):
        """La página de fotos abría 600 miniaturas de golpe (4 s) y no enseñaba más; ahora, todas y al verse."""
        import celebration.model as CM
        import portrait.thumbs as TH
        v = self.view()
        doc = CM.new_project("Boda", "boda", "2026-11-14")
        CM.link_source(doc, session(self.d, 700))
        v._set_doc(doc)
        opened = []
        real = TH.Thumbs.icon
        with mock.patch.object(TH.Thumbs, "icon", lambda s, r: (opened.append(r["key"]), real(s, r))[1]):
            v.frame.go("photos")
        self.assertEqual(v.photos.grid.count(), 700)
        self.assertLess(len(set(opened)), 100)


class PortraitTest(Base):
    def test_strip_of_shots(self):
        """La shot list en la tira: elegir, marcar y quitar es lo mismo que en su tabla; la ventana no crece."""
        import portrait.view as V
        v = self.keep(V.PortraitView(os.path.join(self.d, "cfg"), settings=self.qs))
        v.create_project("Laura", client="Laura Gil")
        for x in list(v.doc["shots"]):
            v.pick_shot(x["id"])
            v._remove_item("shots")
        self.assertEqual(v.strip.list.count(), 0)
        v.add_item("shots", title="Frontal", ratio="4:5")
        b = v.add_item("shots", title="De pie", ratio="2:3")
        v.frame.go("photos")
        v.strip.list.setCurrentRow(1)
        self.assertEqual(v.current_shot(), b["id"])
        v._toggle_item("shots")
        self.assertEqual(b["status"], "done")
        self.assertEqual(v.strip.current(), b["id"])
        self.assertTrue(v.strip_icons.items[1][2].startswith("✓"))
        self.assertLess(v.minimumSizeHint().width(), 1200)


class NightlifeTest(Base):
    def test_fits_and_says_what_is_missing(self):
        """Descarte hacía crecer la ventana hasta 1100 px de alto; los botones sin nada elegido, en gris."""
        import nightlife.model as NM
        import nightlife.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.NightlifeView(os.path.join(self.d, "cfg")))
        doc = NM.new_event("Neón", "club", "2026-11-14")
        NM.add_artist(doc, "Vera Lux", "dj", "18:00", "20:00")
        NM.link_session(doc, session(self.d, 12))
        v._set_doc(doc)
        self.assertLess(v.minimumSizeHint().height(), 620)
        quit_ = next(b for b in v.findChildren(QPushButton) if b.toolTip() == "Elige antes un artista de la tabla")
        self.assertFalse(quit_.isEnabled())
        v.t_art.selectRow(0)
        self.assertTrue(quit_.isEnabled())
        self.assertTrue(button(v, "Ver carpeta").isEnabled())          # una sola sesión: no hace falta elegirla
        button(v, "Galería y entrega").click()
        self.assertEqual(v.frame.current(), "gallery")


    def test_strip_of_the_night(self):
        """Artistas y franjas en la tira, en el orden de la noche; elegir uno elige su fila; la ventana no crece."""
        import nightlife.model as NM
        import nightlife.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.NightlifeView(os.path.join(self.d, "cfg")))
        doc = NM.new_event("Neón", "club", "2026-11-14")
        NM.add_slot(doc, "Cierre", "05:30", "06:00")
        art = NM.add_artist(doc, "Vera Lux", "dj", "01:30", "03:00")
        NM.add_slot(doc, "Apertura", "23:00", "23:30")
        v._set_doc(doc)
        v.frame.go("event")
        self.assertEqual([x[1] for x in v.strip_icons.items], ["Apertura", "Vera Lux", "Cierre"])
        v.strip.list.setCurrentRow(1)
        self.assertEqual(v.t_art.currentRow(), 0)
        self.assertEqual(v.t_sched.currentRow(), -1)
        v.t_sched.selectRow(1)                                 # al revés: desde la tabla
        self.assertEqual(v.t_art.currentRow(), -1)
        self.assertNotEqual(v.strip.current(), art["id"])
        self.assertTrue(v.props.b_next.text().startswith("Traer las fotos"))
        self.assertLess(v.minimumSizeHint().width(), 1200)


class SportsTest(Base):
    def test_panel_fits_and_buttons_say_what_is_missing(self):
        """Los nueve pasos ensanchaban el panel; «Ver sus deportistas», «Consentimiento…» y los de sesión, en gris."""
        import sports.model as SM
        import sports.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(V.SportsView(os.path.join(self.d, "cfg")))
        self.assertEqual(v.name.text(), "")                    # sin club no se llama «SPORTS STUDIO»
        v.create_club("CD Prueba", "club", ["football"])
        t = SM.add(v.doc, "teams", name="Infantil A", sport="football")
        SM.add(v.doc, "athletes", name="Marc Pons", teams=[t["id"]], number="7")
        ev = SM.add(v.doc, "events", name="Partido", date="2026-11-14", teams=[t["id"]])
        SM.link_session(v.doc, ev["id"], session(self.d, 6))
        v._changed("Añadir")
        v._refresh_all()
        self.assertLess(v.steps_row.minimumSize().width(), 300)          # los que no caben siguen debajo
        see = button(v, "Ver sus deportistas")
        self.assertFalse(see.isEnabled())
        v.tables["teams"].t.selectRow(0)
        self.assertTrue(see.isEnabled())
        self.assertFalse(button(v, "Mostrar la carpeta").isEnabled())
        v.tables["events"].t.selectRow(0)
        self.assertTrue(button(v, "Mostrar la carpeta").isEnabled())     # una sola sesión: no hace falta elegirla


class ProductTest(Base):
    def view(self):
        import product.view as V
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            return self.keep(V.ProductView(os.path.join(self.d, "cfg")))

    def test_without_project_and_steps(self):
        """Tienda sin proyecto fallaba; el panel la daba por no disponible y Recorte y Escena no llevaban a su página."""
        import product.model as PM
        v = self.view()
        v.shop.open_all()                       # sin proyecto: no falla
        nav = v.frame.nav.item(v.frame.keys().index("shop"))
        self.assertFalse(nav.flags() & Qt.ItemIsEnabled)
        doc = PM.new_project("Zapatos")
        PM.add_product(doc, "Bota Alta")
        v._set_doc(doc)
        for text, key in (("Recorte", "cutout"), ("Escena", "scene"), ("Tienda", "shop")):
            v.frame.go("panel")
            button(v, text).click()
            self.assertEqual(v.frame.current(), key)

    def test_strip_and_next_step(self):
        """Distribución aprobada: la tira manda en todas las páginas y el siguiente paso sale de lo que falta."""
        import product.model as PM
        v = self.view()
        doc = PM.new_project("Zapatos")
        a, b = PM.add_product(doc, "Bota Alta"), PM.add_product(doc, "Zapato")
        v._set_doc(doc)
        self.assertEqual(v.strip.list.count(), 2)
        self.assertEqual(v.strip.current(), a["id"])
        self.assertTrue(v.props.b_next.text().startswith("Añadir las fotos"))
        v.frame.go("shop")
        v.strip.list.setCurrentRow(1)                               # elegir en la tira
        v.pick_product(b["id"])
        self.assertEqual(v.shop.c_prod.currentData(), b["id"])
        v.frame.go("cutout")
        self.assertEqual(v.cutout.c_prod.currentData(), b["id"])
        self.assertEqual(v.pr_name.text(), "Zapato")
        v._set_product(name="Mocasín")
        self.assertEqual(v.strip.list.count(), 2)
        self.assertIn("Mocasín", v.strip.list.item(1).data(Qt.DisplayRole) or v.strip_icons.items[1][1])

    def test_strip_with_2000(self):
        """La tira sale al momento con 2.000 elementos: las miniaturas se cargan solo a la vista."""
        import time
        from PySide6.QtGui import QPixmap
        from workspaces.strip_icons import LazyIcons
        from workspaces.view_layout import ItemStrip
        st = self.keep(ItemStrip("Fotos", "#4a8cf0"))
        st.resize(196, 600)
        st.show()
        asked = []
        ic = LazyIcons(st, lambda k: asked.append(k) or QPixmap(80, 60))
        t = time.thread_time()                        # lo que gasta esto, no el reloj: con el PC cargado no vale
        ic.fill([(str(i), f"Foto {i}", "", f"f{i}") for i in range(2000)], "0")
        self.assertLess(time.thread_time() - t, 1.5)
        end = time.time() + 30
        while not asked and time.time() < end:
            QTest.qWait(20)
        self.assertTrue(asked)
        QTest.qWait(300)
        self.assertLess(len(asked), 40)

    def test_shop_needs_a_folder(self):
        """Un proyecto sin carpeta guardaba las fotos de tienda en la carpeta desde la que se abrió el programa."""
        import product.model as PM
        from PySide6.QtWidgets import QMessageBox
        v = self.view()
        doc = PM.new_project("Zapatos")
        PM.add_product(doc, "Bota Alta")
        v._set_doc(doc)
        v.frame.go("shop")
        v.shop.jobs = [{"pid": "x"}]
        with mock.patch.object(QMessageBox, "information") as said, \
                mock.patch.object(QFileDialog, "getExistingDirectory", return_value=""):
            v.shop.start_review()
            v.shop.run_all()
            v.shop.open_folder()
        self.assertEqual(said.call_count, 3)
        self.assertEqual(v.shop.currentIndex(), 0)
        self.assertIsNone(v.shop.batch)


    def test_import_stops_and_keeps_what_was_copied(self):
        """Si el disco falla a mitad, lo ya copiado se queda en la ficha y se guarda (antes quedaba a medias)."""
        import product.model as PM
        import product.profiles as PP
        from PySide6.QtWidgets import QMessageBox
        import glob
        v = self.view()
        doc = PM.new_project("Zapatos", folder=os.path.join(self.d, "Fotos"))
        p = PM.add_product(doc, "Bota Alta")
        v._set_doc(doc)
        v.frame.go("products")
        paths = sorted(glob.glob(os.path.join(session(self.d, 3), "*.jpg")))
        real = PM.import_photos

        def copy(d, pid, files):
            if files[0] == paths[2]:
                raise OSError("disco lleno")
            return real(d, pid, files)
        with mock.patch.object(PM, "import_photos", copy), mock.patch.object(QMessageBox, "warning") as said, \
                mock.patch.object(QFileDialog, "getOpenFileNames", return_value=(paths, "")):
            v.import_photos()
        self.assertIn("2 de 3", said.call_args[0][2])
        self.assertEqual([i["role"] for i in PM.product(v.doc, p["id"])["images"]], ["principal", "secundaria"])
        self.assertTrue(v.hist.dirty())
        for c in PP.all_profiles(v.cfg).values():
            self.assertFalse([x for x in c["scenes"] + c["lighting"] if x not in PP.PLAIN])


class RecoverTest(Base):
    """Cierre inesperado → «¿Recuperarlos?» → Sí → cerrar sin tocar nada: lo recuperado tiene que estar en el disco."""

    def check(self, mod, cls, store, doc, open_):
        from PySide6.QtWidgets import QMessageBox
        import importlib
        V = importlib.import_module(mod)
        cfg = os.path.join(self.d, "cfg")
        doc["name"] = "Antes"
        store.save(cfg, doc)
        path = store.path_of(cfg, doc["id"])
        os.utime(path, (1, 1))
        store.autosave(cfg, dict(doc, name="Después"))
        with mock.patch.object(V, "QSettings", lambda *a: self.qs):
            v = self.keep(getattr(V, cls)(cfg))
        for ask in ("_confirm", "_ask"):
            if hasattr(v, ask):
                setattr(v, ask, lambda *a, **k: True)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            getattr(v, open_)(doc["id"])
        self.assertEqual(v.doc["name"], "Después")
        v.shutdown()
        self.assertEqual(store.load(cfg, doc["id"])["name"], "Después")

    def test_celebration(self):
        import celebration.model as M
        from celebration.store import STORE
        self.check("celebration.view", "CelebrationView", STORE, M.new_project("x", "boda", "2026-11-14"), "open_project")

    def test_nightlife(self):
        import nightlife.model as M
        from nightlife.store import STORE
        self.check("nightlife.view", "NightlifeView", STORE, M.new_event("x", "club", "2026-11-14"), "open_event")

    def test_portrait(self):
        import portrait.model as M
        from portrait.store import STORE
        self.check("portrait.view", "PortraitView", STORE, M.new_project("x"), "open_project")

    def test_product(self):
        import product.model as M
        from product.store import STORE
        self.check("product.view", "ProductView", STORE, M.new_project("x"), "open_project")

    def test_sports(self):
        import sports.model as M
        from sports.store import STORE
        self.check("sports.view", "SportsView", STORE, M.new_club("x"), "open_club")


if __name__ == "__main__":
    unittest.main()
