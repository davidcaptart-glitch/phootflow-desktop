"""IDENTITY I3: lo que pidió la revisión del punto 1 (coordinador, 22-12-2026). Sin red: servidor falso local.

Espera del navegador que no se cuelga (conexiones calladas, byte a byte, muchas vueltas falsas), dos procesos de
verdad renovando a la vez, candado que se suelta si el proceso muere, respuesta de renovación perdida sin acusar a
nadie, 403/429 que no cierran la sesión, salir sin red y cerrarla al volver, cambiar de cuenta sin heredar nada y
reloj del PC mal puesto sin bucle de renovaciones."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import cuenta_phootflow as CP  # noqa: E402
from fake_cuenta_server import USER  # noqa: E402
from test_cuenta_phootflow import Base, Clock, _get  # noqa: E402

TOKEN = "/auth/v1/oauth/token"


def _q(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))


def _port(url):
    return urllib.parse.urlparse(_q(url)["redirect_uri"]).port


def _silent(port, n=1):
    """Conexiones que se abren y no mandan nada (como las que abre de antemano un navegador)."""
    out = []
    for _ in range(n):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        out.append(s)
    return out


class Waiting(Base):
    def test_callada_y_vuelta_buena_a_la_vez(self):
        held = []

        def open_(url):
            held.extend(_silent(_port(url), 3))
            threading.Thread(target=_get, args=(self.fake.approve(url),), daemon=True).start()
        a = self.account(browser=open_)
        t0 = time.monotonic()
        a.sign_in(timeout=60)
        self.assertLess(time.monotonic() - t0, 30)
        self.assertEqual(a.status(), CP.SIGNED_IN)
        for s in held:
            s.close()

    def test_callada_y_cancelar(self):
        held = []
        a = self.account(browser=lambda url: held.extend(_silent(_port(url))))
        ev = threading.Event()
        threading.Timer(0.3, ev.set).start()
        t0 = time.monotonic()
        with self.assertRaises(CP.Cancelled):
            a.sign_in(timeout=60, cancel=ev)
        self.assertLess(time.monotonic() - t0, 25)
        with self.assertRaises(CP.Cancelled):          # y la caducidad también
            a.sign_in(timeout=0.5)
        self.assertLess(time.monotonic() - t0, 50)
        for s in held:
            s.close()

    def test_peticion_byte_a_byte(self):
        def open_(url):
            def go():
                back = urllib.parse.urlparse(self.fake.approve(url))
                req = f"GET {back.path}?{back.query} HTTP/1.1\r\nHost: 127.0.0.1:{back.port}\r\n\r\n".encode()
                s = socket.create_connection(("127.0.0.1", back.port), timeout=5)
                for i in range(len(req)):
                    s.send(req[i:i + 1])
                    time.sleep(0.002)
                s.recv(100)
                s.close()
            threading.Thread(target=go, daemon=True).start()
        a = self.account(browser=open_)
        a.sign_in(timeout=15)
        self.assertEqual(a.status(), CP.SIGNED_IN)

    def test_muchas_vueltas_falsas_no_bloquean_ni_se_acumulan(self):
        before = threading.active_count()
        held = []

        def open_(url):
            port, q = _port(url), _q(url)
            held.extend(_silent(port, CP.CALLBACK_MAX_CONN + 10))     # más que el tope: se cierran

            def go():
                def bad(i):
                    try:                               # pasado el tope se cierran sin responder: vale
                        _get(f"http://127.0.0.1:{port}/callback?code=x{i}&state=malo{i}")
                    except OSError:
                        pass
                ts = [threading.Thread(target=bad, args=(i,)) for i in range(150)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
                for s in held:                         # los navegadores acaban soltándolas
                    s.close()
                _get(self.fake.approve(url))
            threading.Thread(target=go, daemon=True).start()
            self.assertTrue(q["state"])
        a = self.account(browser=open_)
        a.sign_in(timeout=30)
        self.assertEqual(a.status(), CP.SIGNED_IN)
        self.assertEqual(sum(1 for p, f in self.fake.calls if p == TOKEN and str(f.get("code", "")).startswith("x")), 0)
        time.sleep(0.5)
        self.assertLess(threading.active_count(), before + 10)

    def test_conexion_que_no_acaba_se_corta(self):
        cb = CP._Callback("s")
        t = threading.Thread(target=cb.wait, args=(30, threading.Event()), daemon=True)
        old = CP.CALLBACK_CONN_DEADLINE
        try:
            CP.CALLBACK_CONN_DEADLINE = 1
            t.start()
            s = socket.create_connection(("127.0.0.1", cb.port), timeout=10)
            s.send(b"GET /callback")                   # y nunca acaba
            t0 = time.monotonic()
            s.settimeout(28)
            self.assertEqual(s.recv(10), b"")          # el servidor la cierra (mucho antes de los 30 s de la espera)
            s.close()
        finally:
            CP.CALLBACK_CONN_DEADLINE = old
            cb.done.set()
            cb.result = {"error": "x"}
            t.join(5)


SCRIPT = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import cuenta_phootflow as CP
a = CP.Account(sys.argv[2], sys.argv[3], clock=lambda: time.time() + 7200, mono=time.monotonic)
a._session()
while time.time() < float(sys.argv[4]):
    time.sleep(0.005)
print(a.access_token())
"""

HOLD = r"""
import sys, os, time
sys.path.insert(0, sys.argv[1])
import cuenta_phootflow as CP
l = CP._FileLock(os.path.join(sys.argv[2], CP.LOCK)).__enter__()
print("cogido", flush=True)
time.sleep(0.3)
os._exit(3)
"""


class Processes(Base):
    def test_dos_procesos_renuevan_a_la_vez(self):
        self.signed()
        start = time.time() + 1.5
        ps = [subprocess.Popen([sys.executable, "-c", SCRIPT, ROOT, self.dir, self.fake.url, str(start)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        outs = [p.communicate(timeout=60) for p in ps]
        for p, (out, err) in zip(ps, outs):
            self.assertEqual(p.returncode, 0, err)
        tokens = {o.strip() for o, _ in outs}
        self.assertEqual(len(tokens), 1)               # los dos usan el rotado
        self.assertEqual(self.fake.count(TOKEN), 2)    # entrar + UNA renovación: nadie reutiliza el viejo
        self.assertNotIn("refresh_token_reused", str(self.fake.calls))
        self.assertTrue(all(self.fake.families.values()))

    def test_candado_se_suelta_si_el_proceso_muere(self):
        p = subprocess.Popen([sys.executable, "-c", HOLD, ROOT, self.dir], stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "cogido")
        p.wait(10)
        p.stdout.close()
        self.assertEqual(p.returncode, 3)
        t0 = time.monotonic()
        with CP._FileLock(os.path.join(self.dir, CP.LOCK)):
            pass
        self.assertLess(time.monotonic() - t0, 25)              # sin soltarse, serían 30


class RefreshTrouble(Base):
    def test_respuesta_perdida_no_acusa_de_robo(self):
        clock = Clock()
        a = self.signed(clock=clock)
        self.fake.drop[TOKEN] = 1                      # el servidor rota y la respuesta no llega
        clock.t += 3600
        with self.assertRaises(CP.Offline):
            a.access_token()
        self.assertEqual(a.status(), CP.SIGNED_IN)     # sin red: la sesión sigue
        clock.t += 60
        with self.assertRaises(CP.SessionRevoked) as cm:
            a.access_token()                           # el viejo ya está usado: el servidor la cierra
        msg = str(cm.exception)
        self.assertEqual(a.revoked_reason, "lost")
        self.assertIn("se cortó", msg)
        for w in ("segur", "robo", "robad", "reutiliz", "sospech"):
            self.assertNotIn(w, msg.lower())
        self.assertNotIn("segur", CP.REVOKED_TEXT["ended"].lower())

    def test_403_y_429_no_cierran_la_sesion(self):
        clock = Clock()
        a = self.signed(clock=clock)
        for st in (403, 429, 404):
            self.fake.force[TOKEN] = (st, b'{"error":"lo_que_sea"}')
            clock.t += 3600
            with self.assertRaises(CP.AccountError) as cm:
                a.access_token()
            self.assertNotIsInstance(cm.exception, CP.SessionRevoked)
            self.assertEqual(a.status(), CP.SIGNED_IN)
        del self.fake.force[TOKEN]
        clock.t += 3600
        self.assertTrue(a.access_token())

    def test_fetch_person_403_no_cierra_y_401_renueva(self):
        a = self.signed()
        self.fake.force["/auth/v1/user"] = (403, b"{}")
        with self.assertRaises(CP.AccountError) as cm:
            a.fetch_person()
        self.assertNotIsInstance(cm.exception, CP.SessionRevoked)
        self.assertEqual(a.status(), CP.SIGNED_IN)
        del self.fake.force["/auth/v1/user"]
        self.fake.access.clear()                       # el token de acceso deja de valer en el servidor
        self.assertEqual(a.fetch_person().id, USER["id"])
        self.assertEqual(self.fake.count(TOKEN), 2)    # renovó una vez y repitió

    def test_401_tras_renovar_si_cierra(self):
        a = self.signed()
        for f in self.fake.families:
            self.fake.families[f] = False
        with self.assertRaises(CP.SessionRevoked):
            a.fetch_person()
        self.assertEqual(a.revoked_reason, "ended")


class Clocks(Base):
    def test_plazo_corto_no_provoca_bucle(self):
        self.fake.expires_in = 5                       # el servidor da tokens de 5 s (se sube a 30)
        clock = Clock()
        a = self.signed(clock=clock)
        for _ in range(50):
            clock.t += 1
            a.access_token()
        self.assertLessEqual(self.fake.count(TOKEN), 1 + 50 // CP.MIN_REFRESH_GAP + 1)

    def test_hora_del_pc_que_salta_no_renueva_de_mas(self):
        wall = Clock()
        a = self.signed(clock=wall, mono=time.monotonic)
        for jump in (86400 * 365, -86400 * 365, 86400 * 30, 0):
            wall.t += jump
            for _ in range(20):
                a.access_token()
        self.assertEqual(self.fake.count(TOKEN), 1)    # solo entrar: el reloj monótono manda en este proceso

    def test_hora_adelantada_en_otro_arranque(self):
        self.signed()
        wall = Clock()
        wall.t += 86400 * 365                          # el PC cree que es dentro de un año
        b = CP.Account(self.dir, self.fake.url, clock=wall, mono=time.monotonic)
        for _ in range(30):
            b.access_token()
        self.assertEqual(self.fake.count(TOKEN), 2)    # una renovación, no una por llamada


class SignOutOffline(Base):
    def test_salir_sin_red_y_cerrar_al_volver(self):
        a = self.signed()
        fam = next(iter(self.fake.families))
        self.fake.force["/auth/v1/logout"] = (503, b"")       # el servidor no responde
        self.assertFalse(a.sign_out())
        self.assertEqual(a.status(), CP.SIGNED_OUT)
        self.assertEqual(a.pending_count(), 1)
        self.assertIn("al volver la conexión", CP.PENDING_TEXT)
        self.assertTrue(self.fake.families[fam])               # en el servidor sigue viva
        with open(os.path.join(self.dir, CP.PENDING), "rb") as f:
            raw = f.read()
        if CP.SecretFile(os.path.join(self.dir, CP.PENDING)).protected:
            self.assertNotIn(b"ref_", raw)                     # cifrado
        del self.fake.force["/auth/v1/logout"]
        self.assertEqual(a.flush_pending(), 0)
        self.assertFalse(self.fake.families[fam])
        self.assertFalse(os.path.exists(os.path.join(self.dir, CP.PENDING)))

    def test_pendiente_ya_muerta_no_se_queda(self):
        a = self.signed()
        self.fake.force["/auth/v1/logout"] = (503, b"")
        a.sign_out()
        del self.fake.force["/auth/v1/logout"]
        for f in self.fake.families:
            self.fake.families[f] = False                      # la cerró otro (salir en todos)
        self.assertEqual(a.flush_pending(), 0)

    def test_se_cierra_al_volver_a_entrar(self):
        a = self.signed()
        fam = next(iter(self.fake.families))
        self.fake.force["/auth/v1/logout"] = (503, b"")
        a.sign_out()
        del self.fake.force["/auth/v1/logout"]
        a.sign_in(timeout=10)
        self.assertFalse(self.fake.families[fam])
        self.assertEqual(a.pending_count(), 0)


class SwitchAccount(Base):
    def test_otra_persona_no_hereda_nada(self):
        a = self.signed()
        first = CP.active_person(a)
        fam_a = next(iter(self.fake.families))
        events = []
        a.listeners.append(events.append)
        self.fake.user = {"id": "99999999-0000-0000-0000-000000000000", "email": "luis@ejemplo.test",
                          "user_metadata": {}}
        a.sign_in(timeout=10)
        p = CP.active_person(a)
        self.assertEqual(p.account_id, "99999999-0000-0000-0000-000000000000")
        self.assertFalse(p.email_verified)
        self.assertNotEqual(p.device_id, first.device_id)
        self.assertEqual(p.represents, ("account:99999999-0000-0000-0000-000000000000",))
        self.assertIn("account_changed", events)
        self.assertFalse(self.fake.families[fam_a])     # la de antes, cerrada en el servidor
        s = a._session()
        self.assertNotIn(USER["email"], str(s))
        self.assertNotIn(USER["id"], str(s))

    def test_la_misma_persona_no_avisa_de_cambio(self):
        a = self.signed()
        events = []
        a.listeners.append(events.append)
        a.sign_in(timeout=10)
        self.assertNotIn("account_changed", events)

    def test_renovar_con_otra_persona_se_rechaza(self):
        clock = Clock()
        a = self.signed(clock=clock)
        self.fake.user, self.fake.token_user = dict(USER, id="otra"), True
        clock.t += 3600
        with self.assertRaises(CP.AccountError):
            a.access_token()
        self.assertEqual(CP.active_person(a).account_id, USER["id"])


if __name__ == "__main__":
    unittest.main()
