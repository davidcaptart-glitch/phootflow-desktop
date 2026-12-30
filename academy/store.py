"""ACADEMY: almacén en disco (sin Qt).

- Incluido con el programa (solo lectura): `assets/academy/categorias.json` y `assets/academy/tutoriales/*.json`.
- Del usuario: `%APPDATA%\\PhootFlow\\academy\\`
    tutoriales/<id>.json   fichas propias o importadas; una con el id de una incluida la sustituye
    categorias.json        categorías añadidas (o que cambian el nombre de una incluida)
    mi_aprendizaje.json    favoritos, «para luego», vistos, progreso e historial
    recetas/<id>/receta.json   recetas propias o importadas (una con el id de una incluida la sustituye)
    recetas/<id>/v<n>.json     versiones anteriores (las últimas `VERSIONS`)
    ejecuciones/<fecha>_<id>.jsonl   registro de cada vez que se sigue una receta (las últimas `RUNS`)
- Recetas incluidas: `assets/academy/recetas/<id>.json`.

Escritura atómica (temporal + `os.replace`). Un JSON dañado se aparta (`.dañado-<fecha>`) y no tumba la biblioteca.
"""
from __future__ import annotations

import json
import os
import trash
import re
import time

import shutil

from academy import model as M
from academy import recipe as R

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "academy")
EXT = ".json"
FILE_EXT = ".pftutorial"   # una ficha suelta para compartir (es el mismo JSON)
HISTORY = 50               # entradas del historial que se guardan
RECIPE_EXT = ".pfrecipe"   # una receta suelta para compartir
VERSIONS = 20              # versiones anteriores de cada receta que se guardan
MAX_IMPORT = 2 * 1024 * 1024
RUNS = 100                 # registros de ejecución que se guardan
_RID = re.compile(r"^[a-z0-9][a-z0-9\-]{0,80}$")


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
        self._rcache: dict[str, dict] | None = None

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
        import video_shell
        rows = [t for t in self._cache.values() if not {*t["envs"], *("ws:" + w for w in t["workspaces"])} & set(video_shell.asleep())]      # de un módulo apagado, su guía tampoco se ve
        return sorted(rows, key=lambda t: M.fold(t["title"]))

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
        trash.remove(self._user_path(tid))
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
        p = M.validate(t, categories=self.categories(), workspaces={w.id for w in W.all_workspaces()},
                       action_exists=lambda a: A.get(a) is not None)
        known = {r["id"] for r in self.recipes()}
        return p + [f"receta desconocida: {r}" for r in t.get("recipes", []) if r not in known]

    # ---------------------------------------------------------------- recetas
    @property
    def user_recipes_dir(self) -> str:
        return os.path.join(self.root, "recetas")

    def _recipe_dir(self, rid: str) -> str:
        if not isinstance(rid, str) or not _RID.fullmatch(rid):      # el id es el nombre de la carpeta
            raise ValueError(f"id de receta no válido: {rid!r}")
        return os.path.join(self.user_recipes_dir, rid)

    def _recipe_path(self, rid: str) -> str:
        return os.path.join(self._recipe_dir(rid), "receta" + EXT)

    def recipes(self) -> list[dict]:
        """Incluidas y del usuario (estas mandan con el mismo id), por nombre."""
        if self._rcache is None:
            d = {}
            folder = os.path.join(self.builtin, "recetas")
            if os.path.isdir(folder):
                for fn in sorted(os.listdir(folder)):
                    if fn.endswith(EXT):
                        x = _read_json(os.path.join(folder, fn), None)
                        if isinstance(x, dict):
                            r = R.clean_recipe({**x, "id": x.get("id") or fn[:-len(EXT)]})
                            r["origin"], r["reviewed"] = "incluida", True
                            d[r["id"]] = r
            if os.path.isdir(self.user_recipes_dir):
                for rid in sorted(os.listdir(self.user_recipes_dir)):
                    if not _RID.fullmatch(rid):
                        continue
                    x = _read_json(self._recipe_path(rid), None)
                    if isinstance(x, dict):
                        r = R.clean_recipe({**x, "id": rid})
                        d[r["id"]] = r
            self._rcache = d
        return sorted(self._rcache.values(), key=lambda r: M.fold(r["name"]))

    def get_recipe(self, rid: str) -> dict | None:
        self.recipes()
        return self._rcache.get(rid)

    def is_builtin_recipe(self, rid: str) -> bool:
        return os.path.isfile(os.path.join(self.builtin, "recetas", rid + EXT))

    def is_user_recipe(self, rid: str) -> bool:
        return isinstance(rid, str) and bool(_RID.fullmatch(rid)) and os.path.isfile(self._recipe_path(rid))

    def save_recipe(self, r: dict) -> dict:
        """Guarda una receta del usuario. Si cambia algo, la anterior pasa a `v<n>.json` y sube la versión.
        Editar una incluida guarda una copia propia que la sustituye (borrarla la devuelve)."""
        r = R.clean_recipe(r)
        if not r["name"]:
            raise ValueError("la receta necesita un nombre")
        if any(x.startswith("id no válido") for x in R.validate(r, lookup=lambda a: None)):
            raise ValueError(f"id de receta no válido: {r['id']!r}")
        if r["origin"] == "incluida":
            r["origin"], r["reviewed"] = "propia", True
        old = self.get_recipe(r["id"])
        if old is not None:
            r["created"] = old["created"]
            skip = ("modified", "version", "origin", "reviewed")
            same = {k: v for k, v in old.items() if k not in skip} == {k: v for k, v in r.items() if k not in skip}
            r["version"] = old["version"] if same else old["version"] + 1
            if not same and self.is_user_recipe(r["id"]):
                _write_json(os.path.join(self._recipe_dir(r["id"]), f"v{old['version']}{EXT}"), old)
                self._prune_versions(r["id"])
        r["modified"] = time.time()
        _write_json(self._recipe_path(r["id"]), r)
        self._rcache = None
        return r

    def _prune_versions(self, rid: str) -> None:
        for n in self.recipe_versions(rid)[:-VERSIONS]:
            try:
                os.remove(os.path.join(self._recipe_dir(rid), f"v{n}{EXT}"))
            except OSError:
                pass

    def recipe_versions(self, rid: str) -> list[int]:
        """Números de las versiones anteriores guardadas, de la más antigua a la más reciente."""
        folder = self._recipe_dir(rid) if _RID.fullmatch(rid or "") else ""
        if not folder or not os.path.isdir(folder):
            return []
        out = []
        for fn in os.listdir(folder):
            m = re.match(r"^v(\d+)\.json$", fn)
            if m:
                out.append(int(m.group(1)))
        return sorted(out)

    def recipe_version(self, rid: str, n: int) -> dict | None:
        x = _read_json(os.path.join(self._recipe_dir(rid), f"v{int(n)}{EXT}"), None)
        return R.clean_recipe({**x, "id": rid}) if isinstance(x, dict) else None

    def restore_recipe_version(self, rid: str, n: int) -> dict:
        """Vuelve a una versión anterior como versión nueva (la actual queda guardada)."""
        old = self.recipe_version(rid, n)
        cur = self.get_recipe(rid)
        if old is None or cur is None:
            raise KeyError(f"{rid} v{n}")
        return self.save_recipe({**old, "origin": cur["origin"], "reviewed": cur["reviewed"]})

    def set_reviewed(self, rid: str, on: bool = True) -> dict:
        """El usuario la ha revisado: sus pasos automáticos ya pueden hacerse solos."""
        r = self.get_recipe(rid)
        if r is None:
            raise KeyError(rid)
        return self.save_recipe({**r, "reviewed": bool(on)})

    def delete_recipe(self, rid: str) -> bool:
        """Borra la receta del usuario con sus versiones (las incluidas no: borrar su copia la restaura)."""
        if not self.is_user_recipe(rid):
            return False
        try:
            trash.remove(self._recipe_dir(rid), missing_ok=True)   # a la Papelera, nunca borrado directo
        except OSError:
            pass
        self._rcache = None
        return True

    def duplicate_recipe(self, rid: str) -> dict:
        """Copia con otro id y sin versiones. Una sin revisar sigue sin revisar: copiarla no la hace de fiar."""
        r = self.get_recipe(rid)
        if r is None:
            raise KeyError(rid)
        ok = R.trusted(r)
        copy = {**r, "id": M.make_id(r["name"]), "name": r["name"] + " (copia)",
                "origin": "propia" if ok else r["origin"], "reviewed": ok, "version": 1, "created": time.time()}
        return self.save_recipe(copy)

    def export_recipe(self, rid: str, path: str) -> str:
        r = self.get_recipe(rid)
        if r is None:
            raise KeyError(rid)
        _write_json(path, {k: v for k, v in r.items() if k != "reviewed"})
        return path

    def import_recipe(self, path: str) -> dict:
        """Importa una receta. Entra «importada» y **sin revisar** (sus pasos automáticos piden confirmación);
        con un id que ya existe, con otro (no pisa nada). Solo datos: un paso nunca es código."""
        if os.path.getsize(path) > MAX_IMPORT:
            raise ValueError("el archivo es demasiado grande para ser una receta")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or not isinstance(d.get("name"), str) or not d["name"].strip() \
                or not isinstance(d.get("steps"), list):
            raise ValueError("no es una receta de PhootFlow")
        r = R.clean_recipe(d)
        bad_id = any(x.startswith("id no válido") for x in R.validate(r, lookup=lambda a: None))
        if bad_id or self.get_recipe(r["id"]) is not None:
            r["id"] = M.make_id(r["name"])
        r.update(origin="importada", reviewed=False, version=1)
        r.pop("created", None)
        r = R.clean_recipe(r)
        _write_json(self._recipe_path(r["id"]), r)
        self._rcache = None
        return r

    def recipes_for(self, tid: str) -> list[dict]:
        """Recetas de un tutorial: las que lo nombran y las que el tutorial nombra."""
        t = self.get(tid)
        ids = set(t["recipes"]) if t else set()
        return [r for r in self.recipes() if r["id"] in ids or tid in r["tutorials"]]

    def recipe_problems(self, r: dict) -> list[str]:
        """`recipe.validate` con las acciones, workspaces y tutoriales que hay de verdad."""
        import workspaces as W
        return R.validate(r, workspaces={w.id for w in W.all_workspaces()},
                          tutorials={t["id"] for t in self.tutorials()})

    # ---------------------------------------------------------------- registro de ejecuciones
    @property
    def runs_dir(self) -> str:
        return os.path.join(self.root, "ejecuciones")

    def run_logger(self, rid: str):
        """Función `log(entry)` que añade líneas JSON a un archivo nuevo de esta ejecución. Solo guarda lo que
        el ejecutor le da (ids, tipos, hechos); se conservan los `RUNS` registros más recientes."""
        if not _RID.fullmatch(rid or ""):
            raise ValueError(f"id de receta no válido: {rid!r}")
        os.makedirs(self.runs_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(self.runs_dir, f"{stamp}_{rid}.jsonl")
        n = 1
        while os.path.exists(path):
            n += 1
            path = os.path.join(self.runs_dir, f"{stamp}-{n}_{rid}.jsonl")
        old = sorted(f for f in os.listdir(self.runs_dir) if f.endswith(".jsonl"))
        for f in old[:max(0, len(old) - RUNS + 1)]:
            try:
                os.remove(os.path.join(self.runs_dir, f))
            except OSError:
                pass

        def log(entry: dict):
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log.path = path
        return log

    def runs(self, rid: str | None = None) -> list[list[dict]]:
        """Registros guardados (de una receta, si se da), del más reciente al más antiguo."""
        if not os.path.isdir(self.runs_dir):
            return []
        out = []
        for f in sorted(os.listdir(self.runs_dir), reverse=True):
            if not f.endswith(".jsonl") or (rid and not f.endswith(f"_{rid}.jsonl")):
                continue
            rows = []
            try:
                with open(os.path.join(self.runs_dir, f), encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            pass
            except OSError:
                continue
            out.append(rows)
        return out
