"""ACADEMY: almacén en disco (sin Qt).

- Incluido con el programa (solo lectura): `assets/academy/categorias.json` y `assets/academy/tutoriales/*.json`.
- Del usuario: `%APPDATA%\\PhootFlow\\academy\\`
    tutoriales/<id>.json   fichas propias o importadas; una con el id de una incluida la sustituye
    categorias.json        categorías añadidas (o que cambian el nombre de una incluida)
    mi_aprendizaje.json    favoritos, «para luego», vistos, progreso e historial

Escritura atómica (temporal + `os.replace`). Un JSON dañado se aparta (`.dañado-<fecha>`) y no tumba la biblioteca.
"""
from __future__ import annotations

import json
import os
import time

from academy import model as M

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "academy")
EXT = ".json"
FILE_EXT = ".pftutorial"   # una ficha suelta para compartir (es el mismo JSON)
HISTORY = 50               # entradas del historial que se guardan


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _read_json(path: str, default):
    """Lee un JSON; si está dañado lo aparta y devuelve `default`."""
    if not os.path.isfile(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        try:
            os.replace(path, path + f".dañado-{int(time.time())}")
        except OSError:
            pass
        return default


class Store:
    def __init__(self, cfg_dir: str, builtin_dir: str | None = None):
        self.root = os.path.join(cfg_dir, "academy")
        self.builtin = builtin_dir if builtin_dir is not None else ASSETS
        self._cache: dict[str, dict] | None = None

    # ---------------------------------------------------------------- rutas
    @property
    def user_tutorials_dir(self) -> str:
        return os.path.join(self.root, "tutoriales")

    def _user_path(self, tid: str) -> str:
        return os.path.join(self.user_tutorials_dir, tid + EXT)

    # ---------------------------------------------------------------- categorías
    def categories(self) -> dict[str, dict]:
        base = _read_json(os.path.join(self.builtin, "categorias.json"), {})
        mine = _read_json(os.path.join(self.root, "categorias.json"), {})
        items = {c["id"]: c for c in (base.get("categories") or []) if isinstance(c, dict) and "id" in c}
        for c in mine.get("categories") or []:
            if isinstance(c, dict) and "id" in c:
                items[c["id"]] = {**items.get(c["id"], {}), **c}
        return M.clean_categories(items.values())

    def add_category(self, cid: str, name: str, parent: str | None = None, icon: str = "") -> dict:
        cats = M.clean_categories([{"id": cid, "name": name, "parent": parent, "icon": icon, "order": 10000}])
        if cid not in cats:
            raise ValueError(f"id de categoría no válido: {cid!r}")
        if parent and parent not in self.categories():
            raise ValueError(f"categoría padre desconocida: {parent}")
        path = os.path.join(self.root, "categorias.json")
        mine = _read_json(path, {})
        items = [c for c in mine.get("categories") or [] if isinstance(c, dict) and c.get("id") != cid]
        items.append({"id": cid, "name": name, "parent": parent, "icon": icon, "order": 10000})
        _write_json(path, {"schema": M.SCHEMA, "categories": items})
        return self.categories()[cid]

    # ---------------------------------------------------------------- tutoriales
    def _load_dir(self, folder: str, origin: str | None) -> dict[str, dict]:
        out = {}
        if not os.path.isdir(folder):
            return out
        for fn in sorted(os.listdir(folder)):
            if not fn.endswith(EXT):
                continue
            d = _read_json(os.path.join(folder, fn), None)
            if not isinstance(d, dict):
                continue
            t = M.clean_tutorial({**d, "id": d.get("id") or fn[:-len(EXT)]})
            if origin:
                t["origin"] = origin
            out[t["id"]] = t
        return out

    def tutorials(self) -> list[dict]:
        """Incluidas y del usuario (estas mandan con el mismo id), por título."""
        if self._cache is None:
            d = self._load_dir(os.path.join(self.builtin, "tutoriales"), "incluida")
            d.update(self._load_dir(self.user_tutorials_dir, None))
            self._cache = d
        return sorted(self._cache.values(), key=lambda t: M.fold(t["title"]))

    def get(self, tid: str) -> dict | None:
        self.tutorials()
        return self._cache.get(tid)

    def is_builtin(self, tid: str) -> bool:
        return os.path.isfile(os.path.join(self.builtin, "tutoriales", tid + EXT))

    def is_user(self, tid: str) -> bool:
        return os.path.isfile(self._user_path(tid))

    def save(self, t: dict) -> dict:
        """Guarda una ficha del usuario. Editar una incluida guarda una copia que la sustituye (borrarla la
        devuelve). Sube la versión si cambia algo."""
        t = M.clean_tutorial(t)
        if not t["title"]:
            raise ValueError("el tutorial necesita un título")
        if t["origin"] == "incluida":
            t["origin"] = "propia"
        old = self.get(t["id"])
        if old is not None:
            t["created"] = old["created"]
            same = {k: v for k, v in old.items() if k not in ("modified", "version", "origin")} == \
                   {k: v for k, v in t.items() if k not in ("modified", "version", "origin")}
            t["version"] = old["version"] if same else old["version"] + 1
        t["modified"] = time.time()
        _write_json(self._user_path(t["id"]), t)
        self._cache = None
        return t

    def delete(self, tid: str) -> bool:
        """Borra la ficha del usuario (las incluidas no se borran: borrar su copia la restaura)."""
        if not self.is_user(tid):
            return False
        os.remove(self._user_path(tid))
        self._cache = None
        return True

    def duplicate(self, tid: str) -> dict:
        t = self.get(tid)
        if t is None:
            raise KeyError(tid)
        copy = {**t, "id": M.make_id(t["title"]), "title": t["title"] + " (copia)", "origin": "propia",
                "version": 1, "created": time.time()}
        return self.save(copy)

    def export(self, tid: str, path: str) -> str:
        t = self.get(tid)
        if t is None:
            raise KeyError(tid)
        _write_json(path, t)
        return path

    def import_file(self, path: str) -> dict:
        """Importa una ficha. Entra como «importada»; si su id ya existe, con otro id (no pisa nada)."""
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or not isinstance(d.get("title"), str) or not d["title"].strip():
            raise ValueError("no es una ficha de tutorial de PhootFlow")
        t = M.clean_tutorial(d)
        if self.get(t["id"]) is not None or any(p.startswith("id no válido") for p in M.validate(t)):
            t["id"] = M.make_id(t["title"])
        t["origin"] = "importada"
        t.pop("created", None)
        t = M.clean_tutorial(t)
        _write_json(self._user_path(t["id"]), t)
        self._cache = None
        return t

    # ---------------------------------------------------------------- mi aprendizaje
    def _ml_path(self) -> str:
        return os.path.join(self.root, "mi_aprendizaje.json")

    def learning(self) -> dict[str, dict]:
        """{id de tutorial: {favorite, later, seen, progress, last}}. Se conserva aunque la ficha falte ahora."""
        d = _read_json(self._ml_path(), {})
        items = d.get("items") if isinstance(d, dict) else None
        out = {}
        for tid, b in (items or {}).items():
            if isinstance(b, dict):
                p = b.get("progress")
                out[tid] = {"favorite": bool(b.get("favorite")), "later": bool(b.get("later")),
                            "seen": bool(b.get("seen")),
                            "progress": min(1.0, max(0.0, float(p))) if isinstance(p, (int, float)) else 0.0,
                            "last": float(b["last"]) if isinstance(b.get("last"), (int, float)) else None}
        return out

    def _update(self, tid: str, **kw) -> dict:
        items = self.learning()
        b = items.get(tid, {"favorite": False, "later": False, "seen": False, "progress": 0.0, "last": None})
        b.update(kw)
        if not any((b["favorite"], b["later"], b["seen"], b["progress"], b["last"])):
            items.pop(tid, None)
        else:
            items[tid] = b
        # el historial no crece sin fin: se olvidan las vistas más antiguas que no son favoritas ni para luego
        seen = sorted((k for k, v in items.items() if v["last"] and not (v["favorite"] or v["later"])),
                      key=lambda k: items[k]["last"], reverse=True)
        for k in seen[HISTORY:]:
            items.pop(k)
        _write_json(self._ml_path(), {"schema": M.SCHEMA, "items": items})
        return b

    def set_favorite(self, tid: str, on: bool = True) -> dict:
        return self._update(tid, favorite=bool(on))

    def set_later(self, tid: str, on: bool = True) -> dict:
        return self._update(tid, later=bool(on))

    def mark_opened(self, tid: str, progress: float | None = None) -> dict:
        """Abrir la ficha la lleva al historial; `progress` (0..1) solo sube."""
        cur = self.learning().get(tid, {})
        p = cur.get("progress", 0.0)
        if progress is not None:
            p = max(p, min(1.0, max(0.0, float(progress))))
        return self._update(tid, last=time.time(), progress=p, seen=p >= 1.0 or cur.get("seen", False))

    def _with(self, pred) -> list[dict]:
        items = self.learning()
        return [t for t in (self.get(k) for k, v in items.items() if pred(v)) if t is not None]

    def favorites(self) -> list[dict]:
        return sorted(self._with(lambda b: b["favorite"]), key=lambda t: M.fold(t["title"]))

    def later(self) -> list[dict]:
        return sorted(self._with(lambda b: b["later"]), key=lambda t: M.fold(t["title"]))

    def history(self, n: int = 20) -> list[dict]:
        items = self.learning()
        ids = sorted((k for k, v in items.items() if v["last"]), key=lambda k: items[k]["last"], reverse=True)
        return [t for t in (self.get(k) for k in ids) if t is not None][:n]

    # ---------------------------------------------------------------- comprobar
    def problems(self, t: dict) -> list[str]:
        """`model.validate` con las categorías, workspaces y acciones que hay de verdad."""
        import actions as A
        import workspaces as W
        return M.validate(t, categories=self.categories(), workspaces={w.id for w in W.all_workspaces()},
                          action_exists=lambda a: A.get(a) is not None)
