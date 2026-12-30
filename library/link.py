"""Cómo se enlazan los módulos con LIBRARY (sin Qt): dónde se abre un archivo y qué viaja al arrastrarlo.

Contrato (detalle en `docs/library_arquitectura.md`, «Cómo se enlaza un módulo»):

- **Ids**: el de un archivo es `catalog.asset_id(ruta)` = `flow_assets.asset_id` = `storage.registry.legacy_asset_id`;
  su referencia en relaciones, `asset:<id>`. Un módulo no necesita guardarlos: LIBRARY lee sus documentos
  (`library.modules`) y deduce el resto.
- **Abrir**: `open_target(cat, aid)` → `Target(kind, env, path)` (lo de siempre); `open_choices` = el menú
  «Abrir en ▾» con los demás destinos (también «en su sesión de Events» y con Windows). `kind` "env" = `Shell.open_from_flow(env, path)`;
  "session" = `Shell.open_session_file(path)` (archivo «.phootflow» o la carpeta); "system" = con su programa;
  None = no se encuentra. Las entidades con casa en un módulo o espacio: `entity_target`.
- **Arrastrar**: `drag_payload(cat, ids)` → rutas (como `text/uri-list`, que ya aceptan todos los lienzos) y
  `MIME` con la ficha de cada archivo (JSON: id, ref, path, type, name, module). Quien suelta y quiera saber qué es
  usa `read_payload(bytes)`; si no, le bastan las rutas.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

from library import catalog as C

MIME = "application/x-phootflow-library"
PAYLOAD_VERSION = 1

# raíz del tipo → módulo que lo edita
TYPE_ENV = {"photo": "studio", "image": "edits", "design": "graphics", "vector": "vector", "garment": "fashion", "model3d": "render"}
SUBTYPE_ENV = {"document.layout": "flow", "image.cutout": "edits", "model3d.scene": "render", "model3d.part": "forms", "model3d.assembly": "forms",
               "model3d.figure": "sculpt"}
DOC_EXT_ENV = {".pfvector": "vector", ".svg": "vector", ".pfflow": "flow", ".pffashion": "fashion", ".json": "graphics", ".pfscene": "render", ".pfpart": "forms", ".pfweld": "forms", ".pfasm": "forms", ".pfform": "forms",
               ".pfsculpt": "sculpt"}
ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt")


ENV_NAME = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
            "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms", "sculpt": "Sculpt"}
# además del suyo, dónde más se puede abrir cada raíz de tipo (menú «Abrir en ▾»)
ALSO_ENV = {"photo": ("studio", "edits"), "image": ("edits",)}


@dataclass
class Target:
    kind: str           # "env" | "session" | "workspace" | "system"
    env: str = ""       # entorno («studio»…) o «ws:<id>»
    path: str = ""
    label: str = ""     # para el menú: «Abrir en Studio», «En su sesión de Events»…


def open_target(cat: C.Catalog, aid: str, prefer: str = "") -> Target | None:
    """Dónde se abre un archivo de LIBRARY. `prefer` = un entorno pedido («edits» para seguir retocando una foto)."""
    a = cat.asset(aid)
    if not a or not a["path"] or not os.path.exists(a["path"]):
        return None
    path = a["path"]
    if prefer in ENVS and prefer != "events":
        return Target("env", prefer, path)
    root = cat.schema.root(a["type"])
    ext = os.path.splitext(path)[1].lower()
    env = SUBTYPE_ENV.get(a["type"]) or TYPE_ENV.get(root)
    if root in ("vector", "design", "document", "garment") and DOC_EXT_ENV.get(ext) != env:
        env = None                  # un PDF o un PNG exportado no se edita en el módulo: con su programa
    if env == "render" and ext not in (".pfscene", ".glb", ".obj"):
        env = None                  # un STL o un FBX, RENDER no los abre
    if root == "photo" and (a["meta"].get("edits") or {}).get("edited"):
        env = "edits"               # ya tiene capas de Edits: se sigue allí
    if env and env.startswith("ws:"):
        from workspaces import gate as WG
        env = getattr(WG.workspace_for_file(path), "env", env)      # de dos espacios que comparten proyecto, el suyo
    return Target("env", env, path) if env else Target("system", "", path)


def _label(t: Target) -> Target:
    if not t.label:
        t.label = {"session": "En su sesión de Events", "system": "Con su programa de Windows"}.get(
            t.kind, f"Abrir en {ENV_NAME.get(t.env, t.env)}")
    return t


def open_choices(cat: C.Catalog, aid: str) -> list[Target]:
    """Todo lo que ofrece el menú «Abrir en ▾» de un archivo; el primero es lo de `open_target` (lo de siempre).
    Una foto de una sesión de Events, también «en su sesión» (`Shell.open_session_file`); al final, con Windows."""
    first = open_target(cat, aid)
    if first is None:
        return []
    a = cat.asset(aid)
    out = [_label(first)]
    root = cat.schema.root(a["type"])
    for env in ALSO_ENV.get(root, ()):
        out.append(_label(Target("env", env, a["path"])))
    if root in ("photo", "image"):
        for r in cat.relations(a["ref"], "belongs_to", direction="out"):
            t = entity_target(cat, r["object"]) if cat.type_of(r["object"]) == "session" else None
            if t is not None and t.kind == "session":
                out.append(_label(Target("session", "events", t.path)))
                break
    out.append(_label(Target("system", "", a["path"])))
    seen, uniq = set(), []
    for t in out:
        if (t.kind, t.env) not in seen:
            seen.add((t.kind, t.env))
            uniq.append(t)
    return uniq


def entity_target(cat: C.Catalog, ref: str) -> Target | None:
    """Dónde se abre una entidad que vive en un módulo o un espacio (sesión de Events, marca, club…)."""
    e = cat.entity(ref)
    if not e:
        return None
    if e["type"] == "session" and (e.get("data") or {}).get("folder"):
        folder = e["data"]["folder"]
        try:
            import session_file as SF
            return Target("session", "events", SF.find(folder) or folder)
        except ImportError:
            return Target("session", "events", folder)
    where = e.get("editable_in") or ""
    if where.startswith("ws:"):
        return Target("workspace", where)
    if where.startswith("env:"):
        return Target("env", where[4:])
    return None


def drag_payload(cat: C.Catalog, ids) -> tuple[list[str], bytes]:
    """(rutas que existen, ficha en JSON para `MIME`) de los archivos que se arrastran."""
    rows = []
    for a in cat.assets(list(ids)):
        if a["provider"] != "local" or not a["path"] or not os.path.exists(a["path"]):
            continue
        rows.append({"id": a["id"], "ref": a["ref"], "path": a["path"], "type": a["type"], "name": a["name"],
                     "module": a["module"]})
    data = json.dumps({"v": PAYLOAD_VERSION, "assets": rows}, ensure_ascii=False).encode("utf-8")
    return [r["path"] for r in rows], data


_SCHEMA = None


def path_payload(paths, module: str = "") -> tuple[list[str], bytes]:
    """Como `drag_payload`, sin catálogo: para los módulos que arrastran sus propias fotos (rejilla de Events, tira
    de Studio). El id es el de LIBRARY para esa ruta (`asset_id`), así que quien suelta la reconoce aunque LIBRARY
    no la haya leído aún; el tipo sale de la extensión."""
    global _SCHEMA
    if _SCHEMA is None:
        from library import schema as S
        _SCHEMA = S.Schema()
    rows, seen = [], set()
    for p in paths:
        if not p or not os.path.isfile(p):
            continue
        p = os.path.abspath(p)
        aid = C.asset_id(p)
        if aid in seen:
            continue
        seen.add(aid)
        rows.append({"id": aid, "ref": "asset:" + aid, "path": p,
                     "type": _SCHEMA.type_for_ext(os.path.splitext(p)[1]), "name": os.path.basename(p),
                     "module": module})
    data = json.dumps({"v": PAYLOAD_VERSION, "assets": rows}, ensure_ascii=False).encode("utf-8")
    return [r["path"] for r in rows], data


def read_payload(data: bytes) -> list[dict]:
    """Las fichas de un arrastre de LIBRARY ([] si no lo es o está dañado)."""
    try:
        d = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, TypeError):
        return []
    rows = d.get("assets") if isinstance(d, dict) else None
    out = []
    for r in rows or []:
        if isinstance(r, dict) and isinstance(r.get("path"), str) and isinstance(r.get("id"), str):
            out.append({k: str(r.get(k) or "") for k in ("id", "ref", "path", "type", "name", "module")})
    return out
