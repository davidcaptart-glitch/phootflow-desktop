"""La llave de cada persona (D-449, D-450; sin Qt). Solo las claves y el cifrado de un archivo suelto: **apagado y sin
enganchar a nada** (`ENABLED = False`); convertir datos y las bases, después (`docs/hoja_de_ruta/cifrado_local.md`).

Todo con `cryptography` (pyca) y estándares, nada inventado:
- **Clave de datos**: 256 bits al azar por persona (`os.urandom`); nunca se guarda en claro.
- **Envuelta dos veces** con AES-256-GCM en `llave.json`, en la carpeta de la persona:
  - con la clave local, derivada con Argon2id (RFC 9106; `ARGON`);
  - con el código de recuperación: 120 bits al azar en base32 de Crockford (seis grupos de cuatro, 24 signos, sin I, L, O ni U; al escribirlo, O vale 0 e I y L valen 1), que por su
    entropía basta con HKDF-SHA256.
  Cambiar la clave local o el código solo vuelve a envolver la clave de datos.
- **Windows Hello** (opcional, `add_hello`): Hello no cifra, solo firma con una clave RSA del TPM. Se firma un reto
  al azar (RSASSA-PKCS1-v1_5, que da siempre la misma firma), la firma se comprueba con la clave pública guardada y,
  pasada por HKDF, envuelve la clave de datos (como KeePassWinHello). Todo lo de Windows va por `HELLO`, que las
  pruebas sustituyen: nunca se llama al de verdad (saldría una ventana). Sin `winrt`, Hello no está y PhootFlow
  sigue igual.
- **Fallos** (lámina Desbloqueo): cinco sin esperar; al quinto, 30 s, y después el doble cada vez hasta `MAX_WAIT`; guardada en `intentos.json`. Nunca borra nada.
- **Archivos**: STREAM (Hoang, Reyhanitabar, Rogaway y Vizár, 2015; el de age y Tink) con AES-256-GCM. Clave por
  archivo = HKDF(clave de datos, sal al azar). Trozos de `CHUNK`; nonce = número de trozo (11 bytes) + marca de
  último (1 byte); la cabecera va como datos asociados de cada trozo.
  Un archivo cortado (también justo entre dos trozos), alterado o de otra persona da `Damaged` y nunca basura. Al
  descifrar a disco, lo escrito a medias se quita.
"""
from __future__ import annotations

import base64
import json
import os
import struct
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ENABLED = False                     # D-450: apagado hasta que exista la pantalla del desbloqueo
KEYFILE = "llave.json"
TRIES = "intentos.json"
REMEMBERED = "llave_recordada.bin"  # D-464: la clave de datos de los días recordados, con DPAPI (nunca en claro)
REMEMBER_DAYS = (0, 7, 15, 30)      # «Pedir la clave»: siempre · cada 7 · 15 · 30 días
REMEMBER_DEFAULT = 15
VERSION = 1
MIN_PASSWORD = 6                    # D-450: seis letras o números, o más
ARGON = {"memory_cost": 256 * 1024, "iterations": 3, "lanes": 4}     # KiB; medido: 0,37 s en el PC de David
MAX_WAIT = 300.0
FREE_TRIES = 4                      # fallos sin esperar; al quinto, FIRST_WAIT
FIRST_WAIT = 30.0
CODE_BYTES = 15                     # 120 bits = 24 signos de Crockford, seis grupos de cuatro
MAGIC = b"PFV1"
CHUNK = 1 << 20
TAG = 16
_HEADER = struct.Struct(">4sBI16s")  # magia, versión, tamaño de trozo, sal del archivo
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class VaultError(Exception):
    """Error de la llave, con una frase para enseñar."""


class WrongKey(VaultError):
    pass


class Wait(VaultError):
    """Hay que esperar `seconds` antes de volver a probar."""

    def __init__(self, seconds: float):
        super().__init__(f"Espera {int(seconds + 0.999)} s antes de volver a probar")
        self.seconds = seconds


class Locked(VaultError):
    pass


class Cancelled(VaultError):
    """La persona cerró la ventana de Windows Hello: no cuenta como fallo."""


class Damaged(VaultError):
    """El archivo cifrado está cortado, alterado o no es de esta persona: no se da nada de él."""


# ------------------------------------------------------------------ código de recuperación (base32 de Crockford)
def encode_code(raw: bytes) -> str:
    n, bits, out = int.from_bytes(raw, "big"), len(raw) * 8, []
    pad = (-bits) % 5
    n <<= pad
    for i in range((bits + pad) // 5):
        out.append(CROCKFORD[(n >> (5 * ((bits + pad) // 5 - 1 - i))) & 31])
    s = "".join(out)
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def confirm_tail(code: str, typed: str) -> bool:
    """La lámina pide escribir los cuatro últimos signos para comprobar que se ha apuntado (da igual mayúsculas, O/0, I/1)."""
    norm = lambda x: x.upper().replace("-", "").replace(" ", "").translate(str.maketrans("OIL", "011"))  # noqa: E731
    t = norm(typed)
    return len(t) == 4 and norm(code)[-4:] == t


def decode_code(code: str, nbytes: int = CODE_BYTES) -> bytes:
    s = code.upper().replace("-", "").replace(" ", "").translate(str.maketrans("OIL", "011"))
    bits = nbytes * 8
    if len(s) != (bits + 4) // 5 or any(c not in CROCKFORD for c in s):
        raise WrongKey("Ese código de recuperación no está bien escrito")
    n = 0
    for c in s:
        n = n * 32 + CROCKFORD.index(c)
    pad = len(s) * 5 - bits
    if n & ((1 << pad) - 1):
        raise WrongKey("Ese código de recuperación no está bien escrito")
    return (n >> pad).to_bytes(nbytes, "big")


# ------------------------------------------------------------------ Windows Hello (sustituible en pruebas)
class WindowsHello:
    """Lo de Windows, sin más: `available()`, `create(nombre)` → clave pública DER, `sign(nombre, reto)` → firma.
    Saca la ventana de Windows Hello: solo lo llama la pantalla del desbloqueo, nunca las pruebas."""

    def _m(self):
        import winrt.windows.security.credentials as C   # opcional (requirements: solo Windows)
        return C

    def _run(self, op):
        import asyncio

        async def go():
            return await op
        return asyncio.run(go())

    def available(self) -> bool:
        try:
            C = self._m()
            return bool(self._run(C.KeyCredentialManager.is_supported_async()))
        except Exception:  # noqa: BLE001 - sin winrt o sin Hello: no está
            return False

    def _check(self, r, C):
        st = r.status
        if st in (C.KeyCredentialStatus.USER_CANCELED, C.KeyCredentialStatus.USER_PREFERS_PASSWORD):
            raise Cancelled("Has cerrado Windows Hello")
        if st != C.KeyCredentialStatus.SUCCESS:
            raise VaultError("Windows Hello no está disponible ahora")

    def create(self, name: str) -> bytes:
        C = self._m()
        r = self._run(C.KeyCredentialManager.request_create_async(name, C.KeyCredentialCreationOption.REPLACE_EXISTING))
        self._check(r, C)
        return bytes(memoryview(r.credential.retrieve_public_key()))

    def sign(self, name: str, challenge: bytes) -> bytes:
        C = self._m()
        from winrt.windows.storage.streams import Buffer
        r = self._run(C.KeyCredentialManager.open_async(name))
        self._check(r, C)
        buf = Buffer(len(challenge))
        buf.length = len(challenge)
        memoryview(buf)[:] = challenge
        s = self._run(r.credential.request_sign_async(buf))
        self._check(s, C)
        return bytes(memoryview(s.result))

    def delete(self, name: str) -> None:
        try:
            C = self._m()
            self._run(C.KeyCredentialManager.delete_async(name))
        except Exception:  # noqa: BLE001
            pass


HELLO = WindowsHello()


def _verify_hello(pub_der: bytes, sig: bytes, challenge: bytes) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    try:
        load_der_public_key(pub_der).verify(sig, challenge, padding.PKCS1v15(), hashes.SHA256())
    except (InvalidSignature, ValueError, TypeError):
        raise WrongKey("Windows Hello no ha dado la firma de esta persona") from None


# ------------------------------------------------------------------ derivar y envolver
def _argon(password: str, salt: bytes, p: dict) -> bytes:
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
    return Argon2id(salt=salt, length=32, iterations=p["iterations"], lanes=p["lanes"],
                    memory_cost=p["memory_cost"]).derive(password.encode("utf-8"))


def _hkdf(key: bytes, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(key)


def _wrap(kek: bytes, dek: bytes, aad: bytes, rnd) -> dict:
    nonce = rnd(12)
    return {"nonce": _b64(nonce), "key": _b64(AESGCM(kek).encrypt(nonce, dek, aad))}


def _unwrap(kek: bytes, w: dict, aad: bytes) -> bytes:
    try:
        return AESGCM(kek).decrypt(_unb64(w["nonce"]), _unb64(w["key"]), aad)
    except (InvalidTag, KeyError, ValueError, TypeError):
        raise WrongKey("No es la clave") from None


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"), validate=True)


# ------------------------------------------------------------------ la llave de una persona
class Vault:
    """La llave de una persona, en su carpeta. `rnd` y `clock` se cambian en las pruebas."""

    def __init__(self, folder: str, person: str = "", rnd=os.urandom, clock=time.time, argon: dict | None = None):
        self.folder, self.person = folder, person
        self.rnd, self.clock = rnd, clock
        self.argon = dict(argon or ARGON)
        self._dek: bytes | None = None
        self._lock = threading.Lock()

    @property
    def path(self) -> str:
        return os.path.join(self.folder, KEYFILE)

    def exists(self) -> bool:
        return os.path.isfile(self.path)

    @property
    def unlocked(self) -> bool:
        return self._dek is not None

    def _aad(self, kind: str) -> bytes:
        return f"phootflow-vault|{VERSION}|{kind}|{self.person}".encode("utf-8")

    # ---- crear
    def create(self, password: str) -> str:
        """Crea la llave y la deja abierta. Devuelve el código de recuperación (se enseña una vez y no se guarda)."""
        if self.exists():
            raise VaultError("Esta persona ya tiene llave")
        _check_password(password)
        dek = self.rnd(32)
        code = self.rnd(CODE_BYTES)
        d = {"kind": "phootflow-vault", "v": VERSION, "person": self.person, "created": self.clock()}
        d["password"] = self._password_wrap(password, dek)
        d["recovery"] = self._recovery_wrap(code, dek)
        self._write(d)
        self._dek = dek
        return encode_code(code)

    def _password_wrap(self, password: str, dek: bytes) -> dict:
        salt = self.rnd(16)
        w = _wrap(_argon(password, salt, self.argon), dek, self._aad("password"), self.rnd)
        return {"kdf": "argon2id", "salt": _b64(salt), **self.argon, **w}

    def _recovery_wrap(self, code: bytes, dek: bytes) -> dict:
        salt = self.rnd(16)
        w = _wrap(_hkdf(code, salt, b"phootflow-vault recovery"), dek, self._aad("recovery"), self.rnd)
        return {"kdf": "hkdf-sha256", "salt": _b64(salt), **w}

    # ---- abrir y cerrar
    def unlock(self, password: str) -> None:
        d = self._read()
        p = d["password"]
        self._attempt(lambda: _unwrap(_argon(password, _unb64(p["salt"]), p), p, self._aad("password")))

    def unlock_with_code(self, code: str) -> None:
        d = self._read()
        r = d["recovery"]
        self._attempt(lambda: _unwrap(_hkdf(decode_code(code), _unb64(r["salt"]), b"phootflow-vault recovery"),
                                      r, self._aad("recovery")))

    # ---- Windows Hello
    @property
    def hello_name(self) -> str:
        return f"PhootFlow-{self.person or 'persona'}"

    def has_hello(self) -> bool:
        try:
            return "hello" in self._read()
        except VaultError:
            return False

    def add_hello(self) -> None:
        """Con la llave abierta: abrir también con Windows Hello (saca su ventana una vez para crear y otra para firmar)."""
        dek = self._need()
        pub = HELLO.create(self.hello_name)
        challenge = self.rnd(32)
        sig = HELLO.sign(self.hello_name, challenge)
        _verify_hello(pub, sig, challenge)
        salt = self.rnd(16)
        w = _wrap(_hkdf(sig, salt, b"phootflow-vault hello"), dek, self._aad("hello"), self.rnd)
        d = self._read()
        d["hello"] = {"kdf": "hello-rsa-pkcs1v15-hkdf", "name": self.hello_name, "challenge": _b64(challenge),
                      "public": _b64(pub), "salt": _b64(salt), **w}
        self._write(d)

    def unlock_with_hello(self) -> None:
        h = self._read().get("hello")
        if not h:
            raise VaultError("Windows Hello no está puesto para esta persona")
        challenge = _unb64(h["challenge"])

        def go():
            sig = HELLO.sign(h["name"], challenge)          # Cancelled no cuenta como fallo
            _verify_hello(_unb64(h["public"]), sig, challenge)
            return _unwrap(_hkdf(sig, _unb64(h["salt"]), b"phootflow-vault hello"), h, self._aad("hello"))
        self._attempt(go)

    def remove_hello(self) -> None:
        d = self._read()
        h = d.pop("hello", None)
        self._write(d)
        if h:
            HELLO.delete(h.get("name", self.hello_name))

    def lock(self) -> None:
        """Olvida la clave de datos (D-450: con Windows bloqueado o pasado el tiempo sin usarlo)."""
        self._dek = None

    # ---- la clave recordada (D-464)
    # Escrita bien una vez, se recuerda en este equipo con DPAPI del usuario de Windows: las aperturas siguientes entran
    # solas hasta `days` días después. Lo recordado es la propia clave de datos: con el cifrado puesto, abre los datos.
    # Por eso quien use la misma cuenta de Windows entra esos días (cifrado_local.md §14). Se olvida (y se pide la clave)
    # al bloquear o salir, al cambiar de persona, si cambian la llave o la contraseña, si la sesión se cerró desde la
    # web, si el reloj fue hacia atrás o si lo recordado no se puede leer; con más de una persona en el equipo, nunca se
    # recuerda (comparten la sesión de Windows). Quien decide lo de la sesión y las personas es quien llama.
    @property
    def remember_days(self) -> int:
        try:
            n = int(self._read().get("remember_days", REMEMBER_DEFAULT))
        except (VaultError, TypeError, ValueError):
            return REMEMBER_DEFAULT
        return n if n in REMEMBER_DAYS else REMEMBER_DEFAULT

    def set_remember_days(self, days: int) -> None:
        """«Pedir la clave». 0 = siempre: se olvida ya lo recordado. Cambiarlo no alarga lo recordado: vale desde la
        última vez que se escribió la clave."""
        if days not in REMEMBER_DAYS:
            raise VaultError("Elige siempre, cada 7, 15 o 30 días")
        d = self._read()
        d["remember_days"] = days
        self._write(d)
        if days == 0:
            self.forget()

    def _remembered(self):
        from storage.secrets import SecretFile
        return SecretFile(os.path.join(self.folder, REMEMBERED), entropy=b"phootflow-vault remembered")

    def _fingerprint(self, d: dict) -> str:
        """Lo que, si cambia, obliga a pedir la clave: la llave (su fecha) y la contraseña (su sal)."""
        p = d.get("password") or {}
        return f"{d.get('person', '')}|{d.get('created', '')}|{p.get('salt', '')}"

    def remember(self) -> bool:
        """Con la llave abierta (recién escrita la clave): la recuerda `remember_days` días desde ahora. False si se pide
        siempre o no se ha podido guardar (sin DPAPI: entonces se pide siempre)."""
        dek = self._need()
        try:
            d = self._read()
            days = self.remember_days
            if days == 0:
                self.forget()
                return False
            now = self.clock()
            self._remembered().write({"v": 1, "dek": _b64(dek), "fp": self._fingerprint(d), "person": self.person,
                                      "since": now, "seen": now})
            return True
        except Exception:  # noqa: BLE001 - recordar es una comodidad: si falla, se pide la clave
            self.forget()
            return False

    def remembered_until(self) -> float | None:
        """Hasta cuándo entra sola (hora del reloj) o None si no hay nada recordado que valga."""
        r = self._check_remembered()
        return None if r is None else r["since"] + self.remember_days * 86400

    def _check_remembered(self) -> dict | None:
        """Lo recordado si todavía vale; si no, lo olvida. Nunca lanza."""
        f = self._remembered()
        if not f.exists():
            return None
        try:
            r = f.read() or {}
            d = self._read()
            days = self.remember_days
            now = self.clock()
            since, seen = float(r["since"]), float(r.get("seen", r["since"]))
            ok = (days > 0 and r.get("person") == self.person and r.get("fp") == self._fingerprint(d)
                  and now >= seen and now >= since and now < since + days * 86400 and len(_unb64(r["dek"])) == 32)
        except Exception:  # noqa: BLE001 - no se puede leer: se pide la clave
            ok = False
        if not ok:
            self.forget()
            return None
        return r

    def unlock_remembered(self) -> bool:
        """Al abrir: entra con lo recordado si todavía vale. True = abierta (y se anota que se ha visto esta hora, para
        notar un reloj que vuelve atrás); False = hay que pedir la clave."""
        r = self._check_remembered()
        if r is None:
            return False
        self._dek = _unb64(r["dek"])
        try:
            r["seen"] = max(float(r.get("seen", 0)), self.clock())
            self._remembered().write(r)
        except Exception:  # noqa: BLE001
            pass
        return True

    def forget(self) -> None:
        """Olvida lo recordado: la próxima vez se pide la clave. Nunca lanza."""
        try:
            self._remembered().delete()
        except Exception:  # noqa: BLE001
            try:
                os.replace(os.path.join(self.folder, REMEMBERED), os.path.join(self.folder, REMEMBERED + ".olvidada"))
            except OSError:
                pass

    def can_reset(self) -> bool:
        """¿Se puede olvidar esta llave y crear otra? Solo si nada de la carpeta está cifrado con ella (no hay
        `cifrado.json`): entonces no se pierde nada. Con datos cifrados, solo el código de recuperación."""
        return not os.path.isfile(os.path.join(self.folder, "cifrado.json"))

    def reset(self) -> None:
        """Clave olvidada, confirmada la persona en el navegador: aparta la llave y los fallos (nunca se borran) para
        crear otra. La clave de datos nueva será otra: por eso solo sin nada cifrado (`can_reset`)."""
        if not self.can_reset():
            raise VaultError("Con tu trabajo ya cifrado, la clave olvidada solo se cambia con tu código de recuperación")
        self.lock()
        self.forget()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
        for name in (KEYFILE, TRIES):
            src = os.path.join(self.folder, name)
            if os.path.exists(src):
                base, ext = os.path.splitext(name)
                dst, n = os.path.join(self.folder, f"{base}.olvidada-{stamp}{ext}"), 1
                while os.path.exists(dst):
                    n += 1
                    dst = os.path.join(self.folder, f"{base}.olvidada-{stamp}-{n}{ext}")
                os.replace(src, dst)

    def _attempt(self, fn) -> None:
        with self._lock:
            wait = self.wait()
            if wait > 0:
                raise Wait(wait)
            try:
                dek = fn()
            except WrongKey:
                self._failed()
                raise
            self._dek = dek
            self._tries({"fails": 0, "last": 0})

    # ---- espera creciente
    def wait(self) -> float:
        """Segundos que faltan para poder volver a probar (0 = ya)."""
        t = self._tries()
        n = t.get("fails", 0)
        if n <= 0:
            return 0.0
        if n <= FREE_TRIES:
            return 0.0
        need = min(FIRST_WAIT * 2.0 ** (n - FREE_TRIES - 1), MAX_WAIT)
        now = self.clock()
        last = t.get("last", 0)
        if now < last:                       # el reloj ha ido hacia atrás: se espera entero
            return need
        return max(0.0, last + need - now)

    def _failed(self) -> None:
        t = self._tries()
        self._tries({"fails": t.get("fails", 0) + 1, "last": self.clock()})

    def _tries(self, d: dict | None = None) -> dict:
        p = os.path.join(self.folder, TRIES)
        if d is None:
            try:
                with open(p, encoding="utf-8") as f:
                    v = json.load(f)
                return v if isinstance(v, dict) else {}
            except (OSError, ValueError):
                return {}
        _atomic_json(p, d)
        return d

    # ---- cambiar
    def change_password(self, new: str) -> None:
        """Con la llave abierta. Solo se vuelve a envolver la clave de datos: nada cifrado cambia."""
        _check_password(new)
        dek = self._need()
        d = self._read()
        d["password"] = self._password_wrap(new, dek)
        self._write(d)

    def new_recovery_code(self) -> str:
        """Con la llave abierta: otro código (el de antes deja de valer)."""
        dek = self._need()
        code = self.rnd(CODE_BYTES)
        d = self._read()
        d["recovery"] = self._recovery_wrap(code, dek)
        self._write(d)
        return encode_code(code)

    def _need(self) -> bytes:
        if self._dek is None:
            raise Locked("La llave está cerrada")
        return self._dek

    def _read(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            raise VaultError("Esta persona no tiene llave") from None
        except (OSError, ValueError):
            raise Damaged("La llave no se puede leer") from None
        if not isinstance(d, dict) or d.get("kind") != "phootflow-vault" or d.get("v") != VERSION:
            raise Damaged("La llave no se puede leer")
        return d

    def _write(self, d: dict) -> None:
        os.makedirs(self.folder, exist_ok=True)
        _atomic_json(self.path, d)

    def subkey(self, purpose: str) -> bytes:
        """Una clave propia para `purpose` (una base de SQLCipher, la huella del manifiesto…), sacada con HKDF de la
        clave de datos. Con la llave abierta."""
        return _hkdf(self._need(), b"phootflow-vault subkey", purpose.encode("utf-8"))

    # ---- archivos
    def encrypt_bytes(self, data: bytes) -> bytes:
        out = bytearray()
        for piece in self._encrypt(_chunks_of(data)):
            out += piece
        return bytes(out)

    def decrypt_bytes(self, blob: bytes) -> bytes:
        out = bytearray()
        for piece in self._decrypt(_reader_of(blob)):
            out += piece
        return bytes(out)

    def encrypt_file(self, src: str, dst: str) -> None:
        with open(src, "rb") as f:
            _write_atomic(dst, self._encrypt(_file_chunks(f)))

    def decrypt_file(self, src: str, dst: str) -> None:
        """Descifra a `dst`. Si algo no cuadra, `Damaged` y `dst` no se crea (lo escrito a medias se quita)."""
        with open(src, "rb") as f:
            _write_atomic(dst, self._decrypt(f.read))

    def _file_key(self, salt: bytes) -> AESGCM:
        return AESGCM(_hkdf(self._need(), salt, b"phootflow-vault file"))

    def _encrypt(self, chunks):
        salt = self.rnd(16)
        header = _HEADER.pack(MAGIC, VERSION, CHUNK, salt)
        g = self._file_key(salt)
        yield header
        i = 0
        prev = next(chunks, b"")
        while True:
            nxt = next(chunks, None)
            last = nxt is None
            yield g.encrypt(_nonce(i, last), prev, header)
            if last:
                return
            prev, i = nxt, i + 1

    def _decrypt(self, read):
        header = read(_HEADER.size)
        if len(header) < _HEADER.size:
            raise Damaged("El archivo está cortado")
        magic, v, chunk, salt = _HEADER.unpack(header)
        if magic != MAGIC or v != VERSION or not 0 < chunk <= 1 << 26:
            raise Damaged("No es un archivo cifrado por PhootFlow")
        g = self._file_key(salt)
        i = 0
        while True:
            piece = read(chunk + TAG)
            if len(piece) < TAG:
                raise Damaged("El archivo está cortado")
            last = len(piece) < chunk + TAG
            if not last:                     # trozo entero: ¿es el último? (cortado justo aquí = falta la marca)
                try:
                    yield g.decrypt(_nonce(i, False), piece, header)
                except InvalidTag:
                    try:
                        plain = g.decrypt(_nonce(i, True), piece, header)
                    except InvalidTag:
                        raise Damaged("El archivo está alterado o no es de esta persona") from None
                    if read(1):
                        raise Damaged("El archivo está alterado")
                    yield plain
                    return
                i += 1
                continue
            try:
                yield g.decrypt(_nonce(i, True), piece, header)
            except InvalidTag:
                try:
                    g.decrypt(_nonce(i, False), piece, header)
                    raise Damaged("El archivo está cortado")
                except InvalidTag:
                    raise Damaged("El archivo está cortado, alterado o no es de esta persona") from None
            return


# ------------------------------------------------------------------ una sola llave por proceso
_open_vaults: dict[str, Vault] = {}
_of_lock = threading.Lock()


def of(cfg_dir: str) -> Vault:
    """La llave de la carpeta de datos `cfg_dir`, la misma en todo el programa (abierta o cerrada). La persona es la
    dueña de esa carpeta (`storage.people.owner_of`) o, si no tiene, la activa."""
    key = os.path.normcase(os.path.abspath(cfg_dir))
    with _of_lock:
        v = _open_vaults.get(key)
        if v is None:
            person = ""
            try:
                from storage import home as H
                from storage import people as PE
                person = PE.owner_of(cfg_dir) or H.active_user() or ""
            except Exception:  # noqa: BLE001
                pass
            v = _open_vaults[key] = Vault(cfg_dir, person)
        return v


def lock_all() -> None:
    """Cierra todas las llaves de este proceso (bloquear PhootFlow, cambiar de persona)."""
    with _of_lock:
        for v in _open_vaults.values():
            v.lock()


# ------------------------------------------------------------------ piezas
def _check_password(p: str) -> None:
    if not isinstance(p, str) or len(p) < MIN_PASSWORD:
        raise VaultError(f"La clave necesita {MIN_PASSWORD} letras o números, o más")


def _nonce(i: int, last: bool) -> bytes:
    if i >= 1 << 88:
        raise VaultError("Archivo demasiado grande")
    return i.to_bytes(11, "big") + (b"\x01" if last else b"\x00")


def _chunks_of(data: bytes):
    return iter([data[i:i + CHUNK] for i in range(0, len(data), CHUNK)] or [])


def _reader_of(blob: bytes):
    pos = [0]

    def read(n: int) -> bytes:
        b = blob[pos[0]:pos[0] + n]
        pos[0] += len(b)
        return b
    return read


def _file_chunks(f):
    while True:
        b = f.read(CHUNK)
        if not b:
            return
        yield b


def _write_atomic(dst: str, pieces) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp = dst + ".pfv-tmp"
    try:
        with open(tmp, "wb") as g:
            for p in pieces:
                g.write(p)
            g.flush()
            os.fsync(g.fileno())
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _atomic_json(path: str, d: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
