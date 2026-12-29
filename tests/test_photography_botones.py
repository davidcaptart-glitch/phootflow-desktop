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


if __name__ == "__main__":
    unittest.main()
