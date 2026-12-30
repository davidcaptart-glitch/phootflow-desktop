"""Los 7 módulos en LIBRARY (sin Qt, solo lectura): lo que hace cada uno, visto sin copiarlo ni tocarlo.

Como los adaptadores de los workspaces (`library.adapters`), cada uno devuelve con `collect()` entidades, relaciones
implícitas (se calculan al leer, no se guardan) y archivos que el catálogo indexa por referencia:

- **Events**: cada sesión es una entidad `session:<huella de la carpeta>` (la de `adapters.session_ref`), con su
  carpeta en `data["folder"]` (así sus archivos son suyos). Las fotos son las del análisis (`analisis.json`; RAW +
  JPG gemelo = una, como en Events), con lo decidido en la revisión en `meta["events"]` (conservada, revisada,
  favorita) y la fecha de captura; las de Entrega (`Entrega/Color` y `Blanco y negro`) son derivadas de su original.
  Qué sesiones: las de `biblioteca\\sesiones_events.json` (`add_session`, al añadir una carpeta que lo es) y las
  carpetas de fotos ya indexadas que tienen trabajo de Events.
- **Studio / Edits**: su trabajo por foto (`.phootflow/studio/<foto>.json`, `.phootflow/edits/<foto>.json`) en las
  carpetas de las sesiones y de las fotos indexadas: la foto recibe `meta["studio"]` (editada y su valoración de
  `ratings`) y `meta["edits"]` (editada y cuántas capas); las imágenes que Edits coloca en capas, «se usa en» la foto.
- **Graphics**: diseños de `diseños\\*.json`; **Vector**: `vectores\\*.pfvector`; **Flow**: `flow\\documentos\\*.pfflow`
  (también los que solo tienen autoguardado); **Fashion**: `fashion\\proyectos\\*.pffashion`. Cada documento es un
  archivo de su módulo; las fotos e imágenes que coloca «se usan en» él; su marca (brand_core) lo «tiene»; si
  lleva un vectorizado de AI Core (`vectorized["source"]` en un nodo, elemento o capa de Edits), «sale de» esa foto.

Nada de esto crea carpetas ni escribe en los módulos. Para no rehacer el trabajo en cada arranque, cada fuente se
recuerda por su firma (fechas y tamaños) en `biblioteca\\modulos_cache.json`: si no cambió y sus archivos siguen en el
catálogo, se reutiliza lo leído sin volver a indexar.
"""
from __future__ import annotations

import json
import os
import threading

from library import catalog as C
from library import private as PV
from library.adapters import Adapter, _ent, session_ref

SESSIONS_FILE = "sesiones_events.json"
CACHE_FILE = "modulos_cache.json"
CACHE_VERSION = 6                    # sube al cambiar lo que se deduce: lo guardado se vuelve a leer
DELIVERY = (("Entrega", "Color"), ("Entrega", "Blanco y negro"))
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".heic", ".heif", ".avif", ".svg"}
MAX_FILES = 20000                    # tope por fuente: una carpeta enorme no bloquea LIBRARY


def lib_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "biblioteca")


def _people_count(data: dict) -> int | None:
    """Cuántas personas se ven en una foto analizada por Events: lo mayor entre las caras (YuNet) y las personas
    (YOLOX). Solo detectar, nunca reconocer. None si no se sabe: el análisis no lo dice, o no detectó a nadie (el
    análisis no distingue «nadie» de «sin detector», ni ve a quien está de espaldas o lejos)."""
    faces = int(data["faces"]) if isinstance(data.get("faces"), (int, float)) else 0
    objs = data.get("objects") if isinstance(data.get("objects"), list) else []
    k = sum(1 for o in objs if isinstance(o, (list, tuple)) and o and o[0] == "persona")
    n = max(faces, k)
    return n if n > 0 else None


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _sig(*paths: str) -> list:
    """Firma de unos archivos o carpetas: fecha y tamaño de cada uno (0 si no existe)."""
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append([round(st.st_mtime, 3), st.st_size])
        except OSError:
            out.append([0, -1])
    return out


# ================================================================== sesiones de Events

def session_out(folder: str) -> str:
    """Carpeta de salida de una sesión (la de su archivo «.phootflow», si no «Editadas»), sin escribir nada."""
    try:
        import session_file as SF
        f = SF.find(folder)
        if f:
            return SF.read(f)[1]
    except (OSError, ValueError, ImportError):
        pass
    return os.path.join(folder, "Editadas")


def is_session(folder: str) -> bool:
    """¿Tiene la carpeta trabajo de Events (su archivo de sesión o un análisis guardado)?"""
    if not os.path.isdir(folder):
        return False
    try:
        import session_file as SF
        if SF.find(folder):
            return True
    except ImportError:
        pass
    return os.path.isfile(os.path.join(session_out(folder), ".phootflow", "analisis.json"))


def known_sessions(cfg_dir: str) -> list[str]:
    d = _read_json(os.path.join(lib_dir(cfg_dir), SESSIONS_FILE))
    rows = d.get("folders") if isinstance(d, dict) else None
    return [os.path.normpath(f) for f in rows or [] if isinstance(f, str) and f.strip()]


def add_session(cfg_dir: str, folder: str) -> bool:
    """Recuerda una carpeta de sesión de Events. False si no lo es o ya estaba."""
    folder = os.path.normpath(os.path.abspath(folder))
    if not is_session(folder):
        return False
    rows = known_sessions(cfg_dir)
    if any(C.norm_path(f) == C.norm_path(folder) for f in rows):
        return False
    _write_json(os.path.join(lib_dir(cfg_dir), SESSIONS_FILE), {"folders": rows + [folder]})
    return True


def remove_session(cfg_dir: str, folder: str) -> bool:
    rows = known_sessions(cfg_dir)
    keep = [f for f in rows if C.norm_path(f) != C.norm_path(folder)]
    if len(keep) == len(rows):
        return False
    _write_json(os.path.join(lib_dir(cfg_dir), SESSIONS_FILE), {"folders": keep})
    return True


def add_sessions_under(cfg_dir: str, root: str, depth: int = 3) -> list[str]:
    """Las sesiones de Events de una carpeta y sus subcarpetas (hasta `depth` niveles); devuelve las nuevas."""
    new = []
    root = os.path.abspath(root)
    base = root.count(os.sep)
    for d, subs, _files in os.walk(root):
        subs[:] = [s for s in subs if s not in C.SKIP_DIRS and not s.startswith(".")]
        if d.count(os.sep) - base >= depth:
            subs[:] = []
        if add_session(cfg_dir, d):
            new.append(d)
    return new


# ================================================================== base con caché

class ModuleAdapter(Adapter):
    """Adaptador de un módulo: recorre sus fuentes (`sources`) y lee cada una (`read`) solo si cambió."""
    module = ""
    _lock = threading.Lock()

    def __init__(self, cfg_dir: str):
        super().__init__(cfg_dir)
        self.catalog = None           # lo pone el catálogo (`Catalog.__init__`): para saber qué ya está indexado

    # --- lo que pone cada módulo
    def sources(self) -> list[tuple[str, list]]:
        """[(clave, firma)] de lo que hay que leer."""
        raise NotImplementedError

    def read(self, key: str) -> dict:
        raise NotImplementedError

    # --- común
    def _cache_path(self) -> str:
        return os.path.join(lib_dir(self.cfg), CACHE_FILE)

    def _indexed(self, ids: list[str]) -> bool:
        if not ids:
            return True
        if self.catalog is None:
            return False
        try:
            with self.catalog._lock:
                n = 0
                for i in range(0, len(ids), 500):
                    part = ids[i:i + 500]
                    n += self.catalog.db.execute(
                        f"select count(*) from asset where id in ({','.join('?' * len(part))})", part).fetchone()[0]
            return n == len(set(ids))
        except Exception:                         # noqa: BLE001  (sin catálogo usable: se vuelve a leer)
            return False

    def collect(self) -> dict:
        out = {"entities": [], "relations": [], "assets": []}
        with ModuleAdapter._lock:
            cache = _read_json(self._cache_path())
            if not isinstance(cache, dict) or cache.get("version") != CACHE_VERSION:
                cache = {"version": CACHE_VERSION, "sources": {}}
            mine = cache["sources"].setdefault(self.module, {})
            seen, changed = set(), False
            for key, sig in self.sources():
                seen.add(key)
                hit = mine.get(key)
                if hit and hit.get("sig") == sig and self._indexed(hit.get("ids", [])):
                    data = hit["data"]
                    out["entities"] += data["entities"]
                    out["relations"] += [tuple(r) for r in data["relations"]]
                    continue
                try:
                    data = self.read(key)
                except Exception:                 # noqa: BLE001  (un archivo dañado de un módulo se salta)
                    continue
                out["entities"] += data["entities"]
                out["relations"] += data["relations"]
                out["assets"] += data["assets"]
                ids = [C.asset_id(p) for p, _m in data["assets"]]
                mine[key] = {"sig": sig, "ids": ids, "data": {"entities": data["entities"],
                                                              "relations": [list(r) for r in data["relations"]]}}
                changed = True
            for k in [k for k in mine if k not in seen]:
                del mine[k]
                changed = True
            if changed:
                try:
                    _write_json(self._cache_path(), cache)
                except OSError:
                    pass
        return out

    def photo_folders(self) -> list[str]:
        """Carpetas de las sesiones conocidas y de las fotos ya indexadas (donde Studio y Edits guardan)."""
        out = {C.norm_path(f): f for f in known_sessions(self.cfg)}
        if self.catalog is not None:
            try:
                with self.catalog._lock:
                    rows = self.catalog.db.execute(
                        "select distinct path from asset where provider='local' and type like 'photo%'").fetchall()
                for (p,) in rows:
                    d = os.path.dirname(p)
                    out.setdefault(C.norm_path(d), d)
            except Exception:                     # noqa: BLE001
                pass
        hidden = PV.roots(self.cfg)
        return [d for d in out.values() if os.path.isdir(d) and not PV.inside(d, hidden)]


def _empty() -> dict:
    return {"entities": [], "relations": [], "assets": []}


# ================================================================== Events

class EventsAdapter(ModuleAdapter):
    name, module, editable_in = "events", "events", "env:events"

    def _folders(self) -> list[str]:
        rows = {C.norm_path(f): f for f in known_sessions(self.cfg)}
        for d in ModuleAdapter.photo_folders(self):
            if C.norm_path(d) not in rows and is_session(d):
                rows[C.norm_path(d)] = d
        hidden = PV.roots(self.cfg)                 # una sesión sensible no sale de su espacio
        return [f for f in rows.values() if os.path.isdir(f) and not PV.inside(f, hidden)]

    def sources(self):
        out = []
        folders = self._folders()
        if self.catalog is not None:             # ¿alguna sesión conocida ha cambiado de sitio? (library.moves)
            try:
                from library import moves as MV
                if MV.reconcile(self.catalog, self.cfg, folders)["moved"]:
                    folders = self._folders()
            except Exception:                    # noqa: BLE001 — reconocer movidas nunca para la lectura
                pass
        for f in folders:
            o = session_out(f)
            w = os.path.join(o, ".phootflow")
            dl = [os.path.join(o, *p) for p in DELIVERY]
            # la carpeta también: al archivar o recuperar los originales cambia qué fotos hay en ella
            out.append((f, _sig(os.path.join(w, "analisis.json"), os.path.join(w, "revision.json"),
                                os.path.join(w, "ajustes.json"), f, *dl)))
        return out

    def read(self, folder: str) -> dict:
        res = _empty()
        out = session_out(folder)
        work = os.path.join(out, ".phootflow")
        rows = _read_json(os.path.join(work, "analisis.json"))
        rows = rows if isinstance(rows, dict) else {}
        rev = _read_json(os.path.join(work, "revision.json"))
        rev = rev if isinstance(rev, dict) else {}
        aj = _read_json(os.path.join(work, "ajustes.json"))
        style = ""
        if isinstance(aj, dict):
            v = aj.get("values") if isinstance(aj.get("values"), dict) else aj
            style = str(v.get("style") or "") if isinstance(v, dict) else ""
        sref = session_ref(folder)
        res["entities"].append(_ent(sref, "session", os.path.basename(folder) or folder, self.name,
                                    self.editable_in, data={"folder": folder, "out": out, "style": style,
                                                            "photos": len(rows)},
                                    tags=[style] if style else []))
        stems = {}
        for name in list(rows)[:MAX_FILES]:
            p = os.path.join(folder, name)
            if not os.path.isfile(p):
                continue
            data = (rows[name] or {}).get("data") or {}
            r = rev.get(name) if isinstance(rev.get(name), dict) else {}
            ev = {"kept": bool(r.get("keep", data.get("keep", True))), "reviewed": bool(r.get("reviewed")),
                  "fav": bool(r.get("fav"))}
            meta = {"events": ev}
            if data.get("when"):
                meta["captured"] = str(data["when"])[:19]
            people = _people_count(data)
            if people is not None:                           # cuántas personas se detectan (no quién): el portal
                meta["people"] = people
            sa = data.get("scene_ai")
            if isinstance(sa, dict) and sa:                  # la escena que vio la IA (para `library.suggest`)
                try:
                    meta["scene"] = str(max(sa, key=lambda k: float(sa[k])))
                except (TypeError, ValueError):
                    pass
            res["assets"].append((p, {"module": "events", "meta": meta}))
            aref = C.asset_ref(C.asset_id(p))
            res["relations"].append((aref, "belongs_to", sref))
            # `name` = el nombre de sus archivos de salida (lleva la extensión si dos fotos se llaman igual)
            stems[str(data.get("name") or os.path.splitext(name)[0]).lower()] = aref
        for parts in DELIVERY:
            d = os.path.join(out, *parts)
            try:
                names = sorted(os.listdir(d))[:MAX_FILES]
            except OSError:
                continue
            for n in names:
                if os.path.splitext(n)[1].lower() not in IMG_EXT:
                    continue
                p = os.path.join(d, n)
                res["assets"].append((p, {"module": "events", "tags": ["entrega"],
                                          "meta": {"delivery": parts[-1]}}))
                aref = C.asset_ref(C.asset_id(p))
                res["relations"].append((aref, "belongs_to", sref))
                src = stems.get(os.path.splitext(n)[0].lower())
                if src:
                    res["relations"].append((aref, "derived_from", src))
        return res


# ================================================================== Studio y Edits

class _PhotoWorkAdapter(ModuleAdapter):
    sub = ""

    def sources(self):
        out = []
        for d in self.photo_folders():
            w = os.path.join(d, ".phootflow", self.sub)
            if os.path.isdir(w):
                try:
                    names = sorted(n for n in os.listdir(w) if n.endswith(".json"))
                except OSError:
                    continue
                out.append((d, _sig(w) + [len(names)] + _sig(*[os.path.join(w, n) for n in names[:MAX_FILES]])))
        return out

    def read(self, folder: str) -> dict:
        res = _empty()
        w = os.path.join(folder, ".phootflow", self.sub)
        for n in sorted(os.listdir(w))[:MAX_FILES]:
            if not n.endswith(".json"):
                continue
            photo = os.path.join(folder, n[:-5])
            if not os.path.isfile(photo):
                continue
            doc = _read_json(os.path.join(w, n))
            if not isinstance(doc, dict):
                continue
            self.photo(res, photo, doc)
        return res

    def photo(self, res: dict, photo: str, doc: dict) -> None:
        raise NotImplementedError


class StudioAdapter(_PhotoWorkAdapter):
    name, module, sub, editable_in = "studio", "studio", "studio", "env:studio"

    def photo(self, res, photo, doc):
        st = {k: doc[k] for k in ("rating", "flag", "label", "client") if doc.get(k) not in (None, "", 0)}
        res["assets"].append((photo, {"module": "studio", "meta": {"studio": dict(st, edited=True)}}))


class EditsAdapter(_PhotoWorkAdapter):
    name, module, sub, editable_in = "edits", "edits", "edits", "env:edits"

    def photo(self, res, photo, doc):
        n = len([x for x in doc.get("layers") or [] if isinstance(x, dict)])
        res["assets"].append((photo, {"module": "edits", "meta": {"edits": {"edited": True, "layers": n}}}))
        pref = C.asset_ref(C.asset_id(photo))
        for lay in doc.get("layers") or []:
            p = lay.get("path") if isinstance(lay, dict) else None
            if isinstance(p, str) and p and os.path.isfile(p):
                res["assets"].append((p, {"module": "edits"}))
                ref = C.asset_ref(C.asset_id(p))
                if ref != pref:
                    res["relations"].append((ref, "used_in", pref))
                    if isinstance(lay.get("vectorized"), dict):      # la foto convertida en ilustración
                        res["relations"].append((ref, "derived_from", pref))


# ================================================================== documentos de Graphics, Vector, Flow, Fashion

def _brand_ref(v) -> str:
    if isinstance(v, dict) and v.get("id"):
        return f"brand:{v['id']}"
    if isinstance(v, str) and v.strip():
        return v if v.startswith("brand:") else f"brand:{v}"
    return ""


class _DocsAdapter(ModuleAdapter):
    folder: tuple = ()
    ext = ""
    doc_type = ""

    def root(self) -> str:
        return os.path.join(self.cfg, *self.folder)

    def files(self) -> list[str]:
        d = self.root()
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return []
        return [os.path.join(d, n) for n in names if n.endswith(self.ext)][:MAX_FILES]

    def sources(self):
        return [(p, _sig(p)) for p in self.files()]

    def load(self, path: str):
        return _read_json(path)

    def read(self, path: str) -> dict:
        res = _empty()
        doc = self.load(path)
        if not isinstance(doc, dict):
            return res
        meta = self.meta(doc)
        res["assets"].append((path, {"type": self.doc_type, "module": self.module, "meta": meta,
                                     "name": str(doc.get("name") or doc.get("title") or "")[:120]}))
        dref = C.asset_ref(C.asset_id(path))
        for p in dict.fromkeys(self.used(doc)):
            if isinstance(p, str) and p and os.path.isabs(p) and os.path.isfile(p):
                res["assets"].append((p, {}))
                ref = C.asset_ref(C.asset_id(p))
                if ref != dref:
                    res["relations"].append((ref, "used_in", dref))
        for p in dict.fromkeys(self.derived(doc)):           # vectorizado de una foto: «sale de» ella
            if isinstance(p, str) and p and os.path.isabs(p) and os.path.isfile(p):
                res["assets"].append((p, {}))
                ref = C.asset_ref(C.asset_id(p))
                if ref != dref:
                    res["relations"].append((dref, "derived_from", ref))
        b = _brand_ref(doc.get("brand"))
        if b:
            res["relations"].append((dref, "belongs_to", b))
        return res

    def meta(self, doc: dict) -> dict:
        return {}

    def used(self, doc: dict) -> list[str]:
        return []

    def derived(self, doc: dict) -> list[str]:
        """Fotos de las que sale el documento (vectorizados: `vectorized["source"]` de AI Core)."""
        return [_vsource(e) for e in _elements(doc)]


def _vsource(n) -> str:
    v = n.get("vectorized") if isinstance(n, dict) else None
    return v.get("source") or "" if isinstance(v, dict) else ""


def _elements(doc: dict):
    for pg in (doc.get("pages") or []) + (doc.get("masters") or []):
        if isinstance(pg, dict):
            yield from _walk_els(pg.get("elements") or [])
    yield from _walk_els(doc.get("elements") or [])


def _walk_els(els):
    for e in els:
        if isinstance(e, dict):
            yield e
            yield from _walk_els(e.get("children") or [])


class GraphicsAdapter(_DocsAdapter):
    name, module, editable_in = "graphics", "graphics", "env:graphics"
    folder, ext, doc_type = ("diseños",), ".json", "design"

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and "elements" in d and "w" in d else None

    def meta(self, doc):
        return {"width": doc.get("w"), "height": doc.get("h"), "pages": len(doc.get("pages") or []) or 1}

    def used(self, doc):
        return [e.get("path") for e in _elements(doc)]


class VectorAdapter(_DocsAdapter):
    name, module, editable_in = "vector", "vector", "env:vector"
    folder, ext, doc_type = ("vectores",), ".pfvector", "vector"

    def used(self, doc):
        out = []

        def walk(n):
            if isinstance(n, dict):
                if n.get("type") == "image" and isinstance(n.get("href"), str):
                    out.append(n["href"])
                for c in n.get("children") or []:
                    walk(c)
        walk(doc.get("root") or {})
        return out

    def derived(self, doc):
        out = []

        def walk(n):
            if isinstance(n, dict):
                out.append(_vsource(n))
                for c in n.get("children") or []:
                    walk(c)
        walk(doc.get("root") or {})
        return out


class FlowAdapter(_DocsAdapter):
    name, module, editable_in = "flow", "flow", "env:flow"
    folder, ext, doc_type = ("flow", "documentos"), ".pfflow", "document.layout"

    def files(self):
        d = self.root()
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return []
        out = []
        for n in names:
            if n.endswith(self.ext):
                out.append(os.path.join(d, n))
            elif n.endswith(self.ext + ".autosave") and not os.path.exists(os.path.join(d, n[:-9])):
                out.append(os.path.join(d, n))
        return out[:MAX_FILES]

    def meta(self, doc):
        return {"pages": len(doc.get("pages") or [])}

    def used(self, doc):
        recs = doc.get("assets") if isinstance(doc.get("assets"), dict) else {}
        return [r.get("path") for r in recs.values() if isinstance(r, dict)] + [e.get("path") for e in _elements(doc)]


class FashionAdapter(_DocsAdapter):
    name, module, editable_in = "fashion", "fashion", "env:fashion"
    folder, ext, doc_type = ("fashion", "proyectos"), ".pffashion", "garment"

    def meta(self, doc):
        g = [x for x in doc.get("garments") or [] if isinstance(x, dict)]
        return {"garment_type": ", ".join(dict.fromkeys(str(x.get("garment") or "") for x in g if x.get("garment"))),
                "size": ", ".join(dict.fromkeys(str(x.get("size") or "") for x in g if x.get("size")))}

    @staticmethod
    def layers(doc):
        for g in doc.get("garments") or []:
            if not isinstance(g, dict):
                continue
            for pc in (g.get("pieces") or {}).values() if isinstance(g.get("pieces"), dict) else []:
                for L in (pc.get("layers") or []) if isinstance(pc, dict) else []:
                    if isinstance(L, dict):
                        yield L
            for L in g.get("layers") or []:
                if isinstance(L, dict):
                    yield L

    @staticmethod
    def _ok(p) -> bool:
        return isinstance(p, str) and bool(p) and os.path.isabs(p) and os.path.isfile(p)

    def used(self, doc):
        """Lo colocado en las prendas (R3): el original (un diseño de Graphics, una imagen, un SVG) «se usa en» el
        proyecto; si el original ya no está, la copia de `fashion/recursos`, que es lo que la prenda pinta."""
        return [L["orig"] if self._ok(L.get("orig")) else L.get("src") for L in self.layers(doc)]

    def read(self, path: str) -> dict:
        res = super().read(path)
        doc = self.load(path)
        if not isinstance(doc, dict):
            return res
        for L in self.layers(doc):                 # la copia de los recursos sale del original (no se usa aparte)
            src, orig = L.get("src"), L.get("orig")
            if self._ok(src) and self._ok(orig):
                sref, oref = C.asset_ref(C.asset_id(src)), C.asset_ref(C.asset_id(orig))
                if sref != oref:
                    res["assets"].append((src, {"module": self.module, "name": os.path.basename(orig)}))
                    res["relations"].append((sref, "derived_from", oref))
        return res


class RenderAdapter(_DocsAdapter):
    """Las escenas 3D (`render3d.scene_doc`), cada una en su carpeta. Los modelos importados, las prendas y los vehículos
    que llevan «se usan en» la escena, también los copiados: la escena salió de ellos."""
    name, module, editable_in = "render", "render", "env:render"
    folder, ext, doc_type = ("render", "proyectos"), ".pfscene", "model3d.scene"

    def files(self):
        d = self.root()
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return []
        return [p for p in (os.path.join(d, n, "proyecto" + self.ext) for n in names[:MAX_FILES]) if os.path.isfile(p)]

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("nodes"), list) else None

    def meta(self, doc):
        return {"objects": sum(1 for n in doc["nodes"] if isinstance(n, dict) and n.get("mesh")), "shots": len(doc.get("shots") or [])}

    def used(self, doc):
        m = doc.get("models")
        out = [x["source"].get("path") for x in (m.values() if isinstance(m, dict) else ())
               if isinstance(x, dict) and isinstance(x.get("source"), dict)]
        return out + [doc["env"].get("source")] if isinstance(doc.get("env"), dict) else out      # y la foto 360°


class FormsAdapter(RenderAdapter):
    """Las piezas de FORMS (`forms.store`), cada una en su carpeta. Los STEP, IGES y dibujos de los que salen «se usan en» ella."""
    name, module, editable_in = "forms", "forms", "env:forms"
    folder, ext, doc_type = ("forms", "proyectos"), ".pfpart", "model3d.part"
    exts, types = (".pfpart", ".pfweld", ".pfform"), {"weld": "model3d.weld"}      # la primera que haya; el tipo lo dice el documento

    def files(self):
        d = self.root()
        try:
            names = sorted(os.listdir(d))[:MAX_FILES]
        except OSError:
            return []
        got = (next((p for e in self.exts or (self.ext,) if os.path.isfile(p := os.path.join(d, n, "proyecto" + e))), "") for n in names)
        return [p for p in got if p]

    def read(self, path):
        res = super().read(path)
        d = self.load(path) if self.types and res["assets"] else None
        if d and d.get("kind") in self.types:
            res["assets"][0][1]["type"] = self.types[d["kind"]]
        return res

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("parts"), list) else None

    @staticmethod
    def _parts(doc):
        return [p for p in doc["parts"] if isinstance(p, dict)]

    def meta(self, doc):
        return {"operations": sum(len(p.get("features") or ()) for p in self._parts(doc))}

    def used(self, doc):
        return [s.get("path") for p in self._parts(doc) for s in p.get("sources") or () if isinstance(s, dict)]


class SculptAdapter(FormsAdapter):
    """Las figuras de SCULPT (`sculpt.store`), cada una en su carpeta. El dibujo del que sale «se usa en» ella."""
    name, module, editable_in = "sculpt", "sculpt", "env:sculpt"
    folder, ext, doc_type = ("sculpt", "proyectos"), ".pfsculpt", "model3d.figure"
    exts, types = (), {}

    def meta(self, doc):
        return {"parts": len(self._parts(doc))}

    def used(self, doc):
        s = doc.get("source")
        return [s.get("path")] if isinstance(s, dict) else []


class VideoAdapter(RenderAdapter):
    """Los montajes de VIDEO (`video.store`), cada uno en su carpeta: solo con su interruptor (`video_shell.turn`). Las fotos, los vídeos y la
    música que están puestos «se usan en» él; lo que se trajo y ya se quitó del montaje, no."""
    name, module, editable_in = "video", "video", "env:video"
    folder, ext, doc_type = ("video", "proyectos"), ".pfvideo", "video.project"

    @staticmethod
    def _clips(doc):
        return [c for t in doc["tracks"] if isinstance(t, dict) for c in t.get("clips") or () if isinstance(c, dict)]

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("tracks"), list) else None

    def meta(self, doc):
        return {"clips": sum(1 for c in self._clips(doc) if c.get("media")), "format": str(doc.get("format") or "")}

    def used(self, doc):
        rows = doc["media"] if isinstance(doc.get("media"), dict) else {}
        got = (rows.get(c["media"]) for c in self._clips(doc) if isinstance(c.get("media"), str))
        return [m.get("orig") if m.get("kind") == "motion" or m.get("song") else m.get("path") for m in got if isinstance(m, dict)]      # de una animación, la de MOTION; de una canción, la de MUSIC


class PodcastAdapter(VideoAdapter):
    """Las charlas de PODCAST (`podcast.store`): solo con su interruptor (`podcast.turn`). Las cámaras y los micrófonos «se usan en» ellas."""
    name, module, editable_in = "podcast", "podcast", "env:podcast"
    folder, ext, doc_type = ("podcast", "proyectos"), ".pfpodcast", "podcast.project"

    @staticmethod
    def _clips(doc):
        p = doc.get("podcast") if isinstance(doc.get("podcast"), dict) else {}
        return [s for k in ("cams", "mics") for s in p.get(k) or () if isinstance(s, dict)]

    def meta(self, doc):
        p = doc.get("podcast") if isinstance(doc.get("podcast"), dict) else {}
        return {"cams": len(p.get("cams") or ()), "mics": len(p.get("mics") or ())}


class MusicAdapter(RenderAdapter):
    """Las canciones de MUSIC (`music.store`): solo con su interruptor (`music.turn`). Los archivos de sonido que están puestos «se usan en» ellas."""
    name, module, editable_in = "music", "music", "env:music"
    folder, ext, doc_type = ("music", "proyectos"), ".pfmusic", "audio.song"

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("tracks"), list) else None

    def meta(self, doc):
        import music.model as MM
        d = MM.normalize(doc)
        return {"bpm": d["bpm"], "tracks": len(d["tracks"]), "duration": round(MM.at(d, MM.length(d)) / MM.RATE, 2), "key": d["key"]}

    def used(self, doc):
        rows = doc["media"] if isinstance(doc.get("media"), dict) else {}
        got = (rows.get(p.get("media")) for t in doc["tracks"] if isinstance(t, dict) for p in t.get("parts") or () if isinstance(p, dict))
        return [m.get("path") for m in got if isinstance(m, dict)]


class MotionAdapter(RenderAdapter):
    """Las animaciones de MOTION (`motion.store`): solo con el interruptor de VIDEO. Las fotos, los dibujos de VECTOR y los diseños de GRAPHICS que
    enseñan «se usan en» ellas."""
    name, module, editable_in = "motion", "motion", "env:motion"
    folder, ext, doc_type = ("motion", "proyectos"), ".pfmotion", "motion.project"

    @staticmethod
    def _layers(doc):
        return [c for c in doc["layers"] if isinstance(c, dict)]

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("layers"), list) else None

    def meta(self, doc):
        return {"layers": len(self._layers(doc)), "size": f"{doc.get('w')} × {doc.get('h')}"}

    def used(self, doc):
        out = []
        for c in self._layers(doc):
            body, link = c.get("content"), c.get("link")
            if isinstance(link, dict) and isinstance(link.get("orig"), str):
                out.append(link["orig"])
            if isinstance(body, dict) and body.get("type") == "image" and isinstance(body.get("path"), str):
                out.append(body["path"])
        return out


class CinematicsAdapter(RenderAdapter):
    """Los proyectos de CINEMATICS y ENGINEERING (`cinematics.store`): solo con su interruptor. Lo que se ha traído de otros módulos «se usa en» ellos."""
    name, module, editable_in = "cinematics", "cinematics", "ws:cinematics"
    folder, ext, doc_type = ("cinematics", "proyectos"), ".pfcinema", "model3d.film"

    def load(self, path):
        d = _read_json(path)
        return d if isinstance(d, dict) and isinstance(d.get("scene"), dict) and isinstance(d["scene"].get("nodes"), list) else None

    def meta(self, doc):
        return {"shots": len(doc.get("shots") or []), "size": f"{doc.get('w')} × {doc.get('h')}"}

    def used(self, doc):
        return super().used(doc["scene"])


class AssemblyAdapter(FormsAdapter):
    """Los ensamblajes de FORMS (`forms.assembly`, en `forms/ensamblajes`). Las piezas de FORMS, STEP e IGES que
    enlaza «se usan en» él (lo que guarda copiado junto al ensamblaje no cuenta aparte)."""
    name, module, editable_in = "forms_assembly", "forms", "env:forms"
    folder, ext, doc_type = ("forms", "ensamblajes", "proyectos"), ".pfasm", "model3d.assembly"
    exts, types = (".pfasm", ".pfform"), {}

    def load(self, path):
        d = super().load(path)
        return d if d is not None and d.get("kind") == "assembly" else None

    def meta(self, doc):
        return {"parts": len(self._parts(doc)), "copies": len([c for c in doc.get("copies") or () if isinstance(c, dict)])}

    def used(self, doc):
        out = []
        for p in self._parts(doc):
            ln = p.get("link") if isinstance(p.get("link"), dict) else {}
            if ln.get("kind") == "form" and isinstance(ln.get("id"), str):
                from forms import store as FST
                out.append(FST.STORE.path_of(self.cfg, ln["id"]))
            elif ln.get("kind") in ("step", "iges"):
                out.append(ln.get("path"))
        return out


MODULE_ADAPTERS = (EventsAdapter, StudioAdapter, EditsAdapter, GraphicsAdapter, VectorAdapter, FlowAdapter,
                   FashionAdapter, RenderAdapter, FormsAdapter, SculptAdapter, AssemblyAdapter)
