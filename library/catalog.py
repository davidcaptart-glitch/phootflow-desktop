"""Catálogo central de PHOOTFLOW LIBRARY (sin Qt): activos, entidades y relaciones.

    %APPDATA%\\PhootFlow\\biblioteca\\catalogo.db     (SQLite WAL, como el registro de almacenamiento)

Fuente de verdad común y una sola (docs/library_arquitectura.md):

- **Activos** = archivos por referencia (nunca se copian ni se mueven). Id = el de `flow_assets.asset_id` (SHA-1 de
  la ruta, `storage.registry.legacy_asset_id`): un documento de Flow, la biblioteca de Flow y el registro de
  almacenamiento nombran el mismo archivo con el mismo id. Cada activo tiene tipo y subtipo del catálogo de tipos
  (`schema.Schema`, ampliable), metadatos según su tipo, procedencia (`origin`: módulo, workspace, de dónde se
  importó, quién y cuándo), permisos (`perms`), estado y etiquetas. Las clasificaciones dejan rastro (`trail`).
- **Entidades** = clientes, marcas, clubes, deportistas, productos… Una entidad no es una carpeta. Las que ya tienen
  casa en un workspace (marcas de BRAND STUDIO, clubes de SPORTS, productos de PRODUCT) **no se copian**: las
  exponen los adaptadores (`library.adapters`) con su referencia (`brand:<id>`, `sports:<club>/team:<id>`…) y se
  editan allí. Las que no tienen casa (cliente, empresa, persona, campaña, proveedor…) son propias: `lib:<id>`.
- **Relaciones** tipadas «sujeto predicado objeto» entre entidades y activos (`asset:<id>`), con estado
  suggested → confirmed/rejected (como las asignaciones de SPORTS): nada inferido se confirma solo, lo rechazado no
  vuelve y lo confirmado no lo toca una sugerencia. Las que ya están en los workspaces (un equipo tiene
  deportistas, una foto confirmada de un deportista) son **implícitas**: se leen del adaptador, no se duplican.

Un activo se relaciona con varias entidades a la vez sin duplicarse. Una entidad con `data["folder"]` (una sesión
de fotos, un proyecto con carpeta) contiene los activos de esa carpeta sin guardar una relación por archivo.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import unicodedata
import uuid

from library import schema as S
from textos import claro

SCHEMA_VERSION = 1
STATES = {"suggested": "Sugerida", "confirmed": "Confirmada", "rejected": "Rechazada"}
SOURCES = {"manual": "A mano", "workspace": "De su espacio", "rule": "Regla", "name": "Por el nombre",
           "ai": "IA", "metadata": "Datos del archivo", "import": "Importación", "export": "Al exportar",
           "folder": "Por la carpeta", "date": "Por la fecha", "scene": "Por la escena"}
BATCH = 400                           # activos por transacción al leer los módulos (cede el catálogo entre lotes)
STATUSES = {"active": "Activo", "draft": "Borrador", "approved": "Aprobado", "delivered": "Entregado",
            "archived": "Archivado"}
VISIBILITY = {"private": "Solo yo", "team": "Equipo", "client": "Cliente", "public": "Público"}
LOCAL = ("local", "local")
NATIVE = "lib"
ASSET = "asset"
MAX_DEPTH = 8
SKIP_DIRS = {".phootflow", ".git", "__pycache__"}

_DDL = """
create table if not exists meta (k text primary key, v text not null);
create table if not exists asset (
    id text primary key, type text not null, name text not null default '', description text not null default '',
    path text not null default '', npath text not null default '', provider text not null default 'local',
    account text not null default 'local', module text not null default 'file', workspace text not null default '',
    created real not null default 0, modified real not null default 0, mtime real not null default 0,
    size integer not null default -1, owner text not null default '', org text not null default '',
    status text not null default 'active', meta text not null default '{}', perms text not null default '{}',
    origin text not null default '{}', tags text not null default '[]', file_ref text not null default '',
    type_locked integer not null default 0, added real not null, search text not null default '');
create index if not exists asset_type on asset (type);
create index if not exists asset_npath on asset (npath);
create table if not exists entity (
    id text primary key, type text not null, name text not null, description text not null default '',
    image text not null default '', data text not null default '{}', tags text not null default '[]',
    owner text not null default '', perms text not null default '{}', created real not null,
    modified real not null, archived integer not null default 0, search text not null default '');
create index if not exists entity_type on entity (type);
create table if not exists relation (
    id text primary key, subject text not null, predicate text not null, object text not null,
    state text not null, source text not null, score real not null default 1, by text not null default '',
    created real not null, decided real, note text not null default '', unique (subject, predicate, object));
create index if not exists rel_subject on relation (subject);
create index if not exists rel_object on relation (object);
create table if not exists trail (
    n integer primary key autoincrement, target text not null, field text not null, old text, new text,
    source text not null, score real, by text not null default '', at real not null);
create index if not exists trail_target on trail (target);
create table if not exists history (
    n integer primary key autoincrement, ref text not null, action text not null, detail text not null default '',
    by text not null default '', at real not null);
create index if not exists history_ref on history (ref);
"""


def _privacy_changed() -> None:
    """Algo pudo pasar a «no»: quien vigila los enlaces abiertos (`collab.exposure`) mira. Nunca lanza."""
    try:
        from collab import exposure
        exposure.changed()
    except Exception:  # noqa: BLE001
        pass


class CatalogError(ValueError):
    pass


def norm(s: str) -> str:
    """Minúsculas y sin tildes (para buscar)."""
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def norm_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def asset_id(path: str, provider: tuple[str, str] = LOCAL) -> str:
    """El id de `flow_assets.asset_id` para el disco; para otro proveedor, la misma fórmula sobre su dirección."""
    key = norm_path(path) if provider == LOCAL else f"{provider[0]}://{provider[1]}/{path}"
    return "a" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def asset_ref(aid: str) -> str:
    return f"{ASSET}:{aid}"


def is_client_selected(asset: dict) -> bool:
    """La foto la eligió el cliente y el dueño lo confirmó (`ratings.client`, en `meta["studio"]`)."""
    meta = asset.get("meta") if isinstance(asset.get("meta"), dict) else {}
    return bool((meta.get("studio") or {}).get("client"))


def is_asset_ref(ref: str) -> bool:
    return ref.startswith(ASSET + ":")


def aid_of(ref: str) -> str:
    return ref[len(ASSET) + 1:] if is_asset_ref(ref) else ref


def default_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "biblioteca", "catalogo.db")


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def _l(s: str, default):
    try:
        v = json.loads(s) if s else default
        return v if isinstance(v, type(default)) else default
    except ValueError:
        return default


def _is_design_json(path: str) -> bool:
    try:
        if os.path.getsize(path) > 50 << 20:
            return False
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return isinstance(d, dict) and "elements" in d and "w" in d and "h" in d
    except (OSError, ValueError):
        return False


FLOW_KINDS = {"photo": "photo", "image": "image", "vector": "vector", "design": "design", "video": "video",
              "font": "font"}


class Catalog:
    def __init__(self, db_path: str, schema: S.Schema | None = None, adapters=None):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.path = db_path
        self.schema = schema or S.Schema()
        self.adapters = list(adapters or [])
        for ad in self.adapters:
            if hasattr(ad, "catalog"):
                ad.catalog = self             # los de los módulos miran qué ya está indexado (`library.modules`)
        self._lock = threading.RLock()
        self._memo: dict | None = None        # `memo()`: lo calculado mientras se pinta una pantalla
        self._depth = 0                       # transacciones anidadas: solo la de fuera abre y cierra
        self.db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("pragma foreign_keys=on")
        self.db.executescript(_DDL)
        row = self.db.execute("select v from meta where k='schema'").fetchone()
        if row and int(row[0]) > SCHEMA_VERSION:
            raise CatalogError("Este catálogo es de una versión más nueva de PhootFlow.")
        self.db.execute("insert or ignore into meta values ('schema', ?)", (str(SCHEMA_VERSION),))
        self._implicit: dict | None = None
        self._implicit_lock = threading.Lock()

    @classmethod
    def for_cfg(cls, cfg_dir: str, with_adapters: bool = True) -> "Catalog":
        adapters = []
        if with_adapters:
            from library import adapters as A
            adapters = A.default_adapters(cfg_dir)
        return cls(default_path(cfg_dir), S.Schema(cfg_dir), adapters)

    @classmethod
    def for_sharing(cls, cfg_dir: str, own: str = "") -> "Catalog":
        """El catálogo con lo que saben los espacios de quién sale (sin leer los 7 módulos): el único con que se decide
        qué puede salir al compartir. `own` = el espacio que comparte, que aplica sus propias reglas de quién sale (por
        correo, «por revisar»…): su adaptador de privacidad no se lee. Lo que no se ha podido leer, en `read_errors()`."""
        from library import adapters as A
        return cls(default_path(cfg_dir), S.Schema(cfg_dir), A.sharing_adapters(cfg_dir, own))

    def read_errors(self) -> list[str]:
        """Lo que los módulos y espacios no han podido leer en la última lectura."""
        return list(self._implicit_data()["errors"])

    def close(self) -> None:
        with self._lock:
            self.db.close()

    def _tx(self):
        cat = self

        class _T:
            def __enter__(self):
                cat._lock.acquire()
                if cat._memo is not None:         # cualquier escritura invalida lo recordado
                    cat._memo.clear()
                cat._depth += 1
                if cat._depth == 1:
                    try:
                        cat.db.execute("begin immediate")
                    except BaseException:
                        cat._depth -= 1
                        cat._lock.release()
                        raise
                return cat.db

            def __exit__(self, et, ev, tb):
                try:
                    cat._depth -= 1
                    if cat._depth == 0:
                        cat.db.execute("rollback" if et else "commit")
                finally:
                    cat._lock.release()
        return _T()

    def _q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, args).fetchall()

    def reader(self) -> sqlite3.Connection:
        """Una conexión propia, solo para leer, para buscar desde un hilo (`find(db=…)`): con WAL no espera a quien
        escribe ni le hace esperar. Quien la pide la cierra; `interrupt()` la corta desde otro hilo."""
        db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("pragma query_only=1")
        return db

    # ================================================================== activos
    def classify(self, path: str, flow_kind: str | None = None) -> tuple[str, str]:
        """(tipo, cómo): por la extensión del catálogo de tipos; un .json de Graphics es un diseño; si la biblioteca
        de Flow ya sabe el tipo, se respeta."""
        ext = os.path.splitext(path)[1].lower()
        if ext == ".json" and _is_design_json(path):
            return "design", "content"
        t = self.schema.type_for_ext(ext)
        if t == S.FALLBACK and flow_kind in FLOW_KINDS:
            return FLOW_KINDS[flow_kind], "flow"
        return t, "ext"

    def _row(self, r) -> dict:
        d = dict(r)
        for k, default in (("meta", {}), ("perms", {}), ("origin", {}), ("tags", [])):
            d[k] = _l(d[k], default)
        d["type_locked"] = bool(d["type_locked"])
        d["ref"] = asset_ref(d["id"])
        d["root_type"] = self.schema.root(d["type"])
        return d

    def _search_text(self, name: str, path: str, description: str, tags: list, tid: str, meta=None) -> str:
        from library import content as CT        # lo que sale en la foto, cámara y objetivo (`library.content`)
        return norm(" ".join([name, path, description, " ".join(tags), self.schema.asset_label(tid),
                              self.schema.asset_label(self.schema.root(tid)), *CT.search_words(meta)]))

    def add_asset(self, path: str, type: str | None = None, module: str = "file", workspace: str = "",
                  name: str = "", meta: dict | None = None, provider: tuple[str, str] = LOCAL, owner: str = "",
                  org: str = "", status: str = "active", perms: dict | None = None, origin: dict | None = None,
                  tags=(), source: str = "import", by: str = "", flow_kind: str | None = None,
                  file_ref: str = "", fetch: bool = True) -> dict | None:
        """Añade o actualiza un activo (misma ruta = mismo id). Nunca toca el archivo. Lo que el usuario cambió (tipo
        fijado a mano, etiquetas, metadatos, estado, permisos) se conserva al volver a indexar."""
        if provider == LOCAL:
            path = os.path.abspath(path)
        aid = asset_id(path, provider)
        how = "given"
        if not type:
            type, how = self.classify(path, flow_kind)
        if type not in self.schema.assets:
            type = S.FALLBACK
        try:
            st = os.stat(path) if provider == LOCAL else None
        except OSError:
            st = None
        mtime, size = (round(st.st_mtime, 3), int(st.st_size)) if st else (0.0, -1)
        now = time.time()
        with self._tx() as db:
            old = db.execute("select * from asset where id=?", (aid,)).fetchone()
            if old:
                o = self._row(old)
                if o["type_locked"] or (how != "given" and self.schema.is_a(o["type"], type)):
                    type = o["type"]          # el subtipo puesto (a mano o por un workspace) no lo baja un reindexado
                m = dict(o["meta"], **(meta or {}))
                m = S.clean_meta(self.schema, type, m)
                tg = list(dict.fromkeys(o["tags"] + [str(t) for t in tags]))
                orig = o["origin"] or (origin or {})
                nm = o["name"] if o["name"] and not name else (name or os.path.basename(path))
                np = norm_path(path) if provider == LOCAL else ""
                same = (type == o["type"] and nm == o["name"] and path == o["path"] and np == o["npath"]
                        and mtime == o["mtime"] and size == o["size"] and m == o["meta"] and tg == o["tags"]
                        and orig == o["origin"] and (o["module"] != "file" or module == "file")
                        and (o["workspace"] or not workspace) and (not file_ref or file_ref == o["file_ref"]))
                if same:                      # nada que cambiar (volver a leer 10 000 fotos sin escribir)
                    return self._row(old) if fetch else None
                db.execute("""update asset set type=?, name=?, path=?, npath=?, mtime=?, size=?, meta=?, tags=?,
                              module=case when module='file' then ? else module end,
                              workspace=case when workspace='' then ? else workspace end, origin=?,
                              file_ref=case when ?<>'' then ? else file_ref end, search=? where id=?""",
                           (type, nm, path, norm_path(path) if provider == LOCAL else "", mtime, size, _j(m), _j(tg),
                            module, workspace, _j(orig), file_ref, file_ref,
                            self._search_text(nm, path, o["description"], tg, type, m), aid))
                if type != o["type"]:
                    self._trail(db, aid, "type", o["type"], type, source, None, by)
            else:
                m = S.clean_meta(self.schema, type, meta or {})
                tg = list(dict.fromkeys(str(t) for t in tags))
                nm = name or os.path.basename(path)
                created = float(m.get("captured_ts") or mtime or now)
                orig = dict(origin or {}, module=module, workspace=workspace, by=by, at=now, how=how)
                db.execute("""insert into asset (id, type, name, path, npath, provider, account, module, workspace,
                              created, modified, mtime, size, owner, org, status, meta, perms, origin, tags, file_ref,
                              added, search) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (aid, type, nm, path, norm_path(path) if provider == LOCAL else "", provider[0],
                            provider[1], module, workspace, created, mtime or now, mtime, size, owner, org,
                            status if status in STATUSES else "active", _j(m),
                            _j(dict({"visibility": "private"}, **(perms or {}))), _j(orig), _j(tg), file_ref, now,
                            self._search_text(nm, path, "", tg, type, m)))
                self._trail(db, aid, "type", None, type, source, None, by)
        return self.asset(aid) if fetch else None

    def asset(self, aid: str) -> dict | None:
        r = self._q("select * from asset where id=?", (aid_of(aid),))
        return self._row(r[0]) if r else None

    def assets(self, ids) -> list[dict]:
        ids = [aid_of(i) for i in ids]
        out = []
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            out += [self._row(r) for r in self._q(
                f"select * from asset where id in ({','.join('?' * len(chunk))})", chunk)]
        order = {a: n for n, a in enumerate(ids)}
        return sorted(out, key=lambda a: order.get(a["id"], 0))

    def briefs(self, ids, meta: dict | None = None) -> list[dict]:
        """Lo justo para pintar muchos activos (id, ref, name, path, type, module, meta), sin el orden de `ids`:
        para listas de miles (una sesión de 10 000 fotos) sin decodificar permisos, procedencia ni etiquetas.
        `meta` = {clave: ruta JSON («$.events.kept»)}: solo esos valores, sacados por SQLite (sin decodificar)."""
        ids = [aid_of(i) for i in ids]
        keys = list((meta or {}).items())
        cols = "".join(f", json_extract(meta, ?) as m{n}" for n in range(len(keys))) if keys else ", meta"
        out = []
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            for r in self._q(f"select id, name, path, type, module{cols} from asset where id in "
                             f"({','.join('?' * len(chunk))})", [p for _k, p in keys] + chunk):
                m = {k: r[f"m{n}"] for n, (k, _p) in enumerate(keys)} if keys else _l(r["meta"], {})
                out.append({"id": r["id"], "ref": asset_ref(r["id"]), "name": r["name"], "path": r["path"],
                            "type": r["type"], "module": r["module"], "meta": m})
        return out

    def count_assets(self) -> int:
        return self._q("select count(*) from asset")[0][0]

    def by_path(self, path: str) -> dict | None:
        return self.asset(asset_id(path))

    def with_size(self, size: int) -> list[dict]:
        """(id, path) de los activos locales que pesan exactamente `size` bytes: los únicos que pueden ser una copia
        idéntica de un archivo (`collab.transport.module_share.copy_block` compara luego su contenido)."""
        if size is None or size < 0:
            return []
        return [{"id": r["id"], "path": r["path"]}
                for r in self._q("select id, path from asset where size=? and provider=?", (int(size), LOCAL[0]))]

    def index_folder(self, folder: str, module: str = "file", workspace: str = "", recursive: bool = True,
                     by: str = "") -> int:
        """Indexa los archivos de una carpeta (por referencia). Salta `.phootflow`, ocultas y los XMP gemelos."""
        n = 0
        for dp, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")] if recursive else []
            for nm in sorted(names):
                if nm.startswith(".") or nm.lower().endswith((".tmp", ".part")):
                    continue
                p = os.path.join(dp, nm)
                stem = os.path.splitext(nm)[0]
                if nm.lower().endswith(".xmp") and any(
                        os.path.splitext(o)[0] == stem and o != nm for o in names):
                    continue
                self.add_asset(p, module=module, workspace=workspace, source="import", by=by)
                n += 1
        return n

    def sync_flow_library(self, library_json: str) -> int:
        """Lee la biblioteca de Flow (solo lee): sus recursos entran en el catálogo con el mismo id, módulo,
        etiquetas y tipo. Las colecciones siguen siendo de Flow."""
        try:
            with open(library_json, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return 0
        n = 0
        for rec in (d.get("assets") or {}).values() if isinstance(d, dict) else []:
            if not isinstance(rec, dict) or not rec.get("path"):
                continue
            a = self.add_asset(rec["path"], module=str(rec.get("module") or "file"), name=str(rec.get("name") or ""),
                               tags=[t for t in rec.get("tags") or [] if isinstance(t, str)],
                               flow_kind=rec.get("kind"), source="import",
                               origin={"from": "flow_library"})
            n += 1 if a else 0
        return n

    def _trail(self, db, target: str, field: str, old, new, source: str, score, by: str) -> None:
        db.execute("insert into trail (target, field, old, new, source, score, by, at) values (?,?,?,?,?,?,?,?)",
                   (target, field, None if old is None else _j(old), None if new is None else _j(new), source, score,
                    by, time.time()))

    def trails(self, ids, changed_only: bool = True) -> dict[str, list[dict]]:
        """El rastro de muchos activos de una vez ({id: [...]}), sin una consulta por archivo. `changed_only` = solo
        lo que tenía un valor antes (los cambios, no las primeras clasificaciones)."""
        ids = [aid_of(i) for i in ids]
        out: dict[str, list[dict]] = {}
        extra = " and old is not null" if changed_only else ""
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            for r in self._q(f"select * from trail where target in ({','.join('?' * len(chunk))}){extra} order by n",
                             chunk):
                d = dict(r)
                d["old"] = _l(d["old"], None) if d["old"] else None
                d["new"] = json.loads(d["new"]) if d["new"] else None
                out.setdefault(d["target"], []).append(d)
        return out

    def light(self, ids) -> list[dict]:
        """Lo mínimo de muchos activos (id, name, type, status, module, workspace, added, mtime), sin decodificar
        nada: para contar y agrupar miles (las áreas de una entidad, su actividad)."""
        ids = [aid_of(i) for i in ids]
        out = []
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            out += [dict(r) for r in self._q(
                "select id, name, type, status, module, workspace, added, mtime from asset where id in "
                f"({','.join('?' * len(chunk))})", chunk)]
        for r in out:
            r["ref"] = asset_ref(r["id"])
        return out

    def trail(self, target: str) -> list[dict]:
        """Rastro de clasificaciones de un activo o una relación: qué cambió, de qué a qué, quién o qué lo hizo."""
        out = []
        for r in self._q("select * from trail where target=? order by n", (aid_of(target),)):
            d = dict(r)
            d["old"] = _l(d["old"], None) if d["old"] else None
            d["new"] = json.loads(d["new"]) if d["new"] else None
            out.append(d)
        return out

    def set_type(self, aid: str, tid: str, source: str = "manual", by: str = "", score: float | None = None) -> dict:
        """Cambia el tipo/subtipo. A mano queda fijado (un reindexado no lo cambia); por IA o regla, no."""
        aid = aid_of(aid)
        if tid not in self.schema.assets:
            raise CatalogError(f"No existe el tipo de activo «{tid}».")
        a = self.asset(aid)
        if not a:
            raise CatalogError("Ese archivo no está en el catálogo.")
        if a["type_locked"] and source != "manual":
            return a
        with self._tx() as db:
            db.execute("update asset set type=?, type_locked=?, meta=?, search=? where id=?",
                       (tid, 1 if source == "manual" else 0, _j(S.clean_meta(self.schema, tid, a["meta"])),
                        self._search_text(a["name"], a["path"], a["description"], a["tags"], tid), aid))
            self._trail(db, aid, "type", a["type"], tid, source, score, by)
        return self.asset(aid)

    def update_asset(self, aid: str, by: str = "", source: str = "manual", **fields) -> dict:
        """name, description, owner, org, status, perms (se combina), meta (se combina; None borra una clave),
        tags (lista), add_tag, remove_tag. `touch=False` no cambia la fecha de modificación (lo que lee LIBRARY
        por su cuenta, como el EXIF y las etiquetas de `library.content`)."""
        aid = aid_of(aid)
        a = self.asset(aid)
        if not a:
            raise CatalogError("Ese archivo no está en el catálogo.")
        sets: dict = {}
        for k in ("name", "description", "owner", "org"):
            if k in fields:
                sets[k] = str(fields[k] or "")
        if "status" in fields:
            if fields["status"] not in STATUSES:
                raise CatalogError(f"Estado desconocido: «{fields['status']}».")
            sets["status"] = fields["status"]
        if "perms" in fields:
            p = dict(a["perms"], **(fields["perms"] or {}))
            if p.get("visibility") not in VISIBILITY:
                p["visibility"] = "private"
            sets["perms"] = _j(p)
        if "meta" in fields:
            m = dict(a["meta"])
            for k, v in (fields["meta"] or {}).items():
                if v is None:
                    m.pop(k, None)
                else:
                    m[k] = v
            sets["meta"] = _j(S.clean_meta(self.schema, a["type"], m))
        tags = list(a["tags"])
        if "tags" in fields:
            tags = list(dict.fromkeys(str(t) for t in fields["tags"] or []))
        if fields.get("add_tag") and fields["add_tag"] not in tags:
            tags.append(str(fields["add_tag"]))
        if fields.get("remove_tag") in tags:
            tags.remove(fields["remove_tag"])
        sets["tags"] = _j(tags)
        sets["search"] = self._search_text(sets.get("name", a["name"]), a["path"],
                                           sets.get("description", a["description"]), tags, a["type"],
                                           _l(sets["meta"], {}) if "meta" in sets else a["meta"])
        if fields.get("touch", True):
            sets["modified"] = time.time()
        with self._tx() as db:
            db.execute(f"update asset set {', '.join(k + '=?' for k in sets)} where id=?", (*sets.values(), aid))
            for k in ("status", "perms", "owner", "org"):
                if k in fields:
                    self._trail(db, aid, k, a[k], fields[k], source, None, by)
        if "perms" in fields:
            _privacy_changed()
        return self.asset(aid)

    def remove_asset(self, aid: str, by: str = "") -> None:
        """Quita la ficha y sus relaciones guardadas. El archivo no se toca nunca."""
        aid = aid_of(aid)
        ref = asset_ref(aid)
        with self._tx() as db:
            db.execute("delete from asset where id=?", (aid,))
            db.execute("delete from relation where subject=? or object=?", (ref, ref))
            db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                       (ref, "remove", "", by, time.time()))

    def link_status(self, aid: str) -> str:
        """«ok», «modified» o «missing» (como `flow_assets.link_status`)."""
        a = self.asset(aid)
        if not a:
            return "missing"
        if a["provider"] != LOCAL[0]:
            return "ok"
        try:
            st = os.stat(a["path"])
        except OSError:
            return "missing"
        return "ok" if abs(round(st.st_mtime, 3) - a["mtime"]) < 0.01 and st.st_size == a["size"] else "modified"

    def duplicates(self) -> list[list[str]]:
        """Grupos de activos con el mismo contenido (tamaño + SHA-256 de los extremos). Solo lo dice: el usuario
        decide (dos copias pueden ser intencionadas: original y entrega)."""
        groups: dict = {}
        hidden = self._private_ids()
        for r in self._q("select id, path, size from asset where size>0 and provider='local' and size in "
                         "(select size from asset where size>0 group by size having count(*)>1)"):
            if r["id"] in hidden:
                continue
            try:
                h = hashlib.sha256()
                with open(r["path"], "rb") as f:
                    h.update(f.read(65536))
                    if r["size"] > 131072:
                        f.seek(-65536, 2)
                        h.update(f.read(65536))
                groups.setdefault((r["size"], h.hexdigest()), []).append(r["id"])
            except OSError:
                continue
        return [sorted(g) for g in groups.values() if len(g) > 1]

    # ================================================================== entidades
    def _entity_row(self, r) -> dict:
        d = dict(r)
        d["data"] = _l(d["data"], {})
        d["tags"] = _l(d["tags"], [])
        d["perms"] = _l(d["perms"], {})
        d["archived"] = bool(d["archived"])
        d["ref"] = f"{NATIVE}:{d['id']}"
        d["source"] = "library"
        d["editable_in"] = ""
        d["sensitive"] = bool(self.schema.entities.get(d["type"], {}).get("sensitive"))
        d.pop("search", None)
        return d

    def create_entity(self, type: str, name: str, description: str = "", data: dict | None = None, tags=(),
                      image: str = "", owner: str = "", perms: dict | None = None, by: str = "") -> dict:
        if type not in self.schema.entities:
            raise CatalogError(f"No existe el tipo de entidad «{type}».")
        name = str(name or "").strip()
        if not name:
            raise CatalogError("La entidad necesita un nombre.")
        eid = "e" + uuid.uuid4().hex[:12]
        now = time.time()
        tags = list(dict.fromkeys(str(t) for t in tags))
        with self._tx() as db:
            db.execute("""insert into entity (id, type, name, description, image, data, tags, owner, perms, created,
                          modified, search) values (?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (eid, type, name, str(description or ""), aid_of(image) if image else "", _j(data or {}),
                        _j(tags), owner, _j(dict({"visibility": "private"}, **(perms or {}))), now, now,
                        norm(" ".join([name, description or "", " ".join(tags)]))))
            db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                       (f"{NATIVE}:{eid}", "create", name, by, now))
        return self.entity(f"{NATIVE}:{eid}")

    def update_entity(self, ref: str, by: str = "", **fields) -> dict:
        """Solo las entidades propias de LIBRARY; las de un workspace se editan en él (`editable_in`)."""
        e = self.entity(ref)
        if not e:
            raise CatalogError("No existe esa entidad.")
        if e["source"] != "library":
            raise CatalogError(f"«{e['name']}» se edita en {e.get('editable_in') or e['source']}.")
        sets: dict = {}
        for k in ("name", "description", "owner"):
            if k in fields:
                sets[k] = str(fields[k] or "")
        if "name" in sets and not sets["name"].strip():
            raise CatalogError("La entidad necesita un nombre.")
        if "image" in fields:
            sets["image"] = aid_of(fields["image"]) if fields["image"] else ""
        if "data" in fields:
            d = dict(e["data"])
            for k, v in (fields["data"] or {}).items():
                if v is None:
                    d.pop(k, None)
                else:
                    d[k] = v
            sets["data"] = _j(d)
        if "tags" in fields:
            sets["tags"] = _j(list(dict.fromkeys(str(t) for t in fields["tags"] or [])))
        if "perms" in fields:
            sets["perms"] = _j(dict(e["perms"], **(fields["perms"] or {})))
        if "archived" in fields:
            sets["archived"] = 1 if fields["archived"] else 0
        sets["modified"] = time.time()
        sets["search"] = norm(" ".join([sets.get("name", e["name"]), sets.get("description", e["description"]),
                                        " ".join(_l(sets.get("tags", ""), e["tags"]))]))
        with self._tx() as db:
            db.execute(f"update entity set {', '.join(k + '=?' for k in sets)} where id=?",
                       (*sets.values(), ref.split(":", 1)[1]))
            changed = ", ".join(k for k in fields if k not in ("by",))
            db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                       (ref, "update", changed, by, time.time()))
        if "data" in fields or "sensitive" in fields:
            _privacy_changed()                        # el consentimiento de una persona
        return self.entity(ref)

    def delete_entity(self, ref: str, by: str = "") -> None:
        """Borra una entidad propia y sus relaciones guardadas (los activos no se tocan). El historial queda."""
        e = self.entity(ref)
        if not e or e["source"] != "library":
            raise CatalogError("Solo se borran aquí las entidades propias de LIBRARY.")
        with self._tx() as db:
            db.execute("delete from entity where id=?", (ref.split(":", 1)[1],))
            db.execute("delete from relation where subject=? or object=?", (ref, ref))
            db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                       (ref, "delete", e["name"], by, time.time()))

    def entity(self, ref: str) -> dict | None:
        if is_asset_ref(ref):
            return None
        if ref.startswith(NATIVE + ":"):
            r = self._q("select * from entity where id=?", (ref.split(":", 1)[1],))
            return self._entity_row(r[0]) if r else None
        return self._implicit_data()["entities"].get(ref)

    def entities(self, type: str | None = None, text: str = "", include_archived: bool = False) -> list[dict]:
        """Entidades propias y de los workspaces, por tipo y texto (sin tildes)."""
        words = norm(text).split()
        out = [self._entity_row(r) for r in self._q(
            "select * from entity" + (" where type=?" if type else ""), (type,) if type else ())]
        out = [e for e in out if include_archived or not e["archived"]]
        out += [e for e in self._implicit_data()["entities"].values() if not type or e["type"] == type]
        if words:
            out = [e for e in out if all(w in norm(" ".join([e["name"], e.get("description", ""),
                                                              " ".join(e.get("tags", []))])) for w in words)]
        return sorted(out, key=lambda e: norm(e["name"]))

    def history(self, ref: str) -> list[dict]:
        return [dict(r) for r in self._q("select * from history where ref=? order by n", (ref,))]

    def type_of(self, ref: str) -> str | None:
        if is_asset_ref(ref):
            return S.ASSET if self.asset(ref) else None
        e = self.entity(ref)
        return e["type"] if e else None

    # ================================================================== adaptadores
    def _implicit_data(self) -> dict:
        data = self._implicit
        if data is None:
            with self._implicit_lock:              # una sola lectura aunque la pidan dos hilos
                if self._implicit is None:
                    self._implicit = self._collect()
                data = self._implicit
        return data

    def _collect(self) -> dict:
        ents, rels, errors = {}, [], []
        for ad in self.adapters:
            try:
                data = ad.collect()
            except Exception as exc:          # un workspace roto no tumba LIBRARY
                errors.append(f"{ad.name}: {claro(exc)}")
                continue
            errors += [str(x) for x in data.get("errors") or []]
            for e in data.get("entities", []):
                ents[e["ref"]] = e
            items = data.get("assets", [])
            for i in range(0, len(items), BATCH):    # por lotes: una transacción cada BATCH, no una por archivo
                with self._tx():
                    for path, meta in items[i:i + BATCH]:
                        try:
                            self.add_asset(path, source="workspace", fetch=False, **meta)
                        except (OSError, CatalogError):
                            pass
            for s, p, o in data.get("relations", []):
                rels.append({"id": "", "subject": s, "predicate": p, "object": o, "state": "confirmed",
                             "source": "workspace", "origin": ad.name, "score": 1.0, "by": "", "note": "",
                             "implicit": True})
        by_s, by_o = {}, {}
        for r in rels:
            by_s.setdefault(r["subject"], []).append(r)
            by_o.setdefault(r["object"], []).append(r)
        return {"entities": ents, "relations": rels, "by_s": by_s, "by_o": by_o, "errors": errors}

    def refresh(self) -> list[str]:
        """Vuelve a leer los módulos y workspaces (marcas, clubes, sesiones…). Devuelve los errores de lectura.
        Mientras lee, lo de antes sigue valiendo: se puede llamar desde un hilo sin bloquear a quien consulta."""
        with self._implicit_lock:
            data = self._collect()
            self._implicit = data
        return data["errors"]

    def defer_adapters(self) -> None:
        """Hasta el próximo `refresh`, nada de módulos ni workspaces (sin leerlos): para abrir una pantalla al
        momento y ponerla al día en un hilo."""
        if self._implicit is None:
            self._implicit = {"entities": {}, "relations": [], "by_s": {}, "by_o": {}, "errors": []}

    # ================================================================== relaciones
    def _rel_row(self, r) -> dict:
        d = dict(r)
        d["implicit"] = False
        d["origin"] = "library"
        return d

    def _check(self, subject: str, predicate: str, obj: str) -> None:
        if subject == obj:
            raise CatalogError("Algo no se puede relacionar consigo mismo.")
        p = self.schema.predicates.get(predicate)
        if not p:
            raise CatalogError(f"No existe la relación «{predicate}».")
        st, ot = self.type_of(subject), self.type_of(obj)
        if st is None or ot is None:
            raise CatalogError("Uno de los dos no está en el catálogo.")
        if not self.schema.allowed(predicate, st, ot):
            raise CatalogError(f"«{self._label_of(st)} {p['label']} {self._label_of(ot)}» no es una relación "
                               f"admitida.")
        if p["contains"] and subject in self.closure(obj, include_self=False):
            raise CatalogError("Eso haría un círculo: ya lo contiene al revés.")

    def _label_of(self, t: str) -> str:
        return "archivo" if t == S.ASSET else self.schema.entity_label(t)

    def relate(self, subject: str, predicate: str, obj: str, source: str = "manual", by: str = "",
               note: str = "") -> dict:
        """Relación confirmada (por una persona o un workspace). Si existía sugerida o rechazada, pasa a confirmada:
        quien confirma a mano manda."""
        self._check(subject, predicate, obj)
        now = time.time()
        with self._tx() as db:
            old = db.execute("select * from relation where subject=? and predicate=? and object=?",
                             (subject, predicate, obj)).fetchone()
            if old:
                db.execute("update relation set state='confirmed', source=?, by=?, decided=?, note=? where id=?",
                           (source, by, now, note or old["note"], old["id"]))
                rid = old["id"]
                self._trail(db, rid, "state", old["state"], "confirmed", source, None, by)
            else:
                rid = "r" + uuid.uuid4().hex[:12]
                db.execute("""insert into relation (id, subject, predicate, object, state, source, score, by, created,
                              decided, note) values (?,?,?,?,?,?,?,?,?,?,?)""",
                           (rid, subject, predicate, obj, "confirmed", source, 1.0, by, now, now, note))
                self._trail(db, rid, "state", None, "confirmed", source, None, by)
            for ref in (subject, obj):
                db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                           (ref, "relate", f"{subject} {predicate} {obj}", by, now))
        if predicate == "depicts":
            _privacy_changed()                        # ahora se sabe que sale alguien
        return self.relation(rid)

    def suggest(self, subject: str, predicate: str, obj: str, source: str, score: float, note: str = "") -> dict | None:
        """Propuesta (IA, nombre, regla, metadatos). Nunca confirma, nunca resucita una rechazada y nunca toca una
        confirmada: solo crea la sugerencia o actualiza su confianza. None si no procede."""
        try:
            self._check(subject, predicate, obj)
        except CatalogError:
            return None
        score = max(0.0, min(1.0, float(score)))
        now = time.time()
        with self._tx() as db:
            old = db.execute("select * from relation where subject=? and predicate=? and object=?",
                             (subject, predicate, obj)).fetchone()
            if old:
                if old["state"] != "suggested":
                    return None
                db.execute("update relation set score=?, source=?, note=? where id=?", (score, source, note, old["id"]))
                rid = old["id"]
            else:
                rid = "r" + uuid.uuid4().hex[:12]
                db.execute("""insert into relation (id, subject, predicate, object, state, source, score, by, created,
                              note) values (?,?,?,?,?,?,?,?,?,?)""",
                           (rid, subject, predicate, obj, "suggested", source, score, "", now, note))
                self._trail(db, rid, "state", None, "suggested", source, score, "")
        return self.relation(rid)

    def _decide(self, rid: str, state: str, by: str) -> dict:
        r = self.relation(rid)
        if not r:
            raise CatalogError("No existe esa relación.")
        with self._tx() as db:
            db.execute("update relation set state=?, by=?, decided=? where id=?", (state, by, time.time(), rid))
            self._trail(db, rid, "state", r["state"], state, "manual", None, by)
        if r["predicate"] == "depicts":
            _privacy_changed()
        return self.relation(rid)

    def confirm(self, rid: str, by: str = "") -> dict:
        return self._decide(rid, "confirmed", by)

    def reject(self, rid: str, by: str = "") -> dict:
        """«No es X»: queda rechazada y ninguna sugerencia la vuelve a proponer."""
        return self._decide(rid, "rejected", by)

    def reopen(self, rid: str, by: str = "") -> dict:
        return self._decide(rid, "suggested", by)

    def unrelate(self, rid: str, by: str = "") -> None:
        r = self.relation(rid)
        if not r:
            return
        with self._tx() as db:
            db.execute("delete from relation where id=?", (rid,))
            self._trail(db, rid, "state", r["state"], None, "manual", None, by)
            for ref in (r["subject"], r["object"]):
                db.execute("insert into history (ref, action, detail, by, at) values (?,?,?,?,?)",
                           (ref, "unrelate", f"{r['subject']} {r['predicate']} {r['object']}", by, time.time()))

    def relation(self, rid: str) -> dict | None:
        r = self._q("select * from relation where id=?", (rid,))
        return self._rel_row(r[0]) if r else None

    def relations(self, ref: str, predicate: str | None = None, direction: str = "both",
                  states=("confirmed",), implicit: bool = True) -> list[dict]:
        """Relaciones de algo: guardadas en LIBRARY y, si `implicit`, las de los workspaces."""
        out = []
        qs = []
        if direction in ("both", "out"):
            qs.append(("subject", "by_s"))
        if direction in ("both", "in"):
            qs.append(("object", "by_o"))
        imp = self._implicit_data() if implicit else None
        for col, key in qs:
            sql = f"select * from relation where {col}=?"
            args: list = [ref]
            if predicate:
                sql += " and predicate=?"
                args.append(predicate)
            out += [self._rel_row(r) for r in self._q(sql, args) if r["state"] in states]
            if imp and "confirmed" in states:
                out += [r for r in imp[key].get(ref, []) if not predicate or r["predicate"] == predicate]
        # una implícita y una guardada iguales cuentan una vez (gana la guardada: tiene id y rastro)
        seen, uniq = set(), []
        for r in sorted(out, key=lambda r: r["implicit"]):
            k = (r["subject"], r["predicate"], r["object"])
            if k not in seen:
                seen.add(k)
                uniq.append(r)
        # una rechazada en LIBRARY anula la misma implícita (p. ej. «esta foto no es de este equipo»)
        rejected = {(r["subject"], r["predicate"], r["object"]) for r in (
            self._rel_row(x) for x in self._q("select * from relation where state='rejected' and (subject=? or "
                                              "object=?)", (ref, ref)))}
        return [r for r in uniq if not (r["implicit"] and (r["subject"], r["predicate"], r["object"]) in rejected)]

    def pending(self, ref: str | None = None) -> list[dict]:
        """Sugerencias por decidir (de algo o de todo), la más segura primero."""
        if ref:
            rows = self._q("select * from relation where state='suggested' and (subject=? or object=?)", (ref, ref))
        else:
            rows = self._q("select * from relation where state='suggested'")
        hidden = {asset_ref(i) for i in self._private_ids()}
        rows = [r for r in rows if r["subject"] not in hidden and r["object"] not in hidden]
        return sorted((self._rel_row(r) for r in rows), key=lambda r: -r["score"])

    # ================================================================== recorrer y buscar
    def closure(self, ref: str, include_self: bool = True, depth: int = MAX_DEPTH,
                include_suggested: bool = False) -> list[str]:
        """La entidad y todo lo que contiene (por predicados `contains`, hacia abajo), sin ciclos."""
        contains = self.schema.containing()
        states = ("confirmed", "suggested") if include_suggested else ("confirmed",)
        out, seen, frontier = [], {ref}, [ref]
        for _ in range(depth):
            nxt = []
            for r in frontier:
                for rel in self.relations(r, direction="out", states=states):
                    o = rel["object"]
                    if rel["predicate"] in contains and not is_asset_ref(o) and o not in seen:
                        seen.add(o)
                        nxt.append(o)
            out += nxt
            frontier = nxt
            if not frontier:
                break
        return ([ref] if include_self else []) + out

    def _private(self) -> tuple[str, ...]:
        """Las carpetas de sesiones sensibles (`library.private`): no salen en listas ni búsquedas."""
        from library import private as PV
        return PV.roots(os.path.dirname(os.path.dirname(os.path.abspath(self.path))))

    def _private_ids(self) -> set[str]:
        out: set[str] = set()
        for r in self._private():
            out |= self._folder_assets(r)
        import video_shell as VS
        for env in VS.asleep():                              # de un módulo apagado (VIDEO, CINEMATICS), lo suyo no se ve aunque ya estuviera apuntado
            out |= self._folder_assets(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(self.path))), env, "proyectos"))
        return out

    def _folder_assets(self, folder: str) -> set[str]:
        pre = norm_path(folder).rstrip("\\/") + os.sep
        return {r["id"] for r in self._q("select id from asset where substr(npath, 1, ?) = ?", (len(pre), pre))}

    def memo(self):
        """`with cat.memo():` = mientras dura, `assets_of` recuerda lo calculado (abrir una entidad lo pide 3 veces
        con 9 000 fotos). Se borra con cualquier escritura de este catálogo y al salir. Solo en el hilo que lo abre."""
        cat = self

        class _M:
            def __enter__(self):
                self.outer = cat._memo is not None
                if not self.outer:
                    cat._memo = {}
                return cat

            def __exit__(self, *_exc):
                if not self.outer:
                    cat._memo = None
                return False
        return _M()

    def assets_of(self, ref: str, deep: bool = True, predicates=None, include_suggested: bool = False) -> set[str]:
        """Ids de los activos de algo: relacionados con la entidad (o con lo que contiene, si `deep`) por cualquier
        predicado de activo, más los de las carpetas de las entidades con `data["folder"]`."""
        memo = self._memo
        if memo is not None:
            k = ("assets_of", ref, deep, tuple(predicates or ()), include_suggested)
            if k not in memo:
                self._memo = None
                try:
                    memo[k] = self.assets_of(ref, deep, predicates, include_suggested)
                finally:
                    self._memo = memo
            return set(memo[k])
        states = ("confirmed", "suggested") if include_suggested else ("confirmed",)
        refs = self.closure(ref, include_suggested=include_suggested) if deep else [ref]
        out: set[str] = set()
        for r in refs:
            for rel in self.relations(r, direction="in", states=states):
                if is_asset_ref(rel["subject"]) and (not predicates or rel["predicate"] in predicates):
                    out.add(aid_of(rel["subject"]))
            e = self.entity(r)
            folder = (e or {}).get("data", {}).get("folder")
            if folder and (not predicates or "belongs_to" in predicates):
                out |= self._folder_assets(folder)
        return out - self._private_ids() if out else out

    def _expand_types(self, types) -> list[str]:
        out = set()
        for t in types or []:
            if t == S.ANY:
                return []
            out |= {k for k in self.schema.assets if self.schema.is_a(k, t)}
        return sorted(out)

    def find(self, text: str = "", types=(), related=(), any_related=(), deep: bool = True, module: str = "",
             workspace: str = "", status=(), tags=(), since: float | None = None, until: float | None = None,
             include_suggested: bool = False, publishable: bool = False, sort: str = "created",
             limit: int | None = None, client_selected: bool = False, db: sqlite3.Connection | None = None
             ) -> list[dict]:
        """Búsqueda combinada. `related` = TODAS estas entidades (un activo de este club Y de esta temporada);
        `any_related` = alguna. `types` incluye los subtipos (photo = también RAW y JPEG). `publishable` quita lo
        que la privacidad no deja publicar (`privacy`). `client_selected` = solo las que el dueño confirmó como
        elegidas por el cliente (`ratings.client`, que llega en `meta["studio"]`; COLLABORATION C3). `db` = una
        conexión de `reader()` (desde un hilo: no toma el candado del catálogo)."""
        ids: set[str] | None = None
        for ref in related or ():
            s = self.assets_of(ref, deep=deep, include_suggested=include_suggested)
            ids = s if ids is None else ids & s
        if any_related:
            u: set[str] = set()
            for ref in any_related:
                u |= self.assets_of(ref, deep=deep, include_suggested=include_suggested)
            ids = u if ids is None else ids & u
        cols = "*"
        light = bool(limit) and not (tags or publishable or client_selected)
        if light:                                 # con límite: ordenar con lo justo y decodificar solo lo que sale
            cols = "id, name, added, modified, created"
        sql, args = f"select {cols} from asset where 1=1", []
        tt = self._expand_types(types)
        if tt:
            sql += f" and type in ({','.join('?' * len(tt))})"
            args += tt
        for col, v in (("module", module), ("workspace", workspace)):
            if v:
                sql += f" and {col}=?"
                args.append(v)
        if status:
            sql += f" and status in ({','.join('?' * len(status))})"
            args += list(status)
        if since is not None:
            sql += " and created>=?"
            args.append(since)
        if until is not None:
            sql += " and created<=?"
            args.append(until)
        for w in norm(text).split():
            sql += " and search like ?"
            args.append(f"%{w}%")
        for r in self._private():
            sql += " and substr(npath, 1, ?) <> ?"
            args += [len(r) + 1, r + os.sep]
        raw = db.execute(sql, args).fetchall() if db is not None else self._q(sql, args)
        if ids is not None:                       # antes de decodificar: de 18 000 filas solo las de la entidad
            raw = [r for r in raw if r["id"] in ids]
        key = {"name": lambda r: norm(r["name"]), "added": lambda r: -r["added"],
               "modified": lambda r: -r["modified"]}.get(sort, lambda r: -r["created"])
        if light:
            want = [r["id"] for r in sorted(raw, key=key)[:limit]]
            full: dict = {}
            for i in range(0, len(want), 500):
                part = want[i:i + 500]
                q = f"select * from asset where id in ({','.join('?' * len(part))})"
                for r in (db.execute(q, part).fetchall() if db is not None else self._q(q, part)):
                    full[r["id"]] = r
            return [self._row(full[a]) for a in want if a in full]
        rows = [self._row(r) for r in raw]
        if tags:
            rows = [r for r in rows if all(t in r["tags"] for t in tags)]
        if publishable:
            rows = [r for r in rows if not self.privacy(r["id"])["blocked"]]
        if client_selected:
            rows = [r for r in rows if is_client_selected(r)]
        rows.sort(key=key)
        return rows[:limit] if limit else rows

    def find_entities(self, text: str = "", types=(), related_to: str | None = None, predicate: str | None = None,
                      deep: bool = False) -> list[dict]:
        """Entidades por texto y tipo; con `related_to`, solo las relacionadas con ella (en cualquier sentido), y con
        `deep` también las que contiene. P. ej. los deportistas de un equipo: types=["athlete"], related_to=equipo."""
        pool = None
        if related_to:
            pool = set()
            refs = self.closure(related_to) if deep else [related_to]
            for r in refs:
                for rel in self.relations(r, predicate=predicate):
                    other = rel["object"] if rel["subject"] == r else rel["subject"]
                    if not is_asset_ref(other):
                        pool.add(other)
                if r != related_to:
                    pool.add(r)
            pool.discard(related_to)
        out = []
        for t in (types or [None]):
            for e in self.entities(type=t, text=text):
                if pool is None or e["ref"] in pool:
                    out.append(e)
        return out

    # ================================================================== vistas y privacidad
    def entity_view(self, ref: str, limit: int | None = 200) -> dict:
        """Ficha dinámica de una entidad: sus secciones (las de su tipo en el esquema) con las entidades y los activos
        relacionados, sin carpetas nuevas. Una sección vacía se devuelve con 0 (la vista decide si la enseña)."""
        e = self.entity(ref)
        if not e:
            raise CatalogError("No existe esa entidad.")
        t = self.schema.entities.get(e["type"], {})
        all_assets = None
        sections = []
        for s in t.get("sections", []):
            sec = {"id": s["id"], "label": s["label"], "entities": [], "assets": [], "count": 0}
            if s["entity_types"]:
                types = None if S.ANY in s["entity_types"] else s["entity_types"]
                found = self.find_entities(types=types or (), related_to=ref, deep=True,
                                           predicate=s["predicates"][0] if len(s["predicates"]) == 1 else None)
                sec["entities"] = found
            if s["asset_types"]:
                if all_assets is None:
                    all_assets = self.assets_of(ref)
                rows = self.find(types=s["asset_types"], status=s["status"]) if all_assets else []
                rows = [r for r in rows if r["id"] in all_assets]
                sec["assets"] = rows[:limit] if limit else rows
                sec["asset_total"] = len(rows)
            sec["count"] = len(sec["entities"]) + sec.get("asset_total", 0)
            sections.append(sec)
        return {"entity": e, "type": t, "sections": sections, "history": self.history(ref)}

    def asset_card(self, aid: str) -> dict:
        """El activo con sus entidades por tipo (club, equipo, temporada, deportista… como metadatos que salen de las
        relaciones), sus sugerencias pendientes, su rastro y su privacidad."""
        a = self.asset(aid)
        if not a:
            raise CatalogError("Ese archivo no está en el catálogo.")
        ref = a["ref"]
        facets: dict = {}
        for rel in self.relations(ref, direction="out"):
            e = self.entity(rel["object"])
            if e:
                facets.setdefault(e["type"], []).append({"entity": e, "predicate": rel["predicate"], "relation": rel})
        # lo que contiene a esas entidades también describe el activo (la foto de un deportista es de su equipo)
        for rel in list(self.relations(ref, direction="out")):
            for anc in self._containers(rel["object"]):
                e = self.entity(anc)
                if e and not any(x["entity"]["ref"] == anc for x in facets.get(e["type"], [])):
                    facets.setdefault(e["type"], []).append({"entity": e, "predicate": "via", "relation": rel})
        return {"asset": a, "schema": self.schema.meta_schema(a["type"]), "facets": facets,
                "pending": self.pending(ref), "trail": self.trail(a["id"]), "privacy": self.privacy(a["id"]),
                "link": self.link_status(a["id"]), **self.usage(ref)}

    def usage(self, ref: str) -> dict:
        """«Dónde se usa»: `used_in` = documentos que usan este archivo (un diseño de Graphics en una prenda, una foto
        en un álbum…) y `uses` = lo que usa él; los dos como `briefs`, por nombre."""
        hidden = self._private_ids()

        def side(direction, key):
            ids = [aid_of(r[key]) for r in self.relations(ref, predicate="used_in", direction=direction)
                   if is_asset_ref(r[key]) and r[key] != ref and aid_of(r[key]) not in hidden]
            return sorted(self.briefs(list(dict.fromkeys(ids))), key=lambda b: (b["name"] or "").lower())
        return {"used_in": side("out", "object"), "uses": side("in", "subject")}

    def _containers(self, ref: str, depth: int = MAX_DEPTH) -> list[str]:
        contains = self.schema.containing()
        out, seen, frontier = [], {ref}, [ref]
        for _ in range(depth):
            nxt = []
            for r in frontier:
                for rel in self.relations(r, direction="in"):
                    s = rel["subject"]
                    if rel["predicate"] in contains and not is_asset_ref(s) and s not in seen:
                        seen.add(s)
                        nxt.append(s)
            out += nxt
            frontier = nxt
        return out

    MAX_LINEAGE = 64

    def lineage(self, ref: str) -> list[str]:
        """El activo y todo de lo que sale: sus originales por «sale de» (toda la cadena) y lo que se usa en él
        («se usa en», una composición), sin ciclos. Lo que vale para el original vale para lo que sale de él."""
        out, seen, todo = [], {ref}, [ref]
        while todo and len(out) < self.MAX_LINEAGE:
            r = todo.pop(0)
            out.append(r)
            nxt = [x["object"] for x in self.relations(r, predicate="derived_from", direction="out")]
            nxt += [x["subject"] for x in self.relations(r, predicate="used_in", direction="in")]
            for n in nxt:
                if n not in seen and n.startswith(ASSET + ":"):
                    seen.add(n)
                    todo.append(n)
        return out

    def depicts_all(self, ref: str) -> list[dict]:
        """Los «sale en» confirmados del activo y de todo de lo que sale (`lineage`), sin repetir persona."""
        out, seen = [], set()
        for r in self.lineage(ref):
            for rel in self.relations(r, predicate="depicts", direction="out"):
                if rel["object"] not in seen:
                    seen.add(rel["object"])
                    out.append(rel)
        return out

    def privacy(self, aid: str) -> dict:
        """¿Se puede publicar? No, si muestra (depicts confirmado, también el de su original o de lo que compone:
        `lineage`) a alguien sensible sin permiso de publicar —un
        menor sin quién firma, un «no», o una persona propia sin consentimiento registrado—, si su tipo es sensible
        o si el activo es privado. Nunca usa caras: solo relaciones confirmadas. `hard` = los motivos que ni una entrega
        privada al cliente deja pasar (D-343): un menor sin quién firma, una foto retirada a petición de alguien."""
        a = self.asset(aid)
        reasons, hard = [], []
        if not a:
            return {"blocked": True, "reasons": ["No está en el catálogo."]}
        if self.schema.is_sensitive_asset(a["type"]):
            reasons.append("Es un documento sensible.")
        from storage import private as PV
        where = os.path.normcase(a.get("path") or "").split(os.sep)
        if PV.is_body_data(a.get("path")) or "tattoo" in where and "privado" in where:       # no sale de este equipo (D-305)
            reasons.append("Es el escaneo o el cuerpo de una persona: se queda en este PC.")
            hard.append(reasons[-1])
        from library import models3d as M3          # un modelo 3D sin licencia conocida no sale del equipo (D-244)
        why = M3.share_block(a["meta"])
        if why:
            reasons.append(why)
        for rel in self.depicts_all(a["ref"]):
            e = self.entity(rel["object"])
            if not e or not e.get("sensitive"):
                continue
            p = e.get("privacy") or {}
            if e["source"] == "library":
                d = e.get("data") or {}
                c = d.get("consent_publish", "")
                p = {"publish": c == "si", "reason": "" if c == "si" else
                     ("menor sin quién firma" if d.get("minor") else "sin consentimiento para publicar"),
                     "hard": bool(d.get("minor")) and c != "si"}
            if not p.get("publish", False):
                text = f"{e['name']}: {p.get('reason') or 'no se puede publicar'}."
                reasons.append(text)
                if p.get("hard"):
                    hard.append(text)
        return {"blocked": bool(reasons), "reasons": reasons, "hard": hard,
                "visibility": a["perms"].get("visibility", "private")}

    # ================================================================== sugerencias
    def suggest_from_names(self, aid: str, min_len: int = 4) -> list[dict]:
        """Propone «este archivo pertenece a X» cuando el nombre de X está entero en el nombre del archivo o de sus
        dos carpetas de arriba. Confianza baja (≤ 0,6): es una pista, el usuario confirma. Nunca personas sensibles
        (no se adivina quién sale en una foto por el nombre del archivo)."""
        a = self.asset(aid)
        if not a:
            return []
        parts = [a["name"]] + [os.path.basename(p) for p in (os.path.dirname(a["path"]),
                                                             os.path.dirname(os.path.dirname(a["path"])))]
        hay = " " + " ".join(norm(p).replace("_", " ").replace("-", " ").replace(".", " ") for p in parts) + " "
        out = []
        for e in self.entities():
            if e.get("sensitive"):
                continue
            nm = norm(e["name"]).replace("_", " ").replace("-", " ")
            if len(nm.replace(" ", "")) < min_len:
                continue
            if f" {nm} " in hay:
                score = 0.6 if f" {nm} " in " " + hay.split("  ")[0] else 0.45
                r = self.suggest(a["ref"], "belongs_to", e["ref"], "name", score,
                                 note=f"«{e['name']}» aparece en el nombre o la carpeta")
                if r:
                    out.append(r)
        return out

    def suggest_type(self, aid: str) -> list[tuple[str, float, str]]:
        """Subtipos posibles por palabras de la ruta («logo», «escudo», «camiseta»…). Solo propone: (tipo, confianza,
        motivo); `set_type(..., source="rule")` lo aplica sin fijarlo."""
        a = self.asset(aid)
        if not a:
            return []
        words = set(norm(a["path"]).replace("\\", " ").replace("/", " ").replace("_", " ").replace("-", " ")
                    .replace(".", " ").split())
        hints = {"logo": "vector.logo", "logotipo": "vector.logo", "escudo": "vector.crest", "icono": "vector.icon",
                 "icon": "vector.icon", "cartel": "design.poster", "poster": "design.poster",
                 "camiseta": "garment.tshirt", "equipacion": "garment.jersey", "manual": "document.brand_manual",
                 "ficha": "document.tech_sheet", "textura": "material.texture", "recorte": "image.cutout"}
        out = []
        for w, t in hints.items():
            if w in words and t in self.schema.assets and t != a["type"]:
                root_ok = self.schema.root(t) == a["root_type"] or a["root_type"] in ("image", S.FALLBACK)
                if root_ok or self.schema.root(t) in ("vector",) and a["root_type"] == "image":
                    out.append((t, 0.5, f"la ruta dice «{w}»"))
        return out
