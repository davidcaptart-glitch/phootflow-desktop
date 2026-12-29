"""Servidor de cuentas falso para las pruebas de `cuenta_phootflow` (solo 127.0.0.1, sin red).

Imita lo que necesita el escritorio del servidor OAuth de la cuenta (ID-07): códigos de un solo uso atados al
`code_challenge` y al `redirect_uri`, rotación de tokens de renovación con detección de reutilización (reutilizar uno
ya rotado cierra toda la familia), salir local y global, y `/user`. Cuenta cada petición para comprobar que no se
llama de más.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.parse

PASSWORD = "clave-de-mentira-1"      # nunca una de verdad
USER = {"id": "11111111-2222-3333-4444-555555555555", "email": "ana@ejemplo.test",
        "email_confirmed_at": "2026-12-01T10:00:00Z", "user_metadata": {"nombre_publico": "Ana"}}


# Los mismos que CLIENTES de servidor_licencias/functions/cuenta/logica.ts
CLIENTES = ("phootflow-desktop", "capture-desktop", "cuenta-web", "creator", "phootflow-lite", "phootflow-pro")


class FakeAuth:
    def __init__(self, expires_in: int = 3600, port: int = 0):
        self.expires_in = expires_in
        self.codes: dict = {}            # code -> {challenge, redirect, client}
        self.refresh: dict = {}          # refresh -> {family, used}
        self.access: dict = {}           # access -> family
        self.families: dict = {}         # family -> activa
        self.calls: list = []            # (ruta, campos)
        self.devices: dict = {}          # familia (= sesión) -> dispositivo (R-13: uno por sesión)
        self.inactive = False            # la cuenta ya no está ACTIVE (ID-10)
        self.drop: dict = {}             # ruta -> cuántas respuestas perder tras hacerlo
        self.user = dict(USER)
        self.token_user = False          # Supabase no manda la persona con el token de OAuth: se pide en /user
        self.extra_token: dict = {}      # campos añadidos a la respuesta de token (ataques)
        self.force: dict = {}            # ruta -> (estado, cuerpo bytes) para forzar respuestas
        self.apikey = None                     # con una, la pide como Supabase
        self.cors: tuple = ()            # orígenes a los que se responde con CORS (la web de la cuenta)
        self.password = PASSWORD          # «entrar» con correo y contraseña (D-466): la de mentira
        self.unconfirmed = False          # correo sin confirmar
        self.mfa = False                  # con segundo factor
        self.totp = None                  # con un código (D-491 C): «entrar» da un vale y «entrar_codigo» lo pide
        self.vales: dict = {}             # vale -> {used, at}
        self.state = None                 # lo que responde «dos_pasos_estado» (None = sin la 023)
        self.tries: dict = {}             # correo -> intentos (como el límite de la función)
        self.lock = threading.Lock()
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def _send(self, status, body, ctype="application/json", headers=None):
                if isinstance(body, dict) and "__location__" in body:      # redirección (handle la pide así)
                    headers = {**(headers or {}), "Location": body["__location__"]}
                    body = b""
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                origin = self.headers.get("Origin") or ""
                if origin and origin in fake.cors:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                    self.send_header("Access-Control-Allow-Headers", "authorization, content-type, apikey")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
                self.send_header("Content-Type", ctype)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _route(self, method):
                u = urllib.parse.urlparse(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode() if n else ""
                if "json" in (self.headers.get("Content-Type") or ""):
                    form = json.loads(raw or "{}")
                else:
                    form = dict(urllib.parse.parse_qsl(raw))
                q = dict(urllib.parse.parse_qsl(u.query))
                with fake.lock:
                    fake.calls.append((u.path, {**q, **form}))
                if u.path in fake.force:
                    st, body = fake.force[u.path]
                    hdr = {"Location": "http://evil.test/"} if 300 <= st < 400 else None
                    return self._send(st, body, headers=hdr)
                auth = self.headers.get("Authorization", "")
                bearer = auth[7:] if auth.startswith("Bearer ") else ""
                if fake.apikey and not u.path.endswith(("/oauth/token", "/oauth/authorize")) \
                        and self.headers.get("apikey") != fake.apikey:       # como la puerta de Supabase
                    return self._send(401, {"message": "No API key found in request"})
                st, body = fake.handle(method, u.path, q, form, bearer)
                if fake.drop.get(u.path):              # el servidor lo hizo, pero la respuesta se pierde
                    fake.drop[u.path] -= 1
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                self._send(st, body)

            def do_GET(self):
                self._route("GET")

            def do_POST(self):
                self._route("POST")

            def do_PUT(self):
                self._route("PUT")

            def do_OPTIONS(self):
                self._send(204, b"")

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # ---- lo que haría la web de la cuenta al aceptar
    def approve(self, authorize_url: str) -> str:
        """Lo que pasa en el navegador: la persona entra y el servidor redirige con un código. Da esa URL."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(authorize_url).query))
        assert q["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(24)
        self.codes[code] = {"challenge": q["code_challenge"], "redirect": q["redirect_uri"], "client": q["client_id"]}
        return q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"]})

    def _issue(self, family: str) -> dict:
        a, r = "acc_" + secrets.token_urlsafe(24), "ref_" + secrets.token_urlsafe(24)
        self.access[a] = family
        self.refresh[r] = {"family": family, "used": False}
        out = {"access_token": a, "refresh_token": r, "token_type": "bearer", "expires_in": self.expires_in}
        if self.token_user:
            out["user"] = self.user
        out.update(self.extra_token)
        return out

    def handle(self, method, path, q, form, bearer):
        if path == "/functions/v1/cuenta" and method == "POST" and form.get("accion") == "entrar":   # sin sesión
            correo = str(form.get("correo", "")).strip().lower()
            if "@" not in correo or not form.get("contrasena"):
                return 400, {"error": "peticion"}
            if getattr(self, "sin_020", False):                    # servidor sin la 020: solo con el navegador
                return 409, {"error": "entrar_no_disponible"}
            n = self.tries[correo] = self.tries.get(correo, 0) + 1
            if n > 5:
                return 429, {"error": "demasiadas"}
            if correo != self.user["email"] or form["contrasena"] != self.password:
                return 401, {"error": "credenciales"}
            if self.unconfirmed:
                return 403, {"error": "sin_confirmar"}
            if self.totp:
                v = "v1." + secrets.token_urlsafe(24)
                self.vales[v] = {"used": False, "at": time.time()}
                return 200, {"paso": "codigo", "vale": v, "expira_en": 300}
            if self.mfa:
                return 403, {"error": "segundo_factor"}
            self.tries[correo] = 0
            fam = secrets.token_hex(8)
            self.families[fam] = True
            out = self._issue(fam)
            out["user"] = self.user                      # la función sí dice quién es
            return 200, out
        if path == "/functions/v1/cuenta" and method == "POST" and form.get("accion") == "entrar_codigo":
            v = self.vales.get(str(form.get("vale", "")))
            if not v or v["used"]:
                return 400, {"error": "vale"}
            if time.time() - v["at"] > 300:
                return 401, {"error": "vale_caducado"}
            if str(form.get("codigo")) != self.totp:
                return 401, {"error": "codigo_mal"}
            v["used"] = True
            fam = secrets.token_hex(8)
            self.families[fam] = True
            out = self._issue(fam)
            out["user"] = self.user
            return 200, out
        if path == "/functions/v1/cuenta" and method == "POST" and form.get("accion") == "dos_pasos_estado":
            if bearer not in self.access:
                return 401, {"error": "sin_sesion"}
            if self.state is None:
                return 200, {"paso": "ok", "disponible": False}
            return 200, {**self.state, "disponible": True}
        if path == "/auth/v1/token" and method == "POST" and q.get("grant_type") == "refresh_token":
            r = self.refresh.get(form.get("refresh_token", ""))          # renovar una sesión de contraseña
            if not r or not self.families.get(r["family"]):
                return 400, {"error_code": "refresh_token_not_found"}
            if r["used"]:
                self.families[r["family"]] = False
                return 400, {"error_code": "refresh_token_already_used"}
            r["used"] = True
            out = self._issue(r["family"])
            out["user"] = self.user
            return 200, out
        if path == "/auth/v1/oauth/token" and method == "POST":
            gt = form.get("grant_type")
            if gt == "authorization_code":
                c = self.codes.pop(form.get("code", ""), None)          # un solo uso
                if not c or c["redirect"] != form.get("redirect_uri") or c["client"] != form.get("client_id"):
                    return 400, {"error": "invalid_grant"}
                v = form.get("code_verifier", "")
                ch = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
                if not v or ch != c["challenge"]:
                    return 400, {"error": "invalid_grant"}
                fam = secrets.token_hex(8)
                self.families[fam] = True
                return 200, self._issue(fam)
            if gt == "refresh_token":
                r = self.refresh.get(form.get("refresh_token", ""))
                if not r or not self.families.get(r["family"]):
                    return 400, {"error": "invalid_grant"}
                if r["used"]:                                          # reutilizado: se cierra toda la familia
                    self.families[r["family"]] = False
                    return 400, {"error": "refresh_token_reused"}
                r["used"] = True
                return 200, self._issue(r["family"])
            return 400, {"error": "unsupported_grant_type"}
        fam = self.access.get(bearer)
        if not fam or not self.families.get(fam):
            return 401, {"error": "invalid_token"}
        if path == "/functions/v1/cuenta" and method == "POST":
            if self.inactive:
                return 403, {"error": "cuenta_inactiva", "estado": "SUSPENDED"}
            if form.get("accion") == "registrar_dispositivo":
                if form.get("app") not in CLIENTES:
                    return 400, {"error": "app_desconocida"}
                new = fam not in self.devices
                if new:
                    self.devices[fam] = {"dispositivo_id": secrets.token_hex(16), **form}
                return 200, {"dispositivo_id": self.devices[fam]["dispositivo_id"], "nuevo": new}
            return 400, {"error": "peticion"}
        if path == "/auth/v1/user":
            return 200, self.user
        if path == "/auth/v1/logout" and method == "POST":
            if q.get("scope") == "global":
                for f in self.families:
                    self.families[f] = False
            else:
                self.families[fam] = False
            return 204, b""
        return 404, {"error": "not_found"}

    def count(self, path: str) -> int:
        return sum(1 for p, _ in self.calls if p == path)

    def revoke_device(self, device_id: str) -> None:
        """`dispositivo_revocar`: borra su sesión (la familia de tokens deja de valer)."""
        for fam, d in self.devices.items():
            if d["dispositivo_id"] == device_id:
                self.families[fam] = False

