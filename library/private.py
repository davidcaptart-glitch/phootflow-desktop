"""LIBRARY: carpetas **privadas** (sin Qt): lo de una sesión sensible de PORTRAIT STUDIO (boudoir…) solo se ve en su
espacio.

`roots(cfg)` = las carpetas de fotos de esas sesiones, la de sus copias («Editadas») y la del propio proyecto. Con
ellas:
- los adaptadores no leen esas carpetas ni enseñan el proyecto (nada nuevo entra en el catálogo);
- el catálogo no las devuelve en sus listas y búsquedas (`Catalog.find`, `assets_of`, `pending`…), aunque estuvieran
  de antes de marcarla sensible. No se borra nada: si deja de serlo, vuelven a salir;
- ni «Recientes» de la bienvenida ni «De otros proyectos…» de Referencias las enseñan.

Pedir un archivo concreto (`Catalog.asset`, `by_path`, `privacy`) sigue respondiendo: es lo que frena que se comparta
algo que no debe. Leer cuesta un `stat` por proyecto; solo se vuelve a abrir el que cambió. Un proyecto que no se puede
leer conserva lo último que se supo de él, para no destapar nada por un fallo pasajero.
"""
from __future__ import annotations

import json
import os
import threading

_lock = threading.Lock()
_cache: dict = {}            # {archivo del proyecto: (firma, carpetas)}


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)).rstrip("\\/")


def _portrait(folder: str, path: str) -> tuple[str, ...]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or not (doc.get("privacy") or {}).get("sensitive"):
        return ()
    from workspaces import photo_sessions as PS
    out = {_norm(folder)}
    for s in doc.get("sessions") or []:
        if isinstance(s, dict) and s.get("folder"):
            out.add(_norm(s["folder"]))
            try:
                out.add(_norm(PS.out_dir(s)))
            except Exception:  # noqa: BLE001 - sin carpeta de salida: basta la de las fotos
                pass
    return tuple(sorted(out))


def roots(cfg_dir: str) -> tuple[str, ...]:
    """Las carpetas privadas de este equipo (normalizadas, sin barra final)."""
    out: set = set()
    ids = []
    for sub in ("proyectos", "papelera"):          # borrar el proyecto no destapa sus fotos
        try:
            from storage import home as H
            ids += [e.path for e in os.scandir(H.work_dir(cfg_dir or "", f"portrait/{sub}")) if e.is_dir()]
        except OSError:
            pass
    for d in ids:
        path = os.path.join(d, "proyecto.pfportrait")
        try:
            st = os.stat(path)
        except OSError:
            continue
        sig = (st.st_mtime_ns, st.st_size)
        with _lock:
            hit = _cache.get(path)
        if hit is None or hit[0] != sig:
            try:
                hit = (sig, _portrait(d, path))
            except (OSError, ValueError, TypeError, AttributeError):
                hit = (None, hit[1] if hit else (_norm(d),))
            with _lock:
                _cache[path] = hit
        out.update(hit[1])
    return tuple(sorted(out))


def inside(path: str, folders) -> bool:
    """¿Está `path` en una de esas carpetas (o es una de ellas)?"""
    if not folders or not path:
        return False
    p = _norm(path)
    return any(p == r or p.startswith(r + os.sep) for r in folders)


def is_private(path: str, cfg_dir: str) -> bool:
    return inside(path, roots(cfg_dir))
