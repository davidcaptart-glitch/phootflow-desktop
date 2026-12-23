"""Los archivos de MakeHuman: qué hay que tener, bajarlos y comprobarlos uno a uno (sin Qt).

Lista cerrada en `assets/body3d/makehuman.tsv` (ruta, bytes, huella git) de una versión fija; D-303. Van a
`%APPDATA%\\PhootFlow\\modelos\\makehuman\\<versión>`, nunca al repositorio. No se ejecuta nada de ellos.

Cada archivo se acepta si mide lo que debe y su huella coincide, y las formas (`.target`), además, si dicen dentro que son CC0. Lo que no
cuadre se aparta a `apartados/` y no se usa.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

VERSION = "a8bc2d54ff0ac92e78ff71431b1023eda42bf482"
URL = f"https://raw.githubusercontent.com/makehumancommunity/makehuman/{VERSION}/makehuman/data/"
LICENSE = f"https://github.com/makehumancommunity/makehuman/blob/{VERSION}/LICENSE.md"
LIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "body3d", "makehuman.tsv")
CHILD = re.compile(r"(^|[^a-z])(baby|child|infant|toddler|teen|kid)([^a-z]|$)", re.I)


class SourceError(RuntimeError):
    pass


def root(cfg_dir: str | None = None) -> str:
    base = cfg_dir or os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhootFlow")
    return os.path.join(base, "modelos", "makehuman", VERSION[:12])


def files() -> list[tuple[str, int, str]]:
    """[(ruta, bytes, huella)]. Una lista con algo de niños, o con una ruta que se salga de su carpeta, no se acepta."""
    out = []
    with open(LIST, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            rel, size, sha = line.rstrip("\n").split("\t")[:3]
            if CHILD.search(rel) or ".." in rel.split("/") or rel.startswith("/") or ":" in rel or "\\" in rel:
                raise SourceError(f"La lista del cuerpo tiene un archivo que no debe estar: {rel}")
            out.append((rel, int(size), sha))
    return out


def check(rel: str, data: bytes, size: int, sha: str) -> str:
    """'' si vale; si no, por qué no."""
    if len(data) != size:
        return f"mide {len(data)} bytes y no {size}"
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != sha:
        return "la huella no coincide"
    if rel.endswith(".target") and b"CC0" not in data[:4096]:
        return "no dice dentro que sea CC0"
    return ""


def _path(folder: str, rel: str) -> str:
    return os.path.join(folder, *rel.split("/"))


def missing(folder: str | None = None) -> list[str]:
    """Lo que falta (por nombre y tamaño; la huella se comprueba al bajar)."""
    folder = folder or root()
    out = []
    for rel, size, _sha in files():
        try:
            ok = os.path.getsize(_path(folder, rel)) == size
        except OSError:
            ok = False
        if not ok:
            out.append(rel)
    return out


def ready(folder: str | None = None) -> bool:
    folder = folder or root()
    return os.path.isfile(os.path.join(folder, "origen.json")) and not missing(folder)


def verify(folder: str | None = None) -> dict[str, str]:
    """Vuelve a comprobar todo lo que hay: {ruta: qué le pasa}."""
    folder, bad = folder or root(), {}
    for rel, size, sha in files():
        try:
            with open(_path(folder, rel), "rb") as f:
                why = check(rel, f.read(), size, sha)
        except OSError:
            why = "no está"
        if why:
            bad[rel] = why
    return bad


def _get(rel: str, size: int) -> bytes:
    req = urllib.request.Request(URL + rel, headers={"User-Agent": "Mozilla/5.0"})
    for turn in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read(size + 1)
        except OSError:
            if turn == 2:
                raise
            time.sleep(1 + turn)
    raise AssertionError


def install(folder: str | None = None, progress=None, cancelled=None, get=_get) -> dict:
    """Baja lo que falte. `progress(bytes hechos, bytes en total)`. Devuelve {"files", "bytes", "bad": {ruta: motivo}}; solo queda
    listo (`ready`) si todo ha pasado la comprobación."""
    folder = folder or root()
    lost = set(missing(folder))
    todo = [x for x in files() if x[0] in lost]
    total, done, bad, lock = sum(s for _r, s, _h in todo), [0], {}, threading.Lock()

    def one(item):
        rel, size, sha = item
        if cancelled and cancelled():
            return
        try:
            data = get(rel, size)
        except OSError as e:
            with lock:
                bad[rel] = f"no se ha podido bajar ({type(e).__name__})"
            return
        why = check(rel, data, size, sha)
        path = _path(os.path.join(folder, "apartados") if why else folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
        with lock:
            if why:
                bad[rel] = why
            done[0] += len(data)
            if progress:
                progress(done[0], total)

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, todo))
    out = {"files": len(todo) - len(bad), "bytes": done[0], "bad": bad}
    if not missing(folder):
        info = {"source": "https://github.com/makehumancommunity/makehuman", "version": VERSION, "license": "CC0-1.0", "license_url": LICENSE,
                "files": len(files()), "bytes": sum(s for _r, s, _h in files()), "checked": time.strftime("%Y-%m-%d")}
        with open(os.path.join(folder, "origen.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
    return out
