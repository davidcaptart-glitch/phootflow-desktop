"""«Una copia de este trabajo» (D-442, sin Qt): otro documento igual, guardado aparte, que no comparte con el original nada que se pueda
modificar.

    nueva = copy_work(cfg, ruta)          # la ruta de la copia, lista para abrir; `CopyError` con el motivo si no se puede

- El original solo se lee. La copia se llama «… (copia)», «… (copia 2)»… y nunca pisa nada; si algo falla a medias, no queda ninguna.
- Los píxeles de las capas de pintura de VECTOR van a su propia carpeta: con el mismo identificador, la copia y el original pintarían en
  los mismos archivos.
- Los documentos de PhootFlow enlazados dentro (un dibujo en un diseño, un diseño en una prenda, una pieza en un ensamblaje…) también se
  copian, y la copia apunta a los suyos: abrir uno desde la copia no toca el del original.
- Las fotos y los modelos de fuera siguen enlazados: nadie los cambia desde un documento.
- No se copia lo que es de aquel trabajo y no de este: lo compartido con un cliente, las fotos del cuerpo de una persona, las medidas de una campaña.
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil

from textos import claro

# extensión → a qué sitio pertenece. Las sesiones de fotos y los proyectos con personas (bodas, clubes…) no se copian desde un atajo
SPACES = {".pfjewel": ("jewelry", "project"), ".pftattoo": ("tattoo", "store"), ".pfengrave": ("engraving", "store")}
FORMS = (".pfpart", ".pfweld", ".pfasm", ".pfform")
EXTS = (".pfvector", ".pfflow", ".pffashion", ".pfscene", ".pfsculpt", ".pfvideo", ".pfmotion", ".pfpodcast", *FORMS, *SPACES)


class CopyError(ValueError):
    pass


def is_design(path: str) -> bool:
    """Un diseño de GRAPHICS (su extensión es .json, como la de muchas otras cosas)."""
    if not path.lower().endswith(".json"):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and isinstance(d.get("elements"), list) and "id" in d and "w" in d


def can_copy(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and (os.path.splitext(path)[1].lower() in EXTS or is_design(path))


def copy_work(cfg: str, path: str) -> str:
    if not os.path.isfile(path):
        raise CopyError("el original ya no está")
    if not can_copy(path):
        raise CopyError("de este tipo de trabajo no se hacen copias")
    job = _Job(cfg)
    try:
        return job.of(path)
    except Exception as e:
        job.undo()
        raise CopyError(claro(e)) from e


def next_name(name: str, taken) -> str:
    base = re.sub(r" \(copia(?: \d+)?\)$", "", (name or "").strip()) or "Sin título"
    used, out, n = {str(t).casefold() for t in taken}, f"{base} (copia)", 2
    while out.casefold() in used:
        out, n = f"{base} (copia {n})", n + 1
    return out


def _dicts(x):
    """Todas las fichas de dentro, cada una una vez (la página activa de un diseño está en dos sitios a la vez)."""
    todo, seen = [x], set()
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            if id(x) in seen:
                continue
            seen.add(id(x))
            yield x
            todo.extend(x.values())
        elif isinstance(x, list):
            todo.extend(x)


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _doc_id(path: str) -> str:
    """El id del documento por su sitio: la carpeta del proyecto, o el nombre del archivo en FASHION."""
    return os.path.splitext(os.path.basename(path))[0] if path.lower().endswith(".pffashion") else os.path.basename(os.path.dirname(path))


class _Job:
    def __init__(self, cfg: str):
        self.cfg = cfg
        self.made: list[str] = []                 # archivos y carpetas nuevos, para quitarlos si no se acaba
        self.done: dict[str, str] = {}            # original → copia: lo enlazado dos veces se copia una

    def undo(self) -> None:
        for p in reversed(self.made):
            shutil.rmtree(p, True) if os.path.isdir(p) else (os.path.isfile(p) and os.remove(p))

    def of(self, path: str) -> str:
        k = _key(path)
        if k not in self.done:
            ext = os.path.splitext(path)[1].lower()
            fn = {".pfvector": self.vector, ".pfflow": self.flow, ".pffashion": self.fashion, ".pfscene": self.scene, ".pfsculpt": self.sculpt, ".pfvideo": self.video, ".pfpodcast": self.podcast, ".pfmotion": self.motion,
                  ".json": self.graphics, **dict.fromkeys(FORMS, self.forms), **dict.fromkeys(SPACES, self.space)}[ext]
            fn(path)
        return self.done[k]

    def _new(self, path: str, new: str, made: str = "") -> str:
        """Se apunta en cuanto existe: así un enlace que da la vuelta no copia sin fin."""
        self.done[_key(path)] = new
        self.made.append(made or new)
        return new

    def linked(self, path) -> str:
        """La copia de un documento enlazado; "" si no es de los que se modifican o no está."""
        return self.of(path) if isinstance(path, str) and os.path.isabs(path) and can_copy(path) else ""

    # ------------------------------------------------------------------ módulos
    def _pixels(self, doc: dict, path: str) -> bool:
        """La misma función que «Duplicar el documento» de VECTOR."""
        import vector_raster as VRA
        return bool(VRA.separate(doc, path, made=self.made))

    def vector(self, path: str) -> None:
        import vector_model as VM
        doc, folder = VM.load(path), VM.docs_dir(self.cfg)
        stems = [os.path.splitext(n)[0] for n in os.listdir(folder)]
        name = next_name(doc.get("name") or os.path.splitext(os.path.basename(path))[0], stems)
        new = self._new(path, os.path.join(folder, (re.sub(r'[<>:"/\\|?*]', "", name).strip() or "Dibujo (copia)") + VM.EXT))
        doc["name"] = name
        self._pixels(doc, new)
        VM.save(doc, new)

    def graphics(self, path: str) -> None:
        import graphics_engine as G
        import graphics_vector_link as GVL
        d, folder = G.load(path), G.designs_dir(self.cfg)
        d.update(id=G.new_id(), name=next_name(d.get("name"), _names(folder, ".json")))
        d.pop("series", None)
        new = self._new(path, os.path.join(folder, d["id"] + ".json"))
        for el in _dicts(d):
            lk = GVL.link_of(el) if "link" in el else None
            to = self.linked(lk["orig"]) if lk else ""
            if to:
                same = lk.get("sha") == GVL.vector_sig(lk["orig"], lk.get("board", 0))
                lk["orig"] = to
                if same:
                    lk["sha"] = GVL.vector_sig(to, lk.get("board", 0))
        G.save(d, folder)
        shot, mine = os.path.splitext(path)[0] + ".png", os.path.splitext(new)[0] + ".png"
        if os.path.isfile(shot):                  # la miniatura de «Mis diseños»
            self.made.append(mine)
            shutil.copyfile(shot, mine)

    def flow(self, path: str) -> None:
        import flow_assets as FA
        import flow_model as FM
        import flow_store as FS
        d = copy.deepcopy(FS.read(path))
        d.update(id=FM.new_id(), name=next_name(d.get("name"), _names(os.path.dirname(FS.doc_path(self.cfg, "x")), ".pfflow")))
        d.pop("shares", None)
        for x in _dicts(d):
            x.pop("campaign_sizes", None)
        self._new(path, FS.doc_path(self.cfg, d["id"]))
        for aid, rec in list(d.get("assets", {}).items()):
            to = self.linked(rec.get("path"))
            if to:
                old = FA.link_status(rec)
                keep = (rec.get("mtime"), rec.get("size"))
                FA.relink(d, aid, to)
                if old != "ok":
                    rec["mtime"], rec["size"] = keep
        FS.save(self.cfg, d, version=False)

    def fashion(self, path: str) -> None:
        import fashion_design as DZ
        import fashion_doc as FD
        import time
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d.update(id=FD.new_id(), created=time.time(), name=next_name(d.get("name"), _names(FD.projects_dir(self.cfg), FD.EXT)))
        self._new(path, os.path.join(FD.projects_dir(self.cfg), d["id"] + FD.EXT))
        for L in _dicts(d):
            to = self.linked(L.get("orig")) if "orig" in L and (L.get("design") or L.get("drawing")) else ""
            if to:
                same = not DZ.original_changed(L)
                L["orig"] = to
                if same:
                    L["orig_mtime"] = os.path.getmtime(to)
        FD.save(self.cfg, d, version=False)

    # ------------------------------------------------------------------ proyectos con su carpeta
    def _project(self, store, path: str, dup=None) -> dict:
        doc = store.read(path)
        own = store.path_of(self.cfg, doc["id"])
        if _key(own) != _key(path):               # un archivo de fuera: entra como otro proyecto y ya es la copia
            doc["id"] = store.new_id()
        name = next_name(doc["name"], [p["name"] for p in store.list_projects(self.cfg)])
        if _key(own) != _key(path):
            new = {**doc, "name": name}
            self.made.append(store.project_dir(self.cfg, new["id"]))
            store.save(self.cfg, new)
        else:
            new = (dup or store.duplicate)(self.cfg, doc, name)
            self.made.append(store.project_dir(self.cfg, new["id"]))
        self.done[_key(path)] = store.path_of(self.cfg, new["id"])
        return new

    def scene(self, path: str) -> None:
        from render3d import scene_doc as SD
        d = self._project(SD.STORE, path)
        touched = False
        for m in d["models"].values():
            s = m.get("source") or {}
            to = self.linked(s.get("path"))
            if to:
                old, new = _doc_id(s["path"]), _doc_id(to)
                s["path"], touched = to, True
                for k in ("project", "item"):              # la prenda dentro del proyecto conserva su id
                    if s.get(k) == old:
                        s[k] = new
        if touched:
            SD.STORE.save(self.cfg, d, version=False)

    def sculpt(self, path: str) -> None:
        from sculpt import store as ST
        d = self._project(ST.STORE, path)
        got = [(s, to) for s in _dicts(d) if {"kind", "path", "scale"} <= set(s) and (to := self.linked(s.get("path")))]
        for s, to in got:
            s["path"] = to
        if got:
            ST.STORE.save(self.cfg, d, version=False)

    def video(self, path: str) -> None:
        """Las fotos y los vídeos no se copian: el montaje ya apunta a ellos sin cambiarlos."""
        from video import store as ST
        self._project(ST.STORE, path)

    def podcast(self, path: str) -> None:
        """Igual que un vídeo: las grabaciones no se copian; su mezcla sí va con él."""
        from podcast import store as ST
        self._project(ST.STORE, path)

    def motion(self, path: str) -> None:
        """Lo enlazado de VECTOR y GRAPHICS está dentro, y avisa: la copia sigue mirando al mismo original."""
        from motion import store as ST
        self._project(ST.STORE, path)

    def forms(self, path: str) -> None:
        from forms import assembly as A
        from forms import store as ST
        with open(path, encoding="utf-8") as f:
            asm = json.load(f).get("kind") == A.KIND
        store = A.STORE if asm else ST.STORE
        d = self._project(store, path)
        if not asm:
            return
        for p in d["parts"]:
            ln = p.get("link") or {}
            if ln.get("kind") == "form":
                to = self.linked(ST.STORE.path_of(self.cfg, ln["id"]))
                if to:
                    ln["id"] = _doc_id(to)
        store.save(self.cfg, d, version=False)

    # ------------------------------------------------------------------ espacios
    def space(self, path: str) -> None:
        import importlib
        pkg, mod = SPACES[os.path.splitext(path)[1].lower()]
        m = importlib.import_module(f"{pkg}.{mod}")
        store = m if pkg == "tattoo" else m.STORE
        if pkg == "tattoo":
            store = _Tattoo(m)
        d = self._project(store, path, getattr(m, "duplicate", None))
        root = store.project_dir(self.cfg, d["id"])
        touched = self._away(d) if pkg == "jewelry" else False
        for rec in d.get("assets", {}).values() if isinstance(d.get("assets"), dict) else ():
            p = rec.get("path")
            if not isinstance(p, str) or not p.lower().endswith(".pfvector") or not os.path.isfile(p):
                continue
            if _key(p).startswith(_key(root) + os.sep):          # el dibujo ya es de la copia; faltan sus capas de pintura
                if pkg == "tattoo":                              # su `duplicate` ya las separa
                    continue
                import vector_model as VM
                doc = VM.load(p)
                if not self._pixels(doc, p):
                    continue
                VM.save(doc, p)
            else:
                rec["path"] = self.linked(p)
            if "mtime" in rec:
                st = os.stat(rec["path"])
                rec["mtime"], rec["size"] = st.st_mtime, st.st_size
            touched = True
        if touched:
            store.save(self.cfg, d)

    def _away(self, d: dict) -> bool:
        """La pieza de FORMS y la figura de SCULPT de una joya: la copia lleva las suyas."""
        from forms import store as FST
        from sculpt import store as SST
        for k, st in (("forms", FST.STORE), ("sculpt", SST.STORE)):
            x = d["away"].get(k)
            to = self.linked(st.path_of(self.cfg, x["id"])) if x else ""
            if to:
                x["id"] = _doc_id(to)
            elif x:
                d["away"].pop(k)
        return bool(d["away"])


class _Tattoo:
    """`tattoo.store` con la forma del almacén común."""

    def __init__(self, m):
        self.m = m

    def __getattr__(self, k):
        return getattr(self.m, k)

    def new_id(self) -> str:
        import tattoo.model as TM
        return TM.new_id("tp")


def _names(folder: str, ext: str) -> list[str]:
    out = []
    for n in os.listdir(folder) if os.path.isdir(folder) else ():
        if n.lower().endswith(ext):
            try:
                with open(os.path.join(folder, n), encoding="utf-8") as f:
                    out.append(str(json.load(f).get("name") or ""))
            except (OSError, ValueError, AttributeError):
                continue
    return out
