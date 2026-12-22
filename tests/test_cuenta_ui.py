"""Ajustes › Cuenta PhootFlow (cuenta_ui) contra el servidor falso, con la pantalla de Ajustes de verdad (offscreen)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import cuenta_phootflow as CP  # noqa: E402
import cuenta_ui as CU  # noqa: E402
from fake_cuenta_server import FakeAuth  # noqa: E402

APP = QApplication.instance() or QApplication([])


def wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def texts(w) -> str:
    return " | ".join(lb.text() for lb in w.findChildren(QLabel) if lb.isVisibleTo(w) or True)


def buttons(w) -> dict:
    return {b.text(): b for b in w.findChildren(QPushButton)}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cuenta_ui_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        self.opened = []

    def configure(self, web="https://cuenta.phootflow.test"):
        CP.write_config(self.dir, self.fake.url)
        if web:
            import json
            p = os.path.join(self.dir, CP.CONFIG)
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            d["web"] = web
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f)

    def browser(self, approve=True):
        def open_(url):
            if approve:
                threading.Thread(target=lambda: urllib.request.urlopen(self.fake.approve(url), timeout=5).read(),
                                 daemon=True).start()
        return open_

    def box(self, approve=True, ask=True):
        acc = CP.Account(self.dir, browser=self.browser(approve))
        b = CU.AccountBox(self.dir, acc, ask=lambda *a: ask, open_url=self.opened.append)
        self.addCleanup(b.deleteLater)
        return b, acc


class Apagada(Base):
    def test_sin_servidor_no_aparece_nada(self):
        from app_settings_ui import SettingsScreen
        s = SettingsScreen(self.dir)
        self.addCleanup(s.deleteLater)
        self.assertIsNone(s.account_box)
        self.assertNotIn("Cuenta PhootFlow", [g.title for g in s.pages["account"].groups])
        self.assertEqual(self.fake.calls, [])            # nada sale a la red

    def test_con_servidor_aparece_primero(self):
        self.configure()
        from app_settings_ui import SettingsScreen
        s = SettingsScreen(self.dir)
        self.addCleanup(s.deleteLater)
        self.assertIsNotNone(s.account_box)
        self.assertEqual(s.pages["account"].groups[0].title, "Cuenta PhootFlow")
        self.assertIn("Licencia", [g.title for g in s.pages["account"].groups])   # la licencia sigue ahí
        s.show_section("account")                        # sin sesión: no pregunta nada al servidor
        self.assertEqual(self.fake.calls, [])


class Estados(Base):
    def test_entrar_ver_y_salir(self):
        self.configure()
        b, acc = self.box()
        self.assertIn("Entra con tu cuenta", texts(b))
        self.assertIn("Crear una cuenta ↗", buttons(b))
        buttons(b)["Iniciar sesión con PhootFlow"].click()
        self.assertIsNotNone(b.dialog)
        self.assertTrue(wait(lambda: acc.status() == CP.SIGNED_IN and not b.busy))
        self.assertIsNone(b.dialog)
        t = texts(b)
        self.assertIn("Ana", t)
        self.assertIn("ana@ejemplo.test · confirmado", t)
        self.assertIn("dado de alta en tu cuenta", t)
        buttons(b)["Gestionar mi cuenta ↗"].click()
        buttons(b)["Dispositivos y sesiones ↗"].click()
        self.assertEqual(self.opened, ["https://cuenta.phootflow.test", "https://cuenta.phootflow.test/dispositivos"])
        buttons(b)["Cerrar sesión"].click()
        self.assertTrue(wait(lambda: not b.busy))
        self.assertEqual(acc.status(), CP.SIGNED_OUT)
        self.assertIn("Entra con tu cuenta", texts(b))

    def test_cancelar_la_espera(self):
        self.configure()
        b, acc = self.box(approve=False)
        buttons(b)["Iniciar sesión con PhootFlow"].click()
        d = b.dialog
        self.assertIn("Sigue en tu navegador", texts(d))
        self.assertTrue(wait(lambda: bool(d.url)))
        self.assertTrue(d.url.startswith(self.fake.url + "/auth/v1/oauth/authorize?"))
        buttons(d)["Copiar el enlace"].click()
        self.assertEqual(QApplication.clipboard().text(), d.url)
        buttons(d)["Cancelar"].click()
        self.assertTrue(wait(lambda: not b.busy))
        self.assertEqual(acc.status(), CP.SIGNED_OUT)
        self.assertIn("se canceló", texts(b))

    def test_sesion_cerrada_desde_la_web(self):
        self.configure()
        b, acc = self.box()
        buttons(b)["Iniciar sesión con PhootFlow"].click()
        self.assertTrue(wait(lambda: acc.status() == CP.SIGNED_IN and not b.busy))
        self.fake.revoke_device(acc.device()["id"])     # «Cerrar sesión ahí» en la web
        b.check()
        self.assertTrue(wait(lambda: acc.status() == CP.REVOKED))
        self.assertTrue(wait(lambda: "Tu sesión ya no es válida" in texts(b)))
        self.assertIn("Volver a iniciar sesión", buttons(b))
        self.assertNotIn("seguridad", texts(b).lower())  # nunca acusa de robo

    def test_sin_red_no_cambia_nada(self):
        self.configure()
        b, acc = self.box()
        buttons(b)["Iniciar sesión con PhootFlow"].click()
        self.assertTrue(wait(lambda: acc.status() == CP.SIGNED_IN and not b.busy))
        self.fake.close()
        b.check()
        self.assertTrue(wait(lambda: True, 1.0))
        self.assertEqual(acc.status(), CP.SIGNED_IN)

    def test_salir_en_todos_pregunta(self):
        self.configure()
        b, acc = self.box(ask=False)
        buttons(b)["Iniciar sesión con PhootFlow"].click()
        self.assertTrue(wait(lambda: acc.status() == CP.SIGNED_IN and not b.busy))
        buttons(b)["Cerrar sesión en todos mis dispositivos…"].click()
        self.assertEqual(acc.status(), CP.SIGNED_IN)     # dijo que no
        b.ask = lambda *a: True
        buttons(b)["Cerrar sesión en todos mis dispositivos…"].click()
        self.assertTrue(wait(lambda: not b.busy))
        self.assertEqual(acc.status(), CP.SIGNED_OUT)
        self.assertEqual(self.fake.calls[-1][1].get("scope"), "global")

    def test_teclado(self):
        self.configure()
        b, _acc = self.box()
        for btn in b.findChildren(QPushButton):
            self.assertTrue(btn.focusPolicy() & 0x1, btn.text())    # se llega con Tab


if __name__ == "__main__":
    unittest.main()
