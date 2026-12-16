"""Cómo se enlazan los módulos con LIBRARY (sin Qt): dónde se abre un archivo y qué viaja al arrastrarlo.

Contrato (detalle en `docs/library_arquitectura.md`, «Cómo se enlaza un módulo»):

- **Ids**: el de un archivo es `catalog.asset_id(ruta)` = `flow_assets.asset_id` = `storage.registry.legacy_asset_id`;
  su referencia en relaciones, `asset:<id>`. Un módulo no necesita guardarlos: LIBRARY lee sus documentos
  (`library.modules`) y deduce el resto.
- **Abrir**: `open_target(cat, aid)` → `Target(kind, env, path)`. `kind` "env" = `Shell.open_from_flow(env, path)`;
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
TYPE_ENV = {"photo": "studio", "image": "edits", "design": "graphics", "vector": "vector", "garment": "fashion"}
SUBTYPE_ENV = {"document.layout": "flow", "image.cutout": "edits"}
DOC_EXT_ENV = {".pfvector": "vector", ".svg": "vector", ".pfflow": "flow", ".pffashion": "fashion", ".json": "graphics"}
ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion")


@dataclass
class Target:
    kind: str           # "env" | "session" | "workspace" | "system"
    env: str = ""       # entorno («studio»…) o «ws:<id>»
    path: str = ""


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
    if root == "photo" and (a["meta"].get("edits") or {}).get("edited"):
        env = "edits"               # ya tiene capas de Edits: se sigue allí
    return Target("env", env, path) if env else Target("system", "", path)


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
