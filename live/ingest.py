"""Traer fotos de una tarjeta u otra carpeta a la de la sesión, comprobando cada copia (sin Qt).

Del origen no se mueve, renombra ni borra nada. Cada foto se copia aparte, se lleva al disco, se vuelve a leer y solo si
es idéntica (SHA-256) pasa a su sitio, sin pisar nunca nada. Si el nombre ya lo tiene otra foto (la cámara vuelve a
empezar la numeración, dos cámaras a la vez) entra con «-2», «-3»…, y su RAW, su JPG y su XMP llevan todos el mismo.
Lo que ya está en la sesión con el mismo contenido no se copia otra vez.
"""
from __future__ import annotations

import hashlib
import os
import shutil

from . import watch as W

PART = ".pf-part"
CHUNK = 4 << 20


class NoSpace(OSError):
    pass


class BadCopy(OSError):
    pass


def sha_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def clean_parts(folder: str) -> int:
    """Quita las copias a medias que dejó un cierre (solo las nuestras: «.<foto>.pf-part»)."""
    n = 0
    for fn in os.listdir(folder):
        if fn.startswith(".") and fn.endswith(PART):
            try:
                os.remove(os.path.join(folder, fn))
                n += 1
            except OSError:
                pass
    return n


def copy_verified(src: str, dst: str, sha: str = "", min_free: int = 0) -> str:
    """Copia `src` en `dst` (que no debe existir) y devuelve su SHA-256. `sha` = el que tiene que dar.
    FileExistsError si el destino ya existe; NoSpace si no cabe dejando `min_free`; BadCopy si no sale idéntica."""
    folder, name = os.path.split(dst)
    st = os.stat(src)
    if shutil.disk_usage(folder).free < st.st_size + min_free:
        raise NoSpace(28, "No queda sitio en el disco para copiar", dst)
    tmp = os.path.join(folder, f".{name}{PART}")
    try:
        h = hashlib.sha256()
        with open(src, "rb") as a, open(tmp, "wb") as b:
            for x in iter(lambda: a.read(CHUNK), b""):
                h.update(x)
                b.write(x)
            b.flush()
            os.fsync(b.fileno())
        got = h.hexdigest()
        if (sha and got != sha) or sha_file(tmp) != got:
            raise BadCopy(5, "La copia no es idéntica al original", src)
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
        if os.name == "nt":
            os.rename(tmp, dst)             # en Windows falla si el destino existe
        else:
            os.link(tmp, dst)
        return got
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Source:
    """Una carpeta o tarjeta de la que entran fotos (con sus subcarpetas). `store` guarda lo ya traído."""

    def __init__(self, root: str, dest: str, store, settle: float = 1.5, give_up: float = 60.0, min_free: int = 0,
                 clock=None, own: bool = False):
        """`own` = la bandeja de PhootFlow donde deja fotos la cámara o el móvil (`live/ftp.py`, `live/phone.py`): lo que ya
        está copiado y comprobado en la sesión se quita de ella. En una tarjeta nunca se borra nada."""
        self.root, self.dest, self.store, self.min_free = os.path.abspath(root), os.path.abspath(dest), store, min_free
        a, b = os.path.normcase(self.root), os.path.normcase(self.dest)
        self.own = own
        if a == b or not own and (b.startswith(a.rstrip("\\/") + os.sep) or a.startswith(b.rstrip("\\/") + os.sep)):
            raise ValueError("La carpeta de origen y la de la sesión no pueden estar una dentro de la otra")
        self.kw = dict(settle=settle, give_up=give_up, **({"clock": clock} if clock else {}))
        self.dirs: dict[str, W.FolderWatch] = {}
        self.lost = False
        self.todo: list[tuple[W.FolderWatch, str]] = []      # listas para copiar

    @property
    def more(self) -> bool:
        return bool(self.todo) or any(w.more for w in self.dirs.values())

    def _key(self, w: W.FolderWatch, name: str) -> str:
        return os.path.normcase(w.path(name))

    def scan(self) -> list[W.Event]:
        """Mira el origen y pone en cola lo que esté listo. Los nombres de los sucesos son rutas completas."""
        if not os.path.isdir(self.root):
            if self.lost:
                return []
            self.lost, self.dirs, self.todo = True, {}, []   # al volver puede ser otra tarjeta: se mira todo de nuevo
            return [W.Event(W.FOLDER_LOST, self.root, "La tarjeta o carpeta de origen no está")]
        out = [W.Event(W.FOLDER_BACK, self.root)] if self.lost else []
        self.lost = False
        done = self.store.section("copied")
        for dp, dirs, _ in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "$")))
            if dp not in self.dirs:
                w = self.dirs[dp] = W.FolderWatch(dp, **self.kw)
                pre = os.path.normcase(dp) + os.sep
                w.prime({r["name"]: dict(r, status=W.READY) for k, r in done.items()
                         if k.startswith(pre) and os.sep not in k[len(pre):]})
        for w in list(self.dirs.values()):
            for e in w.scan():
                if e.kind in (W.NEW, W.REPLACED):
                    self.todo.append((w, e.name))
                elif e.kind == W.DAMAGED:
                    out.append(W.Event(e.kind, w.path(e.name), e.reason))
        if self.own:
            self._tidy()
        return out

    def _tidy(self) -> None:
        """Vacía la bandeja: solo lo que está entero en la sesión con el mismo contenido (también si se repitió el envío)."""
        done, waiting = self.store.section("copied"), {(id(w), n.lower()) for w, n in self.todo}
        for w in self.dirs.values():
            for f in w.files.values():
                if f.status != W.READY or f.gone or (id(w), f.name.lower()) in waiting:
                    continue
                r = done.get(self._key(w, f.name))
                if r and r["sha"] == f.sha and os.path.isfile(os.path.join(self.dest, r["to"])):
                    try:
                        os.remove(w.path(f.name))
                    except OSError:
                        pass                                 # a la próxima
                else:                                        # se envió otra vez y aquí ya no estaba
                    self.todo.append((w, f.name))

    def copy_next(self) -> dict | None:
        """Trae la siguiente: {src, name (en la sesión), copied, renamed} o None si no hay. Si falla, la foto se queda
        en la cola y el error sale fuera (NoSpace, BadCopy, OSError)."""
        while self.todo:
            w, name = self.todo[0]
            f = w.files.get(name.lower())
            if f is None or f.status != W.READY:             # ha cambiado o desaparecido: volverá a salir
                self.todo.pop(0)
                continue
            src = w.path(f.name)
            r = self._copy(src, f)
            self.todo.pop(0)
            self.store.put("copied", self._key(w, f.name), {
                "name": f.name, "size": f.size, "mtime_ns": f.mtime_ns, "sha": f.sha, "to": r["name"]})
            return r
        return None

    def skip(self) -> None:
        """Deja la primera para el final (falló y se volverá a intentar)."""
        if self.todo:
            self.todo.append(self.todo.pop(0))

    def _copy(self, src: str, f: W.File) -> dict:
        import engine as E
        for r in self.store.section("copied").values():      # el mismo contenido ya se trajo
            if r["sha"] == f.sha and os.path.exists(os.path.join(self.dest, r["to"])):
                return {"src": src, "name": r["to"], "copied": False, "renamed": False}
        stem, ext = os.path.splitext(f.name)
        present: dict[str, list] = {}
        for fn in os.listdir(self.dest):
            if W.is_photo(fn):
                present.setdefault(os.path.splitext(fn)[0].lower(), []).append(fn)
        shot, n = E.shot_key(src), 1
        while True:
            cand = stem if n == 1 else f"{stem}-{n}"
            dst = os.path.join(self.dest, cand + ext)
            there = present.get(cand.lower(), [])
            if os.path.exists(dst):
                if os.path.getsize(dst) == f.size and sha_file(dst) == f.sha:
                    return {"src": src, "name": cand + ext, "copied": False, "renamed": False}
            elif all(self._twins(src, shot, fn) for fn in there):
                try:
                    copy_verified(src, dst, f.sha, self.min_free)
                except FileExistsError:                      # otro programa se ha adelantado con ese nombre
                    present = {**present, cand.lower(): there + [cand + ext]}
                    continue
                self._sidecar(src, os.path.join(self.dest, cand + ".xmp"))
                return {"src": src, "name": cand + ext, "copied": True, "renamed": n > 1}
            n += 1

    def _twins(self, src: str, shot, fn: str) -> bool:
        """¿`fn`, que ya está en la sesión, es la pareja (RAW y JPG) de `src`?"""
        import engine as E
        if E.is_raw(src) and E.is_raw(fn):
            return False
        other = E.shot_key(os.path.join(self.dest, fn))
        if shot is not None and other is not None:
            return shot == other
        # sin EXIF: solo si vino de la misma carpeta con el mismo nombre y sigue allí
        a = os.path.normcase(os.path.splitext(src)[0])
        return any(r["to"] == fn and os.path.splitext(k)[0] == a and os.path.exists(k)
                   for k, r in self.store.section("copied").items())

    def _sidecar(self, src: str, dst: str) -> None:
        x = os.path.splitext(src)[0] + ".xmp"
        if os.path.isfile(x) and not os.path.exists(dst):
            try:
                copy_verified(x, dst)
            except OSError:
                pass                                         # sin el XMP, la foto entra igual
