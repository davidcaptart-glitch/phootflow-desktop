"""Ventanas de los espacios de Photography que el recorrido de botones no alcanza: se pulsa el botón de verdad, cancelando y
aceptando, y se deshace. Todo inventado; ningún archivo real ni red."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QAbstractButton, QApplication, QInputDialog

app = QApplication.instance() or QApplication([])


def button(where, text: str) -> QAbstractButton:
    found = [b for b in where.findChildren(QAbstractButton) if b.text().strip() == text and b.isVisibleTo(where)]
    assert found, f"no está «{text}»"
    return found[0]


class Botones(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.qs = QSettings(os.path.join(self.dir, "t.ini"), QSettings.IniFormat)

    def test_retrato_quitar_fotos_de_la_sesion(self):
        import portrait.model as RM
        import portrait.view as V
        folder = os.path.join(self.dir, "Fotos")
        os.makedirs(folder)
        v = V.PortraitView(self.cfg, None, self.qs)
        self.addCleanup(v.close)
        d = RM.new_project("Sesión de prueba")
        RM.link_session(d, folder)
        v._set_doc(d)
        v.show()
        v.show_section("photos")
        v.t_sess.selectRow(0)
        b, asked = button(v, "Quitar de la sesión"), []
        v._confirm = lambda t: asked.append(t) or False
        b.click()
        self.assertEqual((len(asked), len(v.doc["sessions"])), (1, 1), "decir que no, no quita nada")
        v._confirm = lambda t: True
        b.click()
        self.assertEqual(v.doc["sessions"], [])
        self.assertTrue(os.path.isdir(folder))
        v.undo()
        self.assertEqual(len(v.doc["sessions"]), 1)

    def test_noche_anadir_a_alguien(self):
        import nightlife.model as NM
        import nightlife.view as V
        v = V.NightlifeView(self.cfg, None)
        self.addCleanup(v.close)
        v._set_doc(NM.new_event("Noche de prueba"))
        v.show()
        v.show_section("delivery")
        n = len(v.doc["recipients"])
        v._ask_text = lambda *_a: ""
        button(v, "Añadir a alguien").click()
        self.assertEqual(len(v.doc["recipients"]), n, "cancelar no añade a nadie")
        v._ask_text = lambda *_a: "Sala Aurora"
        button(v, "Añadir a alguien").click()
        self.assertEqual(v.doc["recipients"][-1]["name"], "Sala Aurora")
        v.undo()
        self.assertEqual(len(v.doc["recipients"]), n)

    def test_inmobiliaria_etiqueta_energetica(self):
        import realestate.marketing as MK
        import realestate.model as RM
        import realestate.store as RS
        from realestate.view import RealEstateView
        v = RealEstateView(self.cfg, None)
        self.addCleanup(v.close)
        v.qs = self.qs
        d = RM.new_property("Piso de prueba")
        RS.STORE.save(self.cfg, d)
        v._set_doc(d)
        v.show()
        v.show_section("marketing")
        pg = v.extra["marketing"]
        self.addCleanup(pg.wait)
        with mock.patch.object(QInputDialog, "getItem", lambda *_a, **_k: ("E", False)):
            button(pg.energy_card, "Añadirla").click()
        self.assertTrue(MK.missing_energy(v.doc), "cancelar no pone nada")
        with mock.patch.object(QInputDialog, "getItem", lambda *_a, **_k: ("E", True)), \
                mock.patch.object(QInputDialog, "getText", lambda *_a, **_k: ("Certificado", True)):
            button(pg.energy_card, "Añadirla").click()
        self.assertFalse(MK.missing_energy(v.doc))
        v.undo()
        self.assertTrue(MK.missing_energy(v.doc))

    def test_deporte_no_reconocer(self):
        import sports.model as SM
        import sports.view as V
        v = V.SportsView(self.cfg, None)
        self.addCleanup(v.close)
        d = SM.new_club("Club de prueba")
        a = SM.add(d, "athletes", name="Deportista Uno")
        v._set_doc(d)
        v.show()
        v.show_section("privacy")
        v._refresh_privacy()
        asked = []
        v._ask = lambda t: asked.append(t) or False
        v.permits.t.cellWidget(0, 4).click()
        self.assertEqual((len(asked), v.doc["privacy"]["no_faces"]), (1, []), "decir que no lo deja igual")
        v._ask = lambda t: True
        v.permits.t.cellWidget(0, 4).click()
        self.assertEqual(v.doc["privacy"]["no_faces"], [a["id"]])
        self.assertEqual(v.permits.t.cellWidget(0, 4).text().strip(), "Volver a reconocer")
        v.permits.t.cellWidget(0, 4).click()
        self.assertEqual(v.doc["privacy"]["no_faces"], [])

    def test_retrato_subir_y_bajar(self):
        import portrait.model as RM
        import portrait.view as V
        v = V.PortraitView(self.cfg, None, self.qs)
        self.addCleanup(v.close)
        d = RM.new_project("Sesión de prueba")
        d["shots"] = []
        for n in ("Uno", "Dos"):
            RM.add(d, "shots", title=n)
        v._set_doc(d)
        v.show()
        v.show_section("plan")
        t = v.tables["shots"]
        names = lambda: [x["title"] for x in v.doc["shots"]]             # noqa: E731
        up, down = button(v, "Subir"), button(v, "Bajar")
        t.setCurrentCell(0, 0)
        self.assertEqual((up.isEnabled(), down.isEnabled()), (False, True))
        down.click()
        self.assertEqual(names(), ["Dos", "Uno"])
        self.assertEqual((up.isEnabled(), down.isEnabled()), (True, False), "ya es la última")
        up.click()
        self.assertEqual(names(), ["Uno", "Dos"])

    def test_deporte_doble_clic_abre_la_foto(self):
        from types import SimpleNamespace

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        import sports.finder as F
        import sports.finder_ui as FU
        path = os.path.join(self.dir, "DSC1.jpg")
        open(path, "wb").close()
        opened, said = [], []
        host = SimpleNamespace(open_from_flow=lambda env, p: opened.append((env, p)))
        me = SimpleNamespace(view=SimpleNamespace(host=host, _info=said.append))
        hit = F.Hit({"id": "e", "teams": []}, {"id": "s", "folder": self.dir, "out": "", "label": "S"}, "DSC1.jpg", [{"state": "confirmed", "score": 1.0, "source": "manual"}])
        t = FU.Tile(hit, False, "DSC1")
        t.opened.connect(lambda h: FU.FinderPage.open_photo(me, h))
        QTest.mouseDClick(t, Qt.LeftButton)
        self.assertEqual(opened, [("studio", path)])
        os.remove(path)
        QTest.mouseDClick(t, Qt.LeftButton)
        self.assertEqual((len(opened), len(said)), (1, 1))

    def test_inmobiliaria_deshacer_mientras_cargan_las_miniaturas(self):
        import realestate.model as RM
        import realestate.store as RS
        from realestate.view import RealEstateView
        v = RealEstateView(self.cfg, None)
        self.addCleanup(v.close)
        v.qs = self.qs
        d = RM.new_property("Piso de prueba")
        RS.STORE.save(self.cfg, d)
        v._set_doc(d)
        photo = os.path.join(self.dir, "DSC1.jpg")
        open(photo, "wb").close()
        x = RM.add_file(v.doc, photo)
        from PySide6.QtWidgets import QListWidgetItem
        old = [(QListWidgetItem("x"), dict(x))]
        v.doc["assets"].pop(x["asset"])
        v._lazy_icons(old)                                      # antes: KeyError
        for _ in range(20):
            app.processEvents()

    def test_pincel_y_guias_con_el_raton(self):
        """Solo actúan con su herramienta puesta: el pincel de «Recorte» y las líneas de «Guiada»."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QImage
        from PySide6.QtTest import QTest

        from product.cutout_ui import CutoutCanvas
        from realestate.view import ImagePane
        img = QImage(400, 300, QImage.Format_RGB32)
        img.fill(Qt.gray)

        def drag(w):
            a, b = QPoint(w.width() // 2, w.height() // 3), QPoint(w.width() // 2 + 4, w.height() * 2 // 3)
            QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, a)
            QTest.mouseMove(w, (a + b) / 2)
            QTest.mouseMove(w, b)
            QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, b)
        c, strokes = CutoutCanvas(), []
        c.img = c.orig = img
        c.stroked.connect(strokes.append)
        c.resize(500, 400)
        c.show()
        drag(c)
        self.assertEqual(strokes, [], "sin pincel no pinta")
        c.mode = "add"
        drag(c)
        self.assertEqual((len(strokes), strokes[0]["op"]), (1, "add"))
        self.assertTrue(all(0 <= x <= 1 and 0 <= y <= 1 for x, y, *_r in strokes[0]["pts"]))
        g = ImagePane()
        g.set_image(img)
        g.resize(500, 400)
        g.show()
        drag(g)
        self.assertEqual(g.guides, [])
        g.guide_mode = True
        drag(g)
        self.assertEqual([x["axis"] for x in g.guides], ["v"])
        QTest.mouseClick(g, Qt.RightButton)
        self.assertEqual(g.guides, [], "clic derecho quita la última")


if __name__ == "__main__":
    unittest.main()
