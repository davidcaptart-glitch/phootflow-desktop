"""Guardado propio de la carpeta en directo, a prueba de cierres y apagones (sin Qt).

En `<salida>/.phootflow/`: `directo.json` (todo) y `directo.jsonl` (los cambios desde entonces, uno por línea con su
comprobación). Cada `compact()` escribe el completo nuevo aparte, lo lleva al disco y solo entonces lo pone en su sitio;
el completo y los cambios anteriores se quedan en `directo.ant.*`. Al abrir:

- una línea cortada, a ceros o que no cuadra se salta (era el cambio que se estaba escribiendo);
- si `directo.json` no se puede leer, se parte del anterior con sus cambios y los de ahora.

Son secciones de clave → valor JSON (`put`, `get`); no sabe qué guarda. Aquí no va lo que decide la persona: eso es de
Events (`revision.json`). `directo.lock` impide que dos PhootFlow lleven la misma carpeta a la vez.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import zlib

NAME = "directo"
SCHEMA = 1
COMPACT_EVERY = 3000        # cambios en el diario antes de rehacer el completo


class InUse(RuntimeError):
    pass


def write_atomic(path: str, data: bytes) -> None:
    """Escribe entero o nada: aparte, al disco y luego en su sitio."""
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _dump(v) -> bytes:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Store:
    def __init__(self, work_dir: str):
        self.dir = work_dir
        self.data: dict[str, dict] = {}
        self.recovered = ""          # aviso si hubo que tirar del guardado anterior
        self._lines: list[bytes] = []
        self._count = 0
        self._lk = threading.RLock()
        self._lock_f = None

    def _p(self, suffix: str) -> str:
        return os.path.join(self.dir, NAME + suffix)

    # -------------------------------------------------------------- abrir y cerrar
    def open(self) -> "Store":
        os.makedirs(self.dir, exist_ok=True)
        self._take_lock()
        base = self._read_full(self._p(".json"))
        journals = [self._p(".jsonl")]
        if base is None:
            prev = self._read_full(self._p(".ant.json"))
            if prev is not None or os.path.exists(self._p(".json")):
                self.recovered = "El guardado del directo estaba dañado: se ha seguido con el anterior"
            if prev is not None or os.path.exists(self._p(".ant.jsonl")):
                base, journals = prev, [self._p(".ant.jsonl"), self._p(".jsonl")]
        self.data = base or {}
        for j in journals:
            self._replay(j)
        self.compact()
        return self

    def close(self) -> None:
        with self._lk:
            if self._lock_f is None:
                return
            try:
                self.flush()
                if self._count:
                    self.compact()
            finally:                 # aunque no se pueda guardar, la carpeta se suelta
                self._drop_lock()

    def _take_lock(self) -> None:
        f = open(self._p(".lock"), "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise InUse("Esta carpeta ya está en directo en otra ventana de PhootFlow") from None
        self._lock_f = f

    def _drop_lock(self) -> None:
        f, self._lock_f = self._lock_f, None
        if f is not None:
            f.close()                # al cerrarlo, el sistema suelta el bloqueo (también si el programa muere)

    # -------------------------------------------------------------- leer
    @staticmethod
    def _read_full(path: str) -> dict | None:
        try:
            with open(path, "rb") as f:
                head, _, body = f.read().partition(b"\n")
            if head.decode("ascii") != hashlib.sha256(body).hexdigest():
                return None
            d = json.loads(body)
            return d["data"] if isinstance(d.get("data"), dict) else None
        except (OSError, ValueError, KeyError, AttributeError):
            return None

    def _replay(self, path: str) -> None:
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            return
        for line in raw.split(b"\n"):
            crc, _, body = line.partition(b" ")
            try:
                if int(crc, 16) != zlib.crc32(body):
                    continue
                section, key, value = json.loads(body)
            except (ValueError, TypeError):
                continue
            self._set(section, key, value)

    def _set(self, section: str, key: str, value) -> None:
        d = self.data.setdefault(section, {})
        if value is None:
            d.pop(key, None)
        else:
            d[key] = value

    # -------------------------------------------------------------- usar
    def section(self, name: str) -> dict:
        with self._lk:
            return copy.deepcopy(self.data.get(name, {}))

    def get(self, section: str, key: str, default=None):
        with self._lk:
            return copy.deepcopy(self.data.get(section, {}).get(key, default))

    def put(self, section: str, key: str, value) -> None:
        """Apunta un cambio (None = quitar). Llega al disco en `flush()`."""
        body = _dump([section, key, value])
        with self._lk:
            self._set(section, key, json.loads(body)[2])
            self._lines.append(b"%08x " % zlib.crc32(body) + body + b"\n")

    def flush(self) -> None:
        """Lleva al disco lo apuntado. Si falla (sin sitio), se queda en memoria para el siguiente intento."""
        with self._lk:
            if not self._lines:
                return
            # el salto de línea delante separa de una línea que se quedara a medias
            blob = b"\n" + b"".join(self._lines)
            with open(self._p(".jsonl"), "ab") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            self._count += len(self._lines)
            self._lines = []
            if self._count >= COMPACT_EVERY:
                self.compact()

    def compact(self) -> None:
        with self._lk:
            body = _dump({"schema": SCHEMA, "data": self.data})
            tmp = self._p(".json.tmp")
            with open(tmp, "wb") as f:
                f.write(hashlib.sha256(body).hexdigest().encode("ascii") + b"\n" + body)
                f.flush()
                os.fsync(f.fileno())
            # solo se guarda como «anterior» un completo que se lee bien
            if self._read_full(self._p(".json")) is not None:
                os.replace(self._p(".json"), self._p(".ant.json"))
                if os.path.exists(self._p(".jsonl")):
                    os.replace(self._p(".jsonl"), self._p(".ant.jsonl"))
                elif os.path.exists(self._p(".ant.jsonl")):
                    os.remove(self._p(".ant.jsonl"))
            os.replace(tmp, self._p(".json"))
            if os.path.exists(self._p(".jsonl")):
                os.remove(self._p(".jsonl"))
            self._lines, self._count = [], 0
