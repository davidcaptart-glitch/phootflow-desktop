"""Trabajos de vectorizado en disco (sin Qt).

`<base>/<job_id>/`: job.json (ficha), input.png (lo que se mandó al proveedor), raw.svg (salida intacta del
proveedor; nunca se pinta ni se importa), clean.svg (saneado) y preview.png. `<base>/cache.json` lleva la caché
(hash de entrada + perfil + params + proveedor + versión → job_id). `cleanup()` borra lo temporal: trabajos ni
guardados en la biblioteca ni importados (14 días) y fallidos o cancelados (1 día); y si lo temporal que queda pasa
de `MAX_BYTES`, los de uso más antiguo (un acierto de la caché cuenta como uso). Lo importado, lo guardado en la
biblioteca y lo que está en marcha no se borra nunca. Solo borra dentro de `base`.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time

import numpy as np

KEEP_DAYS = 14
KEEP_FAILED_DAYS = 1
MAX_BYTES = 1024 * 1024 * 1024   # tope de los trabajos temporales (los que no se importaron ni guardaron)


def default_base() -> str:
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(root, "PhootFlow", "ia", "vectorizar")


def library_dir(base: str) -> str:
    return os.path.join(os.path.dirname(base), "vectores")


# En Windows no se puede reemplazar un archivo que otro hilo tiene abierto (WinError 5): las lecturas y escrituras
# del motor y de la interfaz pasan por este candado, y el reemplazo se reintenta por si lo abre otro programa
# (antivirus, indexador) un instante.
_IO_LOCK = threading.RLock()


def _replace(tmp: str, path: str) -> None:
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.05)


def _atomic_write(path: str, data: bytes) -> None:
    tmp = f"{path}.{threading.get_ident()}.part"
    with _IO_LOCK:
        with open(tmp, "wb") as f:
            f.write(data)
        _replace(tmp, path)


def write_json(path: str, obj) -> None:
    _atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8"))


def read_json(path: str, default=None):
    try:
        with _IO_LOCK, open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_text(path: str, text: str) -> None:
    _atomic_write(path, text.encode("utf-8"))


def write_png(path: str, img: np.ndarray) -> None:
    from PIL import Image
    tmp = f"{path}.{threading.get_ident()}.part.png"
    Image.fromarray(np.ascontiguousarray(img)).save(tmp, optimize=False)
    with _IO_LOCK:
        _replace(tmp, path)


def cache_key(img: np.ndarray, profile: str, params: dict, provider: str, version: str) -> str:
    h = hashlib.sha256()
    h.update(str(img.shape).encode())
    h.update(np.ascontiguousarray(img).tobytes())
    h.update(json.dumps([profile, params, provider, version], sort_keys=True, default=str).encode())
    return h.hexdigest()[:32]


class Store:
    def __init__(self, base: str | None = None):
        self.base = os.path.abspath(base or default_base())
        os.makedirs(self.base, exist_ok=True)

    def job_dir(self, job_id: str) -> str:
        if not job_id or any(c in job_id for c in "\\/:."):
            raise ValueError("Identificador de trabajo no válido")
        d = os.path.join(self.base, job_id)
        os.makedirs(d, exist_ok=True)
        return d

    def path(self, job_id: str, name: str) -> str:
        return os.path.join(self.base, job_id, name)

    def save_job(self, rec: dict) -> None:
        write_json(os.path.join(self.job_dir(rec["id"]), "job.json"), rec)

    def load_job(self, job_id: str) -> dict | None:
        try:
            return read_json(self.path(job_id, "job.json"))
        except ValueError:
            return None

    def list_jobs(self) -> list[dict]:
        out = []
        for name in os.listdir(self.base):
            rec = read_json(os.path.join(self.base, name, "job.json"))
            if isinstance(rec, dict) and rec.get("id") == name:
                out.append(rec)
        return sorted(out, key=lambda r: r.get("created", 0), reverse=True)

    # --- caché
    def cache_get(self, key: str) -> str | None:
        job_id = (read_json(os.path.join(self.base, "cache.json"), {}) or {}).get(key)
        if job_id and os.path.exists(self.path(job_id, "clean.svg")):
            rec = self.load_job(job_id)
            if rec and rec.get("status") == "done":
                try:
                    os.utime(self.path(job_id, "job.json"))   # último uso: lo mira el tope de tamaño
                except OSError:
                    pass
                return job_id
        return None

    def cache_put(self, key: str, job_id: str) -> None:
        p = os.path.join(self.base, "cache.json")
        c = read_json(p, {}) or {}
        c[key] = job_id
        write_json(p, c)

    # --- mantenimiento
    def mark_interrupted(self) -> int:
        """Al arrancar: lo que estaba en marcha o en cola murió con el programa."""
        n = 0
        for rec in self.list_jobs():
            if rec.get("status") in ("queued", "running"):
                rec["status"] = "failed"
                rec["error"] = "Se cerró PhootFlow mientras se procesaba"
                self.save_job(rec)
                n += 1
        return n

    def _remove(self, job_id: str) -> bool:
        d = os.path.join(self.base, job_id)
        if os.path.dirname(os.path.abspath(d)) != self.base:
            return False
        shutil.rmtree(d, ignore_errors=True)
        return True

    @staticmethod
    def _size(d: str) -> int:
        total = 0
        for root, _, files in os.walk(d):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return total

    def cleanup(self, now: float | None = None, max_bytes: int | None = None) -> int:
        now = now or time.time()
        cap = MAX_BYTES if max_bytes is None else max_bytes
        removed = 0
        alive = set()
        temp = []   # (último uso, bytes, id) de lo que se puede borrar por tamaño
        for rec in self.list_jobs():
            age = (now - float(rec.get("created", now))) / 86400
            keep = rec.get("saved_to_library") or rec.get("imported_into")
            st = rec.get("status")
            dead = (st in ("failed", "cancelled") and age > KEEP_FAILED_DAYS) or \
                   (not keep and st == "done" and age > KEEP_DAYS)
            if dead:
                removed += self._remove(rec["id"])
                continue
            alive.add(rec["id"])
            if not keep and st not in ("queued", "running"):
                d = os.path.join(self.base, rec["id"])
                try:
                    used = max(float(rec.get("created", 0)), os.path.getmtime(os.path.join(d, "job.json")))
                except OSError:
                    used = float(rec.get("created", 0))
                temp.append((used, self._size(d), rec["id"]))
        total = sum(t[1] for t in temp)
        for used, size, job_id in sorted(temp):
            if total <= cap:
                break
            if self._remove(job_id):
                alive.discard(job_id)
                total -= size
                removed += 1
        p = os.path.join(self.base, "cache.json")
        c = read_json(p, {}) or {}
        c2 = {k: v for k, v in c.items() if v in alive}
        if c2 != c:
            write_json(p, c2)
        return removed
