"""Licencia con la cuenta PHOOTFLOW (fase 5, D-290) en el programa: entrar sin clave, sin prueba (D-486; antes, una por PC (la
decide el servidor), la versión gratuita que sigue sin conexión, la señal 2 del equipo (la placa) y el reloj
congelado. Con un servidor de licencias simulado y una cuenta simulada (sin navegador ni red de verdad)."""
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
import entitlements
import license as LIC

SEED = bytes(range(32))
TODO = {D.env_grant(e): None for e in D.ENVIRONMENTS}


def leer() -> dict:
    with open(LIC.STORE, encoding="utf-8") as f:
        return json.load(f)


class Servidor(http.server.BaseHTTPRequestHandler):
    """La función «licencias»: el camino de la clave y el de la cuenta (`accion: cuenta`)."""
    pedidos: list = []
    pruebas: set = set()            # huellas (1 o 2) que ya probaron: así lo recuerda el servidor
    pagado = False
    caido = False
    rechazar = 0                    # cuántas veces contestar 401 antes de aceptar el token
    gratuito = None                 # el entorno gratuito elegido (D-484); None = sin regla (como siempre)
    regla = False                   # ¿aplica el servidor la regla de un solo entorno?
    pronto = None                   # epoch hasta el que no se puede cambiar

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        body["_auth"] = self.headers.get("Authorization")
        Servidor.pedidos.append(body)
        if Servidor.caido:
            return self._json(503, {"error": "caido"})
        now = int(time.time())
        datos = {"v": 2, "clave": "PF-CUENT-00000-00000-00001", "huella": body["huella"], "estado": "activa",
                 "titular": "", "emitido": now, "hasta": now + 7 * 86400, "caduca": None, "producto": "escritorio",
                 "licencia": "escritorio"}
        if body.get("accion") not in ("cuenta", "entorno"):
            datos.update(derechos=TODO, productos={"PF-ALL": None}, uso=D.uso({"derechos": TODO}))
            return self._json(200, {"token": LIC.make_token(SEED, datos), "estado": "activa"})
        if getattr(Servidor, "segundo", False):
            return self._json(403, {"error": "segundo_factor", "paso": "codigo"})
        if Servidor.rechazar:
            Servidor.rechazar -= 1
            return self._json(401, {"error": "sin_sesion"})
        if body["_auth"] != "Bearer bueno":
            return self._json(401, {"error": "sin_sesion"})
        prueba = None                                   # D-486: el servidor ya no da la prueba
        if body.get("accion") == "entorno":
            if not Servidor.regla:
                return self._json(409, {"error": "no_disponible"})
            if Servidor.pronto:
                return self._json(409, {"error": "pronto", "desde": Servidor.pronto})
            Servidor.gratuito = body["entorno"]
        completo = Servidor.pagado
        der = {k: now + 30 * 86400 for k in TODO} if completo else {}
        regla = {"gratuito": Servidor.gratuito, "turnos": {"actual": Servidor.gratuito}} if Servidor.regla else None
        datos.update(derechos=der, productos={}, uso=D.uso({"derechos": der}, regla), via="cuenta",
                     modo="completo" if completo else "gratuita")
        self._json(200, {"token": LIC.make_token(SEED, datos), "estado": "activa",
                         "modo": datos["modo"], "motivo": None, "prueba": prueba})

    def log_message(self, *a):
        pass


class Cuenta:
    """Lo que license.py usa de cuenta_phootflow.Account."""
    def __init__(self, server):
        self.server = server
        self.dentro = False
        self.forzados = 0

    def enabled(self):
        return True

    def status(self):
        import cuenta_phootflow as CP
        return CP.SIGNED_IN if self.dentro else CP.SIGNED_OUT

    def sign_in(self, timeout=0, cancel=None):
        self.dentro = True

    def access_token(self, force=False):
        self.forzados += bool(force)
        return "bueno"


class Base(unittest.TestCase):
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
        p = [mock.patch.object(LIC, "PUBLIC_KEY", LIC.ed25519_public(SEED).hex()),
             mock.patch.object(LIC, "STORE", os.path.join(self.tmp, "licencia.json")),
             mock.patch.dict(os.environ, {"PHOOTFLOW_LICENCIAS_URL": self.url}),
             mock.patch.object(LIC, "_PLACA", ["ab" * 32]),
             mock.patch.object(LIC, "_MONO", [])]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        self.cuenta = Cuenta("http://127.0.0.1:1")
        Servidor.pedidos, Servidor.pruebas, Servidor.pagado = [], set(), False
        Servidor.gratuito, Servidor.regla, Servidor.pronto, Servidor.caido = None, False, None, False
        Servidor.segundo = False
        Servidor.caido, Servidor.rechazar = False, 0

    def con_cuenta(self):
        x = mock.patch.object(LIC, "_account", lambda: self.cuenta)
        x.start()
        self.addCleanup(x.stop)



class LicenciaCuenta(Base):
    # ---- sin cuenta configurada, nada cambia
    def test_sin_cuenta_todo_como_siempre(self):
        self.assertFalse(LIC.account_available())          # sin cuenta.json en %APPDATA% de las pruebas
        self.assertEqual(LIC.refresh().codigo, "sin_licencia")
        st = LIC.activate("PF-AAAAA-BBBBB-CCCCC-DDDDD")
        self.assertEqual((st.ok, st.via), (True, ""))
        self.assertEqual(Servidor.pedidos[-1]["huella2"], "ab" * 32)   # la placa viaja también con la clave
        self.assertNotIn("accion", Servidor.pedidos[-1])
        # con la clave, un token vencido sigue siendo «vencida» (no pasa a gratuita)
        self.assertEqual(LIC.evaluate(ahora=time.time() + 8 * 86400).codigo, "vencida")

    # ---- entrar con la cuenta
    def test_sin_prueba_se_entra_en_la_gratuita(self):
        """D-486: ya no se pide la prueba con todo abierto; se entra en la versión gratuita."""
        self.con_cuenta()
        st = LIC.activate_account()
        self.assertTrue(self.cuenta.dentro)                 # abrió el navegador (simulado)
        self.assertEqual((st.ok, st.codigo, st.via, st.prueba), (True, "gratuita", "cuenta", None))
        p = Servidor.pedidos[-1]
        self.assertEqual((p["accion"], p["huella2"], p["_auth"]), ("cuenta", "ab" * 32, "Bearer bueno"))
        self.assertNotIn("prueba", p)
        self.assertNotIn("clave", p)
        self.assertNotIn("prueba_pedida", leer())
        LIC.refresh()
        self.assertNotIn("prueba", Servidor.pedidos[-1])

    def test_segundo_paso_se_explica(self):
        """Un 403 por la verificación en dos pasos no dice que la cuenta no está activa."""
        self.con_cuenta()
        LIC.activate_account()
        Servidor.segundo = True
        with self.assertRaises(LIC.ErrorLicencia) as c:
            LIC._online_account()
        self.assertIn("dos pasos", str(c.exception))
        self.assertNotIn("no está activa", str(c.exception))
        self.assertEqual(Servidor.pedidos[-1].get("dos_pasos"), 1)   # dice que sabe del código (si no, «actualizar»)

    def test_elegir_el_entorno_gratuito(self):
        """D-484/D-485: se elige en el servidor y el token nuevo lo trae; el «no» se dice con su fecha."""
        self.con_cuenta()
        LIC.activate_account()
        with self.assertRaises(LIC.ErrorLicencia) as c:            # la regla aún apagada en el servidor
            LIC.choose_environment("PF-PHO")
        self.assertIn("como hasta ahora", str(c.exception))
        Servidor.regla = True
        st = LIC.refresh()
        self.assertEqual(entitlements.from_estado(st).state("events"), "cerrado")   # sin elegir, nada abierto
        st = LIC.choose_environment("PF-PHO")
        p = Servidor.pedidos[-1]
        self.assertEqual((p["accion"], p["entorno"], p["quedarse"]), ("entorno", "PF-PHO", False))
        E = entitlements.from_estado(st)
        self.assertEqual((E.state("events"), E.state("graphics")), ("gratuita", "cerrado"))
        self.assertEqual(E.free_info()["gratuito"], "PF-PHO")
        self.assertEqual(entitlements.from_estado(LIC.evaluate()).free_info()["gratuito"], "PF-PHO")   # guardado
        Servidor.pronto = time.time() + 20 * 86400
        with self.assertRaises(LIC.ErrorLicencia) as c:
            LIC.choose_environment("PF-CRV")
        self.assertIn(time.strftime("%d/%m/%Y", time.localtime(Servidor.pronto)), str(c.exception))
        Servidor.caido = True
        with self.assertRaises(LIC.ErrorLicencia) as c:
            LIC.choose_environment("PF-CRV")
        self.assertIn("conexión", str(c.exception))
        self.assertEqual(entitlements.from_estado(LIC.evaluate()).free_info()["gratuito"], "PF-PHO")  # sigue valiendo

    def test_gratuita_sigue_sin_conexion(self):
        self.con_cuenta()
        Servidor.pruebas.add(LIC.fingerprint())
        st = LIC.activate_account()
        self.assertEqual((st.ok, st.codigo, st.gratuita), (True, "gratuita", True))
        Servidor.caido = True
        self.assertEqual(LIC.refresh().codigo, "gratuita")
        lejos = LIC.evaluate(ahora=time.time() + 90 * 86400)              # vencido: sigue en gratuita
        self.assertEqual((lejos.ok, lejos.codigo, lejos.derechos), (True, "gratuita", {}))

    def test_de_pago_con_la_cuenta_vencido_baja_a_gratuita(self):
        self.con_cuenta()
        Servidor.pagado = True
        st = LIC.activate_account()
        self.assertEqual((st.codigo, st.gratuita), ("activa", False))
        e = entitlements.from_estado(st)
        self.assertEqual(e.mode("events"), "completo")
        lejos = LIC.evaluate(ahora=time.time() + 30 * 86400)
        self.assertEqual((lejos.ok, lejos.codigo), (True, "gratuita"))
        self.assertEqual(entitlements.from_estado(lejos).mode("events"), "gratuita")
        atras = LIC.evaluate(ahora=time.time() - 5 * 86400)               # reloj atrasado: tampoco da lo pagado
        self.assertEqual((atras.codigo, atras.derechos), ("gratuita", {}))

    def test_token_rechazado_se_renueva_una_vez(self):
        self.con_cuenta()
        Servidor.rechazar = 1
        self.assertTrue(LIC.activate_account().ok)
        self.assertEqual(self.cuenta.forzados, 1)
        Servidor.rechazar = 5
        with self.assertRaisesRegex(LIC.ErrorLicencia, "Entra otra vez"):
            LIC.activate_account()
        self.assertEqual(self.cuenta.forzados, 2)                         # nunca en bucle

    def test_sin_red_al_entrar(self):
        self.con_cuenta()
        Servidor.caido = True
        with self.assertRaisesRegex(LIC.ErrorLicencia, "conexión"):
            LIC.activate_account()

    # ---- el reloj y la placa
    def test_reloj_congelado_se_nota(self):
        LIC.activate("PF-AAAAA-BBBBB-CCCCC-DDDDD")
        d = leer()
        congelado = time.time()
        LIC._MONO[:] = [(time.monotonic() - 30 * 3600, congelado)]       # el programa lleva 30 h abierto
        self.assertGreater(LIC._visto(d, congelado), congelado + 29 * 3600)
        d["visto"] = LIC._visto(d, congelado)
        self.assertEqual(LIC.evaluate(d, ahora=congelado).codigo, "reloj")

    def test_placa_de_relleno_no_cuenta(self):
        casos = {"03000200-0400-0500-0006-000700080009": "", "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF": "",
                 "": "", "1111": "", "11111111-1111-1111-1111-111111111111": "",
                 "4C4C4544-0042-3510-8051-B4C04F4E3732": "x"}
        for uuid_, esperado in casos.items():
            with mock.patch.object(LIC, "_PLACA", []), mock.patch.object(LIC, "_smbios_uuid", lambda u=uuid_: u):
                h = LIC.fingerprint2()
                if esperado:
                    self.assertRegex(h, "^[0-9a-f]{64}$")
                    self.assertNotIn("4C4C", h.upper())                   # nunca en claro
                else:
                    self.assertEqual(h, "", uuid_)

    def test_placa_de_este_pc(self):
        u = LIC._smbios_uuid()
        if os.name == "nt":
            self.assertRegex(u, r"^([0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12})?$")

    # ---- avisos
    def test_la_gratuita_no_pide_renovar(self):
        import settings_link
        self.con_cuenta()
        Servidor.pruebas.add(LIC.fingerprint())
        LIC.activate_account()
        avisos = settings_link.notices(self.tmp, now=time.time() + 6 * 86400)
        self.assertFalse([n for n in avisos if n.id.startswith("license.")])


@unittest.skipIf(os.environ.get("QT_QPA_PLATFORM") not in (None, "offscreen"), "solo offscreen")
class VentanaCuenta(Base):
    """El botón «Entrar con tu cuenta PhootFlow» de la ventana de activación."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_boton_solo_con_cuenta(self):
        A, _ = LIC._dialog_classes()
        self.assertIsNone(A(LIC.evaluate()).b_account)
        self.con_cuenta()
        dlg = A(LIC.evaluate())
        self.assertIsNotNone(dlg.b_account)
        dichos = []
        dlg._tell = dichos.append
        dlg.do_account()
        from PySide6.QtCore import QCoreApplication
        fin = time.time() + 10
        while dlg.result() == 0 and time.time() < fin:
            QCoreApplication.processEvents()
            time.sleep(0.02)
        self.assertEqual(dlg.result(), 1)                                 # aceptada: la licencia vale
        self.assertTrue(dichos and "prueba" not in dichos[0].lower())       # D-486: entra en la gratuita, sin prueba
        self.assertEqual(LIC.evaluate().via, "cuenta")


if __name__ == "__main__":
    unittest.main()
