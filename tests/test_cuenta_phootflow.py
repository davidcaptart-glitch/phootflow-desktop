"""Cuenta PHOOTFLOW en el escritorio (IDENTITY I3, punto 1) contra un servidor falso local, sin red."""
from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cuenta_phootflow as CP  # noqa: E402
from fake_cuenta_server import FakeAuth  # noqa: E402


def _get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cuenta_")
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.seen = []                      # URLs que «abre el navegador»

    def browser(self, before=None, after=True):
        """Un navegador falso: aprueba y vuelve a la URL de vuelta (antes puede mandar vueltas falsas)."""
        def open_(url):
            self.seen.append(url)

            def go():
                for b in (before or []):
                    _get(b(url) if callable(b) else b)
                if after:
                    _get(self.fake.approve(url))
            threading.Thread(target=go, daemon=True).start()
            return True
        return open_

    def account(self, **kw):
        kw.setdefault("browser", self.browser())
        return CP.Account(self.dir, self.fake.url, **kw)

    def signed(self, **kw):
        a = self.account(**kw)
        a.sign_in(timeout=10)
        return a


# ---------------------------------------------------------------- apagado
class Off(unittest.TestCase):
    def test_sin_servidor_no_hay_cuenta_ni_red(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch("urllib.request.OpenerDirector.open") as op, \
                mock.patch("webbrowser.open") as wb:
            a = CP.Account(d)
            self.assertFalse(a.enabled())
            self.assertEqual(a.status(), CP.OFF)
            self.assertIsNone(a.person())
            self.assertFalse(a.sign_out())
            for f in (a.access_token, a.sign_in, a.sign_out_everywhere):
                with self.assertRaises(CP.NotConfigured):
                    f()
            op.assert_not_called()
            wb.assert_not_called()
        self.assertEqual(os.listdir(d), [])                  # ni archivos

    def test_direcciones(self):
        for bad in ("http://cuentas.ejemplo.test", "ftp://x", "https://u:p@x.test", "https://x.test/?a=1",
                    "javascript:alert(1)", "", "https://"):
            with self.assertRaises(CP.AccountError, msg=bad):
                CP.check_server(bad)
        self.assertEqual(CP.check_server("https://x.supabase.co/"), "https://x.supabase.co")
        self.assertEqual(CP.check_server("http://127.0.0.1:9"), "http://127.0.0.1:9")

    def test_configuracion_mala_queda_apagada(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, CP.CONFIG), "w") as f:
            json.dump({"server": "http://lejos.test"}, f)
        self.assertFalse(CP.Account(d).enabled())
        CP.write_config(d, "https://cuentas.ejemplo.test")
        self.assertTrue(CP.Account(d).enabled())
        CP.write_config(d, None)
        self.assertFalse(CP.Account(d).enabled())


# ---------------------------------------------------------------- entrar
class SignIn(Base):
    def test_entrar(self):
        a = self.account()
        events = []
        a.listeners.append(events.append)
        p = a.sign_in(timeout=10)
        self.assertEqual((p.id, p.email, p.email_verified, p.name),
                         (CP_USER["id"], "ana@ejemplo.test", True, "Ana"))
        self.assertEqual(a.status(), CP.SIGNED_IN)
        self.assertEqual(events, ["signed_in", "device"])
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.seen[0]).query))
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:"))
        self.assertGreaterEqual(len(q["state"]), 20)
        self.assertNotIn("password", self.seen[0])
        tok = [f for p_, f in self.fake.calls if p_.endswith("/token")][0]
        self.assertGreaterEqual(len(tok["code_verifier"]), 43)
        # otra instancia (otro arranque) ve la sesión guardada sin red
        b = CP.Account(self.dir, self.fake.url)
        self.assertEqual(b.person().id, CP_USER["id"])

    def test_state_falso_o_ausente_se_ignora(self):
        def forged(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            return q["redirect_uri"] + "?code=robado&state=otro"

        def nostate(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            return q["redirect_uri"] + "?code=robado"

        a = self.account(browser=self.browser(before=[forged, nostate]))
        a.sign_in(timeout=10)
        tok = [f for p_, f in self.fake.calls if p_.endswith("/token")]
        self.assertEqual(len(tok), 1)
        self.assertNotEqual(tok[0]["code"], "robado")

    def test_otras_rutas_y_host_no_cuentan(self):
        def other_path(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            st = q["state"]
            return q["redirect_uri"].replace("/callback", "/otra") + f"?code=x&state={st}"

        a = self.account(browser=self.browser(before=[other_path]))
        a.sign_in(timeout=10)
        self.assertEqual(sum(1 for p_, f in self.fake.calls if f.get("code") == "x"), 0)

    def test_host_falso_rebinding(self):
        holder = {}

        def open_(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            holder["q"] = q

            def go():
                port = urllib.parse.urlparse(q["redirect_uri"]).port
                st, body = _get(f"http://127.0.0.1:{port}/callback?code=x&state={q['state']}",
                                headers={"Host": f"atacante.test:{port}"})
                holder["status"] = st
                _get(self.fake.approve(url))
            threading.Thread(target=go, daemon=True).start()

        a = self.account(browser=open_)
        a.sign_in(timeout=10)
        self.assertEqual(holder["status"], 400)

    def test_pagina_de_vuelta_no_repite_nada(self):
        holder = {}

        def open_(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))

            def go():
                payload = "<script>alert(1)</script>"
                st, body = _get(q["redirect_uri"] + "?" + urllib.parse.urlencode(
                    {"error": payload, "state": q["state"], "error_description": payload}))
                holder["body"] = body
                holder["done"].set()
            threading.Thread(target=go, daemon=True).start()

        holder["done"] = threading.Event()
        a = self.account(browser=open_)
        with self.assertRaises(CP.AccountError) as cm:
            a.sign_in(timeout=10)
        self.assertTrue(holder["done"].wait(5))
        self.assertNotIn(b"script", holder["body"])
        self.assertNotIn("script", str(cm.exception))
        self.assertEqual(a.status(), CP.SIGNED_OUT)

    def test_acceso_denegado(self):
        def open_(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            threading.Thread(target=_get, args=(q["redirect_uri"] + "?error=access_denied&state=" + q["state"],),
                             daemon=True).start()
        with self.assertRaisesRegex(CP.AccountError, "acceso denegado"):
            self.account(browser=open_).sign_in(timeout=10)

    def test_solo_escucha_en_127(self):
        cb = CP._Callback("s")
        try:
            self.assertEqual(cb.server.server_address[0], "127.0.0.1")
        finally:
            cb.server.server_close()

    def test_puertos_fijos_y_de_uno_en_uno(self):
        free = []
        for _ in range(2):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                free.append(s.getsockname()[1])
        a = CP._Callback("s", free)
        try:
            b = CP._Callback("s", free)                    # el primero está ocupado: el siguiente
            try:
                self.assertEqual((a.redirect, b.redirect), tuple(f"http://127.0.0.1:{p}/callback" for p in free))
                with self.assertRaisesRegex(CP.AccountError, "ocupa los puertos"):
                    CP._Callback("s", free)
            finally:
                b.server.server_close()
        finally:
            a.server.server_close()

    def test_el_identificador_del_servidor_va_en_la_configuracion(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(CP.Account(d, "https://cuentas.example").client_id, CP.CLIENT_ID)
            with open(os.path.join(d, CP.CONFIG), "w", encoding="utf-8") as f:
                f.write('{"server": "https://cuentas.example", "client_id": "abc-123"}')
            a = CP.Account(d)
            self.assertEqual(a.client_id, "abc-123")
            self.assertIn("client_id=abc-123", a.authorize_url("http://127.0.0.1:47821/callback", "s", "c"))

    def test_caduca_y_cancelar(self):
        a = self.account(browser=lambda u: True)
        t0 = time.time()
        with self.assertRaisesRegex(CP.Cancelled, "tiempo"):
            a.sign_in(timeout=0.5)
        self.assertLess(time.time() - t0, 30)
        ev = threading.Event()
        threading.Timer(0.3, ev.set).start()
        with self.assertRaisesRegex(CP.Cancelled, "cancelado"):
            a.sign_in(timeout=30, cancel=ev)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 0)

    def test_vuelta_tras_caducar_no_entra(self):
        holder = {}

        def open_(url):
            holder["url"] = url
        a = self.account(browser=open_)
        with self.assertRaises(CP.Cancelled):
            a.sign_in(timeout=0.3)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(holder["url"]).query))
        with self.assertRaises(OSError):            # el puerto ya está cerrado
            urllib.request.urlopen(self.fake.approve(holder["url"]), timeout=2)
        self.assertEqual(a.status(), CP.SIGNED_OUT)
        self.assertTrue(q["redirect_uri"])

    def test_segunda_vuelta_no_cuenta(self):
        holder = {}

        def open_(url):
            def go():
                good = self.fake.approve(url)
                holder["first"] = _get(good)[0]
            threading.Thread(target=go, daemon=True).start()
        a = self.account(browser=open_)
        a.sign_in(timeout=10)
        self.assertEqual(holder["first"], 200)

    def test_codigo_sin_verificador_lo_rechaza_el_servidor(self):
        # Un código robado de la vuelta no sirve sin el verificador, que nunca sale del proceso.
        code_url = self.fake.approve(self.fake.url + "/x?" + urllib.parse.urlencode({
            "client_id": CP.CLIENT_ID, "redirect_uri": "http://127.0.0.1:1/callback", "state": "s",
            "code_challenge": "abc", "code_challenge_method": "S256"}))
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(code_url).query))["code"]
        st, body = CP._request(self.fake.url + "/auth/v1/oauth/token", {
            "grant_type": "authorization_code", "code": code, "redirect_uri": "http://127.0.0.1:1/callback",
            "client_id": CP.CLIENT_ID, "code_verifier": "adivinado"})
        self.assertEqual(st, 400)

    def test_codigo_de_un_solo_uso(self):
        a = self.signed()
        code = [f for p_, f in self.fake.calls if p_.endswith("/token")][0]["code"]
        st, _ = CP._request(self.fake.url + "/auth/v1/oauth/token", {"grant_type": "authorization_code",
                                                                      "code": code})
        self.assertEqual(st, 400)
        self.assertEqual(a.status(), CP.SIGNED_IN)

    def test_navegador_que_falla(self):
        def boom(url):
            raise RuntimeError("secreto " + url)
        with self.assertRaises(CP.AccountError) as cm:
            self.account(browser=boom).sign_in(timeout=2)
        self.assertNotIn("state", str(cm.exception))
        self.assertNotIn("code_challenge", str(cm.exception))


CP_USER = __import__("fake_cuenta_server").USER


# ---------------------------------------------------------------- respuestas malas del servidor
class BadServer(Base):
    def test_redireccion_no_se_sigue(self):
        self.fake.force["/auth/v1/oauth/token"] = (302, b"")
        with self.assertRaisesRegex(CP.AccountError, "redirección"):
            self.account().sign_in(timeout=10)
        self.assertEqual(self.fake.count("/"), 0)

    def test_respuesta_enorme_no_json_o_incompleta(self):
        cases = [(200, b"x" * (CP.MAX_BODY + 10)), (200, b"<html>no</html>"),
                 (200, json.dumps({"access_token": "a"}).encode()),
                 (200, json.dumps({"access_token": "a", "refresh_token": "r", "token_type": "mac",
                                   "user": CP_USER}).encode()),
                 (200, json.dumps({"access_token": "a", "refresh_token": "r"}).encode()),     # sin persona
                 (400, json.dumps({"error": "<b>texto libre con acc_secreto</b>"}).encode())]
        for st, body in cases:
            self.fake.force["/auth/v1/oauth/token"] = (st, body)
            with self.assertRaises(CP.AccountError) as cm:
                self.account().sign_in(timeout=10)
            self.assertNotIn("secreto", str(cm.exception))
            self.assertNotIn("<", str(cm.exception))
            self.assertFalse(os.path.exists(os.path.join(self.dir, CP.SECRET)))

    def test_sin_red(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        a = CP.Account(self.dir, f"http://127.0.0.1:{port}", browser=self.browser(after=False))
        with self.assertRaises(CP.Offline):
            CP._request(a.endpoints.token, {})


# ---------------------------------------------------------------- renovar
class Refresh(Base):
    def test_no_renueva_si_vale(self):
        a = self.signed()
        tok = a.access_token()
        self.assertEqual(a.access_token(), tok)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 1)

    def test_renueva_y_rota(self):
        clock = Clock()
        a = self.signed(clock=clock)
        old = dict(a._sess)
        clock.t += 3600
        new = a.access_token()
        self.assertNotEqual(new, old["access_token"])
        self.assertNotEqual(a._sess["refresh_token"], old["refresh_token"])
        self.assertEqual(CP.Account(self.dir, self.fake.url)._session()["refresh_token"], a._sess["refresh_token"])

    def test_reutilizacion_cierra_la_sesion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        stolen = a._sess["refresh_token"]
        clock.t += 3600
        a.access_token()                                   # rota: el robado ya está usado
        st, body = CP._request(self.fake.url + "/auth/v1/oauth/token",
                               {"grant_type": "refresh_token", "refresh_token": stolen})
        self.assertEqual(body.get("error"), "refresh_token_reused")    # el atacante lo reutiliza
        clock.t += 3600
        events = []
        a.listeners.append(events.append)
        with self.assertRaises(CP.SessionRevoked):
            a.access_token()                               # la familia entera ya no vale
        self.assertEqual(a.status(), CP.REVOKED)
        self.assertEqual(events, ["revoked"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, CP.SECRET)))

    def test_dos_hilos_una_peticion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        clock.t += 3600
        out = []
        ts = [threading.Thread(target=lambda: out.append(a.access_token())) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(set(out)), 1)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 2)       # entrar + una renovación

    def test_dos_procesos_toman_el_rotado(self):
        clock = Clock()
        a = self.signed(clock=clock)
        b = CP.Account(self.dir, self.fake.url, clock=clock)
        b._session()
        clock.t += 3600
        a.access_token()                                   # «otro proceso» rota primero
        tok = b.access_token()                             # b tenía el viejo: no lo reutiliza
        self.assertEqual(tok, a._sess["access_token"])
        self.assertEqual(b.status(), CP.SIGNED_IN)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 2)

    def test_otro_proceso_cerro_la_sesion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        b = CP.Account(self.dir, self.fake.url, clock=clock)
        b._session()
        a.sign_out()
        clock.t += 3600
        with self.assertRaises(CP.NotSignedIn):
            b.access_token()

    def test_sin_red_sigue_con_la_sesion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        self.fake.close()
        clock.t += 3600
        with self.assertRaises(CP.Offline):
            a.access_token()
        self.assertEqual(a.status(), CP.SIGNED_IN)          # no se pierde la sesión por estar sin red
        self.assertEqual(a.person().email, "ana@ejemplo.test")

    def test_persona(self):
        a = self.signed()
        self.fake.user = dict(CP_USER, email_confirmed_at=None, user_metadata={"nombre_publico": "Ana B."})
        p = a.fetch_person()
        self.assertEqual((p.name, p.email_verified), ("Ana B.", False))
        self.assertEqual(CP.Account(self.dir, self.fake.url).person().name, "Ana B.")


# ---------------------------------------------------------------- salir
class SignOut(Base):
    def test_salir_aqui(self):
        a = self.signed()
        tok = a._sess["access_token"]
        self.assertTrue(a.sign_out())
        self.assertEqual(a.status(), CP.SIGNED_OUT)
        self.assertFalse(os.path.exists(os.path.join(self.dir, CP.SECRET)))
        self.assertEqual(self.fake.handle("GET", "/auth/v1/user", {}, {}, tok)[0], 401)

    def test_salir_sin_red_borra_lo_local(self):
        a = self.signed()
        self.fake.close()
        self.assertFalse(a.sign_out())
        self.assertEqual(a.status(), CP.SIGNED_OUT)

    def test_salir_en_todos(self):
        a = self.signed()
        other = CP.Account(tempfile.mkdtemp(), self.fake.url, browser=self.browser())
        self.addCleanup(shutil.rmtree, other.cfg_dir, True)
        other.sign_in(timeout=10)
        a.sign_out_everywhere()
        self.assertEqual(a.status(), CP.SIGNED_OUT)
        with self.assertRaises(CP.SessionRevoked):
            other.fetch_person()

    def test_salir_en_todos_sin_red_no_toca_nada(self):
        a = self.signed()
        self.fake.close()
        with self.assertRaises(CP.Offline):
            a.sign_out_everywhere()
        self.assertEqual(a.status(), CP.SIGNED_IN)


# ---------------------------------------------------------------- nada sensible fuera
class Secrets(Base):
    def test_nada_sensible_en_registros_ni_en_claro(self):
        clock = Clock()
        with self.assertLogs("phootflow.cuenta", level="DEBUG") as logs:
            a = self.signed(clock=clock)
            clock.t += 3600
            a.access_token()
            a.sign_out()
            logging.getLogger("phootflow.cuenta").debug("fin")
        secrets_seen = [v for _, f in self.fake.calls for k, v in f.items()
                        if k in ("code", "code_verifier", "refresh_token")]
        secrets_seen += list(self.fake.access) + list(self.fake.refresh)
        text = "\n".join(logs.output)
        for s in secrets_seen:
            self.assertNotIn(s, text)

    def test_archivo_cifrado(self):
        a = self.signed()
        with open(os.path.join(self.dir, CP.SECRET), "rb") as f:
            raw = f.read()
        if CP.SecretFile(os.path.join(self.dir, CP.SECRET)).protected:
            self.assertNotIn(a._sess["refresh_token"].encode(), raw)
            self.assertNotIn(b"ana@ejemplo", raw)
        cfg = os.path.join(self.dir, CP.CONFIG)
        self.assertFalse(os.path.exists(cfg))                # la dirección se pasó, nada escrito

    def test_sesion_de_otro_servidor_no_vale(self):
        self.signed()
        other = CP.Account(self.dir, "https://otro.ejemplo.test")
        self.assertEqual(other.status(), CP.SIGNED_OUT)

    def test_archivo_danado(self):
        with open(os.path.join(self.dir, CP.SECRET), "wb") as f:
            f.write(b"basura")
        a = self.account()
        self.assertEqual(a.status(), CP.SIGNED_OUT)


class PublicKey(Base):
    """El Supabase de verdad pide la clave pública (`apikey`) en /user, /logout y las funciones."""

    def test_the_public_key_goes_in_every_call(self):
        self.fake.apikey = "sb_publishable_prueba"
        CP.write_config(self.dir, self.fake.url)
        p = os.path.join(self.dir, CP.CONFIG)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({**d, "anon": "sb_publishable_prueba"}, f)
        a = self.account()
        self.assertTrue(a.sign_in(timeout=10).id)
        self.assertTrue(a.device() is not None)
        a.sign_out()
        self.assertTrue(any(c[0].endswith("/logout") for c in self.fake.calls))

    def test_the_real_server_does_not_say_who_with_the_token(self):
        a = self.account()
        self.assertEqual(a.sign_in(timeout=10).email, self.fake.user["email"])
        self.assertTrue(any(c[0] == "/auth/v1/user" for c in self.fake.calls))

    def test_the_real_server_names_the_error_error_code(self):
        a = self.account()
        a.sign_in(timeout=10)
        self.fake.force["/auth/v1/oauth/token"] = (400, b'{"code":400,"error_code":"refresh_token_not_found"}')
        with self.assertRaises(CP.SessionRevoked):
            a.access_token(force=True)

    def test_only_a_public_key_is_accepted(self):
        with open(os.path.join(self.dir, CP.CONFIG), "w", encoding="utf-8") as f:
            json.dump({"server": self.fake.url, "anon": "sb_" + "secret_x"}, f)
        self.assertIsNone(self.account().anon)

if __name__ == "__main__":
    unittest.main()
