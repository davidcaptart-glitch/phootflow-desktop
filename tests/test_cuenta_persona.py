"""IDENTITY I3, punto 2: el dispositivo y la persona activa (contrato para COLLABORATION), sin red."""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cuenta_phootflow as CP  # noqa: E402
from fake_cuenta_server import USER  # noqa: E402
from test_cuenta_phootflow import Base, Clock  # noqa: E402


class Device(Base):
    def test_se_registra_al_entrar(self):
        a = self.signed()
        d = a.device()
        self.assertTrue(d["id"])
        cuenta = [f for p, f in self.fake.calls if p == "/functions/v1/cuenta"]
        self.assertEqual(cuenta[0]["accion"], "programa_vincular")    # primero enseña su código (dos pasos, G2)
        call = [f for f in cuenta if f.get("accion") == "registrar_dispositivo"][0]
        self.assertEqual((call["accion"], call["tipo"], call["app"]),
                         ("registrar_dispositivo", "escritorio", CP.CLIENT_ID))
        self.assertEqual(len(call["equipo_huella"]), 32)
        import license
        self.assertNotEqual(call["equipo_huella"], license.fingerprint())   # no la huella de la licencia
        # Otra instancia lo lee sin red
        self.assertEqual(CP.Account(self.dir, self.fake.url).device()["id"], d["id"])
        self.assertEqual(self.fake.count("/functions/v1/cuenta"), 2)          # vincular + registrar, nada más

    def test_idempotente_y_se_conserva_al_renovar(self):
        clock = Clock()
        a = self.signed(clock=clock)
        d1 = a.device()["id"]
        self.assertEqual(a.register_device()["id"], d1)                   # reintento = el mismo (R-13)
        clock.t += 3600
        a.access_token()
        self.assertEqual(a.device()["id"], d1)

    def test_pendiente_sin_red_y_se_reintenta(self):
        a = self.account()
        with mock.patch.object(CP.Account, "register_device", side_effect=CP.Offline("x")):
            a.sign_in(timeout=10)
        s = a._session()
        s["device_pending"] = True
        a.secret.write(s)
        self.assertIsNone(CP.active_person(a).device_id)
        self.assertFalse(CP.active_person(a).can_reserve())
        self.assertTrue(a.device()["id"])                                 # ya con red
        self.assertTrue(CP.active_person(a).can_reserve())

    def test_sin_red_device_no_falla(self):
        a = self.account()
        with mock.patch.object(CP.Account, "register_device", side_effect=CP.Offline("x")):
            a.sign_in(timeout=10)
        s = a._session()
        s["device_pending"] = True
        a.secret.write(s)
        self.fake.close()
        self.assertIsNone(a.device())
        self.assertEqual(a.status(), CP.SIGNED_IN)

    def test_dispositivo_revocado_cierra_la_sesion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        self.fake.revoke_device(a.device()["id"])
        clock.t += 3600
        with self.assertRaises(CP.SessionRevoked):
            a.access_token()
        self.assertIsNone(CP.active_person(a))

    def test_cuenta_inactiva(self):
        a = self.signed()
        self.fake.inactive = True
        with self.assertRaisesRegex(CP.AccountInactive, "no está activa"):
            a.register_device()
        self.assertEqual(a.status(), CP.SIGNED_IN)          # no se borra: lo decide quien la suspendió


class Active(Base):
    def test_sin_cuenta_none(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.assertIsNone(CP.active_person(None))
        self.assertIsNone(CP.active_person(CP.Account(d)))                # apagada
        self.assertIsNone(CP.active_person(self.account()))               # sin sesión

    def test_persona_activa(self):
        a = self.signed()
        p = CP.active_person(a)
        self.assertEqual(p.account_id, USER["id"])
        self.assertEqual(p.represents, ("account:" + USER["id"],))
        self.assertTrue(p.email_verified)
        self.assertEqual(p.display, "Ana")
        self.assertEqual(p.device_id, a.device()["id"])
        self.assertEqual(p.to_dict()["represents"], ["account:" + USER["id"]])
        # vale sin red: no llama a nada
        n = len(self.fake.calls)
        self.fake.close()
        self.assertEqual(CP.active_person(CP.Account(self.dir, self.fake.url)).account_id, USER["id"])
        self.assertEqual(len(self.fake.calls), n)

    def test_mismo_hash_que_collab(self):
        from collab import model as M
        p = CP.active_person(self.signed())
        self.assertEqual(p.email_hash, M.email_hash(" Ana@Ejemplo.test "))

    def test_enlazar_solo_con_correo_verificado(self):
        from collab import model as M
        principal = {"id": "pr_1", "email_hash": M.email_hash("ana@ejemplo.test")}
        other = {"id": "pr_2", "email_hash": M.email_hash("otra@ejemplo.test")}
        a = self.signed()
        p = CP.active_person(a)
        self.assertTrue(p.may_link(principal))
        self.assertFalse(p.may_link(other))
        self.assertFalse(p.may_link({"id": "pr_3"}))
        self.fake.user = dict(USER, email_confirmed_at=None)
        a.fetch_person()
        self.assertFalse(CP.active_person(a).may_link(principal))

    def test_collab_la_usa_en_represents(self):
        from collab.core import Collab
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        c = Collab.for_cfg(d)
        p = CP.active_person(self.signed())
        sp = c.spaces.create("project", "Proyecto")
        part = c.spaces.add(sp["id"], p.display, "viewer", email=p.email, represents=p.represents)
        self.assertEqual(part["scope"]["represents"], list(p.represents))
        self.assertTrue(p.may_link(part["principal"]))

    def test_actual_una_por_carpeta(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.assertIs(CP.current(d), CP.current(d))
        self.assertFalse(CP.current(d).enabled())

    def test_huella_del_equipo_derivada(self):
        import license
        self.assertEqual(CP.Account.device_fingerprint(),
                         hashlib.sha256(("cuenta|" + license.fingerprint()).encode()).hexdigest()[:32])


if __name__ == "__main__":
    unittest.main()
