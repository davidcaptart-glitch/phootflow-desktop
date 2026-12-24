"""SPORTS: pantallas de caras (D-324) con caras sintéticas (vectores inventados), nunca reales."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import engine as E  # noqa: E402
import sports.faces as SF  # noqa: E402
import sports.groups as SG  # noqa: E402
import sports.model as SM  # noqa: E402
from sports.store import STORE  # noqa: E402
from tests.test_sports_faces import person  # noqa: E402
from tests.test_sports_groups import Agrupar  # noqa: E402

APP = QApplication.instance() or QApplication([])
SHOT = os.environ.get("PF_SHOT", "")
if SHOT:
    import theme
    APP.setStyleSheet(theme.QSS)


class Pantallas(Agrupar):
    def setUp(self):
        super().setUp()
        import sports.view as V
        STORE.save(self.cfg, self.doc)
        self.v = V.SportsView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        self.msgs = []
        self.v._info, self.v._ask = self.msgs.append, (lambda t: True)
        self.v.open_club(self.doc["id"])
        self.doc = self.v.doc
        self.ana = SM.item(self.doc, "athletes", self.ana["id"])
        self.leo = SM.item(self.doc, "athletes", self.leo["id"])
        self.ev = SM.item(self.doc, "events", self.ev["id"])
        self.real = SF.describe
        SF.describe = self.describer
        self.v.resize(1500, 900)

    def tearDown(self):
        SF.describe = self.real
        self.v.deleteLater()
        super().tearDown()

    def shot(self, name, w=None):
        if SHOT:
            (w or self.v).grab().save(os.path.join(SHOT, name))

    def test_apagado_no_calcula_ninguna_cara(self):
        E.enable_faces(False)
        self.v.open_groups()
        gp = self.v.groups
        self.assertFalse(gp.b_build.isEnabled())
        gp.build(wait=True)
        self.assertEqual(self.n, 0)                                # ni una cara mirada
        self.assertIsNone(gp.g)
        self.assertFalse(os.path.exists(SG.temp_path(self.cfg, self.doc["id"], self.ev["id"])))

    def test_agrupar_nombrar_y_terminar(self):
        v = self.v
        SF.store_vectors(self.cfg, self.doc, self.ana["id"], [person(1)])
        SM.set_no_faces(self.doc, self.leo["id"], True)
        v.open_groups()
        self.assertEqual(v.frame.current(), "groups")
        gp = v.groups
        gp.build(wait=True)
        self.assertEqual(len(gp.groups()), 2)
        self.assertEqual(len(gp.props), 1)                         # «¿Es Ana?», solo propuesta
        self.shot("caras_1_agrupar.png")
        pid = next(p for p in gp.groups() if p not in gp.props)
        v.open_group(pid)
        self.assertEqual(v.frame.current(), "group")
        self.shot("caras_2_grupo.png")
        gp.name(next(iter(gp.props)), self.ana["id"])              # «Sí, es Ana»
        v.group.list.setCurrentRow(next(i for i in range(v.group.list.count())
                                        if v.group.list.item(i).data(0x0100) == self.leo["id"]))
        self.assertIn("No reconocer", v.group.info_title.text())
        v.group.confirm()
        self.assertEqual(SF.ref_count(self.cfg, self.doc, self.leo["id"]), 0)   # «No reconocer»: ninguna cara
        self.assertEqual(len(gp.named), 2)
        gp.finish()
        self.assertFalse(os.path.exists(SG.temp_path(self.cfg, self.doc["id"], self.ev["id"])))

    def test_reabrir_tras_cerrar_a_medias_borra(self):
        self.v.open_groups()
        self.v.groups.build(wait=True)
        path = SG.temp_path(self.cfg, self.doc["id"], self.ev["id"])
        self.assertTrue(os.path.exists(path))
        import sports.view as V
        V.SportsView(self.cfg).deleteLater()                       # «al volver a abrir»
        self.assertFalse(os.path.exists(path))

    def test_viene_encendido_y_sin_ventana_que_aceptar(self):
        import people
        import sports.faces_ui as FUI
        from PySide6.QtWidgets import QLabel
        v, d = self.v, self.doc
        self.assertFalse(hasattr(FUI, "NoticeDialog"))
        self.assertTrue(v.c_faces.isChecked())
        v.show_section("privacy")
        for page in (v.permits.window(), v.groups):                 # la línea, en Privacidad y al agrupar
            self.assertIn(people.NOTICE, [x.text() for x in page.findChildren(QLabel)])
        v.c_faces.setChecked(False)
        self.assertFalse(d["privacy"]["face_recognition"])
        v.c_faces.setChecked(True)                                  # se enciende sin preguntar
        self.assertTrue(d["privacy"]["face_recognition"])
        self.assertEqual(self.msgs, [])

    def test_no_reconocer(self):
        v, d = self.v, self.doc
        SF.store_vectors(self.cfg, d, self.leo["id"], [person(2)])
        v.show_section("privacy")
        v._refresh_privacy()
        self.assertIn("No reconocer  0", v.permits.chips["off"].text())
        self.assertTrue(v.toggle_no_faces(self.leo))
        self.assertEqual(SF.ref_count(self.cfg, d, self.leo["id"]), 0)
        self.assertIn("No reconocer  1", v.permits.chips["off"].text())
        v.undo()
        self.assertFalse(SM.can_recognize(v.doc, SM.item(v.doc, "athletes", self.leo["id"]))[0])
        self.assertTrue(v.toggle_no_faces(self.leo))                # «Volver a reconocer»
        self.assertTrue(SM.can_recognize(v.doc, self.leo)[0])

    def test_texto_del_club(self):
        import sports.faces_ui as FUI
        v, d = self.v, self.doc
        SM.grant_faces(d, self.ana["id"], "Ana", "2026-12-01")
        dlg = FUI.TextDialog(v, d)
        self.assertIn(SM.FACE_NOTE, dlg.state.text())
        self.assertFalse(dlg.b_save.isEnabled())
        dlg.edit.setPlainText("• Lo que dice nuestro club.\n\nOtra línea.")
        self.assertIn("1 permiso", dlg.why.text())
        self.shot("caras_6_texto.png", dlg)
        v.set_face_text(dlg.value())
        t = SM.face_text(d)
        self.assertEqual((t["version"], t["terms"], t["own"]),
                         ("club-1", ["Lo que dice nuestro club.", "Otra línea."], True))
        self.assertIn("otro texto", SM.face_auth_ok(d, self.ana)[1])
        self.assertIn(SM.FACE_TERMS[0], FUI.signed_text(d, self.ana))   # lo que firmó de verdad, no lo de ahora

    def test_permiso_referencias_y_privacidad(self):
        import sports.faces_ui as FUI
        v = self.v
        dlg = FUI.PermitDialog(v, self.doc, self.leo)
        self.assertFalse(dlg.b_save.isEnabled())                   # menor sin quién firma: no guarda
        self.assertIn("firma su tutor", dlg.problems.text())
        dlg.e_by.setText("Marta Prieto")
        self.assertIn("papel", dlg.problems.text())
        dlg.c_paper.setChecked(True)
        self.assertTrue(dlg.b_save.isEnabled())
        dlg.resize(560, 640)
        self.shot("caras_4_permiso.png", dlg)
        dlg.save()
        self.assertTrue(SM.face_auth_ok(self.doc, self.leo)[0])
        self.assertIn("su madre", FUI.signed_text(self.doc, self.leo))
        self.assertIn("no guarda copia escaneada", FUI.signed_text(self.doc, self.leo))
        refs = FUI.RefsDialog(v, self.ana)
        r = refs.add_photos([os.path.join(self.dir, "x.jpg")],
                            describer=lambda img: [SF.Face((0, 0, 100, 100), 100, 200, person(1))])
        self.assertTrue(r[0].ok or "foto" in r[0].why)
        self.shot("caras_3_referencias.png", refs)
        v.show_section("privacy")
        v._refresh_privacy()
        self.assertIn("2", v.permits.title.text())
        self.shot("caras_5_privacidad.png")
        self.assertTrue(v.permit(self.leo, ask=False))             # «Retirar…»
        self.assertFalse(SM.face_auth_ok(self.doc, self.leo)[0])
        self.assertFalse(SM.can_recognize(self.doc, self.leo)[0])
        p = FUI.print_form(None, self.doc, [self.leo], os.path.join(self.dir, "firmar.pdf"))
        with open(p, "rb") as fh:
            self.assertTrue(fh.read(4) == b"%PDF")
        self.assertFalse(SM.item(self.v.doc, "athletes", self.leo["id"])["face_auth"]["granted"]
                         and not self.leo["face_auth"]["revoked"])


if __name__ == "__main__":
    unittest.main()
