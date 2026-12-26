"""Proyectos de ILLUSTRATION STUDIO en disco, posturas y personajes propios (sin ventanas).

    %APPDATA%\\PhootFlow\\illustration\\proyectos\\<id>\\proyecto.pfillustration   el personaje
    …\\<id>\\dibujo\\personaje.pfvector · …\\<id>\\pintura\\raster\\ · …\\<id>\\salida\\       su dibujo, sus pinturas copiadas y lo sacado
    %APPDATA%\\PhootFlow\\illustration\\{posturas,personajes}\\<id>.json          los tuyos
    %APPDATA%\\PhootFlow\\illustration\\{versiones,papelera}\\

Guardar, recuperar, versiones y papelera: `workspaces.project_store.ProjectStore`."""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from illustration import anatomy as AN
from illustration import model as IM
from workspaces.project_store import ProjectStore

STORE = ProjectStore("illustration", IM.EXT, IM.normalize, lambda: IM.new_id("ip"), summary=IM.summary)
project_dir, path_of, read, save, autosave = STORE.project_dir, STORE.path_of, STORE.read, STORE.save, STORE.autosave
recovery, discard_recovery, load = STORE.recovery, STORE.discard_recovery, STORE.load
list_projects, delete, deleted_projects, restore_deleted = STORE.list_projects, STORE.delete, STORE.deleted_projects, STORE.restore_deleted
snapshot, versions, restore_version = STORE.snapshot, STORE.versions, STORE.restore_version


def import_file(cfg: str, path: str) -> dict:
    """Un proyecto de fuera, con su dibujo y sus pinturas si están a su lado (la carpeta entera, copiada de otro sitio o equipo)."""
    import vector_model as VM
    import vector_raster as VRA
    doc = STORE.import_file(cfg, path)
    src, d = os.path.dirname(os.path.abspath(path)), STORE.project_dir(cfg, doc["id"])
    if os.path.normcase(src) != os.path.normcase(os.path.abspath(d)) and IM.has_drawing(src) and not IM.has_drawing(d):
        vd = IM.load_drawing(src)
        p = os.path.join(d, IM.DRAWING_DIR, os.path.basename(IM.drawing_path(src)))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        VRA.separate(vd, p, os.path.join(d, "pintura", "raster"))
        VM.save(vd, p)
    return doc


def duplicate(cfg: str, doc: dict, name: str | None = None) -> dict:
    """Otra copia con su dibujo. Los píxeles de lo pintado están en una carpeta aparte: también se copian, con otro id."""
    import vector_model as VM
    import vector_raster as VRA
    new = STORE.duplicate(cfg, doc, name)
    d = STORE.project_dir(cfg, new["id"])
    if IM.has_drawing(d):
        vd = IM.load_drawing(d)
        for n in VRA.raster_nodes(vd):
            src, n["id"] = n.get("src"), VM.new_id()
            n["src"] = os.path.join(d, "pintura", n["id"])
            if src and os.path.isdir(src):
                shutil.copytree(src, n["src"])
        VM.save(vd, IM.drawing_path(d))
    return new


# ---------------------------------------------------------------- lo tuyo: posturas y personajes
def _dir(cfg: str, what: str) -> str:
    return os.path.join(cfg, "illustration", what)


def _own(cfg: str, what: str, clean) -> list[dict]:
    out, d = [], _dir(cfg, what)
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if n.endswith(".json"):
            try:
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    out.append(dict(clean(json.load(f)), id=n[:-5], own=True))
            except (OSError, ValueError):
                continue                                           # uno dañado no impide ver los demás
    return out


def _save_own(cfg: str, what: str, item: dict, name: str) -> dict:
    d = _dir(cfg, what)
    os.makedirs(d, exist_ok=True)
    base = "mi-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or what[:-1])
    iid, k = base, 2
    while os.path.exists(os.path.join(d, iid + ".json")):
        iid, k = f"{base}-{k}", k + 1
    item = dict({k_: v for k_, v in item.items() if k_ != "own"}, id=iid, name=name[:60])
    p = os.path.join(d, iid + ".json")
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False, indent=1)
    os.replace(p + ".part", p)
    return dict(item, own=True)


def _drop_own(cfg: str, what: str, iid: str) -> bool:
    """Lo aparta a `papelera`: no se borra."""
    p = os.path.join(_dir(cfg, what), iid + ".json")
    if not re.fullmatch(r"mi-[a-z0-9-]+", iid) or not os.path.isfile(p):
        return False
    d = os.path.join(_dir(cfg, "papelera"), what)
    os.makedirs(d, exist_ok=True)
    os.replace(p, os.path.join(d, f"{iid}-{int(time.time() * 1000)}.json"))
    return True


def own_poses(cfg: str) -> list[dict]:
    return _own(cfg, "posturas", AN.clean_pose)


def save_pose(cfg: str, pose: dict, name: str) -> dict:
    return _save_own(cfg, "posturas", AN.clean_pose(pose), name)


def drop_pose(cfg: str, iid: str) -> bool:
    return _drop_own(cfg, "posturas", iid)


def own_characters(cfg: str) -> list[dict]:
    return _own(cfg, "personajes", AN.clean_character)


def save_character(cfg: str, char: dict, name: str) -> dict:
    return _save_own(cfg, "personajes", dict(AN.clean_character(char), group="Los míos"), name)


def drop_character(cfg: str, iid: str) -> bool:
    return _drop_own(cfg, "personajes", iid)
