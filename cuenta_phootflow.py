"""Cuenta PHOOTFLOW en el escritorio (IDENTITY, fase I3; sin Qt).

Diseño en `PhootFlow Capture Live/docs/15_PHOOTFLOW_IDENTITY.md` (ID-07, ID-08) y contrato en
`15_IDENTITY_API_CONTRACTS.md` §4. Entrar = el navegador del sistema con OAuth 2.1 + PKCE S256 y vuelta a
`http://127.0.0.1:<puerto libre>/callback` (patrón RFC 8252, como `drive.py`). **El escritorio nunca pide ni ve una
contraseña**: se escribe en la web de la cuenta.

- Apagado por defecto: sin dirección de servidor (`cuenta.json` → `server`) `enabled()` es False, no aparece nada y
  no sale nada a la red. Solo https, salvo 127.0.0.1/localhost (pruebas con el servidor falso).
- Tokens en `storage.secrets.SecretFile` (DPAPI): `cuenta_sesion.bin`. Nada en claro en el disco.
- Renovación con rotación: un solo hilo y un solo proceso renueva a la vez (candado + archivo de bloqueo); antes de
  renovar se relee el archivo por si otro proceso ya rotó (así nunca se reutiliza un token viejo). Si el servidor
  dice que el token no vale o se reutilizó, la sesión local se borra: «sesión cerrada por seguridad».
- Sin conexión la sesión sigue (persona guardada); nada falla por estar sin red.
- Ni tokens, ni código, ni verificador en mensajes, excepciones ni registros (`log` solo da nombres de eventos).

Los puntos del servidor (`Endpoints`) son los del servidor OAuth de Supabase Auth (ID-07, opción A) y están en un
solo sitio: si I1a dice otra cosa, se cambian aquí.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field

from storage.secrets import SecretError, SecretFile

log = logging.getLogger("phootflow.cuenta")

CLIENT_ID = "phootflow-desktop"
CONFIG = "cuenta.json"            # solo la dirección del servidor y opciones; nunca secretos
SECRET = "cuenta_sesion.bin"
LOCK = "cuenta_sesion.lock"
SIGN_IN_TIMEOUT = 240             # s esperando a que vuelva el navegador
REFRESH_MARGIN = 60               # s antes de caducar se renueva
MAX_BODY = 1 << 20                # 1 MB como mucho en una respuesta del servidor
HTTP_TIMEOUT = 20
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

OFF, SIGNED_OUT, SIGNED_IN, REVOKED = "off", "signed_out", "signed_in", "revoked"

CALLBACK_PAGE = ("<!doctype html><meta charset=utf-8><title>PhootFlow</title>"
                 "<h2>PhootFlow: ya puedes cerrar esta pestaña y volver al programa.</h2>").encode()
BAD_PAGE = "<!doctype html><meta charset=utf-8><title>PhootFlow</title><h2>Enlace no válido.</h2>".encode()


# ---------------------------------------------------------------- errores (mensajes sin nada sensible)
class AccountError(RuntimeError):
    """Error de la cuenta; el mensaje se puede enseñar tal cual."""


class NotConfigured(AccountError):
    pass


class NotSignedIn(AccountError):
    pass


class Offline(AccountError):
    pass


class Cancelled(AccountError):
    pass


class SessionRevoked(AccountError):
    """El servidor ya no acepta la sesión (cerrada en otro sitio, reutilizada o cuenta inactiva)."""


_CODE = re.compile(r"^[a-z0-9_]{1,48}$")


def _code(v) -> str:
    """Un código de error del servidor solo si es un identificador corto; nunca texto libre."""
    return v if isinstance(v, str) and _CODE.match(v) else ""


# ---------------------------------------------------------------- configuración
@dataclass(frozen=True)
class Endpoints:
    authorize: str
    token: str
    logout: str
    user: str
    account: str                      # Edge Function `cuenta` (15_IDENTITY_API_CONTRACTS §3)

    @classmethod
    def for_server(cls, base: str) -> "Endpoints":
        b = base.rstrip("/")
        return cls(b + "/auth/v1/oauth/authorize", b + "/auth/v1/oauth/token", b + "/auth/v1/logout",
                   b + "/auth/v1/user", b + "/functions/v1/cuenta")


def check_server(url: str) -> str:
    """La dirección limpia o AccountError. https obligatorio salvo en este mismo equipo."""
    p = urllib.parse.urlparse((url or "").strip())
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise AccountError("La dirección del servidor de cuentas no es válida")
    if p.scheme == "http" and p.hostname not in LOCAL_HOSTS:
        raise AccountError("El servidor de cuentas tiene que usar https")
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}"


def read_config(cfg_dir: str) -> dict:
    try:
        with open(os.path.join(cfg_dir, CONFIG), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_config(cfg_dir: str, server: str | None) -> None:
    d = read_config(cfg_dir)
    if server:
        d["server"] = check_server(server)
    else:
        d.pop("server", None)
    os.makedirs(cfg_dir, exist_ok=True)
    tmp = os.path.join(cfg_dir, CONFIG + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(cfg_dir, CONFIG))


# ---------------------------------------------------------------- persona
@dataclass
class Person:
    id: str
    email: str = ""
    email_verified: bool = False
    name: str = ""
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_user(cls, u: dict) -> "Person":
        if not isinstance(u, dict) or not isinstance(u.get("id"), str) or not u["id"]:
            raise AccountError("El servidor no dijo quién eres")
        meta = u.get("user_metadata") if isinstance(u.get("user_metadata"), dict) else {}
        name = meta.get("nombre_publico") or meta.get("name") or ""
        return cls(id=u["id"], email=str(u.get("email") or ""),
                   email_verified=bool(u.get("email_confirmed_at") or u.get("email_verified")),
                   name=str(name) if isinstance(name, str) else "")

    def to_dict(self) -> dict:
        return {"id": self.id, "email": self.email, "email_verified": self.email_verified, "name": self.name}

    @classmethod
    def from_dict(cls, d: dict) -> "Person":
        return cls(id=d["id"], email=d.get("email", ""), email_verified=bool(d.get("email_verified")),
                   name=d.get("name", ""))


# ---------------------------------------------------------------- red (sin redirecciones, cuerpo limitado)
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                      # un 30x se queda en error: nunca reenviamos a otro sitio


def _opener():
    import net
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=net.context()))


def _request(url: str, data: dict | None = None, token: str | None = None, method: str | None = None,
             opener=None, json_body: dict | None = None) -> tuple[int, dict]:
    """(estado, json) del servidor. Offline si no hay red o el servidor falla; nunca incluye el cuerpo."""
    if json_body is not None:
        body, ctype = json.dumps(json_body).encode(), "application/json"
    else:
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        ctype = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"))
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        r = (opener or _opener()).open(req, timeout=HTTP_TIMEOUT)
        status, raw = r.status, r.read(MAX_BODY + 1)
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            raw = e.read(MAX_BODY + 1)
        except Exception:
            raw = b""
    except (urllib.error.URLError, OSError, TimeoutError):
        raise Offline("No hay conexión con el servidor de cuentas") from None
    if 300 <= status < 400:
        raise AccountError("El servidor de cuentas respondió con una redirección; no se sigue")
    if status >= 500:
        raise Offline("El servidor de cuentas no responde ahora")
    if len(raw) > MAX_BODY:
        raise AccountError("Respuesta del servidor de cuentas demasiado grande")
    if not raw:
        return status, {}
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise AccountError("Respuesta del servidor de cuentas no válida") from None
    return status, d if isinstance(d, dict) else {}


# ---------------------------------------------------------------- vuelta del navegador
class _Callback:
    """Escucha una vuelta en 127.0.0.1; solo cuenta la de /callback con el `state` esperado."""

    def __init__(self, state: str):
        self.state = state
        self.result: dict | None = None
        cb = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                ok = cb._handle(self)
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(CALLBACK_PAGE if ok else BAD_PAGE)   # nunca se repite nada de la petición

            def log_message(self, *a):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.server.timeout = 0.2
        self.port = self.server.server_port
        self.redirect = f"http://127.0.0.1:{self.port}/callback"

    def _handle(self, h) -> bool:
        if self.result is not None:
            return False                                   # solo la primera vuelta válida
        host = (h.headers.get("Host") or "").lower()
        if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return False                                   # rebinding de DNS
        u = urllib.parse.urlparse(h.path)
        if u.path != "/callback":
            return False
        q = urllib.parse.parse_qs(u.query, max_num_fields=8)
        got = q.get("state", [""])[0]
        if not got or not hmac.compare_digest(got.encode(), self.state.encode()):
            return False
        if "code" in q:
            self.result = {"code": q["code"][0]}
        elif "error" in q:
            self.result = {"error": _code(q["error"][0]) or "error"}
        else:
            return False
        return True

    def wait(self, deadline: float, cancel: threading.Event | None, clock) -> dict:
        try:
            while self.result is None:
                if cancel is not None and cancel.is_set():
                    raise Cancelled("Has cancelado el inicio de sesión")
                if clock() >= deadline:
                    raise Cancelled("Se acabó el tiempo para iniciar sesión en el navegador")
                self.server.handle_request()
            return self.result
        finally:
            self.server.server_close()


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)                   # 86 caracteres (RFC 7636: 43-128)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


# ---------------------------------------------------------------- bloqueo entre procesos
class _FileLock:
    def __init__(self, path: str):
        self.path = path
        self.fd = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
        try:
            import msvcrt
            end = time.monotonic() + 30
            while True:
                try:
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > end:
                        raise AccountError("Otra ventana de PhootFlow está renovando la sesión") from None
                    time.sleep(0.05)
        except ImportError:                                # pragma: no cover - fuera de Windows
            pass
        return self

    def __exit__(self, *a):
        try:
            import msvcrt
            os.lseek(self.fd, 0, 0)
            msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
        except (ImportError, OSError):
            pass
        os.close(self.fd)


# ---------------------------------------------------------------- la cuenta
class Account:
    def __init__(self, cfg_dir: str, server: str | None = None, *, browser=None, opener=None, clock=time.time,
                 client_id: str = CLIENT_ID):
        self.cfg_dir = cfg_dir
        self.server = check_server(server) if server else None
        if self.server is None:
            s = read_config(cfg_dir).get("server")
            try:
                self.server = check_server(s) if s else None
            except AccountError:
                self.server = None
        self.browser = browser or webbrowser.open
        self.opener = opener
        self.clock = clock
        self.client_id = client_id
        self.secret = SecretFile(os.path.join(cfg_dir, SECRET))
        self._lock = threading.RLock()
        self._sess: dict | None = None
        self._revoked = False
        self.listeners: list = []          # f(evento) con «signed_in», «signed_out», «revoked», «refreshed»

    # ---- estado
    def enabled(self) -> bool:
        return bool(self.server)

    @property
    def endpoints(self) -> Endpoints:
        if not self.server:
            raise NotConfigured("La cuenta PHOOTFLOW no está configurada en este equipo")
        return Endpoints.for_server(self.server)

    def _load(self) -> dict | None:
        try:
            d = self.secret.read()
        except SecretError:
            log.warning("cuenta.sesion_ilegible")
            return None
        return d if isinstance(d, dict) and d.get("server") == self.server and d.get("refresh_token") else None

    def _session(self) -> dict | None:
        if self._sess is None and self.enabled():
            self._sess = self._load()
        return self._sess

    def status(self) -> str:
        if not self.enabled():
            return OFF
        if self._session():
            return SIGNED_IN
        return REVOKED if self._revoked else SIGNED_OUT

    def person(self) -> Person | None:
        """La persona de la sesión (guardada: vale sin conexión)."""
        s = self._session() if self.enabled() else None
        return Person.from_dict(s["person"]) if s and s.get("person") else None

    def _emit(self, ev: str) -> None:
        log.info("cuenta.%s", ev)
        for f in list(self.listeners):
            try:
                f(ev)
            except Exception:
                log.exception("cuenta.listener")

    # ---- entrar
    def authorize_url(self, redirect: str, state: str, challenge: str) -> str:
        return self.endpoints.authorize + "?" + urllib.parse.urlencode({
            "client_id": self.client_id, "response_type": "code", "redirect_uri": redirect, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "scope": "openid email profile"})

    def sign_in(self, timeout: float = SIGN_IN_TIMEOUT, cancel: threading.Event | None = None) -> Person:
        """Abre el navegador y espera la vuelta. Cancelled si se cancela o caduca."""
        ep = self.endpoints
        state = secrets.token_urlsafe(16)
        verifier, challenge = _pkce()
        cb = _Callback(state)
        try:
            self.browser(self.authorize_url(cb.redirect, state, challenge))
        except Exception:
            cb.server.server_close()
            raise AccountError("No se pudo abrir el navegador") from None
        got = cb.wait(self.clock() + timeout, cancel, self.clock)
        if "error" in got:
            raise AccountError("No se completó el inicio de sesión" +
                               (" (acceso denegado)" if got["error"] == "access_denied" else ""))
        status, tok = _request(ep.token, {
            "grant_type": "authorization_code", "code": got["code"], "redirect_uri": cb.redirect,
            "client_id": self.client_id, "code_verifier": verifier}, opener=self.opener)
        if status != 200:
            raise AccountError("El servidor no aceptó el inicio de sesión" +
                               (f" ({c})" if (c := _code(tok.get("error"))) else ""))
        with self._lock:
            self._store(tok, None)
            self._revoked = False
        self._emit("signed_in")
        try:
            self.register_device()                 # sin red queda pendiente y se reintenta con device()
        except (Offline, AccountError):
            log.info("cuenta.dispositivo_pendiente")
        return self.person()

    def _store(self, tok: dict, old: dict | None) -> None:
        a, r = tok.get("access_token"), tok.get("refresh_token")
        if not isinstance(a, str) or not a or not isinstance(r, str) or not r:
            raise AccountError("Respuesta del servidor de cuentas incompleta")
        if str(tok.get("token_type", "bearer")).lower() != "bearer":
            raise AccountError("Respuesta del servidor de cuentas no válida")
        try:
            exp = max(30, min(int(tok.get("expires_in", 3600)), 86400))
        except (TypeError, ValueError):
            exp = 3600
        person = Person.from_user(tok["user"]).to_dict() if tok.get("user") else (old or {}).get("person")
        if not person:
            raise AccountError("El servidor no dijo quién eres")
        s = {"v": 1, "server": self.server, "access_token": a, "refresh_token": r,
             "expires_at": self.clock() + exp, "person": person, "since": (old or {}).get("since", self.clock())}
        for k in ("device", "device_pending"):                       # lo que pone el punto 2 se conserva al renovar
            if old and k in old:
                s[k] = old[k]
        self.secret.write(s)                           # primero al disco: si se corta, no se pierde el rotado
        self._sess = s

    # ---- usar
    def access_token(self) -> str:
        """Token de acceso vigente; renueva si hace falta. NotSignedIn, SessionRevoked u Offline."""
        if not self.enabled():
            raise NotConfigured("La cuenta PHOOTFLOW no está configurada en este equipo")
        with self._lock:
            s = self._session()
            if not s:
                raise NotSignedIn("No has iniciado sesión en tu cuenta PHOOTFLOW")
            if self.clock() < s["expires_at"] - REFRESH_MARGIN:
                return s["access_token"]
            self._refresh()
            return self._sess["access_token"]

    def _refresh(self) -> None:
        with _FileLock(os.path.join(self.cfg_dir, LOCK)):
            disk = self._load()
            if disk is None:                       # otra ventana cerró la sesión
                self._sess = None
                raise NotSignedIn("No has iniciado sesión en tu cuenta PHOOTFLOW")
            if disk["refresh_token"] != self._sess["refresh_token"]:
                self._sess = disk                  # otro proceso ya rotó: usamos el suyo, nunca el viejo
                if self.clock() < disk["expires_at"] - REFRESH_MARGIN:
                    return
            s = self._sess
            status, tok = _request(self.endpoints.token, {
                "grant_type": "refresh_token", "refresh_token": s["refresh_token"], "client_id": self.client_id},
                opener=self.opener)
            if status in (400, 401, 403):
                self._drop_local()
                self._revoked = True
                self._emit("revoked")
                raise SessionRevoked("Tu sesión se ha cerrado por seguridad; vuelve a iniciar sesión")
            if status != 200:
                raise AccountError("El servidor de cuentas no renovó la sesión")
            self._store(tok, s)
        self._emit("refreshed")

    def fetch_person(self) -> Person:
        """Vuelve a leer la persona del servidor (correo verificado, nombre). Sin red: Offline."""
        token = self.access_token()
        status, u = _request(self.endpoints.user, token=token, opener=self.opener)
        if status in (401, 403):
            with self._lock:
                self._drop_local()
                self._revoked = True
            self._emit("revoked")
            raise SessionRevoked("Tu sesión se ha cerrado por seguridad; vuelve a iniciar sesión")
        if status != 200:
            raise AccountError("No se pudo leer tu cuenta")
        p = Person.from_user(u)
        with self._lock:
            if self._sess:
                self._sess["person"] = p.to_dict()
                self.secret.write(self._sess)
        return p

    # ---- salir
    def _drop_local(self) -> None:
        self._sess = None
        try:
            self.secret.delete()
        except OSError:
            log.warning("cuenta.no_se_pudo_borrar")

    def sign_out(self) -> bool:
        """Sale en este equipo. Siempre borra lo local; avisa al servidor si puede (True si lo supo)."""
        if not self.enabled():
            return False
        with self._lock:
            s = self._session()
            self._drop_local()
            self._revoked = False
        told = False
        if s:
            try:
                status, _ = _request(self.endpoints.logout + "?scope=local", data={}, token=s["access_token"],
                                     opener=self.opener)
                told = status in (200, 204, 401)
            except AccountError:
                told = False
        self._emit("signed_out")
        return told

    def sign_out_everywhere(self) -> None:
        """Cierra todas las sesiones de la cuenta. Necesita conexión: sin ella no toca nada (Offline)."""
        token = self.access_token()
        status, _ = _request(self.endpoints.logout + "?scope=global", data={}, token=token, opener=self.opener)
        if status not in (200, 204):
            raise AccountError("El servidor no cerró las sesiones")
        with self._lock:
            self._drop_local()
            self._revoked = False
        self._emit("signed_out")

    # ---- dispositivo (ID-08: un dispositivo = una sesión; R-13: registrar es idempotente)
    def device_name(self) -> str:
        import license
        return license.machine_name()

    @staticmethod
    def device_fingerprint() -> str:
        """Huella del equipo para la cuenta: derivada de la de la licencia, no la misma (no se cruzan)."""
        import license
        return hashlib.sha256(("cuenta|" + license.fingerprint()).encode()).hexdigest()[:32]

    def _call(self, accion: str, **fields) -> dict:
        token = self.access_token()
        status, d = _request(self.endpoints.account, token=token, opener=self.opener,
                             json_body={"accion": accion, **fields})
        if status in (401, 403):
            code = _code(d.get("error"))
            with self._lock:
                self._drop_local()
                self._revoked = True
            self._emit("revoked")
            raise SessionRevoked("Tu sesión se ha cerrado por seguridad; vuelve a iniciar sesión"
                                 if code != "cuenta_inactiva" else "Tu cuenta PHOOTFLOW no está activa")
        if status != 200:
            raise AccountError("El servidor de cuentas no pudo hacerlo" +
                               (f" ({c})" if (c := _code(d.get("error"))) else ""))
        return d

    def register_device(self, app_version: str = "") -> dict:
        """Da de alta este equipo para la sesión actual (o recupera el mismo si ya estaba)."""
        with self._lock:
            s = self._session()
            if not s:
                raise NotSignedIn("No has iniciado sesión en tu cuenta PHOOTFLOW")
            s["device_pending"] = True
            self.secret.write(s)
        if not app_version:
            try:
                from version import __version__ as app_version
            except Exception:
                app_version = ""
        d = self._call("registrar_dispositivo", tipo="escritorio", app=self.client_id, version=str(app_version),
                       nombre=self.device_name(), equipo_huella=self.device_fingerprint())
        dev_id = d.get("dispositivo_id")
        if not isinstance(dev_id, str) or not re.match(r"^[0-9A-Za-z-]{8,64}$", dev_id):
            raise AccountError("Respuesta del servidor de cuentas no válida")
        with self._lock:
            s = self._session()
            if s:
                s["device"] = {"id": dev_id, "name": self.device_name(), "registered": self.clock()}
                s.pop("device_pending", None)
                self.secret.write(s)
        self._emit("device")
        return dict(s["device"]) if s else {"id": dev_id}

    def device(self) -> dict | None:
        """Este dispositivo ({id, name, registered}) o None. Si quedó pendiente, lo intenta otra vez (sin red, None)."""
        s = self._session() if self.enabled() else None
        if not s:
            return None
        if s.get("device") and not s.get("device_pending"):
            return dict(s["device"])
        try:
            return self.register_device()
        except Offline:
            return None


# ---------------------------------------------------------------- contrato para COLLABORATION
@dataclass(frozen=True)
class ActivePerson:
    """Quién trabaja ahora en este PhootFlow, para COLLABORATION (ID-15, ID-16; `collab.spaces`).

    - `account_id` = `auth.users.id`: lo que COLLABORATION guarda como `principal.account_id`.
    - `represents` = las entidades que **es** la persona: `account:<id>`. Va tal cual en el `represents` de un
      participante (ve lo suyo aunque la privacidad lo bloquee para los demás).
    - `email`/`email_hash` solo valen para enlazar a una persona de `collab` si `email_verified`: con un correo sin
      verificar, nunca (`may_link`).
    - `device_id` = el dispositivo de esta sesión; sin él (pendiente o sin red) no se puede reservar (ID-16).
    """
    account_id: str
    display: str
    email: str
    email_hash: str
    email_verified: bool
    device_id: str | None
    represents: tuple

    def may_link(self, principal: dict) -> bool:
        """¿Esta cuenta puede reclamar esa persona de `collab` (misma huella de correo y correo verificado)?"""
        h = principal.get("email_hash") or ""
        return bool(self.email_verified and h and hmac.compare_digest(h, self.email_hash))

    def can_reserve(self) -> bool:
        return bool(self.device_id)

    def to_dict(self) -> dict:
        return {"account_id": self.account_id, "display": self.display, "email": self.email,
                "email_hash": self.email_hash, "email_verified": self.email_verified, "device_id": self.device_id,
                "represents": list(self.represents)}


def entity_key(account_id: str) -> str:
    return "account:" + account_id


def active_person(account: Account | None) -> ActivePerson | None:
    """La persona activa o None (cuenta apagada o sin sesión: PhootFlow sigue como siempre, con su licencia).

    Nunca va a la red: usa lo guardado de la sesión, así que vale sin conexión."""
    if account is None or not account.enabled():
        return None
    s = account._session()
    if not s or not s.get("person"):
        return None
    p = Person.from_dict(s["person"])
    dev = s.get("device") if not s.get("device_pending") else None
    email = p.email.strip()
    return ActivePerson(account_id=p.id, display=p.name or email.split("@")[0] or "Yo", email=email,
                        email_hash=hashlib.sha256(email.lower().encode("utf-8")).hexdigest() if email else "",
                        email_verified=p.email_verified, device_id=(dev or {}).get("id"),
                        represents=(entity_key(p.id),))


_CURRENT: dict = {}


def current(cfg_dir: str) -> Account:
    """La cuenta de este equipo (una por carpeta de configuración y proceso)."""
    a = _CURRENT.get(cfg_dir)
    if a is None:
        a = _CURRENT[cfg_dir] = Account(cfg_dir)
    return a

