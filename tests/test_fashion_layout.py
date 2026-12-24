"""Fashion con la distribución aprobada (FashionMezcla): barra de contexto con los grupos, panel de la izquierda,
3D con controles flotantes y puntos por pieza, «Patrón a escala», barra de abajo y menús del Shell."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = tempfile.mkdtemp()   # la vista no toca los proyectos de verdad

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

QSettings.setDefaultFormat(QSettings.IniFormat)   # ni el registro de Windows del usuario
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())


class TestFashionLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])
        import fashion
        import fashion_layout as FAL
        cls.FAL = FAL
        cls.cfg = tempfile.mkdtemp()
        cls.v = fashion.FashionView(cls.cfg)
        FAL.install(cls.v)
        cls.v.resize(1440, 860)
        cls.v.show()
        cls.qa.processEvents()

    def test_install_once_and_old_bar_hidden(self):
        v = self.v
        self.FAL.install(v)                     # la segunda vez no hace nada
        self.assertFalse(v.fa_old_top.isVisible())
        self.assertTrue(v.fa_ctx.isVisible())
        self.assertIn("projects", v.fa_old_menus)
        self.assertIs(v.size.parent(), v.fa_ctx)
        self.assertIs(v.mat.parent(), v.fa_ctx)
        self.assertEqual(len(v.fa_dots), self.FAL.QUICK_COLORS)

    def test_groups_switch_left_panel(self):
        v = self.v
        self.assertEqual([n for _, n in self.FAL.GROUPS],
                         ["Prenda", "Patrón", "Tela", "Estampado", "Tallas", "Producción"])
        for key, _ in self.FAL.GROUPS:
            self.FAL.select_group(v, key)
            self.qa.processEvents()
            self.assertIs(v.fa_pages.currentWidget(), v.fa_page[key])
            self.assertEqual(v.fa_left_title.text(), self.FAL.TITLES[key])
            self.assertTrue(v.fa_group_btn[key].isChecked())
        self.FAL.select_group(v, "print")
        self.assertTrue(v.fa_page["print"].isVisible())

    def test_toggle_left(self):
        v = self.v
        self.FAL.toggle_left(v, False)
        self.assertFalse(v.fa_left.isVisible())
        self.FAL.toggle_left(v)
        self.assertTrue(v.fa_left.isVisible())

    def test_view_modes(self):
        v = self.v
        v.set_view_mode("3d")
        self.assertFalse(v.fa_pat.isVisibleTo(v))
        self.assertTrue(v.fa_stage.isVisibleTo(v))
        v.set_view_mode("2d")
        self.assertTrue(v.fa_pat.isVisibleTo(v))
        self.assertFalse(v.fa_stage.isVisibleTo(v))
        v.mode_chips["split"].click()          # los chips pasan por la envoltura
        self.assertTrue(v.fa_pat.isVisibleTo(v) and v.fa_stage.isVisibleTo(v))

    def test_camera_controls(self):
        v = self.v
        y = v.viewer.cam.yaw
        self.FAL.rotate(v, 30)
        self.assertAlmostEqual((v.viewer.cam.yaw - y) % 360, 30)
        d = v.viewer.cam.dist
        self.FAL.zoom(v, 1.2)
        self.assertAlmostEqual(v.viewer.cam.dist, d / 1.2)
        self.FAL.rotate(v, -30)

    def test_piece_spots(self):
        from fashion_gl import Camera       # en HEAD vive aquí; con render3d, se reexporta
        cam = Camera()
        # dos piezas: una de frente (normales hacia +Z, donde está la cámara) y otra de espaldas
        quad = np.array([[-100, -100, 0], [100, -100, 0], [100, 100, 0], [-100, 100, 0]], float)
        mesh = {"pieces": {"front": {"name": "Delantero", "pos": quad, "nrm": np.tile([0, 0, 1.0], (4, 1))},
                           "back": {"name": "Espalda", "pos": quad, "nrm": np.tile([0, 0, -1.0], (4, 1))}},
                "bbox": (quad.min(axis=0), quad.max(axis=0))}
        cam.fit(mesh["bbox"])
        spots = self.FAL.piece_spots(mesh, cam, 800, 600)
        self.assertEqual([s[0] for s in spots], ["front"])
        _, name, x, y = spots[0]
        self.assertEqual(name, "Delantero")
        self.assertAlmostEqual(x, 400, delta=2)
        self.assertAlmostEqual(y, 300, delta=2)
        self.assertEqual(self.FAL.piece_spots(None, cam, 800, 600), [])

    def test_session_files_photos(self):
        d = tempfile.mkdtemp()
        col = os.path.join(d, "Editadas", "Entrega", "Color")
        os.makedirs(col)
        for n in ("b.jpg", "a.jpg", "nota.txt"):
            open(os.path.join(col, n), "wb").close()
        files = self.FAL.session_files(self.v, cat=None, folder=d)
        photos = [f for f in files if f["mod"] == "studio"]
        self.assertEqual([f["name"] for f in photos], ["a", "b"])
        none = self.FAL.session_files(self.v, cat=None, folder=os.path.join(d, "no"))
        self.assertFalse([f for f in none if f["mod"] == "studio"])

    def test_a_vector_drawing_is_linked(self):
        """Dice «enlazado» y lo está: dos dibujos con el mismo nombre no se pisan y avisa si cambia."""
        import fashion_design as DZ
        import vector_model as VM
        v, paths = self.v, []
        for color in ("#C8102E", "#1040C0"):
            doc = VM.new_document(200, 100, "Logo")
            n = VM.rect(20, 20, 160, 60)
            n["style"]["fill"] = color
            VM.layers(doc)[0]["children"].append(n)
            p = os.path.join(tempfile.mkdtemp(), "Logo.pfvector")
            VM.save(doc, p)
            paths.append((p, doc, n))
        import fashion_doc as FD
        v.set_doc(FD.new_project("Enlace"), new=True)                          # (new_project pregunta el nombre)
        v.add_from_catalog("tee-classic")
        before = len(v.cur()["layers"])
        v._files_dropped([paths[0][0]], "front", 10.0, 300.0)                  # soltado en el patrón
        self.assertTrue(self.FAL.place_file(v, paths[1][0]))                   # y desde la tira de la sesión
        a, b = v.cur()["layers"][before:]
        mid = lambda im: im.pixelColor(im.width() // 2, im.height() // 2)  # noqa: E731
        px = lambda L: mid(DZ.layer_image(L, 200)).name()  # noqa: E731
        self.assertEqual((px(a), px(b), a["drawing"]["format"]), ("#c8102e", "#1040c0", "svg"))
        self.assertEqual(DZ.layer_image(a, 200).pixelColor(3, 3).alpha(), 0)   # sin el fondo de la mesa
        self.assertFalse(DZ.original_changed(a))
        p, doc, n = paths[0]
        n["style"]["fill"] = "#00AA00"
        n["fx"] = [{"type": "blur", "on": True, "blur": 2.0, "opacity": 1.0}]  # ya no cabe en un SVG limpio
        VM.save(doc, p)
        os.utime(p, (a["orig_mtime"] + 5, a["orig_mtime"] + 5))
        self.assertTrue(DZ.original_changed(a))
        w = a["w"]
        DZ.update_from_original(v.cfg, a)
        self.assertEqual((px(a), a["w"], a["drawing"]["format"], DZ.original_changed(a)), ("#00aa00", w, "png", False))
        v.set_doc(FD.new_project("Sin nada"), new=True)

    def test_header_without_layer(self):
        v = self.v
        v._set_scope(None)
        self.FAL.update_header(v)
        self.assertEqual(v.fa_piece_lbl.text(), "Toda la prenda")
        self.assertFalse(v.fa_clear.isEnabled())
        self.assertFalse(v.fa_banner.isVisible())
        self.assertFalse(any(b.isEnabled() for b in v.fa_tech.values()))

    def test_first_time_shows_the_catalog_and_orders_answer(self):
        """Sin prenda: el catálogo a la vista y cada orden dice qué falta (antes callaban 23)."""
        import fashion
        import fashion_doc as FD
        from fashion_actions import handlers
        v = fashion.FashionView(tempfile.mkdtemp())
        self.addCleanup(v.deleteLater)
        self.addCleanup(v.hide)
        self.FAL.install(v)
        v.resize(1290, 640)
        v.show()
        self.qa.processEvents()
        self.assertEqual(v.fa_group, "garment")
        self.assertLessEqual(v.minimumSizeHint().width(), 1290)     # cabe en un portátil de 1366 con el carril
        h = handlers(v)

        def said(aid):
            v.fa_toast.hide()
            v.fa_toast.setText("")
            h[aid]()
            return v.fa_toast.text() if v.fa_toast.isVisible() else ""
        for aid in ("fashion.art.image", "fashion.art.text", "fashion.art.shape", "fashion.art.trim", "fashion.art.jersey",
                    "fashion.garment.variant", "fashion.garment.rename", "fashion.garment.remove", "fashion.layer.up",
                    "fashion.file.save_image"):
            self.FAL.select_group(v, "print")
            self.assertEqual(said(aid), fashion.NEED_GARMENT, aid)
        self.assertEqual(v.fa_group, "garment")                     # y enseña dónde se elige
        FD.add_garment(v.doc, v.cat["tee-classic"])
        self.assertEqual(said("fashion.layer.up"), fashion.NEED_ART)
        v.add_vector("shape")
        self.assertIn("no viene de ningún archivo", said("fashion.layer.update"))   # antes, KeyError
        self.assertIn("simétrica", said("fashion.layer.to_twin"))
        self.assertIn("encima", said("fashion.layer.up"))
        v.fa_toast.hide()
        v.save_now()
        self.assertFalse(v.fa_toast.isVisible())                    # el guardado automático no molesta

    def test_pattern_labels_do_not_overlap_and_refit(self):
        import fashion_canvas as FC
        import fashion_doc as FD
        doc = FD.new_project("Rótulos")
        d = self.v.cat["tee-classic"]
        FD.add_garment(doc, d)
        c = FC.PatternCanvas()
        self.addCleanup(c.deleteLater)
        c.resize(330, 360)
        c.set_garment(FD.garment_pieces(FD.garment(doc), d), {}, [], refit=True)
        boxes = {k: c.to_screen(k, L["outline"]) for k, L in c.lay.items()}
        a, b = boxes["sleeve_l"], boxes["sleeve_r"]
        left, right = sorted((a, b), key=lambda x: x[:, 0].min())
        pid = "sleeve_l" if left is a else "sleeve_r"
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPolygonF, QResizeEvent
        rect = QPolygonF([QPointF(*p) for p in left]).boundingRect()
        self.assertLess(left[:, 0].min() + c.label_room(pid, rect), right[:, 0].min())
        z = c.zoom
        c.resize(260, 360)
        c.resizeEvent(QResizeEvent(c.size(), c.size()))
        self.assertLess(c.zoom, z)                                  # al estrecharse sigue entero

    def test_saved_is_told_and_ctrl_s_answers(self):
        import fashion
        import fashion_doc as FD
        v = fashion.FashionView(tempfile.mkdtemp())
        self.addCleanup(v.deleteLater)
        self.addCleanup(v.hide)
        self.FAL.install(v)
        v.resize(1290, 640)
        v.show()
        v.set_doc(FD.new_project("Prueba"))
        FD.add_garment(v.doc, v.cat["tee-classic"])
        v.commit("Añadir", what="none")
        self.assertIn("sin guardar", v.fa_saved.text())
        v.save_now()
        self.assertRegex(v.fa_saved.text(), r"^Guardado · \d\d:\d\d$")
        self.assertLessEqual(v.minimumSizeHint().width(), 1290)
        keys = [k for k in v.findChildren(fashion.QShortcut) if k.key().toString() == "Ctrl+S"]
        self.assertEqual(len(keys), 1)
        FD.add_garment(v.doc, v.cat["tee-classic"])
        for answer, said in ((("", False), "Proyecto guardado"), (("Lista", True), "«Lista» guardada")):
            with mock.patch.object(fashion.QInputDialog, "getText", return_value=answer):
                keys[0].activated.emit()
            self.assertIn(said, v.fa_toast.text())
            self.assertTrue(v.fa_toast.isVisible())
        self.assertEqual(len(FD.load(v.cfg, v.doc["id"])[0]["garments"]), 2)      # cancelar el nombre no pierde nada
        with mock.patch.object(fashion.FD, "save", side_effect=OSError("disco lleno")):
            v.save_now()
        self.assertEqual(v.fa_saved.text(), "No se pudo guardar")

    def test_shell_menus(self):
        v = self.v
        m = QMenu()
        acts = self.FAL.fill_photo_menu(v, m)
        texts = [a.text() for a in acts]
        for t in ("Proyecto", "Guardar imagen…", "Enviar a DTF…", "Ficha técnica…", "Añadir a la pieza"):
            self.assertIn(t, texts)
        ids = [a.data() for a in acts]
        self.assertIn("fashion.file.export_glb", ids)
        self.assertIn("fashion.file.turntable", ids)
        # del registro común: su id y sus teclas en la columna de atajos, sin atajo propio (los pone la ventana)
        undo = next(a for a in acts if a.data() == "fashion.edit.undo")
        self.assertEqual(undo.text(), "Deshacer\tCtrl+Z")
        self.assertTrue(undo.shortcut().isEmpty())
        redo = next(a for a in acts if a.data() == "fashion.edit.redo")
        self.assertEqual(redo.text(), "Rehacer\tCtrl+Y · Ctrl+Mayús+Z")
        called = []
        orig = v.add_text
        v.add_text = lambda: called.append("text")
        try:
            m2 = QMenu()
            acts2 = self.FAL.fill_photo_menu(v, m2)
            add = next(a for a in acts2 if a.text() == "Añadir a la pieza").menu()
            next(a for a in add.actions() if a.data() == "fashion.art.text").trigger()
        finally:
            v.add_text = orig
        self.assertEqual(called, ["text"])
        w = QMenu()
        texts = [a.text() for a in self.FAL.fill_window_menu(v, w)]
        self.assertIn("Patrón a escala", texts)
        self.assertIn("Estampado", texts)
        # el menú Foto borra lo que añade: los menús de la vista siguen vivos
        for a in list(m.actions()):
            m.removeAction(a)
            if a.menu() is not None:
                a.menu().deleteLater()
        self.qa.processEvents()
        self.assertTrue(v.fa_old_menus["projects"].actions())

    def test_collections_in_the_work_area(self):
        """Colecciones (maqueta «A, tabla») sustituye a la prenda en la zona de trabajo, con su pestaña; el clic en
        la del proyecto, el × y salir de Fashion vuelven a la prenda."""
        import fashion_collection_ui as FCU
        import shell_bars as SB
        import shell_wiring as SW
        v = self.v

        class Shell:
            def __init__(s):
                s.tabs = SB.SessionTabs()
                s.switched = []

            def switch(s, key):
                s.switched.append(key)
                v.show()
                return True

        sh = Shell()
        sh.tabs.show_module("fashion", "Club")
        old = v.fa_shell
        v.fa_shell = sh
        self.FAL._install_tabs(v, sh)
        try:
            self.assertFalse(self.FAL.collections_shown(v))
            w = QMenu()
            a = next(x for x in self.FAL.fill_window_menu(v, w) if x.data() == "fashion.window.collections")
            self.assertFalse(a.isChecked())
            a.trigger()                                   # Ventana › Colecciones (la acción de Graphics)
            self.qa.processEvents()
            page = FCU.page(v)
            self.assertTrue(self.FAL.collections_shown(v))
            self.assertIs(v.fa_work.currentWidget(), page)
            self.assertIn(self.FAL.COLL_TAB, sh.tabs.tabs)
            self.assertEqual(sh.tabs.current, self.FAL.COLL_TAB)
            SW._tab_activated(sh, "fashion")              # clic en la pestaña del proyecto
            self.assertFalse(self.FAL.collections_shown(v))
            self.assertEqual(sh.tabs.current, "fashion")
            SW._tab_activated(sh, self.FAL.COLL_TAB)      # y otra vez en la de Colecciones
            self.assertTrue(self.FAL.collections_shown(v))
            self.assertEqual(sh.switched, ["fashion", "fashion"])
            sh.tabs.tabs[self.FAL.COLL_TAB].close.click()  # × = la prenda, sin pestaña
            self.assertFalse(self.FAL.collections_shown(v))
            self.assertNotIn(self.FAL.COLL_TAB, sh.tabs.tabs)
            FCU.show(v, True)
            v.hide()                                      # salir de Fashion: vuelve a la prenda
            self.assertFalse(self.FAL.collections_shown(v))
        finally:
            v.fa_shell = old
            v.show()
            self.FAL.show_collections(v, False)
            self.qa.processEvents()


if __name__ == "__main__":
    unittest.main()
