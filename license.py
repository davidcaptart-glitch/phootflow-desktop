"""Licencias de PhootFlow: activación en línea, token firmado y modo sin conexión.

- Al arrancar, `ensure()` comprueba la licencia en el servidor (Edge Function de Supabase). Si no hay red, vale el
  último token guardado mientras no pase su fecha «hasta» (7 días por defecto, se decide por clave en el servidor).
- El token lo firma el servidor con Ed25519 y aquí solo está la clave pública: editar licencia.json no sirve.
- La clave queda vinculada al equipo con una huella (MachineGuid de Windows pasado por SHA-256).
- Revocada, caducada o sin comprobar demasiado tiempo: la app lo muestra y no deja trabajar. No se toca nada de
  lo ya exportado.
- Con la cuenta PHOOTFLOW (fase 5, solo si `cuenta.json` tiene servidor): «Entrar con tu cuenta PhootFlow», sin
  clave. Ya no hay prueba de 30 días con todo abierto (D-486): se empieza en la versión gratuita, con un entorno
  que se elige y se cambia cada 30 días (`choose_environment`, D-484/D-485; lo decide el servidor con las dos señales
  del equipo). La versión gratuita no caduca: un token de la
  cuenta vencido o con el reloj raro sigue en gratuita sin conexión (no da nada de pago).
- El reloj: `visto` guarda la última hora vista y crece también con el tiempo que lleva el programa abierto (reloj
  monótono), así que congelar la hora no alarga un token.
La verificación Ed25519 está escrita en Python puro (RFC 8032) para no depender de DLL nuevas, que Smart App
Control podría bloquear.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from storage import home as _home
import platform
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

import net

SERVER = "https://exlegzodfrydddgcvbrp.supabase.co/functions/v1/licencias"
PUBLIC_KEY = "25792572162f00f8dd9586b5e9c6b2cd6f85da82d12c4c04816e2438be65b097"
CONTACTO = "David"
STORE = _home.data("licencia.json")
RELOJ_TOLERANCIA = 24 * 3600  # el reloj puede ir un día por detrás sin que se considere manipulado
TIMEOUT = 8


def server_url() -> str:
    # Solo sirve para pruebas: un servidor falso no puede firmar tokens con la clave privada real.
    return os.environ.get("PHOOTFLOW_LICENCIAS_URL") or SERVER


# ------------------------------------------------------------------ Ed25519 (RFC 8032), solo enteros de Python
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _add(a, b):
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    pa = (y1 - x1) * (y2 - x2) % _P
    pb = (y1 + x1) * (y2 + x2) % _P
    pc = 2 * t1 * t2 * _D % _P
    pd = 2 * z1 * z2 % _P
    e, f, g, h = pb - pa, pd - pc, pd + pc, pb + pa
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _mul(s: int, a):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _add(q, a)
        a = _add(a, a)
        s >>= 1
    return q


def _recover_x(y: int, sign: int):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(a) -> bytes:
    x, y, z, _ = a
    zi = pow(z, _P - 2, _P)
    x, y = x * zi % _P, y * zi % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(b: bytes):
    y = int.from_bytes(b, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _equal(a, b) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _hint(m: bytes) -> int:
    return int.from_bytes(hashlib.sha512(m).digest(), "little") % _L


def _expand(seed: bytes):
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def ed25519_public(seed: bytes) -> bytes:
    return _compress(_mul(_expand(seed)[0], _G))


def ed25519_sign(seed: bytes, msg: bytes) -> bytes:
    """Firma (la usa el servidor simulado de las pruebas; la app solo verifica)."""
    a, prefix = _expand(seed)
    pub = _compress(_mul(a, _G))
    r = _hint(prefix + msg)
    rs = _compress(_mul(r, _G))
    s = (r + _hint(rs + pub + msg) * a) % _L
    return rs + s.to_bytes(32, "little")


def ed25519_verify(pub: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pub) != 32 or len(sig) != 64:
        return False
    a = _decompress(pub)
    r = _decompress(sig[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= _L:
        return False
    h = _hint(sig[:32] + pub + msg)
    return _equal(_mul(s, _G), _add(r, _mul(h, a)))


# ------------------------------------------------------------------ token
def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_token(seed: bytes, data: dict) -> str:
    """Igual que la Edge Function (para el servidor simulado)."""
    p = _b64e(json.dumps(data, separators=(",", ":")).encode())
    return p + "." + _b64e(ed25519_sign(seed, p.encode()))


def decode_token(token: str | None) -> dict | None:
    """Contenido del token si la firma es válida; si no, None."""
    try:
        p, s = token.split(".")
        if not ed25519_verify(bytes.fromhex(PUBLIC_KEY), p.encode(), _b64d(s)):
            return None
        d = json.loads(_b64d(p))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


# ------------------------------------------------------------------ equipo y almacenamiento
def fingerprint() -> str:
    """Huella estable del equipo: no cambia al reinstalar PhootFlow ni al renombrar el PC."""
    raw = ""
    if os.name == "nt":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                               winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
            raw = str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except OSError:
            raw = ""
    if not raw:
        try:
            with open("/etc/machine-id", encoding="ascii") as f:
                raw = f.read().strip()
        except OSError:
            raw = f"{uuid.getnode():x}"
    return hashlib.sha256(("phootflow|" + raw).encode()).hexdigest()[:32]


# UUID de placa que traen muchas placas sin configurar (o con el mismo en todo un lote): no distinguen un PC.
PLACA_RELLENO = {
    "00000000-0000-0000-0000-000000000000", "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF",
    "03000200-0400-0500-0006-000700080009", "00020003-0004-0005-0006-000700080009",
    "12345678-1234-5678-90AB-CDDEEFAABBCC", "4C4C4544-0000-0000-0000-000000000000",
    "00000000-0000-0000-0000-0000000000FF", "01234567-8910-1112-1314-151617181920",
}
_PLACA: list = []


def _smbios_uuid() -> str:
    """UUID del sistema (SMBIOS tipo 1) como lo da Windows (Win32_ComputerSystemProduct.UUID), o ''."""
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            sig = 0x52534D42                                          # «RSMB»
            n = k32.GetSystemFirmwareTable(sig, 0, None, 0)
            if not n:
                return ""
            buf = ctypes.create_string_buffer(n)
            if k32.GetSystemFirmwareTable(sig, 0, buf, n) != n:
                return ""
            raw = buf.raw
            data, i = raw[8:8 + int.from_bytes(raw[4:8], "little")], 0
            while i + 4 <= len(data):
                tipo, largo = data[i], data[i + 1]
                if largo < 4:
                    break
                if tipo == 1 and largo >= 0x19:
                    u = data[i + 8:i + 24]
                    a = u[3::-1] + u[5:3:-1] + u[7:5:-1] + u[8:]        # los tres primeros campos, al revés
                    h = a.hex().upper()
                    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"
                if tipo == 127:
                    break
                j = i + largo                                          # textos de la estructura, hasta dos ceros
                while j + 1 < len(data) and not (data[j] == 0 and data[j + 1] == 0):
                    j += 1
                i = j + 2
        except Exception:
            return ""
        return ""
    try:
        with open("/sys/class/dmi/id/product_uuid", encoding="ascii") as f:
            return f.read().strip().upper()
    except OSError:
        return ""


def fingerprint2() -> str:
    """Señal 2 del equipo: sha256 del UUID de la placa, o '' si no hay o es de relleno. Solo la usa el servidor para
    que la prueba sea una por PC (formatear Windows cambia la huella 1, no esta). Nunca sale el UUID en claro."""
    if not _PLACA:
        u = _smbios_uuid().strip().upper()
        ok = len(u) == 36 and u not in PLACA_RELLENO and len(set(u.replace("-", ""))) > 2
        _PLACA.append(hashlib.sha256(("phootflow-placa|" + u).encode()).hexdigest() if ok else "")
    return _PLACA[0]


def machine_name() -> str:
    return (platform.node() or "equipo")[:80]


def _load() -> dict:
    try:
        with open(STORE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STORE)


_MONO: list = []          # (reloj monótono, `visto` al empezar) de este proceso


def _visto(d: dict, ahora: float | None = None) -> float:
    """La última hora vista: nunca baja, y con el programa abierto crece con el reloj monótono aunque la hora del PC
    se congele o se atrase."""
    v = max(float(d.get("visto", 0)), time.time() if ahora is None else ahora)
    if not _MONO:
        _MONO.append((time.monotonic(), v))
    m0, v0 = _MONO[0]
    return max(v, v0 + (time.monotonic() - m0))


def mask(clave: str) -> str:
    return clave[:8] + "…" + clave[-5:] if len(clave) > 14 else clave


def normalize(clave: str) -> str:
    return "".join(clave.split()).upper()


# ------------------------------------------------------------------ estado
@dataclass
class Estado:
    ok: bool
    codigo: str  # activa | sin_licencia | revocada | caducada | vencida | otro_equipo | reloj | clave_no_valida
    #               | producto | sin_productos | gratuita (con la cuenta: ok, sin nada pagado en este PC)
    mensaje: str
    titular: str = ""
    clave: str = ""
    hasta: float = 0.0
    emitido: float = 0.0
    en_linea: bool = False
    # Token v2: {código de derecho: vence (segundos) | None}. None aquí = token v1 (anterior al catálogo).
    derechos: dict | None = None
    productos: dict | None = None
    # Versión gratuita (D-274, `derechos.uso`): qué entornos van «completo» y cuáles en «gratuita». None = token sin
    # `uso` (los de hoy): todo como siempre.
    uso: dict | None = None
    # Con la cuenta (fase 5): «cuenta» o «» (clave); qué pasó con la prueba al entrar y por qué va en gratuita.
    via: str = ""
    prueba: str | None = None
    motivo: str | None = None

    @property
    def gratuita(self) -> bool:
        return bool(self.uso and self.uso.get("gratuita"))


def _uso_gratuito() -> dict:
    import derechos
    return derechos.uso({"derechos": {}})


class ErrorLicencia(Exception):
    pass


def evaluate(d: dict | None = None, ahora: float | None = None) -> Estado:
    """Estado sin conexión, a partir de lo guardado en este equipo."""
    d = _load() if d is None else d
    ahora = time.time() if ahora is None else ahora
    clave = d.get("clave", "")
    if d.get("codigo") == "clave_no_valida":
        return Estado(False, "clave_no_valida", "Esta clave ya no existe. Escribe otra.", clave=clave)
    t = decode_token(d.get("token"))
    if not t:
        return Estado(False, "sin_licencia", "Escribe tu clave de activación para empezar.", clave=clave)
    via = "cuenta" if t.get("via") == "cuenta" else ""
    base = dict(titular=t.get("titular", ""), clave=t.get("clave", clave),
                hasta=float(t.get("hasta", 0)), emitido=float(t.get("emitido", 0)),
                derechos=t.get("derechos") if isinstance(t.get("derechos"), dict) else None,
                productos=t.get("productos") if isinstance(t.get("productos"), dict) else None,
                uso=t.get("uso") if isinstance(t.get("uso"), dict) else None, via=via,
                motivo=d.get("motivo") if via else None)
    if t.get("producto", "escritorio") != "escritorio":
        return Estado(False, "producto", "Esta clave es de la app móvil de PhootFlow, no de la de PC.", **base)
    if t.get("huella") != fingerprint():
        return Estado(False, "otro_equipo", "Esta licencia se activó en otro equipo.", **base)
    if t.get("estado") == "revocada":
        return Estado(False, "revocada", f"Esta licencia se ha desactivado. Habla con {CONTACTO}.", **base)
    if t.get("estado") == "caducada":
        return Estado(False, "caducada", f"Esta licencia ha caducado. Habla con {CONTACTO} para renovarla.",
                      **base)
    visto = float(d.get("visto", 0))
    reloj = ahora + RELOJ_TOLERANCIA < max(base["emitido"], visto)
    vencida = ahora > base["hasta"]
    if via and (reloj or vencida) and base["uso"] is not None:
        # La gratuita no caduca: sin conexión (o con la hora rara) se sigue en gratuita, que no da nada de pago.
        base.update(derechos={}, productos={}, uso=_uso_gratuito())
        return Estado(True, "gratuita", "Versión gratuita (sin comprobar). Conéctate para recuperar lo que "
                                        "tengas contratado.", **base)
    if reloj:
        return Estado(False, "reloj", "La fecha de este equipo está atrasada. Corrígela y vuelve a abrir "
                                      "PhootFlow.", **base)
    if vencida:
        return Estado(False, "vencida", "Hace demasiado que no se comprueba la licencia. Conéctate a internet y "
                                        "pulsa «Comprobar».", **base)
    if base["derechos"] is not None:
        import entitlements
        if not entitlements.Entitlements(base["derechos"]).environments(ahora):
            if base["uso"] is not None and base["uso"].get("gratuita"):
                why = (" Tu licencia ya está en todos sus PCs: libera uno en Mi cuenta para usar aquí lo "
                       "contratado." if base["motivo"] == "limite_equipos" else "")
                return Estado(True, "gratuita", "Versión gratuita: todos los módulos, exportando hasta 2048 px."
                              + why, **base)
            return Estado(False, "sin_productos", "Tu licencia no tiene ningún producto activo. Habla con "
                                                 f"{CONTACTO} para contratarlo o renovarlo.", **base)
    dias = max(0, int((base["hasta"] - ahora + 3600) // 86400))
    return Estado(True, "activa", f"Licencia activa. Funciona sin conexión {dias} día(s) más.", **base)


def _post(payload: dict, timeout: float = TIMEOUT, url: str | None = None,
          token: str | None = None) -> tuple[int, dict]:
    """(código HTTP, JSON). Lanza OSError si no hay conexión con el servidor."""
    h = {"Content-Type": "application/json", "User-Agent": "PhootFlow"}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url or server_url(), data=json.dumps(payload).encode(), headers=h)
    try:
        with net.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except ValueError:
            body = {}
        if e.code >= 500:
            raise OSError(f"servidor {e.code}") from e
        return e.code, body if isinstance(body, dict) else {}
    except ValueError as e:  # respuesta que no es JSON (portal cautivo, proxy…)
        raise OSError("respuesta no válida") from e


def _online(clave: str, timeout: float) -> Estado:
    """Pregunta al servidor y guarda el resultado. Lanza OSError sin conexión y ErrorLicencia si la rechaza."""
    from version import __version__
    pedido = {"clave": clave, "huella": fingerprint(), "nombre": machine_name(), "version": __version__,
              "producto": "escritorio"}
    if fingerprint2():
        pedido["huella2"] = fingerprint2()
    code, body = _post(pedido, timeout)
    d = _load()
    if code == 200 and decode_token(body.get("token")):
        d.update(clave=clave, token=body["token"], comprobada=time.time(), codigo="")
        for k in ("via", "motivo", "prueba"):
            d.pop(k, None)
        d["visto"] = _visto(d)
        _save(d)
        st = evaluate(d)
        st.en_linea = True
        return st
    if code == 404:
        if d.get("clave") == clave:
            d.update(token=None, codigo="clave_no_valida")
            _save(d)
        raise ErrorLicencia("Esa clave no existe. Revisa que esté bien escrita.")
    if code == 403 and body.get("error") == "producto_distinto":
        app = {"lite": "PhootFlow Lite", "pro": "PhootFlow Pro"}.get(body.get("producto"), "otra app")
        raise ErrorLicencia(f"Esta clave es de {app} para el móvil. Para el PC necesitas una clave de escritorio.")
    if code == 426 and body.get("error") == "actualizar":
        raise ErrorLicencia(f"Tu licencia necesita PhootFlow {body.get('minima', 'más reciente')} o posterior. "
                            "Actualiza PhootFlow y vuelve a intentarlo.")
    if code == 409:
        raise ErrorLicencia("Esta clave ya está en uso en otro equipo. Si has cambiado de PC, pide a "
                            f"{CONTACTO} que libere el anterior.")
    if code == 200:
        raise ErrorLicencia("El servidor ha respondido con una firma que no es válida.")
    raise ErrorLicencia(f"El servidor no ha aceptado la petición ({code}).")


def activate(clave: str, timeout: float = TIMEOUT) -> Estado:
    clave = normalize(clave)
    if not clave:
        raise ErrorLicencia("Escribe la clave.")
    try:
        return _online(clave, timeout)
    except OSError as e:
        raise ErrorLicencia("No hay conexión con el servidor de licencias. Para activar hace falta internet "
                            "una vez.") from e


# ------------------------------------------------------------------ con la cuenta PHOOTFLOW (fase 5)
TEXTO_PRUEBA = {
    "empezada": "Tienes {dias} días con todo PhootFlow abierto. Después sigues en la versión gratuita.",
    "prueba_usada_equipo": "Este PC ya hizo la prueba gratuita: entras en la versión gratuita.",
    "prueba_usada": "Tu cuenta ya hizo la prueba gratuita: entras en la versión gratuita.",
}


def _account():
    """La cuenta PHOOTFLOW de este equipo, o None si no está configurada (entonces todo sigue como siempre)."""
    try:
        import cuenta_phootflow as CP
        a = CP.Account(os.path.dirname(STORE))
        return a if a.enabled() else None
    except Exception:
        return None


def account_available() -> bool:
    return _account() is not None


def _account_url(a) -> str:
    return os.environ.get("PHOOTFLOW_LICENCIAS_URL") or a.server.rstrip("/") + "/functions/v1/licencias"


def _account_request(timeout: float, a, extra: dict | None = None) -> tuple[int, dict]:
    """(código HTTP, JSON) de pedir el token con la sesión de la cuenta. OSError sin conexión; ErrorLicencia si la
    sesión no vale. Ya no se pide la prueba con todo abierto (D-486): se empieza con un entorno gratuito. `extra` =
    {"accion": "entorno", "entorno": …, "quedarse": …} para elegir o cambiar el entorno gratuito (D-484/D-485)."""
    import cuenta_phootflow as CP
    from version import __version__
    pedido = {"accion": "cuenta", "huella": fingerprint(), "nombre": machine_name(), "version": __version__,
              "producto": "escritorio", "dos_pasos": 1, **(extra or {})}   # sabe del código (si no: «actualizar»)
    if fingerprint2():
        pedido["huella2"] = fingerprint2()
    code, body = 0, {}
    for intento in (False, True):                     # un token rechazado se renueva una vez, nunca en bucle
        try:
            tok = a.access_token(force=intento)
        except CP.Offline as e:
            raise OSError("sin conexión con la cuenta") from e
        except CP.AccountError as e:
            raise ErrorLicencia("Entra otra vez con tu cuenta PhootFlow.") from e
        code, body = _post(pedido, timeout, url=_account_url(a), token=tok)
        if code != 401:
            break
    return code, body


def _account_data(d: dict, body: dict) -> dict:
    """Lo guardado con el token de la cuenta, sin clave. La clave de antes no se pierde: va a `anterior`."""
    n = dict(d)
    if d.get("clave"):
        n["anterior"] = {"clave": d["clave"], "token": d.get("token"), "hasta": time.time()}
    n.update(clave="", token=body["token"], comprobada=time.time(), codigo="", via="cuenta",
             motivo=body.get("motivo"))
    n.pop("prueba", None)
    if body.get("prueba"):
        n["prueba"] = body["prueba"]
    n["visto"] = _visto(n)
    return n


def _online_account(timeout: float = TIMEOUT, account=None, extra: dict | None = None) -> Estado:
    """Token con la sesión de la cuenta, sin clave. OSError sin conexión; ErrorLicencia si no se puede."""
    a = account or _account()
    if a is None:
        raise ErrorLicencia("La cuenta PhootFlow no está configurada en este equipo.")
    code, body = _account_request(timeout, a, extra)
    if code == 409 and extra:                             # elegir el entorno gratuito: lo que dice el servidor
        raise ErrorLicencia(environment_refusal(body))
    if code == 200 and decode_token(body.get("token")):
        d = _account_data(_load(), body)
        _save(d)
        st = evaluate(d)
        st.en_linea, st.prueba = True, body.get("prueba")
        return st
    if code == 401:
        raise ErrorLicencia("Tu sesión de la cuenta PhootFlow ha caducado. Entra otra vez.")
    if code == 403 and body.get("error") == "segundo_factor":      # la verificación en dos pasos (D-491)
        raise ErrorLicencia("Tu cuenta tiene la verificación en dos pasos: vuelve a entrar con tu cuenta y pon el "
                            "código de tu app.")
    if code == 403:
        raise ErrorLicencia("Tu cuenta PhootFlow no está activa. Mira tu correo o entra en Mi cuenta.")
    if code == 426 and body.get("error") == "actualizar":
        raise ErrorLicencia(f"Necesitas PhootFlow {body.get('minima', 'más reciente')} o posterior. "
                            "Actualiza PhootFlow y vuelve a intentarlo.")
    if code == 429:
        raise ErrorLicencia("Demasiados intentos seguidos. Espera un rato y vuelve a probar.")
    if code == 200:
        raise ErrorLicencia("El servidor ha respondido con una firma que no es válida.")
    raise ErrorLicencia(f"El servidor no ha aceptado la petición ({code}).")


# ---- pasar de la clave a la licencia de la cuenta (D-463): nadie ve ni pega una clave
def _vigentes(st: Estado, ahora: float) -> tuple[dict, object]:
    import entitlements as EN
    E = EN.Entitlements(st.derechos, st.productos, st.uso)     # derechos None (token v1) = todo
    return {c: v for c, v in E.grants.items() if E.allowed(c, ahora)}, E


def covers(new: Estado, old: Estado, ahora: float | None = None) -> bool:
    """¿La licencia `new` da todo lo que da `old`? Ningún derecho de menos ni que venza antes, ningún módulo (los 10,
    también los de 3D) que pase de completo a gratuita y nunca caer en la gratuita. Un token v1 (sin derechos) cuenta
    como todo."""
    ahora = time.time() if ahora is None else ahora
    if not new.ok or (new.gratuita and not old.gratuita) or (new.codigo == "gratuita" and old.codigo != "gratuita"):
        return False
    if not old.ok:
        return True
    import derechos as D
    viejos, Eo = _vigentes(old, ahora)
    nuevos, En = _vigentes(new, ahora)
    for code, vence in viejos.items():
        if code not in nuevos:
            return False
        nv = nuevos[code]
        if nv is not None and (vence is None or float(nv) < float(vence)):
            return False
    # También FORMS, SCULPT y RENDER (D-281): un token v1 los abre completos y uno con `uso` los deja en gratuita si
    # no trae su derecho. Si se perderían, no se pasa.
    return all(En.mode(e, ahora) == "completo" for e in D.APP_ENVIRONMENTS if Eo.mode(e, ahora) == "completo")


def switch_to_account(timeout: float = TIMEOUT, account=None, old: Estado | None = None) -> Estado | None:
    """Con una clave guardada y sesión de la cuenta: pide la licencia de la cuenta (sin pedir la prueba) y pasa a ella
    solo si cubre todo lo de ahora (`covers`). La clave va a `anterior` en licencia.json, no se borra. Devuelve el
    estado nuevo si ha pasado; None si se queda como estaba (sin red, con error o si la cuenta da menos)."""
    import cuenta_phootflow as CP
    d = _load()
    if not d.get("clave"):
        return None
    a = account or _account()
    if a is None or a.status() != CP.SIGNED_IN:
        return None
    try:
        code, body = _account_request(timeout, a)
    except (OSError, ErrorLicencia):
        return None
    if code != 200 or not decode_token(body.get("token")):
        return None
    d = _load()                                   # lo de ahora, por si otro hilo lo cambió mientras tanto
    if not d.get("clave"):
        return None
    n = _account_data(d, body)
    new = evaluate(n)
    if not covers(new, old if old is not None else evaluate(d)):
        return None
    _save(n)
    new.en_linea = True
    return new


def activate_account(timeout: float = TIMEOUT, cancel: threading.Event | None = None, account=None) -> Estado:
    """«Entrar con tu cuenta PhootFlow»: abre el navegador si no hay sesión y pide el token. Ya no pide la prueba
    (D-486). Bloquea: llamar desde un hilo."""
    import cuenta_phootflow as CP
    a = account or _account()
    if a is None:
        raise ErrorLicencia("La cuenta PhootFlow no está configurada en este equipo.")
    if a.status() != CP.SIGNED_IN:
        try:
            a.sign_in(cancel=cancel)
        except CP.Cancelled as e:
            raise ErrorLicencia("Has cancelado la entrada con la cuenta.") from e
        except CP.AccountError as e:
            raise ErrorLicencia(str(e) or "No se pudo entrar con la cuenta.") from e
    d = _load()
    if d.get("clave"):
        st = switch_to_account(timeout, account=a)        # nunca pide la prueba ni deja una licencia peor
        if st is not None:
            return st
        cur = evaluate(d)
        if cur.ok:
            return cur                                     # la clave da más que la cuenta: se sigue con ella
    try:
        return _online_account(timeout, account=a)
    except OSError as e:
        raise ErrorLicencia("No hay conexión con el servidor de licencias. Para entrar hace falta internet "
                            "una vez.") from e


# ---- el entorno gratuito (D-484, D-485): se elige y se cambia en el servidor, con su hora
REFUSALS = {
    "probado": "Ese entorno ya lo has probado: solo puedes volver a él para quedártelo.",
    "fijo": "Ya te quedaste con un entorno gratuito: para otro, contrátalo.",
    "mismo": "Ya estás en ese entorno.",
    "no_disponible": "Aún no se elige el entorno gratuito: sigues como hasta ahora.",
}


def environment_refusal(body: dict) -> str:
    """Una frase para el «no» del servidor al elegir el entorno gratuito."""
    code = str(body.get("error") or "")
    if code == "pronto":
        try:
            dia = time.strftime("%d/%m/%Y", time.localtime(float(body.get("desde"))))
            return f"Podrás cambiar de entorno gratuito a partir del {dia} (cada 30 días)."
        except (TypeError, ValueError):
            return "Aún no puedes cambiar de entorno gratuito: cada turno dura 30 días."
    return REFUSALS.get(code, "El servidor no ha aceptado el cambio de entorno.")


def choose_environment(env: str, keep: bool = False, timeout: float = TIMEOUT, account=None) -> Estado:
    """Elige o cambia el entorno gratuito («PF-PHO», «PF-CRV», «PF-FSH», «PF-3D»); `keep` = quedarse con él para
    siempre. Lo decide el servidor (plazo, probados, fijo). Bloquea: llamar desde un hilo. ErrorLicencia con la frase
    para enseñar; sin conexión no se puede (el elegido sigue valiendo lo que dure el token)."""
    try:
        return _online_account(timeout, account=account,
                               extra={"accion": "entorno", "entorno": str(env), "quedarse": bool(keep)})
    except OSError as e:
        raise ErrorLicencia("Para cambiar de entorno hace falta conexión.") from e


def prueba_texto(st: Estado) -> str:
    """Una frase para lo que pasó con la prueba al entrar con la cuenta («» si nada)."""
    t = TEXTO_PRUEBA.get(st.prueba or "", "")
    if st.prueba == "empezada":
        vence = [v for v in (st.derechos or {}).values() if v]
        dias = max(1, round((min(vence) - time.time()) / 86400)) if vence else 30
        t = t.format(dias=dias)
    return t


def _session_stamp() -> float:
    """Cuándo cambió la sesión de la cuenta en este equipo (0 sin sesión). Solo mira la fecha del archivo."""
    try:
        import cuenta_phootflow as CP
        return os.path.getmtime(os.path.join(os.path.dirname(STORE), CP.SECRET))
    except (OSError, ImportError, AttributeError):
        return 0.0


def after_sign_in(timeout: float = TIMEOUT) -> Estado | None:
    """Se acaba de entrar con la cuenta (evento «signed_in», desde cualquier ventana): si se trabaja con una clave, pasa
    a la licencia de la cuenta cuando esta lo cubre todo. Bloquea: llamar desde un hilo. Nunca lanza."""
    try:
        return switch_to_account(timeout)
    except Exception:  # noqa: BLE001
        return None


def listen(account) -> None:
    """Engancha `after_sign_in` (en un hilo) al evento «signed_in» de una cuenta concreta. `watch` ya lo nota en
    cualquier ventana; esto solo lo adelanta."""
    def on(ev):
        if ev == "signed_in" and _load().get("clave"):
            threading.Thread(target=after_sign_in, daemon=True).start()
    if on not in getattr(account, "listeners", []):
        account.listeners.append(on)


def refresh(timeout: float = TIMEOUT) -> Estado:
    """Comprueba en línea si se puede; si no hay red, decide con el último token guardado."""
    d = _load()
    clave = d.get("clave", "")
    if not clave and d.get("via") == "cuenta" and account_available():
        try:
            return _online_account(timeout)
        except ErrorLicencia as e:
            st = evaluate()            # la sesión de la cuenta no vale: el token guardado sigue hasta su fecha
            if not st.ok:
                st.mensaje = str(e)
            return st
        except OSError:
            pass
    elif clave:
        try:
            st = _online(clave, timeout)
            return switch_to_account(timeout, old=st) or st
        except ErrorLicencia as e:
            st = evaluate()
            if st.ok:  # el servidor la rechaza (p. ej. equipo liberado y ocupado por otro)
                d = _load()
                d["token"] = None
                _save(d)
                st = evaluate()
            st.mensaje = str(e)
            return st
        except OSError:
            pass
    d = _load()
    if d:
        d["visto"] = _visto(d)
        _save(d)
    return evaluate(d)


# ------------------------------------------------------------------ lo contratado, en palabras (nunca la clave)
PLAN_NAMES = {"PF-ALL": "Todo incluido", "PF-PHO": "Photography", "PF-CRV": "Creative", "PF-FSH": "Fashion",
              "PF-DES": "Design", "PF-3D": "3D Design"}
PLAN_ORDER = ("PF-ALL", "PF-PHO", "PF-CRV", "PF-FSH", "PF-DES", "PF-3D")


def _plan_name(code: str) -> str:
    if code in PLAN_NAMES:
        return PLAN_NAMES[code]
    if code.startswith("WS-"):
        return "Espacio " + code[3:].replace("-", " ").title()
    return code


def _until(v) -> str:
    return " · hasta el " + time.strftime("%d/%m/%Y", time.localtime(float(v))) if v else ""


def plan(st: Estado | None = None, ahora: float | None = None) -> list[str]:
    """Lo contratado, una línea por cosa: «Todo incluido», «Photography · hasta el 12/03/2027», «Gratuita»,
    «Prueba gratuita · hasta el …». Para el menú del usuario y Ajustes › Cuenta y licencia; nunca lleva la clave."""
    st = evaluate() if st is None else st
    ahora = time.time() if ahora is None else ahora
    if not st.ok:
        return [st.mensaje]
    if st.gratuita or st.codigo == "gratuita":
        return ["Gratuita"]
    if st.derechos is None:                                   # token v1: todo, como siempre
        return ["Todo incluido"]
    vivos = {k: v for k, v in (st.productos or {}).items() if v is None or float(v) >= ahora}
    if vivos:
        orden = sorted(vivos, key=lambda k: (PLAN_ORDER.index(k) if k in PLAN_ORDER else len(PLAN_ORDER), k))
        if "PF-ALL" in vivos:                                  # lo que ya trae el completo no se repite
            orden = ["PF-ALL"] + [k for k in orden if k.startswith("WS-") and vivos[k] != vivos["PF-ALL"]]
        return [_plan_name(k) + _until(vivos[k]) for k in orden]
    import derechos as D
    vence = [v for v in st.derechos.values() if v is not None and float(v) >= ahora]
    hasta = _until(min(vence)) if vence else ""
    if st.via == "cuenta" and _load().get("prueba") == "empezada" and vence:
        return ["Prueba gratuita" + hasta]
    if all(c in st.derechos for c, _, _ in D.GRANTS):
        return ["Todo incluido" + hasta]
    fam = [f for f in (st.uso or {}).get("familias") or [] if f in PLAN_NAMES]
    return [PLAN_NAMES[f] + hasta for f in fam] or ["Algunos módulos" + hasta]


def shows_key(st: Estado | None = None) -> bool:
    """¿Se enseña la clave? Solo a quien sigue con una de las de antes (no con la cuenta)."""
    st = evaluate() if st is None else st
    return bool(st.clave) and st.via != "cuenta"


# ------------------------------------------------------------------ interfaz
def _fmt(ts: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(ts)) if ts else "—"


def _dialog_classes():
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import (QApplication, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                                   QPushButton, QVBoxLayout)

    class _Hilo(QObject):
        """Lleva a la ventana el resultado de entrar con la cuenta (se espera al navegador en otro hilo)."""
        done = Signal(object)

    import theme as T

    def btn(text, kind):
        b = QPushButton(text)
        b.setObjectName(kind)
        b.setCursor(Qt.PointingHandCursor)
        return b

    class ActivateDialog(QDialog):
        """Pide la clave. Se acepta solo cuando la licencia queda activa."""

        def __init__(self, st: Estado, parent=None):
            super().__init__(parent)
            self.setWindowTitle("Licencia de PhootFlow")
            self.setMinimumWidth(460)
            v = QVBoxLayout(self)
            v.setContentsMargins(24, 22, 24, 20)
            v.setSpacing(12)
            title = QLabel("Activa PhootFlow")
            title.setStyleSheet(f"font-size: 15pt; font-weight: 600; color: {T.TEXT};")
            v.addWidget(title)
            self.msg = QLabel()
            self.msg.setWordWrap(True)
            v.addWidget(self.msg)
            self.key = QLineEdit(st.clave if st.codigo not in ("revocada", "caducada", "clave_no_valida")
                                 and st.via != "cuenta" else "")
            self.key.setPlaceholderText("PF-XXXXX-XXXXX-XXXXX-XXXXX")
            self.key.returnPressed.connect(self.do_activate)
            v.addWidget(self.key)
            info = QLabel("La licencia se vincula a este equipo. Después funciona sin conexión unos días; "
                          "lo que ya hayas exportado es tuyo pase lo que pase.")
            info.setObjectName("muted")
            info.setWordWrap(True)
            v.addWidget(info)
            h = QHBoxLayout()
            h.addStretch(1)
            self.b_exit = btn("Salir", "ghost")
            self.b_exit.clicked.connect(self.reject)
            self.b_retry = btn("Comprobar", "ghost")
            self.b_retry.clicked.connect(self.do_retry)
            self.b_retry.setVisible(bool(st.clave) and st.codigo in ("vencida", "otro_equipo", "reloj",
                                                                     "sin_productos"))
            self.b_ok = btn("Activar", "primary")
            self.b_ok.clicked.connect(self.do_activate)
            for b in (self.b_exit, self.b_retry, self.b_ok):
                h.addWidget(b)
            v.addLayout(h)
            # Con la cuenta PHOOTFLOW configurada: entrar sin clave (prueba la primera vez, luego la gratuita)
            self.b_account = None
            self._cancel = None
            if account_available():
                self.b_account = btn("Entrar con tu cuenta PhootFlow", "ghost")
                self.b_account.clicked.connect(self.do_account)
                cuenta = QLabel("Sin clave: la primera vez en este PC tienes 30 días con todo; después, la versión "
                                "gratuita, que no caduca.")
                cuenta.setObjectName("muted")
                cuenta.setWordWrap(True)
                v.addWidget(self.b_account)
                v.addWidget(cuenta)
                self.l_account = cuenta
                self._hilo = _Hilo(self)
                self._hilo.done.connect(self._account_done)
            self.show_state(st)

        def hide_account(self):
            """Desde la pantalla de entrar (`usuario_cuenta_ui.EntryDialog`), que ya ofrece la cuenta: solo la clave."""
            if self.b_account is not None:
                self.b_account.hide()
                self.l_account.hide()

        def show_state(self, st: Estado, error: bool | None = None):
            bad = (not st.ok and st.codigo != "sin_licencia") if error is None else error
            self.msg.setStyleSheet(f"color: {T.WARN if bad else T.MUTED};")
            self.msg.setText(st.mensaje)

        def _busy(self, on: bool):
            for w in (self.b_ok, self.b_retry, self.key):
                w.setEnabled(not on)
            if on:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                QApplication.processEvents()
            else:
                QApplication.restoreOverrideCursor()

        def do_activate(self):
            self._busy(True)
            try:
                st = activate(self.key.text())
            except ErrorLicencia as e:
                self._busy(False)
                return self.show_state(Estado(False, "error", str(e)), True)
            self._busy(False)
            if st.ok:
                return self.accept()
            self.show_state(st)

        def do_retry(self):
            self._busy(True)
            st = refresh()
            self._busy(False)
            if st.ok:
                return self.accept()
            self.show_state(st)

        def do_account(self):
            if self._cancel is not None:               # segundo clic = cancelar la espera del navegador
                self._cancel.set()
                return
            self._cancel = threading.Event()
            for w in (self.b_ok, self.b_retry, self.key):
                w.setEnabled(False)
            self.b_account.setText("Cancelar")
            self.show_state(Estado(False, "espera", "Termina de entrar en el navegador…"), False)

            def run(cancel=self._cancel, done=self._hilo.done):
                try:
                    done.emit(activate_account(cancel=cancel))
                except ErrorLicencia as e:
                    done.emit(e)
                except Exception as e:   # noqa: BLE001 — nunca dejar la ventana esperando
                    done.emit(ErrorLicencia(f"No se pudo entrar con la cuenta ({type(e).__name__})."))
            threading.Thread(target=run, daemon=True).start()

        def _tell(self, texto: str):                    # se sustituye en las pruebas
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "PhootFlow", texto)

        def _account_done(self, r):
            self._cancel = None
            self.b_account.setText("Entrar con tu cuenta PhootFlow")
            for w in (self.b_ok, self.b_retry, self.key):
                w.setEnabled(True)
            if isinstance(r, ErrorLicencia):
                return self.show_state(Estado(False, "error", str(r)), True)
            if r.ok:
                self.resultado = r
                aviso = prueba_texto(r)
                if aviso or r.gratuita:
                    self._tell(" ".join(x for x in (aviso, r.mensaje) if x))
                return self.accept()
            self.show_state(r)

    class StatusDialog(QDialog):
        """Estado de la licencia (opción de la barra lateral)."""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setWindowTitle("Licencia")
            self.setMinimumWidth(440)
            v = QVBoxLayout(self)
            v.setContentsMargins(22, 20, 22, 18)
            v.setSpacing(12)
            self.form = QFormLayout()
            self.form.setHorizontalSpacing(18)
            self.lbl = {}
            for k, t in (("estado", "Estado"), ("plan", "Contratado"), ("titular", "Titular"), ("clave", "Clave"),
                         ("equipo", "Este equipo"), ("hasta", "Sin conexión hasta"),
                         ("comprobada", "Última comprobación")):
                lab = QLabel()
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lab.setWordWrap(True)
                self.form.addRow(QLabel(t), lab)
                self.lbl[k] = lab
            v.addLayout(self.form)
            h = QHBoxLayout()
            b_change = self.b_change = btn("Cambiar clave…", "ghost")
            b_change.clicked.connect(self.change)
            b_check = btn("Comprobar ahora", "ghost")
            b_check.clicked.connect(self.check)
            b_close = btn("Cerrar", "primary")
            b_close.clicked.connect(self.accept)
            h.addWidget(b_change)
            h.addStretch(1)
            h.addWidget(b_check)
            h.addWidget(b_close)
            v.addLayout(h)
            self.fill(evaluate())

        def fill(self, st: Estado):
            color = T.OK if st.ok else T.WARN
            self.lbl["estado"].setText(st.mensaje)
            self.lbl["estado"].setStyleSheet(f"color: {color};")
            self.lbl["plan"].setText("\n".join(plan(st)) if st.ok else "—")
            self.lbl["titular"].setText(st.titular or "—")
            key = shows_key(st)                       # la clave, solo para quien sigue con una de las de antes
            self.lbl["clave"].setText(mask(st.clave) if key else "—")
            for w in (self.lbl["clave"], self.form.labelForField(self.lbl["clave"])):
                w.setVisible(key)
            self.b_change.setVisible(st.via != "cuenta")
            self.lbl["equipo"].setText(f"{machine_name()} · {fingerprint()[:8]}")
            self.lbl["hasta"].setText(_fmt(st.hasta))
            self.lbl["comprobada"].setText(_fmt(float(_load().get("comprobada", 0))))

        def check(self):
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                st = refresh()
            finally:
                QApplication.restoreOverrideCursor()
            self.fill(st)

        def change(self):
            dlg = ActivateDialog(Estado(False, "sin_licencia", "Escribe la clave nueva."), self)
            dlg.key.clear()
            dlg.exec()
            self.fill(evaluate())

    return ActivateDialog, StatusDialog


def ensure(parent=None) -> bool:
    """Comprobación de arranque. True si se puede trabajar; si no, pide la clave hasta que valga o se salga."""
    st = refresh(timeout=6)
    if st.ok:
        return True
    from PySide6.QtWidgets import QDialog
    return _first_dialog(st, parent).exec() == QDialog.Accepted and evaluate().ok


def _first_dialog(st: Estado, parent=None):
    """Lo que se ve al abrir sin licencia: con servidor de cuentas, «Entra en PhootFlow» (D-448; la clave sigue ahí);
    sin él, o con un problema de una clave ya puesta, la ventana de la clave de siempre."""
    if account_available() and (st.codigo == "sin_licencia" or st.via == "cuenta"):
        try:
            from PySide6.QtCore import QSettings
            from usuario_cuenta_ui import EntryDialog
            return EntryDialog(st, parent, settings=QSettings("PhootFlow", "PhootFlow"))
        except Exception:                          # nunca dejar a nadie fuera por esta pantalla
            pass
    ActivateDialog, _ = _dialog_classes()
    return ActivateDialog(st, parent)


def show_status(parent=None) -> None:
    _, StatusDialog = _dialog_classes()
    StatusDialog(parent).exec()


_WATCH = None
SESSION_POLL_MS = 20_000


def watch(window, hours: float = 6.0) -> None:
    """Revisa la licencia cada pocas horas con la app abierta. Si deja de valer, bloquea la ventana (una
    exportación en marcha termina igualmente) con el diálogo modal de la clave; si se sale, se cierra con
    normalidad."""
    global _WATCH
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtWidgets import QDialog

    class Watcher(QObject):
        result = Signal(object)

        def __init__(self):
            super().__init__(window)
            self.result.connect(self.handle)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(int(hours * 3600 * 1000))
            self.busy = False
            # Entrar con la cuenta en cualquier ventana cambia el archivo de la sesión: con una clave, se mira si la
            # licencia de la cuenta lo cubre todo (D-463). Solo la fecha del archivo; la red, solo al cambiar.
            self.stamp = _session_stamp()
            self.sessions = QTimer(self)
            self.sessions.timeout.connect(self.session_tick)
            self.sessions.start(SESSION_POLL_MS)

        def session_tick(self):
            stamp = _session_stamp()
            if stamp == self.stamp:
                return
            self.stamp = stamp
            if stamp and not self.busy and _load().get("clave"):
                self.busy = True
                threading.Thread(target=lambda: self.result.emit(after_sign_in() or evaluate()),
                                 daemon=True).start()

        def tick(self):
            if not self.busy:
                self.busy = True
                threading.Thread(target=lambda: self.result.emit(refresh()), daemon=True).start()

        def handle(self, st: Estado):
            self.busy = False
            if st.ok:
                return
            ActivateDialog, _ = _dialog_classes()  # modal: mientras está abierto no se puede tocar la ventana
            if not (ActivateDialog(st, window).exec() == QDialog.Accepted and evaluate().ok):
                window.close()

    _WATCH = Watcher()
