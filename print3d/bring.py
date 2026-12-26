"""Lo que viene de fuera (sin Qt): un trabajo de otro equipo con sus mallas, la cera de Joyería y si el original de una pieza ha cambiado."""
from __future__ import annotations

import hashlib
import os

from . import job as J

WAX = "Es la cera de una joya, para fundir: no se vacía ni se vuelve a agrandar por el metal"


def job(cfg: str, path: str) -> tuple[str, str]:
    """Un `.pfprint` de fuera: (su id aquí, aviso). Si a su lado está su carpeta «mallas» (la carpeta entera), las piezas vienen con él."""
    src = os.path.join(os.path.dirname(os.path.abspath(path)), "mallas")
    d = J.STORE.import_file(cfg, path)
    lost = []
    for x in d["pieces"]:
        for key in {x["src"], x.get("fix"), (x["hollow"] or {}).get("key")} - {None, ""}:
            try:
                J.stored(cfg, d, key)
            except FileNotFoundError:
                try:
                    J.keep(cfg, d, *J.load(os.path.join(src, key + ".npz")))
                except FileNotFoundError:
                    if x["name"] not in lost:
                        lost.append(x["name"])
    return d["id"], "" if not lost else ("Este archivo ha venido sin la forma de " + ", ".join(f"«{n}»" for n in lost[:6]) + (f" y {len(lost) - 6} piezas más" if len(lost) > 6 else "")
                                         + ". Va en la carpeta «mallas» de al lado: copia la carpeta entera del trabajo y ábrelo otra vez.")


def wax(cfg: str, path: str) -> bool:
    """¿Es un archivo de imprimir que ha guardado Joyería en este equipo? Lo dice su huella, se llame como se llame."""
    try:
        from jewelry.project import STORE
        if not os.path.isdir(STORE.root(cfg)):
            return False
        with open(path, "rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        for r in STORE.list_projects(cfg):
            if any(n.get("sha256") == sha and n.get("kind") != "client" for n in STORE.read(r["path"])["log"]):
                return True
    except (ImportError, OSError, ValueError):
        pass
    return False


def stamp(path: str) -> dict:
    """De qué archivo sale una pieza, para saber luego si ha cambiado."""
    try:
        s = os.stat(path)
        return {"path": path, "bytes": s.st_size, "when": s.st_mtime}
    except OSError:
        return {"path": path}


def changed(cfg: str, source: dict) -> bool:
    """¿El original es otro que cuando se trajo? Si ya no está, o no se sabe, no se dice nada: la pieza de aquí es una copia."""
    path = source.get("path") or ""
    try:
        if source.get("sig") and source.get("kind"):
            from render3d import link as LK
            return LK._now(cfg, source) != source["sig"]
        if "when" not in source:
            return False
        s = os.stat(path)
        return s.st_size != source["bytes"] or abs(s.st_mtime - source["when"]) > 2
    except (OSError, ValueError, LookupError, ImportError):
        return False
