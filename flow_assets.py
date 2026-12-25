"""FLOW · COLLECTIONS: biblioteca de recursos de todo PhootFlow, colecciones y vínculos (sin Qt).

La biblioteca (`%APPDATA%\\PhootFlow\\flow\\biblioteca.json`) guarda REFERENCIAS a los archivos, no copias:

    {"assets": {id: recurso}, "collections": [{"id", "name", "parent", "items": [ids]}],
     "smart": [{"id", "name", "rules": {...}}], "brands": [marca]}

Un recurso: {"id", "kind", "module", "path", "name", "added", "mtime", "size", "tags", "favorite", "rating",
"meta"}. El id sale de la ruta (`asset_id`), así volver a leer una sesión no duplica nada.

- kind: photo (RAW, JPG, TIFF…), image (PNG/WebP con transparencia, recortes), vector (documento de VECTOR o
  SVG), design (diseño de GRAPHICS), video, font.
- module: de dónde viene: events (fotos de la sesión, la editada de «Entrega/Color» si existe), studio (exportadas
  en «<carpeta>/Studio»), edits («<carpeta>/Edits»), graphics (`diseños/*.json`), vector (`vectores/*.pfvector`),
  file (importado a mano) o flow.

Vínculos: al colocar un recurso en un documento se copia su ficha a `doc["assets"]` con el tamaño y la fecha de
ese momento. `link_status` compara con el archivo actual: «ok», «modified» (cambió en su módulo: p. ej. el logo
se retocó en VECTOR) o «missing»; `update_link` acepta el cambio y `relink` lo apunta a otro archivo.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import graphics_engine as G

RAW_EXT = {".arw", ".srf", ".sr2", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".raf", ".dng", ".orf", ".rw2", ".raw",
           ".pef", ".srw", ".x3f", ".3fr", ".iiq", ".rwl", ".erf", ".kdc", ".mef", ".mos"}
PHOTO_EXT = {".jpg", ".jpeg", ".jpe", ".jfif", ".tif", ".tiff", ".heic", ".heif", ".hif", ".avif", ".bmp"} | RAW_EXT
IMAGE_EXT = {".png", ".webp", ".gif"}
VECTOR_EXT = {".pfvector", ".svg"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
FONT_EXT = {".ttf", ".otf"}
KINDS = {"photo": "Fotos", "image": "Imágenes", "vector": "Vectores", "design": "Diseños", "video": "Vídeos",
         "font": "Tipografías"}
MODULES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
           "file": "Importados", "flow": "Flow"}


# ------------------------------------------------------------------ recursos

def asset_id(path: str) -> str:
    return "a" + hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8")).hexdigest()[:12]


def kind_for(path: str) -> str | None:
    ext = os.path.splitext(path)[1].lower()
    if ext in PHOTO_EXT:
        return "photo"
    if ext in IMAGE_EXT:
        return "image"
    if ext in VECTOR_EXT:
        return "vector"
    if ext in VIDEO_EXT:
        return "video"
    if ext in FONT_EXT:
        return "font"
    if ext == ".json" and _is_design(path):
        return "design"
    return None


def _is_design(path: str) -> bool:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return isinstance(d, dict) and "elements" in d and "w" in d and "h" in d
    except (OSError, ValueError):
        return False


def _stat(path: str) -> tuple[float, int]:
    try:
        st = os.stat(path)
        return round(st.st_mtime, 3), int(st.st_size)
    except OSError:
        return 0.0, -1


def asset_record(path: str, module: str = "file", kind: str | None = None, name: str = "", **meta) -> dict:
    path = os.path.abspath(path)
    kind = kind or kind_for(path) or "image"
    mtime, size = _stat(path)
    return {"id": asset_id(path), "kind": kind, "module": module, "path": path,
            "name": name or os.path.basename(path), "added": time.time(), "mtime": mtime, "size": size,
            "tags": [], "favorite": False, "rating": 0, "meta": meta}


def link_status(rec: dict) -> str:
    """«ok», «modified» o «missing» comparando la ficha con el archivo de ahora."""
    if not rec.get("path") or not os.path.exists(rec["path"]):
        return "missing"
    mtime, size = _stat(rec["path"])
    return "ok" if (abs(mtime - float(rec.get("mtime", 0))) < 0.01 and size == rec.get("size")) else "modified"


# ------------------------------------------------------------------ biblioteca

class Library:
    """Biblioteca de FLOW en disco. Todos los cambios se guardan al momento (escritura atómica)."""

    def __init__(self, cfg_dir: str):
        self.dir = os.path.join(cfg_dir, "flow")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "biblioteca.json")
        self.data = {"assets": {}, "collections": [], "smart": [], "brands": []}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    from storage import paths as SP
                    SP.fix_doc(d, cfg_dir)      # rutas de otro equipo, solo en memoria (D-437)
                    for k in self.data:
                        if isinstance(d.get(k), type(self.data[k])):
                            self.data[k] = d[k]
            except (OSError, ValueError):
                # biblioteca dañada: se aparta (no se pierde) y se empieza de nuevo
                try:
                    os.replace(self.path, self.path + f".dañada-{int(time.time())}")
                except OSError:
                    pass

    @property
    def assets(self) -> dict:
        return self.data["assets"]

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.path)

    # ---------------------------------------------------------- añadir
    def add(self, rec: dict, save: bool = True) -> dict:
        """Añade o actualiza (misma ruta = mismo id): conserva etiquetas, favoritos y valoración."""
        old = self.assets.get(rec["id"])
        if old:
            for k in ("tags", "favorite", "rating", "added"):
                rec[k] = old.get(k, rec[k])
            rec["meta"] = dict(old.get("meta") or {}, **(rec.get("meta") or {}))
        self.assets[rec["id"]] = rec
        if save:
            self.save()
        return rec

    def add_many(self, recs: list[dict]) -> list[dict]:
        out = [self.add(r, save=False) for r in recs]
        self.save()
        return out

    def import_files(self, paths: list[str]) -> list[dict]:
        recs = []
        for p in paths:
            if os.path.isdir(p):
                for dp, _, names in os.walk(p):
                    if ".phootflow" in dp:
                        continue
                    recs += [asset_record(os.path.join(dp, n)) for n in sorted(names)
                             if kind_for(os.path.join(dp, n)) and not n.endswith(".json")]
            elif kind_for(p):
                recs.append(asset_record(p))
        return self.add_many(recs)

    def remove(self, ids) -> None:
        """Quita fichas de la biblioteca (los archivos no se tocan nunca)."""
        ids = set(ids)
        for i in ids:
            self.assets.pop(i, None)
        for c in self.data["collections"]:
            c["items"] = [i for i in c["items"] if i not in ids]
        self.save()

    # ---------------------------------------------------------- ecosistema
    def scan_folder(self, folder: str) -> dict:
        """Lee lo que han producido Events, Studio y Edits para la carpeta de sesión. Devuelve {módulo: n}."""
        out = {}
        if not folder or not os.path.isdir(folder):
            return out
        recs = scan_events(folder) + scan_studio(folder) + scan_edits(folder)
        self.add_many(recs)
        for r in recs:
            out[r["module"]] = out.get(r["module"], 0) + 1
        return out

    def scan_app(self, cfg_dir: str) -> dict:
        """Diseños de Graphics y vectores de VECTOR (comunes a todas las sesiones)."""
        recs = scan_graphics(cfg_dir) + scan_vector(cfg_dir)
        self.add_many(recs)
        out = {}
        for r in recs:
            out[r["module"]] = out.get(r["module"], 0) + 1
        return out

    def refresh(self) -> dict:
        """Vuelve a mirar fecha y tamaño de todos los archivos: {id: estado} de los que han cambiado."""
        changed = {}
        for rec in self.assets.values():
            st = link_status(rec)
            if st != "ok":
                changed[rec["id"]] = st
                if st == "modified":
                    rec["mtime"], rec["size"] = _stat(rec["path"])
        if changed:
            self.save()
        return changed

    # ---------------------------------------------------------- organizar
    def set_meta(self, ids, **kw) -> None:
        """favorite / rating / tags (lista) / add_tag / remove_tag / name."""
        for i in ids:
            r = self.assets.get(i)
            if not r:
                continue
            if "add_tag" in kw and kw["add_tag"] not in r["tags"]:
                r["tags"].append(kw["add_tag"])
            if "remove_tag" in kw and kw["remove_tag"] in r["tags"]:
                r["tags"].remove(kw["remove_tag"])
            for k in ("favorite", "rating", "tags", "name"):
                if k in kw:
                    r[k] = kw[k]
            if "rating" in kw and r["kind"] == "photo" and os.path.isfile(r["path"]):
                import ratings as RT   # valoración única: las estrellas de una foto son las de Studio
                RT.write(r["path"], rating=int(kw["rating"]))
        self.save()

    @staticmethod
    def rating_of(r: dict) -> int:
        """Estrellas del recurso: en las fotos con valoración en Studio, las de Studio (valoración única)."""
        if r.get("kind") == "photo" and r.get("path"):
            import ratings as RT
            if RT.has_marks(r["path"]):
                return RT.read(r["path"])["rating"]
        return int(r.get("rating", 0) or 0)

    def tags(self) -> list[str]:
        return sorted({t for r in self.assets.values() for t in r.get("tags", [])}, key=str.lower)

    def new_collection(self, name: str, parent: str | None = None, items=()) -> dict:
        c = {"id": "c" + hashlib.sha1(f"{name}{time.time()}".encode()).hexdigest()[:10], "name": name,
             "parent": parent, "items": list(dict.fromkeys(items))}
        self.data["collections"].append(c)
        self.save()
        return c

    def collection(self, cid: str) -> dict | None:
        return next((c for c in self.data["collections"] if c["id"] == cid), None)

    def add_to_collection(self, cid: str, ids) -> None:
        c = self.collection(cid)
        if c:
            c["items"] = list(dict.fromkeys(c["items"] + list(ids)))
            self.save()

    def remove_from_collection(self, cid: str, ids) -> None:
        c = self.collection(cid)
        if c:
            c["items"] = [i for i in c["items"] if i not in set(ids)]
            self.save()

    def delete_collection(self, cid: str) -> None:
        """Borra la colección y sus subcolecciones (los recursos siguen en la biblioteca)."""
        kill = {cid}
        grew = True
        while grew:
            more = {c["id"] for c in self.data["collections"] if c.get("parent") in kill}
            grew = not more <= kill
            kill |= more
        self.data["collections"] = [c for c in self.data["collections"] if c["id"] not in kill]
        self.save()

    def children(self, parent: str | None) -> list[dict]:
        return [c for c in self.data["collections"] if c.get("parent") == parent]

    def collection_items(self, cid: str, deep: bool = True) -> list[str]:
        c = self.collection(cid)
        if not c:
            return []
        ids = list(c["items"])
        if deep:
            for ch in self.children(cid):
                ids += self.collection_items(ch["id"], True)
        return [i for i in dict.fromkeys(ids) if i in self.assets]

    def new_smart(self, name: str, **rules) -> dict:
        s = {"id": "s" + hashlib.sha1(f"{name}{time.time()}".encode()).hexdigest()[:10], "name": name,
             "rules": rules}
        self.data["smart"].append(s)
        self.save()
        return s

    def delete_smart(self, sid: str) -> None:
        self.data["smart"] = [s for s in self.data["smart"] if s["id"] != sid]
        self.save()

    def smart_items(self, sid: str) -> list[dict]:
        s = next((s for s in self.data["smart"] if s["id"] == sid), None)
        return self.query(**s["rules"]) if s else []

    # ---------------------------------------------------------- buscar
    def query(self, text: str = "", kind: str = "", module: str = "", tag: str = "", favorite: bool = False,
              min_rating: int = 0, collection: str = "", since_days: float = 0.0, sort: str = "added") -> list[dict]:
        """Busca por texto (nombre, ruta, etiquetas), tipo, módulo, etiqueta, favoritos, valoración, colección y
        antigüedad. Orden: added (lo último primero), name, rating o score (de Events)."""
        items = (self.collection_items(collection) if collection else list(self.assets))
        words = [w for w in text.lower().split() if w]
        now = time.time()
        out = []
        for i in items:
            r = self.assets.get(i)
            if not r:
                continue
            if kind and r["kind"] != kind or module and r["module"] != module:
                continue
            if tag and tag not in r.get("tags", []):
                continue
            if favorite and not r.get("favorite") or min_rating and self.rating_of(r) < min_rating:
                continue
            if since_days and now - float(r.get("added", 0)) > since_days * 86400:
                continue
            if words:
                hay = " ".join([r["name"], r["path"], " ".join(r.get("tags", [])), MODULES.get(r["module"], ""),
                                KINDS.get(r["kind"], "")]).lower()
                if not all(w in hay for w in words):
                    continue
            out.append(r)
        key = {"name": lambda r: r["name"].lower(), "rating": lambda r: -self.rating_of(r),
               "score": lambda r: -float((r.get("meta") or {}).get("score", 0))}.get(
            sort, lambda r: -float(r.get("added", 0)))
        return sorted(out, key=key)

    def duplicates(self, ids=None) -> list[list[str]]:
        """Grupos de recursos repetidos: mismo contenido (tamaño + huella de los extremos del archivo) o, en fotos
        e imágenes, casi iguales (dHash a ≤ 4 bits)."""
        recs = [self.assets[i] for i in (ids or self.assets) if i in self.assets]
        parent = {r["id"]: r["id"] for r in recs}

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def join(a, b):
            parent[root(a)] = root(b)

        first: dict = {}
        for r in recs:   # copias exactas
            fp = quick_hash(r["path"])
            if fp:
                if fp in first:
                    join(r["id"], first[fp])
                else:
                    first[fp] = r["id"]
        hashes = []
        for r in recs:   # casi iguales (otro tamaño, otra compresión)
            if r["kind"] not in ("photo", "image"):
                continue
            h = (r.get("meta") or {}).get("dhash")
            if h is None:
                h = image_dhash(r["path"])
                if h is not None:
                    r.setdefault("meta", {})["dhash"] = h
            if h is not None:
                hashes.append((r["id"], int(h)))
        for k, (a, ha) in enumerate(hashes):
            for b, hb in hashes[k + 1:]:
                if bin(ha ^ hb).count("1") <= 4:
                    join(a, b)
        groups: dict = {}
        for r in recs:
            groups.setdefault(root(r["id"]), []).append(r["id"])
        return [g for g in groups.values() if len(g) > 1]

    # ---------------------------------------------------------- marcas (BRAND)
    def brands(self) -> list[dict]:
        return self.data["brands"]

    def brand(self, bid: str) -> dict | None:
        return next((b for b in self.data["brands"] if b["id"] == bid), None)

    def save_brand(self, b: dict) -> dict:
        b.setdefault("id", "b" + hashlib.sha1(f"{b.get('name', '')}{time.time()}".encode()).hexdigest()[:10])
        for k, v in new_brand("").items():
            b.setdefault(k, v)
        self.data["brands"] = [x for x in self.data["brands"] if x["id"] != b["id"]] + [b]
        self.save()
        return b

    def delete_brand(self, bid: str) -> None:
        self.data["brands"] = [b for b in self.data["brands"] if b["id"] != bid]
        self.save()


# ------------------------------------------------------------------ lectores de cada módulo

def scan_events(folder: str) -> list[dict]:
    """Fotos de la sesión de Events (con su análisis si lo hay: puntuación, conservada, editada)."""
    import graphics_magic as M
    out = []
    for i, ph in enumerate(M.session_photos(folder)):
        out.append(asset_record(ph["path"], "events", "photo", ph["name"], session=folder, order=i,
                                score=ph.get("score", 0.0), keep=ph.get("keep", True), edited=ph.get("edited"),
                                thumb=ph.get("thumb", ""), crop=ph.get("crop")))
    return out


def _scan_dir(d: str, module: str, folder: str) -> list[dict]:
    if not os.path.isdir(d):
        return []
    return [asset_record(os.path.join(d, n), module, session=folder) for n in sorted(os.listdir(d))
            if kind_for(os.path.join(d, n)) in ("photo", "image")]


def scan_studio(folder: str) -> list[dict]:
    """Fotos exportadas desde Studio (`<carpeta>/Studio`)."""
    return _scan_dir(os.path.join(folder, "Studio"), "studio", folder)


def scan_edits(folder: str) -> list[dict]:
    """Retoques y composiciones exportados desde Edits (`<carpeta>/Edits`)."""
    return _scan_dir(os.path.join(folder, "Edits"), "edits", folder)


def scan_graphics(cfg_dir: str) -> list[dict]:
    d = os.path.join(cfg_dir, "diseños")
    out = []
    if os.path.isdir(d):
        for p, des in G.list_designs(d):
            if os.path.basename(p) == "marca.json":
                continue
            out.append(asset_record(p, "graphics", "design", des.get("name") or "Diseño",
                                    w=des["w"], h=des["h"], pages=len(des.get("pages") or [1])))
        cut = os.path.join(d, "recortes")
        out += _scan_dir(cut, "graphics", "")
    return out


def scan_vector(cfg_dir: str) -> list[dict]:
    d = os.path.join(cfg_dir, "vectores")
    out = []
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n.endswith(".pfvector"):
                p = os.path.join(d, n)
                name = os.path.splitext(n)[0]
                try:
                    with open(p, encoding="utf-8") as f:
                        name = json.load(f).get("name") or name
                except (OSError, ValueError):
                    pass
                out.append(asset_record(p, "vector", "vector", name))
    return out


# ------------------------------------------------------------------ huellas

def quick_hash(path: str, chunk: int = 65536) -> str:
    """Huella barata: tamaño + SHA-1 del principio y del final del archivo."""
    try:
        size = os.path.getsize(path)
        h = hashlib.sha1(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(chunk))
            if size > 2 * chunk:
                f.seek(-chunk, os.SEEK_END)
                h.update(f.read(chunk))
        return h.hexdigest()
    except OSError:
        return ""


def image_dhash(path: str) -> int | None:
    """dHash de 64 bits (lo mismo que usa Events). Los RAW salen por su JPEG incrustado."""
    import cv2
    import numpy as np
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in RAW_EXT:
            from studio import quick_thumb
            buf = np.frombuffer(quick_thumb(path, 256) or b"", np.uint8)
            g = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf.size else None
        else:
            g = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_4)
    except Exception:
        return None
    if g is None or not g.size:
        return None
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    bits = (s[:, 1:] > s[:, :-1]).flatten()
    return int(sum(1 << k for k, b in enumerate(bits) if b))


# ------------------------------------------------------------------ vínculos dentro de un documento

def place(doc: dict, rec: dict) -> str:
    """Registra el recurso en el documento (copia de su ficha con la fecha y el tamaño de ahora)."""
    snap = {k: rec[k] for k in ("id", "kind", "module", "path", "name", "mtime", "size") if k in rec}
    snap["mtime"], snap["size"] = _stat(rec["path"])
    snap["embedded"] = bool(rec.get("embedded"))
    doc["assets"][rec["id"]] = snap
    return rec["id"]


def check_links(doc: dict) -> dict:
    """{id: estado} de los recursos del documento que no están «ok»."""
    return {aid: st for aid, rec in doc["assets"].items() if (st := link_status(rec)) != "ok"}


def update_link(doc: dict, aid: str) -> None:
    """Acepta la versión actual del archivo vinculado (lo que cambió en su módulo pasa al documento)."""
    rec = doc["assets"].get(aid)
    if rec:
        rec["mtime"], rec["size"] = _stat(rec["path"])


def relink(doc: dict, aid: str, new_path: str) -> None:
    """Apunta el recurso a otro archivo (movido o sustituido); los elementos que lo usan lo siguen."""
    rec = doc["assets"].get(aid)
    if not rec:
        return
    rec["path"] = os.path.abspath(new_path)
    rec["mtime"], rec["size"] = _stat(rec["path"])
    if rec["kind"] in ("photo", "image"):
        for pg in doc["pages"] + doc["masters"]:
            for e in pg["elements"]:
                if e.get("asset") == aid:
                    e["path"] = rec["path"]


def embed(doc: dict, aid: str, folder: str) -> str:
    """Incrusta: copia el archivo a la carpeta de recursos del documento y deja de depender del original."""
    import shutil
    rec = doc["assets"][aid]
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, aid + os.path.splitext(rec["path"])[1].lower())
    if not os.path.exists(dst):
        shutil.copy2(rec["path"], dst)
    relink(doc, aid, dst)
    rec["embedded"] = True
    return dst


def unused_assets(doc: dict) -> list[str]:
    used = {e["asset"] for pg in doc["pages"] + doc["masters"] for e in pg["elements"] if e.get("asset")}
    return [a for a in doc["assets"] if a not in used]


# ------------------------------------------------------------------ marcas

def new_brand(name: str) -> dict:
    """Identidad visual: logotipos y variantes (ids de recursos), paleta, tipografías, iconos, patrones y notas
    de uso. Sus recursos son de la biblioteca: los mismos que usan GRAPHICS, VECTOR y los documentos."""
    return {"name": name, "logos": [], "colors": [], "fonts": {"title": "", "body": ""}, "icons": [],
            "patterns": [], "notes": "", "created": time.time()}


def brand_from_graphics(cfg_dir: str, name: str = "Marca de Graphics") -> dict:
    """Marca a partir del kit de Graphics (`diseños/marca.json`: colors, title_font, body_font, logos).
    Los logotipos van en `_logo_paths` para que quien la guarde los añada a la biblioteca."""
    kit = G.load_brand(cfg_dir)
    b = new_brand(name)
    b["colors"] = list(dict.fromkeys(kit.get("colors") or []))
    fonts = kit.get("fonts") or {}
    b["fonts"] = {"title": kit.get("title_font") or fonts.get("title", ""),
                  "body": kit.get("body_font") or fonts.get("body", "")}
    logos = [q for q in (kit.get("logos") or []) + ([kit["logo"]] if kit.get("logo") else []) if os.path.exists(q)]
    b["_logo_paths"] = list(dict.fromkeys(logos))
    b["logos"] = [asset_record(q, "graphics")["id"] for q in b["_logo_paths"]]
    return b
