"""Los documentos de FORMS en disco: guardar, autoguardar, versiones y papelera, y qué pasa si uno se daña (sin Qt).

    <cfg>/forms/proyectos/<id>/proyecto.pfform      el documento (y `cuerpos/`, lo importado que usa)
    <cfg>/forms/versiones/<id>/<fecha>.pfform       versiones
    <cfg>/forms/papelera/                           eliminados, recuperables

Es el almacén común (`workspaces.project_store`). Aquí se añade `open`: si el archivo está dañado (a medias, a ceros
tras un corte de luz…) se aparta sin borrarlo y se abre **lo último bueno**, sea el autoguardado o una versión, y se
dice. Un archivo de una versión más nueva de PhootFlow no está dañado: no se toca.
"""
from __future__ import annotations

import os
import time

from workspaces import project_store as PS

from . import doc as D

AUTOSAVE = PS.AUTOSAVE


def _summary(d: dict) -> dict:
    return {"parts": len(d["parts"]), "features": sum(len(p.get("features", ())) for p in d["parts"])}


STORE = PS.ProjectStore("forms", D.EXT, D.clean, D.new_id, _summary)


def _try(path: str, store=STORE) -> dict | None:
    try:
        d = store.read(path)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    for k in ("autosaved", "version_label"):
        d.pop(k, None)
    return d


def last_good(cfg: str, pid: str, store=STORE) -> tuple[dict, float, str] | None:
    """(documento, cuándo, «autoguardado» o «versión») más reciente que se puede leer, sin mirar el archivo principal."""
    got = []
    a = store.path_of(cfg, pid) + AUTOSAVE
    if (d := _try(a, store)) is not None:
        got.append((d, os.path.getmtime(a), "autoguardado"))
    for v in store.versions(cfg, pid):
        if (d := _try(v["path"], store)) is not None:
            got.append((d, v["when"], "versión"))
            break
    return max(got, key=lambda g: g[1], default=None)


def open(cfg: str, pid: str, store=STORE) -> tuple[dict, str]:  # noqa: A001
    """(documento, aviso). El aviso va vacío si todo está bien. `ValueError` si no se puede abrir de ninguna forma."""
    path = store.path_of(cfg, pid)
    try:
        return store.load(cfg, pid), ""
    except D.Newer:
        raise
    except (OSError, ValueError, TypeError, KeyError) as e:
        good = last_good(cfg, pid, store)
        if good is None:
            raise ValueError(f"No se puede abrir y no hay ninguna versión buena guardada ({e}).") from None
        d, when, kind = good
        aside = ""
        if os.path.exists(path):
            aside = f"{path}.dañado-{time.strftime('%Y%m%d-%H%M%S')}"
            try:
                os.replace(path, aside)
            except OSError:
                aside = ""
        d["id"] = pid
        store.save(cfg, d, version=False)
        t = time.strftime("%d/%m a las %H:%M", time.localtime(when))
        return d, (f"El archivo {'estaba dañado' if aside else 'no estaba'}: se ha abierto "
                   f"{'el autoguardado' if kind == 'autoguardado' else 'la versión'} del {t}."
                   + (f" El dañado se ha dejado aparte como «{os.path.basename(aside)}»." if aside else ""))


def listing(cfg: str, store=STORE) -> list[dict]:
    """Todos, el último que se tocó primero; también los dañados y los que solo tienen autoguardado (`state`)."""
    out = [dict(r, state="ok") for r in store.list_projects(cfg)]
    seen = {r["id"] for r in out}
    for pid in os.listdir(store.projects_dir(cfg)):
        p = store.path_of(cfg, pid)
        if pid in seen or not (os.path.exists(p) or os.path.exists(p + AUTOSAVE)):
            continue
        if os.path.exists(p):
            try:
                store.read(p)
            except D.Newer as e:
                out.append({"id": pid, "name": str(e), "modified": os.path.getmtime(p), "path": p, "state": "newer"})
                continue
            except (OSError, ValueError, TypeError, KeyError):
                pass
        good = last_good(cfg, pid, store)
        out.append({"id": pid, "name": good[0]["name"] if good else pid, "path": p,
                    "modified": good[1] if good else os.path.getmtime(p),
                    "state": "damaged" if os.path.exists(p) else "unsaved"})
    return sorted(out, key=lambda r: -r["modified"])
