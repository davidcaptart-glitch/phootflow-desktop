"""Los escaneos guardados en este PC (sin Qt). Un objeto, en claro; un rostro o un antebrazo, **siempre cifrados** y con su permiso.

    s = Store(cfg_dir); sid = s.create("object", "Taza"); s.add(sid, "fotos/0001.jpg", datos); s.listing(); s.delete(sid)

- Cada uno en su carpeta: `escaneos/<id>` o `escaneos/privado/<id>`. Los privados llevan cada archivo con AES-GCM y su propia clave, que solo abre este
  usuario de Windows en este equipo (DPAPI).
- `delete` borra de verdad, sin Papelera: primero la clave y después los archivos. Sin la clave, ni una copia de los archivos se puede abrir.
- El programa que sitúa las cámaras necesita las fotos en claro: `bench` las deja en una carpeta temporal del equipo solo mientras trabaja, y `sweep`,
  al abrir, quita las que dejara un corte de luz.
- LIBRARY, la IA, la nube y compartir solo ven lo que sale de aquí con `export`; un privado no sale sin que quien llama lo confirme.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid

from scan import crypt as X
from scan.cameras import ScanError
from scan.package import KINDS, PRIVATE

INFO, KEYFILE = "escaneo.json", "clave.bin"
ENTROPY = b"PhootFlow-escaneo-v1"
NAME = re.compile(r"(?:[a-z0-9_]+/){0,3}[A-Za-z0-9_][A-Za-z0-9_.-]*")
ADULT = "Solo se escanea a personas adultas que han dado su permiso."
_LOCK = threading.RLock()


def root(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "escaneos")


def bench_root() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "PhootFlow", "escaneo_trabajo")


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _gone(folder: str) -> None:
    """Borrado directo de una carpeta nuestra. Lo que Windows tenga cogido se dice, no se calla."""
    for _ in range(20):
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(0.1)
    raise ScanError("Otro programa tiene abierto un archivo de este escaneo. Ciérralo y vuelve a borrar.")


def consent(who: str = "", adult: bool = False, agrees: bool = False) -> dict:
    return {"who": " ".join(who.split())[:80], "adult": bool(adult), "agrees": bool(agrees), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}


class Store:
    def __init__(self, cfg_dir: str):
        self.dir = root(cfg_dir)
        self._keys: dict[str, bytes] = {}

    # ------------------------------------------------------------------ dónde
    def private(self, sid: str) -> bool:
        return os.path.isdir(os.path.join(self.dir, "privado", self._id(sid)))

    @staticmethod
    def _id(sid: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{32}", sid or ""):
            raise ScanError("Ese escaneo no existe.")
        return sid

    def folder(self, sid: str) -> str:
        for d in (os.path.join(self.dir, self._id(sid)), os.path.join(self.dir, "privado", sid)):
            if os.path.isdir(d):
                return d
        raise ScanError("Ese escaneo ya no está.")

    def _path(self, sid: str, name: str) -> str:
        if not NAME.fullmatch(name) or ".." in name:
            raise ScanError("Ese nombre de archivo no vale.")
        return os.path.join(self.folder(sid), *name.split("/"))

    def _key(self, sid: str) -> bytes | None:
        if not self.private(sid):
            return None
        if sid not in self._keys:
            from storage import secrets as S
            try:
                with open(os.path.join(self.folder(sid), KEYFILE), "rb") as f:
                    self._keys[sid] = S.unprotect(f.read(), ENTROPY)
            except (OSError, S.SecretError):
                raise ScanError("Este escaneo privado solo se abre con el usuario de Windows y en el equipo donde se hizo.") from None
        return self._keys[sid]

    # ------------------------------------------------------------------ leer y escribir
    def put(self, sid: str, name: str, data: bytes) -> None:
        k = self._key(sid)
        _write(self._path(sid, name), X.seal(k, data, name.encode()) if k else data)

    def get(self, sid: str, name: str) -> bytes:
        try:
            with open(self._path(sid, name), "rb") as f:
                b = f.read()
        except OSError:
            raise ScanError(f"Falta «{name}» en este escaneo.") from None
        k = self._key(sid)
        try:
            return X.unseal(k, b, name.encode()) if k else b
        except X.CryptError as e:
            raise ScanError(str(e)) from None

    def has(self, sid: str, name: str) -> bool:
        return os.path.isfile(self._path(sid, name))

    def drop(self, sid: str, name: str) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(self._path(sid, name))

    # ------------------------------------------------------------------ los escaneos
    def create(self, kind: str, name: str = "", permission: dict | None = None, **more) -> str:
        if kind not in KINDS:
            raise ScanError("Ese tipo de escaneo no se conoce.")
        sid = uuid.uuid4().hex
        d = {"id": sid, "kind": kind, "name": name.strip()[:80] or KINDS[kind], "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "photos": [], "measure": None, "check": None,
             "report": None, **more}
        if kind in PRIVATE:
            if not (permission and permission.get("adult") is True and permission.get("agrees") is True):
                raise ScanError(ADULT)
            from storage import secrets as S
            d["consent"] = {k: permission.get(k) for k in ("who", "adult", "agrees", "at")}
            home, key = os.path.join(self.dir, "privado", sid), X.new_key()
            _write(os.path.join(home, KEYFILE), S.protect(key, ENTROPY))
            self._keys[sid] = key
        else:
            os.makedirs(os.path.join(self.dir, sid))
        self.save(d)
        return sid

    def load(self, sid: str) -> dict:
        b = self.get(sid, INFO)
        try:
            d = json.loads(b.decode("utf-8"))
        except ValueError:
            raise ScanError("La ficha de este escaneo está dañada.") from None
        if not isinstance(d, dict) or d.get("id") != sid or d.get("kind") not in KINDS:
            raise ScanError("La ficha de este escaneo está dañada.")
        return d

    def save(self, d: dict) -> None:
        self.put(d["id"], INFO, json.dumps(d, ensure_ascii=False).encode("utf-8"))

    def listing(self) -> list[dict]:
        """De más nuevo a más antiguo. Lo que no se puede abrir también sale, con su motivo."""
        out = []
        for base in (self.dir, os.path.join(self.dir, "privado")):
            for n in os.listdir(base) if os.path.isdir(base) else []:
                if re.fullmatch(r"[0-9a-f]{32}", n):
                    try:
                        out.append(self.load(n))
                    except ScanError as e:
                        out.append({"id": n, "kind": "", "name": "No se puede abrir", "created": "", "photos": [], "error": str(e)})
        return sorted(out, key=lambda d: d["created"], reverse=True)

    def add(self, sid: str, photos: dict[str, bytes], rows: list[dict] | None = None) -> list[str]:
        """Añade fotos ya limpias, sin repetir ninguna. Devuelve las nuevas, con el nombre que tienen aquí."""
        info = {r["file"]: r for r in rows or []}
        with _LOCK:
            d = self.load(sid)
            have, n, new = {p["sha"] for p in d["photos"]}, max((int(p["file"][6:10]) for p in d["photos"]), default=0), []
            for old, b in photos.items():
                h = hashlib.sha256(b).hexdigest()
                if h in have:
                    continue
                n += 1
                name = f"fotos/{n:04d}.jpg"
                self.put(sid, name, b)
                have.add(h)
                d["photos"].append({"file": name, "sha": h, **{k: v for k, v in info.get(old, {}).items() if k in ("lap", "yaw", "pitch")}})
                new.append(name)
            self.save(d)
        return new

    def change(self, sid: str, **kw) -> dict:
        with _LOCK:
            d = self.load(sid)
            d.update(kw)
            self.save(d)
        return d

    def delete(self, sid: str) -> None:
        """Para siempre, con todo lo suyo: fotos, modelo y lo que hubiera a medias. Lo ya exportado fuera no se toca."""
        home = self.folder(sid)
        if self.private(sid):
            self._keys.pop(sid, None)
            p = os.path.join(home, KEYFILE)
            if os.path.isfile(p):
                with open(p, "r+b") as f:
                    f.write(os.urandom(os.path.getsize(p)))
                    f.flush()
                    os.fsync(f.fileno())
                os.remove(p)
        _gone(home)
        _gone(os.path.join(bench_root(), sid))

    # ------------------------------------------------------------------ mientras se trabaja
    @contextlib.contextmanager
    def bench(self, sid: str):
        """(fotos, carpeta de trabajo) en claro. Al salir, lo hecho se guarda para no repetirlo y la carpeta temporal desaparece."""
        d, home = self.load(sid), self.folder(sid)
        if not self.private(sid):
            work = os.path.join(home, "trabajo")
            os.makedirs(work, exist_ok=True)
            yield [os.path.join(home, *p["file"].split("/")) for p in d["photos"]], work
            return
        desk = desk_for(sid)
        _gone(desk)
        work = os.path.join(desk, "trabajo")
        os.makedirs(work)
        try:
            self._tree(sid, work, out=True)
            photos = []
            for p in d["photos"]:
                q = os.path.join(desk, *p["file"].split("/"))
                _write(q, self.get(sid, p["file"]))
                photos.append(q)
            try:
                yield photos, work
            finally:
                self._tree(sid, work, out=False)
        finally:
            _gone(desk)

    def _tree(self, sid: str, work: str, out: bool) -> None:
        a = os.path.join(self.folder(sid), "trabajo") if out else work
        for base, _d, files in os.walk(a):
            for f in files:
                p = os.path.join(base, f)
                rel = os.path.relpath(p, a).replace(os.sep, "/")
                name = "trabajo/" + rel
                if not NAME.fullmatch(name):
                    continue
                if out:
                    q = os.path.join(work, *rel.split("/"))
                    _write(q, self.get(sid, name))
                    os.utime(q, ns=(os.stat(p).st_mtime_ns,) * 2)
                elif not (self.has(sid, name) and os.stat(self._path(sid, name)).st_mtime_ns == os.stat(p).st_mtime_ns):
                    with open(p, "rb") as h:
                        self.put(sid, name, h.read())
                    os.utime(self._path(sid, name), ns=(os.stat(p).st_mtime_ns,) * 2)

    def export(self, sid: str, path: str, agreed: bool = False) -> None:
        """El modelo, fuera de aquí. Un privado deja de estar protegido al salir: `agreed` = la persona lo ha confirmado en ese momento."""
        if self.private(sid) and not agreed:
            raise ScanError("Este escaneo es privado: al guardarlo fuera deja de estar protegido. Hay que confirmarlo.")
        _write(path, self.get(sid, "modelo.glb"))


class Pairs:
    """Las claves de los QR que se han enseñado, por si las fotos llegan en un archivo y no por la red. Cifradas con DPAPI y con caducidad."""
    DAYS = 7

    def __init__(self, cfg_dir: str):
        from storage import secrets as S
        self.file = S.SecretFile(os.path.join(root(cfg_dir), "parejas.bin"), ENTROPY)

    def _all(self) -> dict:
        try:
            d = self.file.read() or {}
        except (OSError, RuntimeError):
            d = {}
        return {k: v for k, v in d.items() if isinstance(v, dict) and v.get("until", 0) > time.time()}

    def keep(self, pair: str, key: bytes) -> None:
        with _LOCK:
            self.file.write({**self._all(), pair: {"key": key.hex(), "until": time.time() + self.DAYS * 86400}})

    def key(self, pair: str) -> bytes | None:
        v = self._all().get(pair)
        return bytes.fromhex(v["key"]) if v else None


def desk_for(name: str) -> str:
    """Una carpeta temporal en claro, con el número del programa que la usa: `sweep` sabe así si sigue vivo."""
    return os.path.join(bench_root(), f"{os.getpid()}-{name}")


def _running(pid: int) -> bool:
    if pid == os.getpid():
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)                                                    # solo preguntar
    if not h:
        return ctypes.get_last_error() == 5
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def sweep() -> int:
    """Lo que un cierre de golpe dejara en claro. Se llama al abrir PhootFlow; lo de otro que siga trabajando no se toca."""
    n, top = 0, bench_root()
    for d in os.listdir(top) if os.path.isdir(top) else []:
        pid = d.split("-")[0]
        if not (pid.isdigit() and _running(int(pid))):
            with contextlib.suppress(ScanError):
                _gone(os.path.join(top, d))
                n += 1
    return n
