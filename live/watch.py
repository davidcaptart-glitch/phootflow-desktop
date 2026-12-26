"""Vigila una carpeta por sondeo y dice qué archivos de foto están listos (sin Qt, sin hilos propios).

`FolderWatch.scan()` mira la carpeta una vez y devuelve lo que ha pasado desde la anterior (`Event`). Quien lo usa decide
cada cuánto; un aviso del sistema solo sirve para llamar antes: en carpetas de red o sincronizadas los avisos se pierden y
el sondeo no.

Un archivo pasa por: aparece (WAITING) → deja de cambiar durante `settle` segundos → se comprueba (`integrity.check`) →
READY. Si le falta algo se sigue esperando, cada vez con más pausa; al cabo de `give_up` segundos sin cambios se aparta
(BROKEN) con su motivo, y si vuelve a cambiar se mira otra vez. Uno que otro programa tiene abierto espera sin límite.
Nunca escribe, mueve ni borra nada.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

from textos import claro

from . import integrity as I

WAITING, READY, BROKEN = "waiting", "ready", "broken"
# sucesos
NEW, REPLACED, DAMAGED, MISSING, BACK, FOLDER_LOST, FOLDER_BACK = (
    "new", "replaced", "damaged", "missing", "back", "folder_lost", "folder_back")
RETRY_MAX = 10.0


@dataclass
class Event:
    kind: str
    name: str = ""
    reason: str = ""


@dataclass
class File:
    name: str
    size: int = -1
    mtime_ns: int = 0
    status: str = WAITING
    reason: str = ""
    sha: str = ""            # del último contenido bueno
    since: float = 0.0       # desde cuándo no cambia
    next: float = 0.0        # cuándo toca comprobarlo
    tries: int = 0
    gone: int = 0            # miradas seguidas sin verlo

    def saved(self) -> dict:
        return {"size": self.size, "mtime_ns": self.mtime_ns, "status": self.status, "reason": self.reason,
                "sha": self.sha}


def is_photo(name: str) -> bool:
    """¿Es un archivo de foto de los que entran en una sesión de Events? (los mismos que `engine.list_photos`)."""
    import engine as E
    if name.startswith((".", "~")):                 # ocultos, temporales y los «._foto» de macOS
        return False
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    return ext in E.RAW_EXT or (ext in E.IMG_EXT and not E.OWN_OUTPUT.search(stem))


class FolderWatch:
    def __init__(self, folder: str, settle: float = 1.5, give_up: float = 60.0, checks: int = 8,
                 clock=time.monotonic):
        self.folder, self.settle, self.give_up = os.path.abspath(folder), settle, give_up
        self.checks, self.clock = checks, clock      # `checks`: comprobaciones por mirada (leen el archivo entero)
        self.files: dict[str, File] = {}             # nombre en minúsculas -> File
        self.lost = False
        self.more = False                            # quedaron archivos por comprobar: volver a mirar ya

    def prime(self, saved: dict) -> None:
        """Lo que ya se sabía al cerrar: {nombre: File.saved()}. Si no ha cambiado, no se vuelve a leer."""
        for name, d in saved.items():
            if d.get("status") in (READY, BROKEN):
                self.files[name.lower()] = File(name, int(d.get("size", -1)), int(d.get("mtime_ns", 0)), d["status"],
                                                str(d.get("reason", "")), str(d.get("sha", "")))
            elif d.get("sha"):                       # se estaba sustituyendo al cerrar: se vuelve a comprobar
                self.files[name.lower()] = File(name, sha=str(d["sha"]))

    def path(self, name: str) -> str:
        return os.path.join(self.folder, name)

    def waiting(self) -> list[File]:
        return [f for f in self.files.values() if f.status == WAITING]

    def scan(self) -> list[Event]:
        now, out, seen = self.clock(), [], set()
        try:
            with os.scandir(self.folder) as it:
                entries = [e for e in it if is_photo(e.name)]
                found = []
                for e in entries:
                    try:
                        if e.is_file():
                            found.append((e.name, e.stat()))
                    except OSError:                  # desapareció entre medias
                        continue
        except OSError as e:
            self.more = False
            if not self.lost:
                self.lost = True
                out.append(Event(FOLDER_LOST, reason=f"No se puede leer la carpeta: {claro(e)}"))
            return out
        if self.lost:
            self.lost = False
            out.append(Event(FOLDER_BACK))
        due = []
        for name, st in found:
            k = name.lower()
            seen.add(k)
            f = self.files.get(k)
            if f is None:
                f = self.files[k] = File(name)
            if f.gone >= 2 and f.status == READY and (st.st_size, st.st_mtime_ns) == (f.size, f.mtime_ns):
                out.append(Event(BACK, name))
            f.gone, f.name = 0, name
            if f.status != WAITING and (st.st_size, st.st_mtime_ns) == (f.size, f.mtime_ns):
                continue
            # el listado de Windows puede llevar un tamaño viejo mientras se escribe: se pregunta al archivo
            try:
                st = os.stat(self.path(name))
            except OSError:
                continue
            if (st.st_size, st.st_mtime_ns) != (f.size, f.mtime_ns):
                f.size, f.mtime_ns, f.status, f.reason = st.st_size, st.st_mtime_ns, WAITING, ""
                f.since, f.next, f.tries = now, now + self.settle, 0
            elif now >= f.next:
                due.append(f)
        due.sort(key=lambda f: -f.mtime_ns)          # lo recién llegado, antes
        self.more = len(due) > self.checks
        for f in due[:self.checks]:
            ev = self._check(f, now)
            if ev:
                out.append(ev)
        for k, f in list(self.files.items()):
            if k in seen:
                continue
            f.gone += 1
            if f.gone == 2:                          # dos miradas: un cambio de nombre en marcha no cuenta
                if f.status == READY:
                    out.append(Event(MISSING, f.name, "Ya no está en la carpeta"))
                else:
                    del self.files[k]
        return out

    def _check(self, f: File, now: float) -> Event | None:
        try:
            c = I.check(self.path(f.name))
            st = os.stat(self.path(f.name))
        except OSError as e:
            c, st = I.Check(I.PARTIAL, f"No se puede leer: {claro(e)}"), None
        if st is not None and (st.st_size, st.st_mtime_ns) != (f.size, f.mtime_ns):
            f.size, f.mtime_ns, f.since, f.next, f.tries = st.st_size, st.st_mtime_ns, now, now + self.settle, 0
            return None                              # cambió mientras se leía
        f.reason = c.reason
        if c.ok:
            old, f.sha, f.status = f.sha, c.sha, READY
            if old == c.sha:
                return None                          # la misma foto con otra fecha
            return Event(REPLACED, f.name, "Hay otra foto con el mismo nombre") if old else Event(NEW, f.name)
        if c.status == I.DAMAGED or (c.reason != I.WHY_BUSY and now - f.since >= self.give_up):
            f.status = BROKEN
            return Event(DAMAGED, f.name, c.reason)
        f.tries += 1
        f.next = now + min(RETRY_MAX, self.settle * 2 ** min(f.tries, 6))
        return None
