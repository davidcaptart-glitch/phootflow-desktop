"""De la clave a la licencia de la cuenta (D-463): al entrar con la cuenta, PhootFlow pasa solo a la licencia de la
cuenta si cubre todo lo que da la clave; la clave se guarda aparte; sin red o con error, nada cambia; nunca se pide
la prueba. Con un servidor de licencias simulado y una cuenta simulada."""
from __future__ import annotations

import http.server
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import derechos as D
import license as LIC
from tests.test_licencia_cuenta import SEED, TODO, Cuenta

CLAVE = "PF-AAAAA-BBBBB-CCCCC-DDDDD"


def leer() -> dict:
    with open(LIC.STORE, encoding="utf-8") as f:
        return json.load(f)


class Servidor(http.server.BaseHTTPRequestHandler):
    """La función «licencias»: qué da la clave (`clave`) y qué da la cuenta (`cuenta`): None = token v1."""
    pedidos: list = []
    clave: dict | None = TODO
    cuenta: dict | None = {}
    cuenta_caida = False

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Servidor.pedidos.append(body)
        now = int(time.time())
        cuenta = body.get("accion") == "cuenta"
        if cuenta and Servidor.cuenta_caida:
            return self._json(503, {"error": "caido"})
        der = Servidor.cuenta if cuenta else Servidor.clave
        datos = {"v": 2 if der is not None else 1, "clave": "PF-CUENT-00000-00000-00001" if cuenta else CLAVE,
                 "huella": body["huella"], "estado": "activa", "titular": "", "emitido": now,
                 "hasta": now + 7 * 86400, "producto": "escritorio"}
        if der is not None:
            datos.update(derechos=der, productos={}, uso=D.uso({"derechos": der}))
        if cuenta:
            datos["via"] = "cuenta"
        self._json(200, {"token": LIC.make_token(SEED, datos), "estado": "activa", "prueba": None})

    def log_message(self, *a):
        pass


class Pasar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cuenta = Cuenta("http://127.0.0.1:1")
        p = [mock.patch.object(LIC, "PUBLIC_KEY", LIC.ed25519_public(SEED).hex()),
             mock.patch.object(LIC, "STORE", os.path.join(self.tmp, "licencia.json")),
             mock.patch.dict(os.environ, {"PHOOTFLOW_LICENCIAS_URL": self.url}),
             mock.patch.object(LIC, "_PLACA", ["ab" * 32]),
             mock.patch.object(LIC, "_MONO", []),
             mock.patch.object(LIC, "_account", lambda: self.cuenta)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        Servidor.pedidos, Servidor.clave, Servidor.cuenta, Servidor.cuenta_caida = [], TODO, {}, False
        self.assertTrue(LIC.activate(CLAVE).ok)            # se trabaja con una clave de las de antes

    def entrar(self):
        self.cuenta.dentro = True

    def pedidos_cuenta(self):
        return [p for p in Servidor.pedidos if p.get("accion") == "cuenta"]

    # ---- pasa
    def test_pasa_si_la_cuenta_lo_cubre_todo(self):
        Servidor.cuenta = dict(TODO)
        self.entrar()
        st = LIC.after_sign_in()
        self.assertIsNotNone(st)
        self.assertEqual((st.ok, st.via), (True, "cuenta"))
        d = leer()
        self.assertEqual(d["clave"], "")
        self.assertEqual(d["anterior"]["clave"], CLAVE)    # la clave de antes, aparte, no se borra
        self.assertEqual(LIC.evaluate().via, "cuenta")
        self.assertEqual([p.get("prueba") for p in self.pedidos_cuenta()], [None])   # nunca pide la prueba (D-486)

    def test_desde_un_token_v1_solo_con_todo(self):
        Servidor.clave = None                              # token v1 = acceso completo
        self.assertTrue(LIC.activate(CLAVE).ok)
        todo3d = {D.env_grant(e): None for e in D.FREE_ENVIRONMENTS}
        Servidor.cuenta = dict({k: None for k, _, _ in D.GRANTS}, **todo3d)
        self.entrar()
        self.assertEqual(LIC.after_sign_in().via, "cuenta")

    def test_caso_de_david_founder_sin_3d_no_pasa(self):
        """Clave con token v1 y founder «todo» de hoy (los 21 derechos + jewelry y live, sin FORMS, SCULPT ni RENDER):
        FORMS, SCULPT y RENDER pasarían de completos a gratuita, así que se sigue con la clave."""
        Servidor.clave = None
        self.assertTrue(LIC.activate(CLAVE).ok)
        Servidor.cuenta = dict({k: None for k, _, _ in D.GRANTS}, **{"workspace.jewelry.access": None,
                                                                    "workspace.live.access": None})
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(leer()["clave"], CLAVE)
        self.assertIsNone(LIC.evaluate().derechos)

    def test_refresh_con_clave_mira_la_cuenta(self):
        Servidor.cuenta = dict(TODO)
        self.entrar()
        st = LIC.refresh()
        self.assertEqual(st.via, "cuenta")
        self.assertEqual(LIC.refresh().via, "cuenta")      # después sigue con la cuenta
        self.assertEqual(leer()["anterior"]["clave"], CLAVE)

    # ---- no pasa
    def test_no_pasa_a_la_gratuita(self):
        Servidor.cuenta = {}
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(leer()["clave"], CLAVE)
        self.assertEqual(LIC.evaluate().via, "")

    def test_no_pasa_si_falta_un_derecho(self):
        Servidor.cuenta = {k: v for k, v in TODO.items() if k != D.env_grant("fashion")}
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(leer()["clave"], CLAVE)

    def test_no_pasa_si_vence_antes(self):
        Servidor.cuenta = {k: int(time.time()) + 30 * 86400 for k in TODO}   # la clave no vence
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())

    def test_desde_un_token_v1_no_pasa_con_menos(self):
        Servidor.clave = None
        self.assertTrue(LIC.activate(CLAVE).ok)
        Servidor.cuenta = dict(TODO)                       # los 7 módulos, pero sin IA, espacios, etc.
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(LIC.evaluate().derechos, None)

    def test_sin_red_se_queda_como_esta(self):
        Servidor.cuenta, Servidor.cuenta_caida = dict(TODO), True
        self.entrar()
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(leer()["clave"], CLAVE)
        self.assertTrue(LIC.refresh().ok)

    def test_sin_sesion_no_pregunta(self):
        Servidor.cuenta = dict(TODO)
        self.assertIsNone(LIC.after_sign_in())
        self.assertEqual(self.pedidos_cuenta(), [])

    def test_entrar_con_la_cuenta_no_pierde_la_clave(self):
        """«Entrar con tu cuenta» con una clave que da más: se sigue con la clave y no se gasta la prueba."""
        Servidor.cuenta = {}
        st = LIC.activate_account(account=self.cuenta)
        self.assertEqual((st.ok, st.via), (True, ""))
        self.assertEqual(leer()["clave"], CLAVE)
        self.assertTrue(all("prueba" not in p for p in self.pedidos_cuenta()))

    # ---- covers, a mano
    def test_covers(self):
        hoy = time.time()
        ok = lambda der, **k: LIC.Estado(True, k.pop("codigo", "activa"), "", derechos=der,
                                         uso=None if der is None else D.uso({"derechos": der}), **k)
        self.assertTrue(LIC.covers(ok(TODO), ok(TODO)))
        self.assertFalse(LIC.covers(ok({}, codigo="gratuita"), ok(TODO)))
        self.assertTrue(LIC.covers(ok(TODO), LIC.Estado(False, "vencida", "")))
        self.assertFalse(LIC.covers(LIC.Estado(False, "vencida", ""), ok(TODO)))
        caduco = {D.env_grant("events"): hoy - 10}                 # lo que ya venció no cuenta
        self.assertTrue(LIC.covers(ok(TODO), ok(dict(TODO, **caduco))))
        self.assertTrue(LIC.covers(ok({k: hoy + 99 for k in TODO}), ok({k: hoy + 50 for k in TODO})))


class Plan(unittest.TestCase):
    """Lo que se enseña de la licencia: lo contratado, nunca la clave."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        x = mock.patch.object(LIC, "STORE", os.path.join(self.tmp, "licencia.json"))
        x.start()
        self.addCleanup(x.stop)

    def st(self, der, productos=None, via="", **k):
        return LIC.Estado(True, k.pop("codigo", "activa"), "", clave="PF-CLAVE-DE-ANTES-1234", derechos=der,
                          productos=productos, uso=None if der is None else D.uso({"derechos": der}), via=via, **k)

    def test_textos(self):
        dia = time.mktime((2027, 3, 12, 12, 0, 0, 0, 0, -1))
        self.assertEqual(LIC.plan(self.st(None)), ["Todo incluido"])
        self.assertEqual(LIC.plan(self.st({}, codigo="gratuita", via="cuenta")), ["Gratuita"])
        todo = {c: None for c, _, _ in D.GRANTS}
        self.assertEqual(LIC.plan(self.st(todo, {}, via="cuenta")), ["Todo incluido"])      # founder «todo»
        pho = {D.env_grant(e): dia for e in ("events", "studio", "edits")}
        self.assertEqual(LIC.plan(self.st(pho, {"PF-PHO": dia})), ["Photography · hasta el 12/03/2027"])
        self.assertEqual(LIC.plan(self.st(todo, {"PF-ALL": None, "PF-PHO": None})), ["Todo incluido"])
        self.assertEqual(LIC.plan(self.st(pho, {}, via="cuenta")), ["Photography · hasta el 12/03/2027"])
        self.assertEqual(LIC.plan(LIC.Estado(False, "vencida", "Conéctate.")), ["Conéctate."])
        for linea in sum((LIC.plan(self.st(d, p)) for d, p in ((None, None), (pho, {"PF-PHO": dia}))), []):
            self.assertNotIn("PF-CLAVE", linea)

    def test_prueba(self):
        with open(LIC.STORE, "w", encoding="utf-8") as f:
            json.dump({"prueba": "empezada"}, f)
        dia = time.time() + 20 * 86400
        st = self.st({D.env_grant(e): dia for e in D.ENVIRONMENTS}, {}, via="cuenta")
        self.assertTrue(LIC.plan(st)[0].startswith("Prueba gratuita · hasta el "))

    def test_la_clave_solo_con_las_de_antes(self):
        self.assertTrue(LIC.shows_key(self.st(None)))
        self.assertFalse(LIC.shows_key(self.st({}, {}, via="cuenta")))


if __name__ == "__main__":
    unittest.main()
