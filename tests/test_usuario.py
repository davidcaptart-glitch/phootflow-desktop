"""El usuario a la vista (D-448): lo que se lee (usuario) y el botón con su menú en la ventana real (usuario_ui)."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import license as LIC  # noqa: E402
import usuario as U  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import sync as SY  # noqa: E402

NOW = time.mktime((2026, 12, 26, 12, 0, 0, 0, 0, -1))


def lic(ok=True, codigo="activa", hasta=NOW + 7 * 86400, uso=None):
    return LIC.Estado(ok, codigo, "mensaje", hasta=hasta, uso=uso)


def account(done=0, pending=0, last=None, provider="gdrive", kind="cloud", label="Google Drive"):
    return {"id": provider, "label": label, "provider": provider, "kind": kind, "done": done, "pending": pending,
            "failed": 0, "last": last}


def state(*acc, failed=()):
    return {"accounts": list(acc), "pending": sum(a["pending"] for a in acc), "failed": list(failed)}


class Read(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)

    def test_licence(self):
        r = U.licence_row(lic(), NOW)
        self.assertEqual((r.dot, r.title, r.sub), (U.OK, "Licencia activa", "Sin conexión funciona hasta el 2 de enero "
                                                   "de 2027"))
        self.assertEqual(U.licence_row(lic(uso={"gratuita": True})).title, "Versión gratuita")
        self.assertEqual(U.licence_row(lic(False, "sin_licencia")).dot, U.WARN)
        self.assertEqual(U.licence_row(lic(False, "vencida")).title, "Revisa tu licencia")

    def test_copies(self):
        self.assertIsNone(U.copies_row(state()))
        r = U.copies_row(state(account(3, last=NOW - 240)), now=NOW)
        self.assertEqual((r.dot, r.title, r.sub, r.link), (U.OK, "Todo copiado", "Última copia, hace 4 minutos", ""))
        r = U.copies_row(state(account(3, 1)), now=NOW)
        self.assertEqual((r.dot, r.title, r.link), (U.WARN, "Falta 1 archivo", "Ver ›"))
        self.assertEqual(U.copies_row(state(account(3, 5)), offline=True).dot, U.OFF)
        self.assertEqual(U.copies_row(state(account(3, 5)), offline=True).sub, "Se copiarán al volver la conexión")
        r = U.copies_row(state(account(3, 2), failed=[{}, {}]))
        self.assertEqual(r.title, "No se han podido copiar 2 archivos")
        self.assertEqual(U.copies_row(state(account())).title, "Aún no hay copias")
        self.assertEqual(U.copies_row(state(account()), mirror=NS(ok=False, stopped="full", message="Tu nube está "
                                                                   "llena")).sub, "Tu nube está llena")

    def test_nothing_connected_reads_nothing_and_creates_nothing(self):
        s = U.snapshot(self.cfg, " ana luz ", licence=lic(), now=NOW)
        self.assertEqual((s.name, s.initial, s.sub, s.account), ("ana luz", "AL", "Usuario de este equipo", U.NO_SERVER))
        self.assertEqual([r.kind for r in s.rows], ["licence", "cloud"])
        self.assertEqual((s.rows[1].title, s.rows[1].link, s.dot), ("Sin nube", "Conectar ›", U.OFF))
        self.assertEqual(os.listdir(self.cfg), [])

    def test_a_cloud_that_lost_its_permission_warns(self):
        cfg = SC.load(self.cfg)
        cfg["accounts"] = [{"id": "gdrive", "provider": "gdrive", "label": "Google Drive", "root": "root", "extra": {}}]
        SC.save(self.cfg, cfg)
        s = U.snapshot(self.cfg, licence=lic())
        self.assertEqual((s.rows[1].title, s.dot, s.initial), ("Google Drive sin conectar", U.WARN, ""))
        with mock.patch.object(U, "_drive_connected", lambda c: True):
            self.assertEqual(U.snapshot(self.cfg, licence=lic()).rows[1].dot, U.OK)

    def test_missing_and_signature(self):
        self.assertEqual(U.missing(self.cfg), [])
        a = U.signature(self.cfg)
        q = SY.SyncQueue(self.cfg)
        f = os.path.join(self.cfg, "boda.jpg")
        with open(f, "wb") as h:
            h.write(b"x" * 10)
        q.enqueue("upload", [{"file_id": "1", "local_path": f, "remote_path": "PhootFlow/boda.jpg", "size": 10}],
                  "gdrive")
        q.close()
        self.assertEqual([(os.path.basename(p), w) for p, w in U.missing(self.cfg)], [("boda.jpg", "En espera")])
        self.assertNotEqual(U.signature(self.cfg), a)

    def test_no_engine_no_change_of_user(self):
        self.assertIsNone(U.people(self.cfg)) if not os.path.exists(os.path.join("storage", "people.py")) else None


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import usuario_ui as UU
        cls.UU = UU
        cls.cfg = tempfile.mkdtemp()
        cls.threads = []
        cls.next = U.Snapshot("Ana Luz", "Usuario de este equipo", U.OK,
                              [U.Row("licence", U.OK, "Licencia activa", "Sin conexión funciona hasta el 2 de enero"),
                               U.Row("cloud", U.OK, "Google Drive", "Conectado"),
                               U.Row("copies", U.WARN, "Faltan 3 archivos", "Se copian solos, sin parar tu trabajo",
                                     "Ver ›")])

        def read(cfg, name="", offline=False, account=None):
            cls.threads.append(threading.current_thread())
            return cls.next
        cls.ps = [mock.patch.object(A, "CFG_DIR", cls.cfg), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None),
                  mock.patch.object(A.Shell, "remember_start", False), mock.patch.object(U, "snapshot", read)]
        for p in cls.ps:
            p.start()
        A.make_app()
        cls.sh = A.Shell()
        cls.sh.resize(1366, 768)
        cls.sh.show()
        cls.u = cls.sh.user
        end = time.monotonic() + 10
        while cls.u.snap is not cls.next and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(.01)

    @classmethod
    def tearDownClass(cls):
        cls.u.stop()
        cls.sh.close()
        for p in cls.ps:
            p.stop()
        shutil.rmtree(cls.cfg, True)

    def pump(self, n=5):
        for _ in range(n):
            QApplication.processEvents()

    def test_button_is_last_read_off_the_window_thread(self):
        b = self.u.button
        self.assertEqual((b.width(), b.height()), (26, 26))
        self.assertGreaterEqual(b.geometry().left(), self.sh.menus.input.geometry().right())
        self.assertIs(self.u.snap, self.next)
        self.assertTrue(self.threads)
        self.assertNotIn(threading.main_thread(), self.threads)
        self.assertIn("Faltan 3 archivos", b.toolTip())

    def test_narrow_window_no_wider_than_before(self):
        sh, m = self.sh, self.sh.menus
        sh.resize(1920, 900)
        self.pump()
        self.assertTrue(sh.ws_label.isVisible())
        wide = m.layout().minimumSize().width()
        before = wide - 26 - m.layout().spacing()                   # sin el botón
        for text in ("  Ninguno", "  REAL ESTATE STUDIO"):
            old = sh.ws_btn.text()
            sh.ws_btn.setText(text)
            sh.resize(600, 700)
            self.pump(20)
            self.assertFalse(sh.ws_label.isVisible())
            if text == "  Ninguno":
                self.assertLessEqual(m.layout().minimumSize().width(), before)
            b = self.u.button
            self.assertLessEqual(b.mapTo(sh, b.rect().topRight()).x(), sh.width())   # entero dentro de la ventana
            mb = m.menubar
            self.assertLessEqual(mb.actionGeometry(mb.actions()[-1]).right(), mb.width())   # ningún menú tapado
            sh.ws_btn.setText(old)
        sh.resize(1366, 768)
        self.pump(20)
        self.assertTrue(sh.ws_label.isVisible())

    def test_menu_every_entry_does_something(self):
        import settings_link as SL
        u = self.u
        u.closed_at = 0
        QTest.mouseClick(u.button, Qt.LeftButton)
        self.pump()
        self.assertTrue(u.menu.isVisible())
        self.assertEqual(list(u.menu.items), ["picture", "licence", "cloud", "copies", "licence_open", "storage", "other_pc", "settings"])
        for b in u.menu.items.values():
            self.assertGreaterEqual(b.height(), b.sizeHint().height() - 1)
        u.menu.close()
        opened, shown = [], []
        with mock.patch.object(SL, "open_settings", lambda *a: opened.append(a)), \
                mock.patch.object(LIC, "show_status", lambda *a: shown.append(1)):
            for k in ("licence", "cloud", "licence_open", "storage", "other_pc", "settings"):
                u.open_menu()
                u.menu.items[k].click()
                self.assertFalse(u.menu.isVisible())
        self.assertEqual((opened, len(shown)), ([("storage",), ("storage",), ("storage", "other_pc"), ()], 2))
        u.open_menu()
        u.menu.items["copies"].click()
        end = time.monotonic() + 5
        while u.dialog is None and time.monotonic() < end:
            self.pump()
        self.assertTrue(u.dialog.isVisible())
        u.dialog.close()

    def test_keyboard_and_second_click(self):
        u = self.u
        u.closed_at = 0
        u.open_menu()
        QTest.keyClick(u.menu, Qt.Key_Down)
        self.assertTrue(u.menu.items["picture"].hasFocus() or not QApplication.focusWidget())
        QTest.keyClick(u.menu, Qt.Key_Escape)
        self.pump()
        self.assertFalse(u.menu.isVisible())
        u.closed_at = time.monotonic()
        u.toggle()                                                    # el clic que lo cierra no lo vuelve a abrir
        self.assertFalse(u.menu.isVisible())

    def test_no_name(self):
        u, old = self.u, self.u.snap
        u.show_snapshot(U.Snapshot("", "Usuario de este equipo", U.OFF, old.rows[:2]))
        self.assertEqual(u.entries()[0], ("name", "Pon tu nombre…"))
        self.assertFalse(u.button.grab().isNull())
        u.show_snapshot(old)

    def test_in_palette_and_settings_targets_exist(self):
        from actions import bind as AB
        self.assertTrue(AB.run("shell.user.menu"))
        self.assertTrue(self.u.menu.isVisible())
        self.u.menu.close()
        import settings_link as SL
        for sec, key in (("general", "user_name"), ("storage", "other_pc")):
            self.assertTrue(SL.open_settings(sec, key))
            self.assertIn(key, [r.key for r in self.sh.settings_screen.findChildren(type(
                next(iter(self.sh.settings_screen.findChildren(__import__("app_settings_ui").Row)))))])


if __name__ == "__main__":
    unittest.main()
