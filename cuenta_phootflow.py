"""Cuenta PHOOTFLOW en el escritorio (IDENTITY, fase I3; sin Qt).

Diseño en `PhootFlow Capture Live/docs/15_PHOOTFLOW_IDENTITY.md` (ID-07, ID-08) y contrato en
`15_IDENTITY_API_CONTRACTS.md` §4. Entrar = el navegador del sistema con OAuth 2.1 + PKCE S256 y vuelta a
`http://127.0.0.1:<uno de PORTS>/callback` (los que Supabase tiene registrados). **El escritorio nunca pide ni ve una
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
import datetime
import hashlib
import hmac
import http.server
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field

from storage.secrets import SecretError, SecretFile

log = logging.getLogger("phootflow.cuenta")

CLIENT_ID = "phootflow-desktop"    # el nombre de este programa; el identificador que da Supabase va en cuenta.json (`client_id`)
PORTS = (47821, 47822, 47823)     # la vuelta del navegador: Supabase solo admite direcciones registradas, exactas
CONFIG = "cuenta.json"            # solo la dirección del servidor y opciones; nunca secretos
SECRET = "cuenta_sesion.bin"
LOCK = "cuenta_sesion.lock"
SIGN_IN_TIMEOUT = 240             # s esperando a que vuelva el navegador
REFRESH_MARGIN = 60               # s antes de caducar se renueva
MAX_BODY = 1 << 20                # 1 MB como mucho en una respuesta del servidor
HTTP_TIMEOUT = 20
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
CALLBACK_MAX_CONN = 16            # conexiones a la vez en la vuelta del navegador
CALLBACK_READ_TIMEOUT = 5         # s por lectura de una conexión
CALLBACK_CONN_DEADLINE = 15       # s como mucho por conexión (byte a byte también)
MIN_REFRESH_GAP = 15              # s: nunca dos renovaciones seguidas más juntas (reloj mal puesto, plazos raros)
PENDING = "cuenta_pendiente.bin"  # sesiones cerradas sin red que hay que cerrar en el servidor al volver
PENDING_MAX = 8

OFF, SIGNED_OUT, SIGNED_IN, REVOKED = "off", "signed_out", "signed_in", "revoked"

# La página de vuelta (maqueta aprobada D-261): la sirve el propio programa; sin nada de la petición ni recursos de fuera.
CALLBACK_PAGE = (
    "<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>PhootFlow</title><style>body{margin:0;background:#050505;color:#f5f5f5;font:14px/1.5 Inter,'Segoe UI',"
    "system-ui,sans-serif;display:flex;justify-content:center;padding:56px 16px}main{max-width:380px;width:100%;"
    "background:#111;border:1px solid rgba(255,255,255,.07);border-radius:12px;padding:32px}.p{display:inline-block;"
    "background:rgba(74,222,128,.13);color:#86efac;border-radius:11px;padding:2px 10px;font-size:12px}h1{font-weight:"
    "400;font-size:22px;margin:12px 0 6px}p{color:#a3a3a3;margin:0}</style><main><span class=p>Hecho</span>"
    "<h1>Ya puedes volver a PhootFlow</h1><p>Puedes cerrar esta pestaña.</p></main></html>").encode()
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
    """El servidor ya no acepta la sesión (cerrada en otro sitio, caducada o renovación perdida)."""


class WrongCredentials(AccountError):
    """Correo o contraseña mal (no se dice cuál)."""


class NotConfirmed(AccountError):
    """La cuenta existe y la contraseña vale, pero el correo aún no se ha confirmado."""


class TooMany(AccountError):
    """Demasiados intentos: el servidor hace esperar."""


class SecondFactor(AccountError):
    """La cuenta tiene un segundo factor: se entra por el navegador."""


class CodeNeeded(SecondFactor):
    """La contraseña vale y la cuenta tiene móvil: falta el código (D-491, trozo C). `ticket` = el vale del servidor,
    con la sesión sin código cifrada dentro: este programa no la ve ni la guarda; solo lo devuelve con el código a
    `Account.sign_in_code`. Vale `expires` segundos. Es un SecondFactor: quien solo sabe de aquel sigue funcionando."""

    def __init__(self, ticket: str, expires: int = 300):
        super().__init__("Escribe el código de tu app de códigos")
        self.ticket = ticket
        self.expires = expires


class WrongCode(AccountError):
    """El código del móvil no es el que toca (o ya pasó su medio minuto)."""


class CodeExpired(AccountError):
    """Han pasado más de 5 minutos desde la contraseña: hay que volver a empezar."""


class AccountInactive(AccountError):
    """La cuenta no está activa (ID-10). La sesión no se borra: lo decide quien la suspendió."""


# Los avisos nunca acusan de robo: quien solo perdió la red ve lo mismo que quien cerró en otro sitio.
REVOKED_TEXT = {
    "ended": "Tu sesión ya no es válida (se cerró en otro sitio o caducó); vuelve a iniciar sesión",
    "lost": ("La conexión se cortó mientras se renovaba tu sesión y el servidor ya no la acepta; vuelve a iniciar "
             "sesión. Tu licencia y tus archivos no cambian"),
}
PENDING_TEXT = "Has cerrado la sesión en este equipo; se cerrará del todo en el servidor al volver la conexión"
DEAD_GRANT = {"invalid_grant", "refresh_token_reused", "refresh_token_not_found", "refresh_token_already_used",
              "session_not_found", "session_expired", "invalid_refresh_token"}


_CODE = re.compile(r"^[a-z0-9_]{1,48}$")


def _code(v) -> str:
    """Un código de error del servidor solo si es un identificador corto; nunca texto libre."""
    return v if isinstance(v, str) and _CODE.match(v) else ""


def _why(d: dict) -> str:
    """El código del fallo: Supabase lo manda en `error_code`; OAuth, en `error`."""
    return _code(d.get("error_code")) or _code(d.get("error"))


# ---------------------------------------------------------------- configuración
@dataclass(frozen=True)
class Endpoints:
    authorize: str
    token: str
    logout: str
    user: str
    account: str                      # Edge Function `cuenta` (15_IDENTITY_API_CONTRACTS §3)
    refresh: str = ""                 # renovar una sesión de correo y contraseña (no es de OAuth, D-466)

    @classmethod
    def for_server(cls, base: str) -> "Endpoints":
        b = base.rstrip("/")
        return cls(b + "/auth/v1/oauth/authorize", b + "/auth/v1/oauth/token", b + "/auth/v1/logout",
                   b + "/auth/v1/user", b + "/functions/v1/cuenta", b + "/auth/v1/token?grant_type=refresh_token")


def check_server(url: str) -> str:
    """La dirección limpia o AccountError. https obligatorio salvo en este mismo equipo."""
    p = urllib.parse.urlparse((url or "").strip())
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise AccountError("La dirección del servidor de cuentas no es válida")
    if p.scheme == "http" and p.hostname not in LOCAL_HOSTS:
        raise AccountError("El servidor de cuentas tiene que usar https")
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}"


def read_config(cfg_dir: str) -> dict:
    p = os.path.join(cfg_dir, CONFIG)
    if not os.path.isfile(p):                  # el servidor es del equipo: la otra persona lo lee de ahí (D-447)
        try:
            from storage import home as H
            q = os.path.join(H.base(), CONFIG)
            in_base = os.path.normcase(os.path.abspath(cfg_dir)).startswith(
                os.path.normcase(os.path.join(H.base(), H.USERS_DIR)) + os.sep)
            p = q if in_base else p
        except Exception:  # noqa: BLE001
            pass
    try:
        with open(p, encoding="utf-8") as f:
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
             opener=None, json_body: dict | None = None, apikey: str | None = None) -> tuple[int, dict]:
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
    if apikey:                                 # Supabase la pide en /user y /logout; es pública, no un secreto
        req.add_header("apikey", apikey)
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
class _CallbackServer(http.server.ThreadingHTTPServer):
    """Un hilo por conexión con tope: una conexión callada (los navegadores abren de antemano) o lenta nunca
    bloquea a la buena, y cada una tiene un plazo total. Lo que sobra del tope se cierra sin leer."""
    daemon_threads = True
    request_queue_size = 32
    allow_reuse_address = False                          # en Windows dejaría a otro programa ponerse en el mismo puerto

    def __init__(self, handler, port: int = 0):
        super().__init__(("127.0.0.1", port), handler)
        self.slots = threading.BoundedSemaphore(CALLBACK_MAX_CONN)

    def server_bind(self):
        only = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if only is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, only, 1)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        timer = threading.Timer(CALLBACK_CONN_DEADLINE, self._cut, (request,))
        timer.daemon = True
        timer.start()
        try:
            super().process_request_thread(request, client_address)
        finally:
            timer.cancel()
            self.slots.release()

    @staticmethod
    def _cut(request):
        try:
            request.shutdown(2)
        except OSError:
            pass

    def handle_error(self, request, client_address):
        pass                                              # nada de trazas con lo que mande el otro lado


class _Callback:
    """Escucha una vuelta en 127.0.0.1; solo cuenta la de /callback con el `state` esperado."""

    def __init__(self, state: str, ports=(0,)):
        self.state = state
        self.result: dict | None = None
        self.done = threading.Event()
        self._lock = threading.Lock()
        cb = self

        class H(http.server.BaseHTTPRequestHandler):
            timeout = CALLBACK_READ_TIMEOUT               # por lectura; el plazo total lo pone el servidor

            def do_GET(self):
                ok = cb._handle(self)
                self.send_response(200 if ok else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(CALLBACK_PAGE if ok else BAD_PAGE)   # nunca se repite nada de la petición
                self.close_connection = True

            def log_message(self, *a):
                pass

        for port in ports:
            try:
                self.server = _CallbackServer(H, port)
                break
            except OSError:
                continue
        else:
            raise AccountError("Otro programa ocupa los puertos con los que PhootFlow espera al navegador. "
                               "Cierra otras ventanas de PhootFlow y vuelve a probar")
        self.port = self.server.server_port
        self.redirect = f"http://127.0.0.1:{self.port}/callback"

    def _handle(self, h) -> bool:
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
            res = {"code": q["code"][0]}
        elif "error" in q:
            res = {"error": _code(q["error"][0]) or "error"}
        else:
            return False
        with self._lock:
            if self.result is not None:
                return False                               # solo la primera vuelta válida
            self.result = res
        self.done.set()
        return True

    def close(self) -> None:
        self.server.server_close()

    def wait(self, timeout: float, cancel: threading.Event | None) -> dict:
        """Plazo con el reloj monótono: cambiar la hora del PC no lo alarga ni lo acorta."""
        t = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        t.start()
        end = time.monotonic() + timeout
        try:
            while not self.done.wait(0.1):
                if cancel is not None and cancel.is_set():
                    raise Cancelled("Has cancelado el inicio de sesión")
                if time.monotonic() >= end:
                    raise Cancelled("Se acabó el tiempo para iniciar sesión en el navegador")
            return dict(self.result)
        finally:
            self.server.shutdown()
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
                 client_id: str | None = None, mono=None):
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
        self.clock = clock                 # hora del PC (lo que se guarda en el disco)
        self.mono = mono or (time.monotonic if clock is time.time else clock)   # plazos dentro del proceso
        given = client_id or read_config(cfg_dir).get("client_id")
        self.client_id = given if isinstance(given, str) and given else CLIENT_ID
        anon = read_config(cfg_dir).get("anon")
        self.anon = anon if isinstance(anon, str) and anon.startswith("sb_publishable_") else None   # nunca otra clave
        self.secret = SecretFile(os.path.join(cfg_dir, SECRET))
        self._lock = threading.RLock()
        self._sess: dict | None = None
        self._revoked = False
        self.revoked_reason = ""
        self._mono = None                  # (refresh_token, caducidad monótona) de lo renovado en este proceso
        self._last_refresh = -1e9
        self.tells = True                  # avisa a storage de entrar y salir; no, al confirmar a otra persona (usuario_cuenta_ui)
        self.listeners: list = []          # f(evento): signed_in, signed_out, revoked, refreshed, device,
                                           # account_changed (otra persona: COLLABORATION olvida lo de la anterior)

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
        except OSError:                    # se acaba de borrar en otro hilo (salir) o en otro proceso
            return None
        return d if isinstance(d, dict) and d.get("server") == self.server and d.get("refresh_token") else None

    def _session(self) -> dict | None:
        with self._lock:                   # salir en otro hilo borra memoria y disco bajo el mismo candado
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
        """Abre el navegador y espera la vuelta. Cancelled si se cancela o caduca.

        Entrar con otra persona no hereda nada de la anterior: su sesión se cierra antes (o queda pendiente de cerrar
        si no hay red), la sesión nueva empieza vacía (ni dispositivo ni datos) y se avisa con «account_changed»."""
        ep = self.endpoints
        self.flush_pending()
        state = secrets.token_urlsafe(16)
        verifier, challenge = _pkce()
        local = (urllib.parse.urlparse(self.server or "").hostname or "") in LOCAL_HOSTS   # el servidor de pruebas
        cb = _Callback(state, (0,) if local else PORTS)
        try:
            self.browser(self.authorize_url(cb.redirect, state, challenge))
        except Exception:
            cb.close()
            raise AccountError("No se pudo abrir el navegador") from None
        got = cb.wait(timeout, cancel)
        if "error" in got:
            raise AccountError("No se completó el inicio de sesión" +
                               (" (acceso denegado)" if got["error"] == "access_denied" else ""))
        status, tok = _request(ep.token, {
            "grant_type": "authorization_code", "code": got["code"], "redirect_uri": cb.redirect,
            "client_id": self.client_id, "code_verifier": verifier}, opener=self.opener, apikey=self.anon)
        if status != 200:
            raise AccountError("El servidor no aceptó el inicio de sesión" +
                               (f" ({c})" if (c := _why(tok)) else ""))
        if not tok.get("user") and isinstance(tok.get("access_token"), str):   # Supabase no dice quién es al dar el token
            st, u = _request(ep.user, token=tok["access_token"], opener=self.opener, apikey=self.anon)
            if st == 200:
                tok["user"] = u
        self._link_program(tok.get("access_token"), got["code"])
        return self._signed(tok, "oauth")

    def _link_program(self, access: object, code: str) -> None:
        """Con la verificación en dos pasos (D-491, G2), el «Permitir» con código vale para la sesión que enseñe el código
        de autorización de esa petición: se enseña una vez, ya cambiado (no sirve para nada más). Sin red o en un
        servidor sin los dos pasos no pasa nada: la sesión sigue igual."""
        if not isinstance(access, str) or not code:
            return
        try:
            _request(self.endpoints.account, json_body={"accion": "programa_vincular", "codigo": code}, token=access,
                     opener=self.opener, apikey=self.anon)
        except Exception:  # noqa: BLE001 — nunca impide entrar
            log.info("cuenta.vincular_fallo")

    def sign_in_password(self, email: str, password: str) -> Person:
        """Entrar con correo y contraseña desde el propio programa (D-466), por la acción «entrar» de la función
        `cuenta`. La contraseña va solo en esta petición, por https: nunca se guarda ni sale en un error o un registro.
        WrongCredentials (correo o contraseña, sin decir cuál), NotConfirmed, TooMany, SecondFactor u Offline."""
        ep = self.endpoints
        self.flush_pending()
        status, tok = _request(ep.account, json_body={"accion": "entrar", "correo": (email or "").strip(),
                                                      "contrasena": password or ""},
                               opener=self.opener, apikey=self.anon)
        why = _why(tok)
        if status == 401 or why == "credenciales":
            raise WrongCredentials("El correo o la contraseña no son correctos")
        if why == "sin_confirmar":
            raise NotConfirmed("Confirma tu correo para entrar: te enviamos un enlace al crear la cuenta")
        if why == "segundo_factor":
            raise SecondFactor("Tu cuenta tiene un segundo paso de seguridad: entra con el navegador")
        if why == "entrar_no_disponible":            # el servidor aún no tiene la 020: solo con el navegador
            raise SecondFactor("Ahora mismo no se puede entrar con la contraseña desde aquí: entra con el navegador")
        if status == 429 or why == "demasiadas":
            raise TooMany("Demasiados intentos. Espera unos minutos y vuelve a probar")
        if status != 200:
            raise AccountError("El servidor no aceptó la entrada" + (f" ({why})" if why else ""))
        if tok.get("paso") == "codigo" and isinstance(tok.get("vale"), str):
            raise CodeNeeded(tok["vale"], int(tok.get("expira_en") or 300))
        return self._signed(tok, "password")

    def sign_in_code(self, ticket: str, code: str) -> Person:
        """El código de la app de códigos tras `CodeNeeded` (D-491, trozo C). Seis cifras; los espacios no cuentan.
        WrongCode, CodeExpired (vuelve a la contraseña), TooMany u Offline. El código no se guarda ni sale en un error."""
        code = "".join((code or "").split())
        if len(code) != 6 or not code.isdigit():
            raise WrongCode("El código son seis cifras")
        status, tok = _request(self.endpoints.account, json_body={"accion": "entrar_codigo", "vale": ticket or "",
                                                                  "codigo": code},
                               opener=self.opener, apikey=self.anon)
        why = _why(tok)
        if why == "codigo_mal":
            raise WrongCode("Ese código no vale. Mira el que sale ahora en tu app: cambia cada 30 segundos")
        if why in ("vale", "vale_caducado"):
            raise CodeExpired("Ha pasado demasiado tiempo. Vuelve a escribir tu contraseña")
        if status == 429 or why == "demasiadas":
            raise TooMany("Demasiados intentos. Espera unos minutos y vuelve a probar")
        if status != 200:
            raise AccountError("El servidor no aceptó el código" + (f" ({why})" if why else ""))
        return self._signed(tok, "password")

    def two_step_state(self) -> dict | None:
        """Lo que dice el servidor de los dos pasos de esta cuenta (`dos_pasos_estado`): paso, tiene, códigos que
        quedan, modo, obligatorio_desde y retirada. None si el servidor aún no lo tiene (sin la 023) o no hay red."""
        try:
            status, d = _request(self.endpoints.account, json_body={"accion": "dos_pasos_estado"},
                                 token=self.access_token(), opener=self.opener, apikey=self.anon)
        except AccountError:
            return None
        if status == 403 and _why(d) == "segundo_factor":
            return {"paso": str((d or {}).get("paso") or "codigo"), "disponible": True}
        if status != 200 or not isinstance(d, dict) or not d.get("disponible"):
            return None
        return d

    def _signed(self, tok: dict, via: str) -> Person:
        """Lo común a entrar por el navegador y con contraseña: guardar, avisar y registrar el dispositivo."""
        tok = dict(tok, via=via)
        new_id = Person.from_user(tok.get("user")).id
        with self._lock:
            before = self._session()
        if before:
            self.sign_out(_quiet=True)              # nada de la sesión anterior pasa a la nueva
        with self._lock:
            self._store(tok, None)
            self._revoked = False
        self._emit("signed_in")
        if self.tells:
            _storage("signed_in", self.cfg_dir)          # la dueña: su nube sigue; otra persona: nada (D-448)
        if before and (before.get("person") or {}).get("id") != new_id:
            self._emit("account_changed")
        try:
            self.register_device()                 # sin red queda pendiente y se reintenta con device()
        except AccountError:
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
        if old and old.get("person") and old["person"].get("id") != person.get("id"):
            raise AccountError("El servidor devolvió otra persona al renovar")
        s = {"v": 1, "server": self.server, "access_token": a, "refresh_token": r, "lifetime": exp,
             "expires_at": self.clock() + exp, "person": person, "since": (old or {}).get("since", self.clock()),
             "via": tok.get("via") or (old or {}).get("via") or "oauth"}
        for k in ("device", "device_pending"):        # al renovar (misma sesión) se conserva el dispositivo
            if old and k in old:
                s[k] = old[k]
        self.secret.write(s)                           # primero al disco: si se corta, no se pierde el rotado
        self._sess = s
        self._mono = (r, self.mono() + exp)       # caducidad con el reloj monótono en este proceso

    # ---- usar
    def _fresh(self, s: dict) -> bool:
        """¿El token de acceso sigue valiendo? Con el reloj monótono si lo renovó este proceso (la hora del PC puede
        estar mal o cambiar), si no con la del PC. Nunca pide renovar más de una vez cada MIN_REFRESH_GAP s."""
        margin = min(REFRESH_MARGIN, s.get("lifetime", 3600) / 2)
        if self._mono and self._mono[0] == s["refresh_token"]:
            if self.mono() < self._mono[1] - margin:
                return True
        elif self.clock() < s["expires_at"] - margin:
            return True
        return self.mono() - self._last_refresh < MIN_REFRESH_GAP

    def access_token(self, force: bool = False) -> str:
        """Token de acceso vigente; renueva si hace falta. NotSignedIn, SessionRevoked u Offline.
        `force` = el servidor acaba de rechazar el que había (una vez por llamada, nunca en bucle)."""
        if not self.enabled():
            raise NotConfigured("La cuenta PHOOTFLOW no está configurada en este equipo")
        with self._lock:
            s = self._session()
            if not s:
                raise NotSignedIn("No has iniciado sesión en tu cuenta PHOOTFLOW")
            if not force and self._fresh(s):
                return s["access_token"]
            self._refresh(force)
            return self._sess["access_token"]

    def _dead(self, reason: str) -> SessionRevoked:
        self._drop_local()
        self._revoked = True
        self.revoked_reason = reason
        self._emit("revoked")
        return SessionRevoked(REVOKED_TEXT[reason])

    def _refresh(self, force: bool = False) -> None:
        with _FileLock(os.path.join(self.cfg_dir, LOCK)):
            disk = self._load()
            if disk is None:                       # otra ventana cerró la sesión
                self._sess = None
                raise NotSignedIn("No has iniciado sesión en tu cuenta PHOOTFLOW")
            if disk["refresh_token"] != self._sess["refresh_token"]:
                self._sess = disk                  # otro proceso ya rotó: usamos el suyo, nunca el viejo
                if not force and self.clock() < disk["expires_at"] - min(REFRESH_MARGIN, disk.get("lifetime", 3600) / 2):
                    return
            s = self._sess
            lost = bool(s.get("inflight"))         # una renovación anterior se mandó y no llegó la respuesta
            s["inflight"] = True
            self.secret.write(s)
            self._last_refresh = self.mono()
            status, tok = self._renew(s.get("via"), s["refresh_token"])   # Offline: queda «inflight» y se sabrá después
            if status == 200:
                s.pop("inflight", None)
                self._store(tok, s)
            elif status == 401 or (status == 400 and _why(tok) in DEAD_GRANT):
                raise self._dead("lost" if lost else "ended")
            else:                                  # 403 de un proxy, 429, 4xx raros: no es robo, la sesión sigue
                s.pop("inflight", None)
                self.secret.write(s)
                raise AccountError("El servidor de cuentas no renovó la sesión ahora; se intentará más tarde")
        self._emit("refreshed")
        self.flush_pending()

    def _renew(self, via: str | None, refresh_token: str) -> tuple[int, dict]:
        """Renovar: la sesión de OAuth por su ruta; la de correo y contraseña, por la de Auth de siempre."""
        if via == "password":
            return _request(self.endpoints.refresh, json_body={"refresh_token": refresh_token}, opener=self.opener,
                            apikey=self.anon)
        return _request(self.endpoints.token, {"grant_type": "refresh_token", "refresh_token": refresh_token,
                                               "client_id": self.client_id}, opener=self.opener, apikey=self.anon)

    def _authed(self, url: str, **kw) -> tuple[int, dict]:
        """Una petición con el token; si el servidor lo rechaza (401), renueva una vez y repite."""
        status, d = _request(url, token=self.access_token(), opener=self.opener, apikey=self.anon, **kw)
        if status == 401:
            status, d = _request(url, token=self.access_token(force=True), opener=self.opener, apikey=self.anon, **kw)
            if status == 401:
                with self._lock:
                    raise self._dead("ended")
        return status, d

    def fetch_person(self) -> Person:
        """Vuelve a leer la persona del servidor (correo verificado, nombre). Sin red: Offline."""
        status, u = self._authed(self.endpoints.user)
        if status == 403:
            raise AccountError("El servidor de cuentas no deja leer tu cuenta ahora")
        if status != 200:
            raise AccountError("No se pudo leer tu cuenta")
        p = Person.from_user(u)
        with self._lock:
            if self._sess:
                if self._sess["person"].get("id") != p.id:
                    raise AccountError("El servidor devolvió otra persona")
                self._sess["person"] = p.to_dict()
                self.secret.write(self._sess)
        return p

    # ---- salir
    def _drop_local(self) -> None:
        self._sess = None
        self._mono = None
        try:
            self.secret.delete()
        except OSError:
            log.warning("cuenta.no_se_pudo_borrar")

    def _pending(self) -> SecretFile:
        return SecretFile(os.path.join(self.cfg_dir, PENDING))

    def pending_count(self) -> int:
        try:
            return len((self._pending().read() or {}).get("items", []))
        except SecretError:
            return 0

    def _add_pending(self, s: dict) -> None:
        f = self._pending()
        try:
            items = (f.read() or {}).get("items", [])
        except SecretError:
            items = []
        items.append({"server": s["server"], "refresh_token": s["refresh_token"],
                      "via": s.get("via") or "oauth"})   # lo mínimo para cerrarla
        f.write({"items": items[-PENDING_MAX:]})

    def flush_pending(self) -> int:
        """Cierra en el servidor las sesiones que se cerraron aquí sin red. Devuelve cuántas quedan."""
        if not self.enabled():
            return 0
        f = self._pending()
        try:
            items = (f.read() or {}).get("items", [])
        except SecretError:
            items = []
        left = []
        for it in items:
            if it.get("server") != self.server:
                left.append(it)
                continue
            try:
                st, tok = self._renew(it.get("via"), it["refresh_token"])
                if st == 200 and isinstance(tok.get("access_token"), str):
                    st2, _ = _request(self.endpoints.logout + "?scope=local", data={}, token=tok["access_token"],
                                      opener=self.opener, apikey=self.anon)
                    if st2 not in (200, 204, 401):
                        left.append(it)
                elif st >= 400 and st not in (400, 401):
                    left.append(it)                # 403/429: más tarde. 400/401: ya no vale, nada que cerrar
            except AccountError:
                left.append(it)
        if left:
            f.write({"items": left})
        else:
            f.delete()
        if len(left) != len(items):
            log.info("cuenta.pendientes_cerradas")
        return len(left)

    def sign_out(self, _quiet: bool = False) -> bool:
        """Sale en este equipo. Siempre borra lo local. True si el servidor la cerró; si no (sin red), queda guardado
        cifrado lo mínimo para cerrarla al volver la conexión (`PENDING_TEXT`, `flush_pending`)."""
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
                                     opener=self.opener, apikey=self.anon)
                told = status in (200, 204)
            except AccountError:
                status = 0
            if not told:                       # sin red o token caducado: lo mínimo, cifrado, para cerrarla luego
                self._add_pending(s)
                if status == 401:
                    try:
                        told = self.flush_pending() == 0
                    except AccountError:
                        told = False
        if not _quiet:
            self._emit("signed_out")
        if self.tells:
            _storage("signed_out", self.cfg_dir)             # D-448: la nube de estos datos para en el acto
        return told

    def sign_out_everywhere(self) -> None:
        """Cierra todas las sesiones de la cuenta. Necesita conexión: sin ella no toca nada (Offline)."""
        status, _ = self._authed(self.endpoints.logout + "?scope=global", data={})
        if status not in (200, 204):
            raise AccountError("El servidor no cerró las sesiones")
        with self._lock:
            self._drop_local()
            self._revoked = False
        self._emit("signed_out")
        _storage("signed_out", self.cfg_dir)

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
        status, d = self._authed(self.endpoints.account, json_body={"accion": accion, **fields})
        if status == 403:
            if _code(d.get("error")) == "cuenta_inactiva":
                raise AccountInactive("Tu cuenta PHOOTFLOW no está activa")
            raise AccountError("El servidor de cuentas no deja hacerlo ahora")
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
        d = self._call("registrar_dispositivo", tipo="escritorio", app=CLIENT_ID, version=str(app_version),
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


def _storage(event: str, cfg_dir: str) -> None:
    """Avisa al almacenamiento de que se entra o se sale (`storage.people`). Nunca lanza."""
    try:
        from storage import people as PE
        getattr(PE, event)(cfg_dir)
    except Exception:  # noqa: BLE001
        pass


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



# ---------------------------------------------------------------- aviso de los dos pasos (D-491, trozo C)
def two_step_notice(state: dict | None, now: datetime.datetime | None = None) -> dict | None:
    """El aviso para activar los dos pasos, sin Qt: {kind, text, path} o None. `path` = dónde de la web de la cuenta
    (el alta se hace allí: Supabase la empieza y la acaba desde la misma dirección de internet). kind: «required»
    (ya hace falta para seguir), «soon» (aviso de los 30 días, D-491 4), «codes» (sin códigos de recuperación)."""
    if not state:
        return None
    paso = state.get("paso")
    if paso in ("activar", "poner_movil"):
        return {"kind": "required", "path": "/",
                "text": "Para seguir, protege tu cuenta con un código del móvil. Se hace en la web de tu cuenta."}
    if state.get("tiene"):
        if state.get("codigos") == 0:
            return {"kind": "codes", "path": "/",
                    "text": "No te quedan códigos de recuperación. Haz unos nuevos en la web de tu cuenta."}
        return None
    desde = state.get("obligatorio_desde")
    if isinstance(desde, str) and desde:
        try:
            when = datetime.datetime.fromisoformat(desde.replace("Z", "+00:00"))
        except ValueError:
            when = None
        if when is not None:
            now = now or datetime.datetime.now(datetime.timezone.utc)
            if when.tzinfo is None:
                when = when.replace(tzinfo=datetime.timezone.utc)
            days = (when - now).total_seconds() / 86400
            if days <= 0:
                return {"kind": "required", "path": "/",
                        "text": "Desde ahora hace falta un código del móvil para entrar. Actívalo en la web de tu cuenta."}
            n = max(1, int(days + 0.999))
            return {"kind": "soon", "path": "/",
                    "text": (f"Dentro de {n} día{'s' if n != 1 else ''} hará falta un código del móvil para entrar. "
                             "Actívalo ya en la web de tu cuenta: es un minuto.")}
    return None
