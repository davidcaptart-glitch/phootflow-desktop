"""Tipos de activo, tipos de entidad y predicados de relación de PHOOTFLOW LIBRARY, como datos (sin Qt).

Los incluidos están en `assets/library/` (tipos_activo.json, tipos_entidad.json, relaciones.json). Los del usuario,
en `%APPDATA%\\PhootFlow\\biblioteca\\{tipos_activo,tipos_entidad,relaciones}\\*.json` (un archivo con un objeto o
con la lista `types`/`predicates`): **mandan por id** y las claves que no se conocen se conservan. Así un workspace
nuevo añade sus tipos sin tocar LIBRARY.

- Tipo de activo: {id, label, parent ("" = raíz; un subtipo es «<padre>.<algo>»), ext, meta [{key, label, type,
  choices}], meta_from (hereda el esquema de otro), sensitive, icon}. `meta_schema` une el del padre y el propio.
- Tipo de entidad: {id, label, fields, sections [{id, label, entity_types, asset_types, predicates, status}],
  sensitive, icon}. «*» = cualquiera.
- Predicado: {id, label, inverse, contains, subject [tipos o «asset»], object}. `contains` = el sujeto agrupa al
  objeto (las búsquedas «todo lo de X» bajan por ellos).
"""
from __future__ import annotations

import copy
import json
import os

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "library")
FILES = {"asset": ("tipos_activo.json", "types"), "entity": ("tipos_entidad.json", "types"),
         "predicate": ("relaciones.json", "predicates")}
USER_DIRS = {"asset": "tipos_activo", "entity": "tipos_entidad", "predicate": "relaciones"}
META_TYPES = ("str", "int", "number", "bool", "date", "choice", "list", "dict")
ASSET = "asset"          # sujeto/objeto de un predicado que es un archivo
ANY = "*"
FALLBACK = "file"


def user_dir(cfg_dir: str, kind: str) -> str:
    return os.path.join(cfg_dir, "biblioteca", USER_DIRS[kind])


def _read(path: str, key: str) -> list[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(d, dict) and isinstance(d.get(key), list):
        d = d[key]
    elif isinstance(d, dict):
        d = [d]
    return [x for x in d if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"].strip()]


def _clean_field(f) -> dict | None:
    if not isinstance(f, dict) or not isinstance(f.get("key"), str) or not f["key"]:
        return None
    out = dict(f)
    out["label"] = str(f.get("label") or f["key"])
    out["type"] = f.get("type") if f.get("type") in META_TYPES else "str"
    if out["type"] == "choice":
        out["choices"] = [str(c) for c in f.get("choices") or []]
    return out


def _list(v) -> list[str]:
    return [str(x) for x in v] if isinstance(v, list) else []


class Schema:
    """Los tres catálogos juntos. `Schema(cfg_dir)` lee también los del usuario; `Schema()` solo los incluidos."""

    def __init__(self, cfg_dir: str | None = None):
        self.cfg_dir = cfg_dir
        self.assets: dict[str, dict] = {}
        self.entities: dict[str, dict] = {}
        self.predicates: dict[str, dict] = {}
        self.origin: dict[tuple[str, str], str] = {}        # (kind, id) → "builtin" | "user"
        self.reload()

    # ---------------------------------------------------------- carga
    def reload(self) -> None:
        tables = {"asset": {}, "entity": {}, "predicate": {}}
        for kind, (fname, key) in FILES.items():
            for x in _read(os.path.join(ASSETS, fname), key):
                tables[kind][x["id"]] = x
                self.origin[(kind, x["id"])] = "builtin"
            if self.cfg_dir:
                d = user_dir(self.cfg_dir, kind)
                for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                    if n.lower().endswith(".json"):
                        for x in _read(os.path.join(d, n), key):
                            tables[kind][x["id"]] = x
                            self.origin[(kind, x["id"])] = "user"
        self.assets = {k: self._asset(v) for k, v in tables["asset"].items()}
        self.entities = {k: self._entity(v) for k, v in tables["entity"].items()}
        self.predicates = {k: self._predicate(v) for k, v in tables["predicate"].items()}
        if FALLBACK not in self.assets:
            self.assets[FALLBACK] = self._asset({"id": FALLBACK, "label": "Otro archivo"})
        self._by_ext = {}
        # la extensión la reclama el subtipo más concreto (más profundo); a igual profundidad, el primero
        for t in sorted(self.assets.values(), key=lambda t: -self.depth(t["id"])):
            for e in t["ext"]:
                self._by_ext.setdefault(e, t["id"])

    @staticmethod
    def _asset(x: dict) -> dict:
        t = copy.deepcopy(x)
        t["label"] = str(x.get("label") or x["id"])
        t["parent"] = str(x.get("parent") or "")
        t["ext"] = [e.lower() if e.startswith(".") else "." + e.lower() for e in _list(x.get("ext"))]
        t["meta"] = [f for f in (_clean_field(f) for f in x.get("meta") or []) if f]
        t["sensitive"] = bool(x.get("sensitive", False))
        return t

    @staticmethod
    def _entity(x: dict) -> dict:
        t = copy.deepcopy(x)
        t["label"] = str(x.get("label") or x["id"])
        t["fields"] = [f for f in (_clean_field(f) for f in x.get("fields") or []) if f]
        secs = []
        for s in x.get("sections") or []:
            if isinstance(s, dict) and s.get("id"):
                s = dict(s, label=str(s.get("label") or s["id"]), entity_types=_list(s.get("entity_types")),
                         asset_types=_list(s.get("asset_types")), predicates=_list(s.get("predicates")),
                         status=_list(s.get("status")))
                secs.append(s)
        t["sections"] = secs
        t["sensitive"] = bool(x.get("sensitive", False))
        return t

    @staticmethod
    def _predicate(x: dict) -> dict:
        t = copy.deepcopy(x)
        t["label"] = str(x.get("label") or x["id"])
        t["inverse"] = str(x.get("inverse") or t["label"])
        t["contains"] = bool(x.get("contains", False))
        t["subject"] = _list(x.get("subject")) or [ANY]
        t["object"] = _list(x.get("object")) or [ANY]
        return t

    # ---------------------------------------------------------- activos
    def depth(self, tid: str) -> int:
        n, seen = 0, set()
        while tid in self.assets and self.assets[tid]["parent"] and tid not in seen:
            seen.add(tid)
            tid = self.assets[tid]["parent"]
            n += 1
        return n

    def ancestors(self, tid: str) -> list[str]:
        """[tid, padre, abuelo…] (sin ciclos)."""
        out = []
        while tid and tid not in out:
            out.append(tid)
            tid = self.assets.get(tid, {}).get("parent", "")
        return out

    def root(self, tid: str) -> str:
        return self.ancestors(tid)[-1] if tid else FALLBACK

    def is_a(self, tid: str, other: str) -> bool:
        """`photo.raw` es una `photo`; «*» lo es todo."""
        return other == ANY or other in self.ancestors(tid)

    def subtypes(self, tid: str) -> list[str]:
        return [k for k, t in self.assets.items() if t["parent"] == tid]

    def type_for_ext(self, ext: str) -> str:
        ext = ext.lower() if ext.startswith(".") else "." + ext.lower()
        return self._by_ext.get(ext, FALLBACK)

    def meta_schema(self, tid: str) -> list[dict]:
        """Campos del tipo: los del padre (y de su `meta_from`) primero, sin repetir claves."""
        out, keys = [], set()
        chain = []
        for t in reversed(self.ancestors(tid)):
            src = self.assets.get(t, {})
            if src.get("meta_from") in self.assets:
                chain.append(self.assets[src["meta_from"]])
            chain.append(src)
        for src in chain:
            for f in src.get("meta") or []:
                if f["key"] not in keys:
                    keys.add(f["key"])
                    out.append(f)
        return out

    def is_sensitive_asset(self, tid: str) -> bool:
        return any(self.assets.get(t, {}).get("sensitive") for t in self.ancestors(tid))

    def asset_label(self, tid: str) -> str:
        return self.assets.get(tid, {}).get("label", tid)

    # ---------------------------------------------------------- entidades y predicados
    def entity_label(self, tid: str) -> str:
        return self.entities.get(tid, {}).get("label", tid)

    def allowed(self, predicate: str, subject_type: str, object_type: str) -> bool:
        """¿Se puede decir «sujeto <predicado> objeto»? subject/object_type = tipo de entidad o «asset»."""
        p = self.predicates.get(predicate)
        if not p:
            return False

        def ok(t, allowed):
            if ANY in allowed:
                return True
            return t in allowed
        return ok(subject_type, p["subject"]) and ok(object_type, p["object"])

    def containing(self) -> set[str]:
        return {k for k, p in self.predicates.items() if p["contains"]}

    def problems(self) -> list[str]:
        """Incoherencias de los catálogos (padres que no existen, ciclos, campos de tipo desconocido…)."""
        out = []
        for k, t in self.assets.items():
            if t["parent"] and t["parent"] not in self.assets:
                out.append(f"El tipo de activo «{k}» tiene un padre que no existe: «{t['parent']}».")
            anc = self.ancestors(k)
            if self.assets.get(anc[-1], {}).get("parent") in anc:
                out.append(f"El tipo de activo «{k}» está en un ciclo.")
            if t.get("meta_from") and t["meta_from"] not in self.assets:
                out.append(f"«{k}» toma los campos de «{t['meta_from']}», que no existe.")
        for k, t in self.entities.items():
            for s in t["sections"]:
                for e in s["entity_types"]:
                    if e != ANY and e not in self.entities:
                        out.append(f"La sección «{s['id']}» de «{k}» nombra la entidad «{e}», que no existe.")
                for a in s["asset_types"]:
                    if a != ANY and a not in self.assets:
                        out.append(f"La sección «{s['id']}» de «{k}» nombra el activo «{a}», que no existe.")
                for p in s["predicates"]:
                    if p not in self.predicates:
                        out.append(f"La sección «{s['id']}» de «{k}» nombra la relación «{p}», que no existe.")
        known = set(self.entities) | {ASSET, ANY}
        for k, p in self.predicates.items():
            for t in p["subject"] + p["object"]:
                if t not in known:
                    out.append(f"La relación «{k}» nombra el tipo «{t}», que no existe.")
        return out

    # ---------------------------------------------------------- del usuario
    def save_user(self, kind: str, item: dict) -> str:
        """Guarda un tipo o predicado del usuario (manda sobre el incluido del mismo id)."""
        if not self.cfg_dir:
            raise ValueError("Sin carpeta de configuración.")
        if not isinstance(item.get("id"), str) or not item["id"].strip():
            raise ValueError("Falta el id.")
        d = user_dir(self.cfg_dir, kind)
        os.makedirs(d, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in item["id"])
        path = os.path.join(d, safe + ".json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(item, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        self.reload()
        return path


def clean_meta(schema: Schema, tid: str, meta) -> dict:
    """Sanea los metadatos con el esquema del tipo; las claves que no conoce se conservan tal cual."""
    meta = dict(meta) if isinstance(meta, dict) else {}
    for f in schema.meta_schema(tid):
        k = f["key"]
        if k not in meta or meta[k] is None:
            continue
        v, t = meta[k], f["type"]
        try:
            if t == "int":
                meta[k] = int(v)
            elif t == "number":
                meta[k] = float(v)
            elif t == "bool":
                meta[k] = bool(v)
            elif t == "choice":
                meta[k] = str(v) if str(v) in f.get("choices", []) else None
            elif t == "list":
                meta[k] = list(v) if isinstance(v, (list, tuple)) else [v]
            elif t == "dict":
                meta[k] = dict(v) if isinstance(v, dict) else None
            else:
                meta[k] = str(v)
        except (TypeError, ValueError):
            meta[k] = None
        if meta[k] is None:
            del meta[k]
    return meta
