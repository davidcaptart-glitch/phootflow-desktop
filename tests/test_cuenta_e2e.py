"""Recorrido de punta a punta de la cuenta PHOOTFLOW (D-261, punto 4), con el servidor falso:

registro en la web → confirmar con el enlace del correo → Mi cuenta → salir y entrar → recuperar la contraseña →
entrar desde el programa (Ajustes › Cuenta, `cuenta_ui`, el navegador pulsa «Permitir») → ver el PC en Dispositivos
con su equipo de licencia → cerrar su sesión desde la web → el programa lo nota («Tu sesión ya no es válida»).

Piezas de verdad: la web compilada (`PhootFlow-Mobile/apps/cuenta`, con Vite), Edge sin ventana conducido por CDP
(`tests/e2e_cuenta.mjs`, sin dependencias), `cuenta_phootflow` y `cuenta_ui` (Qt offscreen). Simulado: el servidor
(`tests/fake_cuenta_web.py`, con la forma de Supabase Auth y de las funciones `cuenta` y `tienda`).

Se salta si falta Edge, Node o la otra carpeta. Con PF_E2E_CAPTURAS=<carpeta> guarda capturas de cada pantalla.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

MOBILE = os.path.join(os.path.dirname(ROOT), "PhootFlow-Mobile")
WEBAPP = os.path.join(MOBILE, "apps", "cuenta")
EDGE = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), None)
NODE = shutil.which("node")
VITE = os.path.join(MOBILE, "node_modules", ".bin", "vite.cmd" if os.name == "nt" else "vite")
SKIP = ("sin Edge" if not EDGE else "sin Node" if not NODE else
        "sin PhootFlow-Mobile/apps/cuenta" if not os.path.isdir(WEBAPP) or not os.path.exists(VITE) else "")


class _Spa(http.server.SimpleHTTPRequestHandler):
    """Estático con vuelta a index.html (lo que hace public/_redirects en Cloudflare Pages)."""

    def send_head(self):
        path = self.translate_path(self.path.split("?")[0].split("#")[0])
        if not os.path.exists(path):
            self.path = "/index.html"
        return super().send_head()

    def log_message(self, *a):
        pass


class _Quiet(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):      # Edge corta conexiones al cerrar: no es un fallo
        pass


@unittest.skipIf(SKIP, SKIP)
class Recorrido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fake_cuenta_web import FakeCuenta
        cls.tmp = tempfile.mkdtemp(prefix="cuenta_e2e_")
        dist = os.path.join(cls.tmp, "dist")
        # el puerto lo da el sistema al abrir (antes se elegía uno libre y se abría después: otro podía cogerlo)
        cls.httpd = _Quiet(("127.0.0.1", 0), functools.partial(_Spa, directory=dist))
        cls.web_port = cls.httpd.server_address[1]
        cls.web = f"http://127.0.0.1:{cls.web_port}"
        cls.fake = FakeCuenta(cls.web)
        env = dict(os.environ, VITE_CUENTA_SERVER=cls.fake.url)
        r = subprocess.run([VITE, "build", "--outDir", dist, "--emptyOutDir", "--logLevel", "error"], cwd=WEBAPP,
                           env=env, capture_output=True, text=True, timeout=180, shell=os.name == "nt")
        if r.returncode != 0:
            raise RuntimeError("la web no compila: " + r.stderr[-2000:])
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        perfil = os.path.join(cls.tmp, "edge")
        cls.edge = subprocess.Popen([EDGE, "--headless=new", "--remote-debugging-port=0",   # puerto del sistema
                                     f"--user-data-dir={perfil}", "--no-first-run",
                                     "--disable-extensions", "--disable-sync", "about:blank"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import urllib.request
        cls.cdp = None
        fin = time.monotonic() + 60
        while time.monotonic() < fin:
            try:
                with open(os.path.join(perfil, "DevToolsActivePort"), encoding="utf-8") as f:
                    cls.cdp = int(f.readline().strip())
                urllib.request.urlopen(f"http://127.0.0.1:{cls.cdp}/json/version", timeout=2).read()
                break
            except (OSError, ValueError):
                time.sleep(0.2)
        else:
            raise RuntimeError("Edge no abrió su puerto de depuración en 60 s")
        cls.fallos = os.path.join(tempfile.gettempdir(), "cuenta_e2e_fallos")   # capturas si un paso falla
        os.makedirs(cls.fallos, exist_ok=True)
        cls.capturas = os.environ.get("PF_E2E_CAPTURAS") or ""
        if cls.capturas:
            os.makedirs(cls.capturas, exist_ok=True)
        cls.correo, cls.clave = "lucia@ejemplo.test", "una frase larga de prueba"

    @classmethod
    def tearDownClass(cls):
        cls.edge.terminate()
        try:
            cls.edge.wait(10)
        except subprocess.TimeoutExpired:
            cls.edge.kill()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.fake.close()
        shutil.rmtree(cls.tmp, True)

    def paso(self, cual: str, **args) -> dict:
        args = {"web": self.web, "servidor": self.fake.url, "capturas": self.capturas, "fallos": self.fallos, **args}
        r = subprocess.run([NODE, os.path.join(HERE, "e2e_cuenta.mjs"), str(self.cdp), cual, json.dumps(args)],
                           capture_output=True, text=True, encoding="utf-8", timeout=300)
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            self.fail(f"{cual}: {r.stdout[-500:]} {r.stderr[-1500:]}")
        self.assertNotIn("error", out, f"paso {cual}: {out.get('error')}"
                         + (f" · captura: {out['captura']}" if out.get("captura") else ""))
        return out

    def guion(self, *pasos, movil: bool = False) -> dict:
        return self.paso("guion", pasos=[list(x) for x in pasos], movil=movil)

    def invitar(self, correo: str, **extra) -> str:
        import urllib.request
        req = urllib.request.Request(self.fake.url + "/__falso/founder", method="POST",
                                     data=json.dumps({"correo": correo, **extra}).encode(),
                                     headers={"content-type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=10).read())["enlace"]

    def test_founder(self):
        """D-272: la invitación founder desde el correo, con otra cuenta, con la suya, en Mi cuenta y los casos que
        no valen (caducada, ya usada, retirada, enlace roto) y por el registro."""
        f = self.fake
        for c in ("marta@ejemplo.test", "otro@ejemplo.test"):
            if c not in f.by_email:
                f._add_user(c, self.clave, confirmed=True)
        enlace = self.invitar("marta@ejemplo.test", nombres=["Photography", "Creative"], hasta="2027-12-31T23:59:59Z")
        entrar = lambda correo: (("ver", "Olvidaste"), ("rellenar", "Correo", correo), ("rellenar", "Contraseña", self.clave),
                                 ("pulsar", "Entrar"))
        # 1. Sin sesión: la invitación, y el token fuera de la barra
        r = self.guion(("salir",), ("ir", enlace), ("ver", "Te invitamos a PhootFlow como founder"), ("url",),
                       ("captura", "f01_invitacion"))
        self.assertTrue(r["urls"][0].endswith("/founder"), r["urls"])
        # 2. Entra con otra cuenta: la consulta (014) ya dice «es para otro correo», sin decir cuál y sin aceptar
        r = self.guion(("pulsar", "Entrar"), ("ver", "Entrar"), *entrar("otro@ejemplo.test"),
                       ("ver", "La invitación es para otro correo"), ("captura", "f03_otro_correo"), ("texto",))
        self.assertNotIn("marta@", r["textos"][0])
        # 3. Con la suya: antes de aceptar ya ve qué incluye, hasta cuándo y hasta cuándo vale el enlace; luego acepta
        r = self.guion(("pulsar", "Entrar con otra cuenta"), ("ver", "Entrar"), *entrar("marta@ejemplo.test"),
                       ("ver", "Aceptar la invitación"), ("ver", "Puedes aceptarla hasta el"), ("texto",),
                       ("captura", "f02_aceptar"))
        self.assertIn("Photography y Creative", r["textos"][0])
        self.assertIn("31 de diciembre de 2027", r["textos"][0])
        self.assertFalse(f.founders[enlace.split("t=", 1)[1]]["cuenta"])        # mirar no acepta
        r = self.guion(("pulsar", "Aceptar la invitación"),
                       ("ver", "Bienvenido a PhootFlow como founder"), ("captura", "f04_aceptada"), ("texto",))
        self.assertIn("Photography y Creative", r["textos"][0])
        self.assertIn("31 de diciembre", r["textos"][0])
        self.assertIn("Gratis, sin tarjeta", r["textos"][0])
        # 4. Mi cuenta: el bloque Founder en Perfil y la fila de Licencias (de licencias-web)
        self.guion(("ir", "/perfil"), ("ver", "Eres founder de PhootFlow"), ("captura", "f05_mi_cuenta"),
                   ("ir", "/licencias"), ("ver", "Founder"))
        self.guion(("ir", "/perfil"), ("ver", "Eres founder de PhootFlow"), ("captura", "f05m_mi_cuenta_movil"), movil=True)
        # 5. El mismo enlace otra vez: con su cuenta, «ya eras»; con otra, ya usada
        self.guion(("ir", enlace), ("ver", "Ya eras founder de PhootFlow"))
        self.guion(("salir",), ("ir", enlace), ("ver", "Te invitamos"), ("pulsar", "Entrar"), ("ver", "Entrar"),
                   *entrar("otro@ejemplo.test"), ("ver", "Esta invitación ya se aceptó"), ("captura", "f06_usada"))
        # 6. Caducada, retirada y enlace roto
        self.guion(("ir", self.invitar("otro@ejemplo.test", caduca_dias=-1)), ("ver", "Esta invitación caducó"),
                   ("captura", "f07_caducada"))
        ret = self.invitar("otro@ejemplo.test")
        self.invitar_retirar(ret)
        self.guion(("ir", ret), ("ver", "Esta invitación ya no está disponible"),
                   ("captura", "f08_retirada"))
        self.guion(("ir", "/founder?t=roto"), ("ver", "Este enlace de invitación no vale"), ("captura", "f09_no_vale"))
        self.guion(("ir", "/founder"), ("ver", "Abre la invitación desde tu correo"))
        # 7. Por el registro: crear la cuenta con ese correo, confirmar y seguir con la invitación
        nueva = self.invitar("nuevo@ejemplo.test", nombres=["Todo PhootFlow"])
        r = self.guion(("salir",), ("ir", nueva), ("ver", "Te invitamos"), ("captura", "f01m_invitacion_movil"),
                       ("pulsar", "Crear la cuenta"), ("ver", "Crea tu cuenta PhootFlow"),
                       ("rellenar", "Correo", "nuevo@ejemplo.test"), ("rellenar", "Contraseña", self.clave),
                       ("marcar", "Acepto las"), ("pulsar", "Crear cuenta"), ("ver", "Revisa tu correo"),
                       ("correo", "nuevo@ejemplo.test", "signup"), ("ver", "Seguir con tu invitación founder"),
                       ("pulsar", "Seguir con tu invitación founder"), ("pulsar", "Aceptar la invitación"),
                       ("ver", "Bienvenido a PhootFlow como founder"), ("captura", "f04m_aceptada_movil"), ("texto",),
                       ("salir",), movil=True)
        self.assertIn("Sin fecha de fin", r["textos"][0])

    def test_dos_pasos(self):
        """D-491: activar con el QR y guardar los 10 códigos; entrar otra vez pide el código (y el servidor también);
        «Permitir» al programa con el código y su sesión vale; un código de recuperación (una vez) obliga a poner
        móvil nuevo; la retirada sin nada se para con el enlace del correo y, pasados los días, se completa."""
        import base64, hashlib
        f = self.fake
        correo = "dos@ejemplo.test"
        if correo not in f.by_email:
            f._add_user(correo, self.clave, confirmed=True)
        entrar = (("salir",), ("ir", "/entrar"), ("ver", "Olvidaste"), ("rellenar", "Correo", correo),
                  ("rellenar", "Contraseña", self.clave), ("pulsar", "Entrar"))
        # 1. Activar desde Seguridad: QR, código y los 10 códigos una vez
        r = self.guion(*entrar, ("ver", "Lo que pones aquí es privado"), ("ir", "/seguridad"),
                       ("ver", "Verificación en dos pasos"), ("pulsar", "Activar", "Verificación en dos pasos"),
                       ("ver", "Activa la verificación"), ("captura", "d01_activar"), ("totp", correo),
                       ("pulsar", "Activar"), ("ver", "Guarda tus 10 códigos"), ("captura", "d02_codigos"), ("texto",),
                       ("marcar", "Los he guardado"), ("pulsar", "Seguir"), ("ver", "te quedan 10 códigos"))
        import re
        codigos = re.findall(r"\b[A-Z2-9]{5}-[A-Z2-9]{5}\b", r["textos"][0])
        self.assertEqual(len(codigos), 10, r["textos"][0][:600])
        uid = f.by_email[correo]

        def token_sin_codigo() -> str:
            return f.handle("POST", "/auth/v1/token", {"grant_type": "password"},
                            {"email": correo, "password": self.clave}, "")[1]["access_token"]
        # 2. El servidor lo exige: una sesión nueva sin código no ve el perfil
        st, body = f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, token_sin_codigo())
        self.assertEqual((st, body.get("error"), body.get("paso")), (403, "segundo_factor", "codigo"))
        # 3. Entrar otra vez en la web: el código, y sigue
        self.guion(*entrar, ("ver", "Pon el código"), ("captura", "d03_pon_el_codigo"), ("totp", correo),
                   ("pulsar", "Seguir"), ("ver", "Lo que pones aquí es privado"))
        # 4. «Permitir» al programa: primero el código; la sesión del programa vale sin pedirlo otra vez
        recibido: list = []

        class _Vuelta(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                recibido.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write("Ya puedes volver a PhootFlow".encode())

            def log_message(self, *a):
                pass
        vuelta = _Quiet(("127.0.0.1", 0), _Vuelta)
        threading.Thread(target=vuelta.serve_forever, daemon=True).start()
        try:
            ru = f"http://127.0.0.1:{vuelta.server_address[1]}/callback"
            v = "v" * 50
            ch = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
            st, loc = f.handle("GET", "/auth/v1/oauth/authorize", {"client_id": "phootflow-desktop", "redirect_uri": ru,
                               "state": "s1", "code_challenge": ch, "code_challenge_method": "s256",
                               "response_type": "code"}, {}, "")
            self.guion(*entrar, ("ver", "Pon el código"), ("ir", loc["__location__"]), ("ver", "Pon el código"),
                       ("totp", correo), ("pulsar", "Seguir"), ("ver", "quiere entrar en tu cuenta"),
                       ("pulsar", "Permitir"), ("ver", "Ya puedes volver a PhootFlow"))
        finally:
            vuelta.shutdown()
            vuelta.server_close()
        vuelto = [urllib.parse.parse_qs(urllib.parse.urlparse(x).query) for x in recibido]
        code = next((q["code"][0] for q in vuelto if "code" in q), None)
        self.assertTrue(code, recibido)
        # G2: quien tenga la contraseña y abra una sesión justo ahora no se queda el «Permitir»
        intruso = token_sin_codigo()
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "programa_vincular",
                                  "codigo": "otro-codigo-cualquiera"}, intruso)[1].get("vinculado"), False)
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, intruso)[0], 403)
        st, tok = f.handle("POST", "/auth/v1/oauth/token", {}, {"grant_type": "authorization_code", "code": code,
                           "redirect_uri": ru, "client_id": "phootflow-desktop", "code_verifier": v}, "")
        self.assertEqual(st, 200)
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, tok["access_token"])[0], 403)
        vin = f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "programa_vincular", "codigo": code},
                       tok["access_token"])[1]                     # lo que hace el programa al volver
        self.assertEqual(vin.get("vinculado"), True)
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, tok["access_token"])[0], 200)
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "programa_vincular", "codigo": code},
                                  intruso)[1].get("vinculado"), False)          # una vez, y de esa sesión
        # 4b. Entrar otra vez desde el programa: Auth recuerda el «Permitir» y aprueba sola; la sesión nueva vale (G1)
        recibido.clear()
        vuelta = _Quiet(("127.0.0.1", 0), _Vuelta)
        threading.Thread(target=vuelta.serve_forever, daemon=True).start()
        try:
            ru = f"http://127.0.0.1:{vuelta.server_address[1]}/callback"
            st, loc = f.handle("GET", "/auth/v1/oauth/authorize", {"client_id": "phootflow-desktop", "redirect_uri": ru,
                               "state": "s2", "code_challenge": ch, "code_challenge_method": "s256",
                               "response_type": "code"}, {}, "")
            self.guion(("ir", loc["__location__"]), ("ver", "Ya puedes volver a PhootFlow"))
        finally:
            vuelta.shutdown()
            vuelta.server_close()
        code = next((urllib.parse.parse_qs(urllib.parse.urlparse(x).query).get("code", [None])[0] for x in recibido), None)
        self.assertTrue(code, recibido)
        st, tok = f.handle("POST", "/auth/v1/oauth/token", {}, {"grant_type": "authorization_code", "code": code,
                           "redirect_uri": ru, "client_id": "phootflow-desktop", "code_verifier": v}, "")
        self.assertEqual(st, 200)
        f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "programa_vincular", "codigo": code}, tok["access_token"])
        self.assertEqual(f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, tok["access_token"])[0], 200)
        # 5. Sin el móvil: un código guardado (en minúsculas vale), y luego hay que poner móvil nuevo
        self.guion(*entrar, ("ver", "Pon el código"), ("pulsar", "Usar un código de recuperación"),
                   ("rellenar", "Código", "NOVALE-0000"), ("pulsar", "Usar el código"), ("ver", "no vale o ya se usó"),
                   ("rellenar", "Código", codigos[0].lower()), ("pulsar", "Usar el código"),
                   ("ver", "Pon tu móvil nuevo"), ("captura", "d04_movil_nuevo"))
        st, body = f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, token_sin_codigo())
        self.assertEqual((st, body.get("paso")), (403, "recuperar"))       # otra sesión, ni el perfil (G4)
        r = self.guion(("totp", correo), ("pulsar", "Activar"), ("ver", "Guarda tus 10 códigos"), ("texto",),
                       ("marcar", "Los he guardado"), ("pulsar", "Seguir"), ("ver", "Lo que pones aquí es privado"))
        nuevos = re.findall(r"\b[A-Z2-9]{5}-[A-Z2-9]{5}\b", r["textos"][0])
        self.assertEqual(len(nuevos), 10)
        self.assertNotIn(codigos[0], nuevos)
        self.assertIn("codigo_recuperacion_usado", [e["tipo"] for e in f.users[uid]["eventos"]])
        # 5b. A mitad de otra recuperación se pierde la sesión (salir, borrar el navegador…): al volver a entrar hay
        # salida (G4) y, mientras, otra sesión con la contraseña que pone su móvil no se queda la cuenta (G3)
        self.guion(*entrar, ("ver", "Pon el código"), ("pulsar", "Usar un código de recuperación"),
                   ("rellenar", "Código", nuevos[0]), ("pulsar", "Usar el código"), ("ver", "Pon tu móvil nuevo"))
        intruso = token_sin_codigo()
        fam_i = f.access[intruso]
        st, alta = f.handle("POST", "/auth/v1/factors", {}, {"factor_type": "totp"}, intruso)
        self.assertEqual(st, 200)                                         # Auth se lo deja: la cuenta no tiene móvil
        from fake_cuenta_web import _totp
        sec = next(x["secret"] for x in f.users[uid]["factors"] if x["id"] == alta["id"])
        st, tok_i = f.handle("POST", f"/auth/v1/factors/{alta['id']}/verify", {}, {"code": _totp(sec)}, intruso)
        self.assertEqual(st, 200)
        st, body = f.handle("POST", "/functions/v1/cuenta", {}, {"accion": "perfil"}, tok_i["access_token"])
        self.assertEqual((st, body.get("paso")), (403, "recuperar"))
        f.users[uid]["factors"] = [x for x in f.users[uid]["factors"] if x["id"] != alta["id"]]   # se fue (o lo quita)
        f.families[fam_i] = False
        self.guion(("salir",), *entrar, ("ver", "Termina de poner tu móvil nuevo"), ("captura", "d04b_a_medias"),
                   ("pulsar", "Usar un código de recuperación"), ("rellenar", "Código", nuevos[1]),
                   ("pulsar", "Usar el código"), ("ver", "Pon tu móvil nuevo"))
        r = self.guion(("totp", correo), ("pulsar", "Activar"), ("ver", "Guarda tus 10 códigos"), ("texto",),
                       ("marcar", "Los he guardado"), ("pulsar", "Seguir"), ("ver", "Lo que pones aquí es privado"))
        self.assertEqual(len(re.findall(r"\b[A-Z2-9]{5}-[A-Z2-9]{5}\b", r["textos"][0])), 10)
        # 6. Ni móvil ni códigos: pedirlo, pararlo con el enlace del correo; pedirlo otra vez y, pasados los días, hecho
        self.guion(*entrar, ("ver", "Pon el código"), ("pulsar", "No tengo el móvil ni los códigos"),
                   ("pulsar", "Pedir que se quite en 3 días"), ("ver", "Pedido."), ("captura", "d05_retirada_pedida"),
                   ("correo", correo, "retirada"), ("ver", "Tu verificación sigue igual"), ("url",),
                   ("captura", "d06_parada"))
        self.assertNotIn(uid, f.retiradas)
        self.guion(*entrar, ("ver", "Pon el código"), ("pulsar", "No tengo el móvil ni los códigos"),
                   ("pulsar", "Pedir que se quite en 3 días"), ("ver", "Pedido."))
        f.handle("POST", "/__falso/retirada_vencida", {}, {"correo": correo}, "")
        self.guion(("ir", "/codigo"), ("ver", "Pon el código"), ("pulsar", "No tengo el móvil ni los códigos"),
                   ("pulsar", "Quitar el móvil y poner otro"), ("ver", "Pon tu móvil nuevo"))
        self.assertFalse(f._verificados(uid))

    def invitar_retirar(self, enlace: str) -> None:
        import urllib.request
        req = urllib.request.Request(self.fake.url + "/__falso/founder", method="POST",
                                     data=json.dumps({"retirar": enlace.split("t=", 1)[1]}).encode(),
                                     headers={"content-type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()

    def test_recorrido_completo(self):
        from PySide6.QtWidgets import QApplication
        import cuenta_phootflow as CP
        import cuenta_ui as CU
        import license
        app = QApplication.instance() or QApplication([])

        # 1. Registro en la web, confirmar con el enlace del correo, Mi cuenta
        self.paso("registro", correo=self.correo, clave=self.clave, nombre="Lucía Foto")
        self.assertEqual(self.fake.users[self.fake.by_email[self.correo]]["perfil"]["nombre_publico"], "Lucía Foto")
        self.paso("salir_y_entrar", correo=self.correo, clave=self.clave)
        self.clave = "otra frase larga de prueba"
        self.paso("recuperar", correo=self.correo, clave=self.clave)

        # 2. Entrar desde el programa: Ajustes › Cuenta › «Iniciar sesión con PhootFlow»
        cfg = os.path.join(self.tmp, "programa")
        CP.write_config(cfg, self.fake.url)
        abiertas: list = []

        def navegador(url):                     # el «navegador del sistema» = este Edge; la persona pulsa Permitir
            abiertas.append(url)
            threading.Thread(target=lambda: abiertas.append(self.paso("permitir", url=url)), daemon=True).start()

        acc = CP.Account(cfg, browser=navegador)
        box = CU.AccountBox(cfg, acc, ask=lambda *a: True, open_url=lambda u: None)
        box.sign_in()
        fin = time.monotonic() + 60
        while (box.busy or acc.status() != CP.SIGNED_IN) and time.monotonic() < fin:
            app.processEvents()
            time.sleep(0.05)
        self.assertEqual(acc.status(), CP.SIGNED_IN, box.message)
        self.assertEqual(acc.person().email, self.correo)
        dev = acc.device()
        self.assertTrue(dev and dev["id"])

        # 3. El PC sale en Dispositivos de la web, con su equipo de la licencia (simulado, de licencias-web)
        equipo = license.machine_name()
        t = self.paso("dispositivos", equipo=equipo)["texto"]
        self.assertIn("PhootFlow para Windows", t)
        self.assertIn("Aquí", t)                                  # la propia web, marcada

        # 4. Cerrar su sesión desde la web → el programa lo nota
        t = self.paso("cerrar_ahi", equipo=equipo)["texto"]
        # cerrar la sesión no libera el equipo: el PC sigue como «Revocado» con su línea y «Liberar» (licencias-web §6.2)
        self.assertIn("Revocado", t)
        self.assertIn("Sigue ocupando un equipo de tu licencia", t)
        self.assertNotIn("Equipo sin cuenta", t)
        uid = self.fake.by_email[self.correo]
        self.fake.equipos[uid].append({"equipo_id": "5b0c7a7e-0000-4000-8000-00000000e001", "licencia": "PF-••••-7Q2K", "producto": "PHOOTFLOW COMPLETE",
                                       "dispositivo_id": None, "nombre": "Portátil viejo", "version": "0.3"})
        t = self.paso("liberar", equipo="Portátil viejo")["texto"]   # liberar, aparte (docs/licencias_web.md §6.2)
        self.assertNotIn("Portátil viejo", t)
        self.assertIn(equipo, t)
        box.check()
        fin = time.monotonic() + 60
        while acc.status() != CP.REVOKED and time.monotonic() < fin:
            app.processEvents()
            time.sleep(0.05)
        self.assertEqual(acc.status(), CP.REVOKED)
        for _ in range(20):
            app.processEvents()
            time.sleep(0.02)
        from PySide6.QtWidgets import QLabel
        self.assertIn("Tu sesión ya no es válida", " ".join(lb.text() for lb in box.findChildren(QLabel)))
        if self.capturas:
            box.resize(700, 360)
            box.grab().save(os.path.join(self.capturas, "p5_programa_lo_nota.png"))

    def test_teclado_y_pantallas(self):
        vistos = self.paso("teclado")["vistos"]
        etiquetas = [v[1] for v in vistos]
        for k in ("clave", "Olvidaste", "Entrar", "Enviarme un enlace"):   # el correo ya tiene el foco al abrir
            self.assertTrue(any(k in e for e in etiquetas), etiquetas)
        self.assertTrue(all(v[2] for v in vistos if v[0] in ("INPUT", "BUTTON")), vistos)    # el foco se ve
        if self.capturas:
            rutas = [["/entrar", "w10_entrar", "Entrar"], ["/confirmar?correo=ana%40ejemplo.test", "w11_confirmar", "Revisa"],
                     ["/enlace-caducado", "w12_caducado", "ya no sirve"],
                     ["/licencias", "w13_licencias", "Añadir una licencia"], ["/seguridad", "w14_seguridad", "Actividad reciente"],
                     ["/privacidad", "w15_privacidad", "Dar de baja la cuenta"]]
            self.paso("capturas", rutas=rutas)
            self.paso("capturas", rutas=[["/dispositivos", "m02_dispositivos_movil", "Dónde has entrado"]], movil=True)
            self.paso("capturas", rutas=[["/registro", "m01_registro_movil", "Crea tu cuenta"]], movil=True)


    def test_tienda(self):
        """Precios, Compra y Licencias (D-274, lámina WebPrecios): los totales los da la tienda; comprar dos familias,
        añadir una (se paga ya) y quitar otra (al final del periodo) con la tienda simulada."""
        from fake_cuenta_web import USER, PASSWORD
        r = self.paso("tienda", usuario=USER["email"], clave=PASSWORD)
        pasos = dict((k, v) for k, v in r["pasos"])
        self.assertTrue(pasos["gratuita"])
        self.assertEqual(pasos["dos"], ["23,31 €"])
        self.assertEqual(pasos["tres"], ["27,20 €"])
        self.assertEqual(pasos["tres_anual"], ["272,00 €"])
        self.assertTrue(pasos["sin_casilla"])                       # sin la casilla del desistimiento no se paga
        self.assertTrue(pasos["mas"])
        self.assertTrue(pasos["se_acaba"])

if __name__ == "__main__":
    unittest.main()
