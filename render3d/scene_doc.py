"""El documento de escena `.pfscene` (sin Qt): lo que guarda RENDER y lo que se pasa entre los módulos 3D.

    %APPDATA%\\PhootFlow\\render\\proyectos\\<id>\\proyecto.pfscene      JSON: objetos, materiales, luces, cámaras, tomas
    …\\<id>\\geo\\<sha256>.npz                                         la geometría, una vez aunque se repita
    …\\<id>\\tex\\<sha256>.<ext>                                       las texturas, tal cual llegaron

**La verdad es el JSON** (`doc`): moverse por el historial, autoguardar o crear una versión no copia mallas, porque en él
solo hay huellas. `resolve(doc, blobs)` da la escena de `render3d.scene` para pintarla y reutiliza las mismas mallas entre
llamadas: el visor no vuelve a subir lo que no ha cambiado.

`doc["models"]` = de dónde salió cada modelo (`render3d.model_import`), `doc["shots"]` = tomas guardadas. Las claves que
no conoce se conservan. Nada de lo que hay en `geo` y `tex` se borra solo: una versión antigua puede necesitarlo.
"""
from __future__ import annotations

import copy
import hashlib
import io
import os
import re
import shutil
import time
import zipfile

import numpy as np

import flow_store as FS
from render3d import scene as SC
from render3d import shots as SH
from workspaces.project_store import ProjectStore
from textos import claro

EXT = ".pfscene"
FORMAT, VERSION = "phootflow-scene", 1
MIMES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/vnd.radiance": "hdr"}
GEO = {"pos": ("<f4", 3), "nrm": ("<f4", 3), "uv": ("<f4", 2), "tri": ("<u4", 3)}
MAX_GEO = 1 << 30                 # bytes de una malla ya descomprimida
children = SC.children
_SHA = re.compile(r"^[0-9a-f]{64}$")


class Blobs:
    """Geometría y texturas de un proyecto, por su huella, con lo leído en memoria."""

    def __init__(self, folder: str):
        self.folder = folder
        self._geo: dict[str, dict] = {}
        self._prims: dict[tuple, dict] = {}
        self._tex: dict[tuple, dict] = {}

    def _path(self, sub: str, name: str) -> str:
        return os.path.join(self.folder, sub, name)

    def _write(self, path: str, data: bytes) -> None:
        if os.path.exists(path) and os.path.getsize(path) == len(data):
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.part"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    # --- geometría
    @staticmethod
    def _arrays(p: dict) -> dict:
        out = {k: np.ascontiguousarray(np.asarray(p[k]).astype(t)) for k, (t, _n) in GEO.items()}
        if "face" in p:
            out["face"] = np.ascontiguousarray(np.asarray(p["face"]).astype("<i4"))
        return out

    def put_geo(self, p: dict) -> str:
        """Guarda una primitiva y devuelve su huella (la del contenido, sin el material)."""
        arr = self._arrays(p)
        h = hashlib.sha256()
        for k, a in arr.items():
            h.update(f"{k}{a.shape}".encode())
            h.update(a.tobytes())
        sha = h.hexdigest()
        if sha not in self._geo:
            path = self._path("geo", sha + ".npz")
            if not os.path.exists(path):
                buf = io.BytesIO()
                np.savez_compressed(buf, **arr)
                self._write(path, buf.getvalue())
            self._geo[sha] = SC.prim(arr["pos"], arr["tri"], arr["nrm"], arr["uv"], face=arr.get("face"))
        return sha

    def geo(self, sha: str) -> dict | None:
        """La geometría de una huella, comprobada; None si falta o está dañada."""
        if sha not in self._geo:
            if not isinstance(sha, str) or not _SHA.match(sha):
                return None
            try:
                path = self._path("geo", sha + ".npz")
                with zipfile.ZipFile(path) as z:
                    if sum(i.file_size for i in z.infolist()) > MAX_GEO:
                        return None
                with np.load(path, allow_pickle=False) as z:
                    arr = {k: z[k] for k in z.files}
                if any(arr[k].ndim != 2 or arr[k].shape[1] != n for k, (_t, n) in GEO.items()):
                    return None
                self._geo[sha] = SC.prim(arr["pos"], arr["tri"].astype(np.int64), arr["nrm"], arr["uv"], face=arr.get("face"))
            except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, NotImplementedError):
                return None
        return self._geo[sha]

    def prim(self, sha: str, mat: str | None) -> dict | None:
        """La primitiva con su material: el mismo objeto mientras no cambien."""
        if (sha, mat) not in self._prims:
            g = self.geo(sha)
            if g is None:
                return None
            self._prims[(sha, mat)] = {**g, "mat": mat}
        return self._prims[(sha, mat)]

    # --- texturas
    def put_tex(self, data: bytes, mime: str) -> str:
        sha = hashlib.sha256(data).hexdigest()
        self._write(self._path("tex", f"{sha}.{MIMES[mime]}"), data)
        return sha

    def tex(self, sha: str, mime: str, name: str = "", wrap: str = "repeat") -> dict | None:
        key = (sha, mime, name, wrap)
        if key not in self._tex:
            if not isinstance(sha, str) or not _SHA.match(sha) or mime not in MIMES:
                return None
            try:
                with open(self._path("tex", f"{sha}.{MIMES[mime]}"), "rb") as f:
                    data = f.read()
            except OSError:
                return None
            if hashlib.sha256(data).hexdigest() != sha:
                return None
            self._tex[key] = {"name": name, "mime": mime, "data": data, "wrap": wrap}
        return self._tex[key]


# ------------------------------------------------------------------ documento
def new_doc(name: str = "Escena sin título") -> dict:
    now = time.time()
    return normalize({"id": SC.new_id(), "name": name, "created": now, "modified": now})


def _dicts(v) -> list[dict]:
    return [d for d in v if isinstance(d, dict)] if isinstance(v, list) else []


def _table(v) -> dict:
    return {str(k): d for k, d in v.items() if isinstance(d, dict)} if isinstance(v, dict) else {}


def _unique(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for d in items:
        if not isinstance(d.get("id"), str) or not d["id"] or d["id"] in seen:
            d["id"] = SC.new_id()
        seen.add(d["id"])
        out.append(d)
    return out


def _matrix(m) -> list:
    try:
        a = np.asarray(m, float)
    except (TypeError, ValueError):
        return np.eye(4).tolist()
    return a.tolist() if a.shape == (4, 4) and np.isfinite(a).all() else np.eye(4).tolist()


def normalize(d: dict) -> dict:
    """Un documento completo y coherente a partir de lo que haya. `ValueError` si no es una escena."""
    if not isinstance(d, dict):
        raise ValueError("No es una escena de PhootFlow")
    if d.get("format", FORMAT) != FORMAT:
        raise ValueError("No es una escena de PhootFlow")
    if int(SC._num(d.get("version"), VERSION)) > VERSION:
        raise ValueError("La escena es de una versión más nueva de PhootFlow")
    d = copy.deepcopy(d)
    now = time.time()
    pid = d.get("id")
    d.update(format=FORMAT, version=VERSION, units="mm",
             id=pid if isinstance(pid, str) and re.fullmatch(r"[\w-]{1,64}", pid) else SC.new_id(),
             name=str(d.get("name") or "Escena sin título")[:200],
             created=SC._num(d.get("created"), now), modified=SC._num(d.get("modified"), now))
    d["materials"] = {k: SC.material(**{**m, "name": str(m.get("name") or "Material")[:120]})
                      for k, m in _table(d.get("materials")).items()}
    d["textures"] = {k: {**t, "name": str(t.get("name") or "")[:200], "wrap": "clamp" if t.get("wrap") == "clamp" else "repeat"}
                     for k, t in _table(d.get("textures")).items() if t.get("mime") in MIMES and _SHA.match(str(t.get("file")))}
    d["meshes"] = {k: {**m, "name": str(m.get("name") or "Malla")[:200],
                       "prims": [{**p, "mat": p.get("mat") if p.get("mat") in d["materials"] else None}
                                 for p in _dicts(m.get("prims")) if _SHA.match(str(p.get("geo")))]}
                   for k, m in _table(d.get("meshes")).items()}
    nodes = _unique(_dicts(d.get("nodes")))
    ids = {n["id"] for n in nodes}
    for n in nodes:
        n.update(name=str(n.get("name") or "Objeto")[:200], matrix=_matrix(n.get("matrix")),
                 mesh=n.get("mesh") if n.get("mesh") in d["meshes"] else None,
                 parent=n.get("parent") if n.get("parent") in ids and n.get("parent") != n["id"] else None,
                 visible=n.get("visible") is not False)
    by = {n["id"]: n for n in nodes}
    for n in nodes:                                    # un grupo dentro de sí mismo: se suelta
        seen, cur = {n["id"]}, n
        while cur["parent"]:
            if cur["parent"] in seen:
                cur["parent"] = None
                break
            seen.add(cur["parent"])
            cur = by[cur["parent"]]
    d["nodes"] = nodes
    d["lights"] = _unique([SC.light(**{**li, "type": str(li.get("type"))}) for li in _dicts(d.get("lights"))])
    _forget(d, {n["id"] for n in nodes})
    d["cameras"] = _unique([SC.camera(**c) for c in _dicts(d.get("cameras"))])
    d["env"] = SC.environment(d.get("env"))
    d["models"] = _table(d.get("models"))
    d["shots"] = _unique([SH.clean(s) for s in _dicts(d.get("shots"))])
    if "finishes" in d:
        from render3d import finishes as FN
        FN.clean(d)
    return d


def add_scene(doc: dict, sc: dict, blobs: Blobs, parent: str | None = None, model: str | None = None,
              extras: bool = False) -> list[str]:
    """Mete en el documento lo que trae una escena (un modelo importado), con ids nuevos. Devuelve los objetos de arriba.

    `model`: a qué entrada de `doc["models"]` pertenece. `extras`: también sus luces y cámaras."""
    tex = {}
    for k, t in sc["textures"].items():
        if t["mime"] in MIMES:
            tex[k] = SC.new_id()
            doc["textures"][tex[k]] = {"name": t.get("name", ""), "mime": t["mime"], "wrap": t.get("wrap", "repeat"),
                                       "file": blobs.put_tex(t["data"], t["mime"])}
    mats = {}
    for k, m in sc["materials"].items():
        mats[k] = SC.new_id()
        doc["materials"][mats[k]] = {**copy.deepcopy(m), "maps": {s: tex[t] for s, t in m["maps"].items() if t in tex}}
    meshes = {}
    for k, me in sc["meshes"].items():
        meshes[k] = SC.new_id()
        doc["meshes"][meshes[k]] = {"name": me["name"], "prims": [{"geo": blobs.put_geo(p), "mat": mats.get(p.get("mat"))}
                                                                  for p in me["prims"] if len(p["tri"])]}
    ids = {n["id"]: SC.new_id() for n in sc["nodes"]}
    tops = []
    for n in sc["nodes"]:
        up = ids.get(n.get("parent"))
        new = {**copy.deepcopy(n), "id": ids[n["id"]], "mesh": meshes.get(n["mesh"]), "parent": up or parent}
        if model:
            new.update(model=model, src=n.get("src") or n["id"])
        doc["nodes"].append(new)
        if not up:
            tops.append(new["id"])
    if extras:
        doc["lights"] += [{**copy.deepcopy(li), "id": SC.new_id()} for li in sc["lights"]]
        doc["cameras"] += [{**copy.deepcopy(c), "id": SC.new_id()} for c in sc["cameras"]]
    return tops


def resolve(doc: dict, blobs: Blobs) -> tuple[dict, list[str]]:
    """(escena para pintar, avisos). A lo que le falta su archivo no se pinta y se dice."""
    warn, texs, meshes = [], {}, {}
    for k, t in doc["textures"].items():
        got = blobs.tex(t["file"], t["mime"], t["name"], t["wrap"])
        if got is None:
            warn.append(f"Falta la textura «{t['name'] or k}» o está dañada.")
        else:
            texs[k] = got
    for k, me in doc["meshes"].items():
        prims = [blobs.prim(p["geo"], p["mat"]) for p in me["prims"]]
        if None in prims:
            warn.append(f"Falta la geometría de «{me['name']}» o está dañada.")
        meshes[k] = {"name": me["name"], "prims": [p for p in prims if p is not None]}
    sc = {"units": "mm", "materials": doc["materials"], "textures": texs, "meshes": meshes, "nodes": doc["nodes"],
          "lights": doc["lights"], "cameras": doc["cameras"], "env": doc["env"]}
    if plates := {s["plate"]["tex"] for s in doc["shots"] if s.get("plate")}:
        sc["plates"] = plates                                                  # fotos de detrás (`render3d.plate`): no son texturas de nada
    return sc, warn


def used_materials(doc: dict) -> set:
    return {p["mat"] for me in doc["meshes"].values() for p in me["prims"]}


def prune(doc: dict, before: set) -> None:
    """Quita mallas, materiales, texturas y modelos que ya nadie usa. `before` = `used_materials` antes del cambio: un
    material que nunca se usó se queda, puede estar esperando."""
    live = {n["mesh"] for n in doc["nodes"]}
    doc["meshes"] = {k: m for k, m in doc["meshes"].items() if k in live}
    still = used_materials(doc)
    doc["materials"] = {k: m for k, m in doc["materials"].items() if k in still or k not in before}
    maps = {t for m in doc["materials"].values() for t in m["maps"].values()} | {doc["env"].get("texture")} | {li.get("gobo_tex") for li in doc["lights"]}
    maps |= {(s.get("plate") or {}).get("tex") for s in doc["shots"]}
    if doc.get("finishes"):
        from render3d import finishes as FN
        maps |= FN.textures(doc)
    doc["textures"] = {k: t for k, t in doc["textures"].items() if k in maps}
    models = {n.get("model") for n in doc["nodes"]}
    doc["models"] = {k: m for k, m in doc["models"].items() if k in models}


def _forget(doc: dict, have: set[str]) -> None:
    """Las luces dejan de nombrar las piezas que ya no están."""
    for li in doc["lights"]:
        if li.get("skip"):
            li["skip"] = {k: ids for k, v in li["skip"].items() if (ids := [i for i in v if i in have])}
            if not li["skip"]:
                del li["skip"]


def remove_nodes(doc: dict, ids) -> set[str]:
    """Quita objetos con lo que llevan dentro y lo que solo usaban ellos."""
    gone, before = children(doc, ids), used_materials(doc)
    doc["nodes"] = [n for n in doc["nodes"] if n["id"] not in gone]
    _forget(doc, {n["id"] for n in doc["nodes"]})
    prune(doc, before)
    return gone


# ------------------------------------------------------------------ en disco
class SceneStore(ProjectStore):
    def __init__(self):
        super().__init__("render", EXT, normalize, SC.new_id,
                         summary=lambda d: {"objects": sum(1 for n in d["nodes"] if n["mesh"]), "shots": len(d["shots"])})

    def blobs(self, cfg: str, pid: str) -> Blobs:
        return Blobs(self.project_dir(cfg, pid))

    def import_file(self, cfg: str, path: str) -> dict:
        """Como en los demás proyectos, y con él la geometría y las texturas que tenga al lado."""
        src = os.path.dirname(os.path.abspath(path))
        doc = super().import_file(cfg, path)
        dst = self.project_dir(cfg, doc["id"])
        if os.path.normcase(src) != os.path.normcase(os.path.abspath(dst)):
            for sub, ext in (("geo", ("npz",)), ("tex", tuple(MIMES.values()))):
                folder = os.path.join(src, sub)
                for f in os.listdir(folder) if os.path.isdir(folder) else ():
                    stem, _, e = f.partition(".")
                    if _SHA.match(stem) and e in ext and not os.path.exists(os.path.join(dst, sub, f)):
                        os.makedirs(os.path.join(dst, sub), exist_ok=True)
                        shutil.copyfile(os.path.join(folder, f), os.path.join(dst, sub, f))
        return doc

    def open(self, cfg: str, pid: str) -> tuple[dict, str]:
        """(documento, aviso). Si el archivo está dañado se aparta y se abre la última versión que se lea."""
        path = self.path_of(cfg, pid)
        try:
            return self.read(path), ""
        except (OSError, ValueError, TypeError) as e:
            for v in self.versions(cfg, pid):
                try:
                    doc = self.restore_version(v["path"])
                except (OSError, ValueError, TypeError):
                    continue
                if os.path.exists(path):
                    os.replace(path, f"{path}.{time.strftime('%Y%m%d-%H%M%S')}.dañado")
                FS._write_json(path, doc, compact=False)
                return doc, "La escena estaba dañada: se ha recuperado su última versión."
            raise ValueError(f"La escena no se puede leer ({claro(e)})") from None


STORE = SceneStore()
