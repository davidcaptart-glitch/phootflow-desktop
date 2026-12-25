"""Llevar el trabajo a la carpeta PhootFlow (D-439; sin Qt). Copia, comprueba, cambia y se puede volver; nunca borra.

    p = plan(cfg_dir, destino)          # qué se lleva, cuánto ocupa, sitio libre y problemas (sin tocar nada)
    r = copy(cfg_dir, destino, progress, cancel)   # copia con huella SHA-256 de cada archivo, sin pisar nada
    switch(cfg_dir, r)                  # solo si todo llegó igual: desde ahora `home.work_dir` lee el destino
    back(cfg_dir)                       # volver: lo cambiado allí vuelve a `cfg_dir` sin perder nada

Lo de `cfg_dir` (`%APPDATA%\\PhootFlow`) se queda donde está: es la copia de antes, por si acaso. Lo protegido
(`home.PROTECTED`: licencia, permisos, caras, colas…) no se lleva nunca. Un archivo distinto que ya esté en el destino no
se pisa: la copia falla y no se cambia. Volver sigue la misma regla: si lo de `cfg_dir` cambió desde que se copió,
se quedan las dos («(desde la carpeta PhootFlow)» al lado).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass, field

from storage import home as H

MANIFEST = ".phootflow.json"     # en la carpeta PhootFlow: qué es, de qué versión y de qué equipos (D-438)
RECORD = "carpeta_copia.json"    # en cfg_dir: la huella de cada archivo copiado (para volver sin perder nada)
SKIP = ("Thumbs.db", "desktop.ini")


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _files(base: str):
    for d, dirs, fs in os.walk(base):
        dirs.sort()
        for n in sorted(fs):
            if n in SKIP or n.endswith((".part", ".tmp")):
                continue
            yield os.path.join(d, n)


@dataclass
class Plan:
    dest: str
    names: list = field(default_factory=list)       # carpetas del trabajo que se llevan
    files: int = 0
    bytes: int = 0
    free: int | None = None
    problems: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def plan(cfg_dir: str, dest: str | None = None) -> Plan:
    dest = os.path.abspath(dest or H.default_root())
    p = Plan(dest)
    src = os.path.abspath(cfg_dir)
    a, b = os.path.normcase(src), os.path.normcase(dest)
    if a == b or b.startswith(a + os.sep) or a.startswith(b + os.sep):
        p.problems.append("La carpeta PhootFlow no puede estar dentro de los datos protegidos, ni al revés")
    done = set(H.moved(cfg_dir))
    for n in H.WORK:
        d = os.path.join(cfg_dir, n)
        if n in done or not os.path.isdir(d):
            continue
        fs = list(_files(d))
        if not fs:
            continue
        p.names.append(n)
        p.files += len(fs)
        p.bytes += sum(os.path.getsize(f) for f in fs)
    try:
        probe = dest
        while not os.path.exists(probe):
            probe = os.path.dirname(probe)
        p.free = shutil.disk_usage(probe).free
    except OSError:
        p.free = None
    if p.free is not None and p.bytes > p.free:
        p.problems.append(f"No cabe: hacen falta {p.bytes / 1e9:.1f} GB y quedan {p.free / 1e9:.1f} GB")
    return p


@dataclass
class Copied:
    dest: str
    names: list = field(default_factory=list)
    copied: int = 0
    same: int = 0                                     # ya estaban iguales (una copia anterior a medias)
    failed: list = field(default_factory=list)        # (ruta relativa, motivo)
    cancelled: bool = False
    hashes: dict = field(default_factory=dict)        # ruta relativa → sha256

    @property
    def ok(self) -> bool:
        return not self.failed and not self.cancelled


def copy(cfg_dir: str, dest: str | None = None, progress=None, cancel=None) -> Copied:
    pl = plan(cfg_dir, dest)
    r = Copied(pl.dest, list(pl.names))
    if not pl.ok:
        r.failed = [("", x) for x in pl.problems]
        return r
    done = 0
    for n in pl.names:
        for src in _files(os.path.join(cfg_dir, n)):
            if cancel and cancel():
                r.cancelled = True
                return r
            relp = os.path.relpath(src, cfg_dir).replace("\\", "/")
            dst = os.path.join(pl.dest, *relp.split("/"))
            try:
                h = _sha(src)
                if os.path.exists(dst):
                    if _sha(dst) == h:
                        r.same += 1
                        r.hashes[relp] = h
                    else:
                        r.failed.append((relp, "En la carpeta PhootFlow ya hay otro archivo con ese nombre"))
                else:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    part = dst + ".part"
                    shutil.copy2(src, part)
                    if _sha(part) != h:
                        os.remove(part)
                        r.failed.append((relp, "La copia no ha llegado igual"))
                    else:
                        os.replace(part, dst)
                        r.copied += 1
                        r.hashes[relp] = h
            except OSError as e:
                r.failed.append((relp, f"No se ha podido copiar ({e.strerror or e})"))
            done += 1
            if progress:
                progress(done, pl.files)
    return r


def write_manifest(root: str, cfg_dir: str | None = None) -> dict:
    """El cartel de la carpeta PhootFlow (D-438): versión, equipos que la usan y qué contiene. Sin nombres de archivo."""
    import platform
    path = os.path.join(root, MANIFEST)
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        m = {}
    m.update({"kind": "phootflow-folder", "v": 1, "updated": time.time()})
    try:
        import app_version
        m["app"] = getattr(app_version, "VERSION", "")
    except Exception:  # noqa: BLE001
        pass
    machines = m.setdefault("machines", [])
    me = platform.node() or "este equipo"
    if me not in machines:
        machines.append(me)
    m["content"] = sorted(n for n in H.WORK if os.path.isdir(os.path.join(root, n)))
    os.makedirs(root, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    return m


def read_manifest(root: str) -> dict | None:
    try:
        with open(os.path.join(root, MANIFEST), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) and m.get("kind") == "phootflow-folder" else None
    except (OSError, ValueError):
        return None


def switch(cfg_dir: str, r: Copied) -> bool:
    """Usar la carpeta PhootFlow para lo copiado, solo si todo llegó igual (y sigue estándolo)."""
    if not r.ok:
        return False
    for relp, h in r.hashes.items():
        dst = os.path.join(r.dest, *relp.split("/"))
        if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(os.path.join(cfg_dir, *relp.split("/"))):
            return False
    rec_path = os.path.join(cfg_dir, RECORD)
    with open(rec_path, "w", encoding="utf-8") as f:
        json.dump({"dest": H.rel(r.dest), "hashes": r.hashes, "when": time.time()}, f, ensure_ascii=False)
    p = H.pointer(cfg_dir)
    moved = sorted(set(p.get("moved") or ()) | set(r.names))
    H.write_pointer(cfg_dir, {**p, "root": H.rel(r.dest), "moved": moved, "since": time.time()})
    write_manifest(r.dest, cfg_dir)
    return True


@dataclass
class Back:
    returned: int = 0
    kept_both: list = field(default_factory=list)
    failed: list = field(default_factory=list)


def back(cfg_dir: str) -> Back:
    """Volver a `cfg_dir`: lo que cambió en la carpeta PhootFlow se trae; si lo de `cfg_dir` también cambió desde la
    copia, quedan los dos. Lo de antes que se sustituye se guarda en `cfg_dir/.antes_de_volver/<fecha>`. Nada se borra."""
    out = Back()
    p = H.pointer(cfg_dir)
    names = list(H.moved(cfg_dir))
    if not names:
        return out
    root = H.root(cfg_dir)
    try:
        with open(os.path.join(cfg_dir, RECORD), encoding="utf-8") as f:
            hashes = json.load(f).get("hashes") or {}
    except (OSError, ValueError):
        hashes = {}
    keep = os.path.join(cfg_dir, ".antes_de_volver", time.strftime("%Y%m%d-%H%M%S"))
    for n in names:
        for src in _files(os.path.join(root, n)):
            relp = os.path.relpath(src, root).replace("\\", "/")
            dst = os.path.join(cfg_dir, *relp.split("/"))
            try:
                h = _sha(src)
                if os.path.exists(dst):
                    old = _sha(dst)
                    if old == h:
                        continue
                    if hashes.get(relp) == old:            # lo de aquí es lo de antes de copiar: se guarda aparte
                        k = os.path.join(keep, *relp.split("/"))
                        os.makedirs(os.path.dirname(k), exist_ok=True)
                        shutil.copy2(dst, k)
                    else:                                  # cambió aquí también: los dos
                        stem, ext = os.path.splitext(dst)
                        dst = f"{stem} (desde la carpeta PhootFlow){ext}"
                        out.kept_both.append(relp)
                        if os.path.exists(dst):
                            continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst + ".part")
                if _sha(dst + ".part") != h:
                    os.remove(dst + ".part")
                    out.failed.append((relp, "La copia no ha llegado igual"))
                    continue
                os.replace(dst + ".part", dst)
                out.returned += 1
            except OSError as e:
                out.failed.append((relp, f"No se ha podido traer ({e.strerror or e})"))
    if not out.failed:
        H.write_pointer(cfg_dir, {**p, "moved": [], "previous": p.get("root"), "back": time.time()})
    return out
