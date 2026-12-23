"""Tablero de referencias de un proyecto (sin Qt). Decisiones de David R-1, R-3, R-5 y R-6.

Dónde vive (R-1): `<proyecto>/.phootflow/referencias/` (`board_root(proyecto)`); sin carpeta propia,
`%APPDATA%\\PhootFlow\\referencias\\` (`board_root(None, cfg)`). Ahí van `referencias.json` y los archivos
**copiados**: lo pegado (`add_bytes`) o descargado (`add_url`). Lo que ya está en el disco se **enlaza**
(`add_file`): nunca se copia, se mueve ni se borra; si cambia o desaparece, `status` lo dice.

Ficha = {id, kind image|note|color, file (nombre dentro del tablero si `copied`, si no ruta absoluta), copied, sha,
w, h, title, source {url, site, author}, ref_only (R-5: «Solo referencia», sí por defecto), tags, notes, label
(color de etiqueta, `LABELS`), palette, content (etiquetas de `library.content`), text (nota), color (muestra),
pos {x, y, w, rot, z} del Tablero, uses [{doc, mode, at}], added}. El tablero guarda también `view` («list» por
defecto o «board», R-6) y un registro `log` de lo que importa (quitar la marca, colocar).

Colocar en un diseño (R-5, `place`): `CALCO` = como calco bajo el lienzo (no se exporta), `OWN` = «Es mía: usarla»
(quita la marca y queda en el registro), `NONE` = no ponerla. Exportar y compartir preguntan con `is_ref_only` /
`split_shareable` (lo marcado nunca sale).

Índice de tableros en `%APPDATA%\\PhootFlow\\referencias\\tableros.json` (para «De otros proyectos…» y LIBRARY).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid

from references import fetch as RF
from references import palette as RP

SCHEMA = 1
SUBDIR = os.path.join(".phootflow", "referencias")
FILE = "referencias.json"
INDEX = "tableros.json"
REMOVED = ".quitadas"
LABELS = ("", "red", "orange", "yellow", "green", "blue", "purple", "gray")
KINDS = ("image", "note", "color")
VIEWS = ("list", "board")
CALCO, OWN, NONE = "calco", "own", "none"
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".heic", ".heif")
EDITABLE = ("title", "tags", "notes", "label", "text", "color", "pos")
LOG_MAX = 500


class RefError(Exception):
    pass


def global_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "referencias")


def board_root(project: str | None, cfg_dir: str) -> str:
    """Carpeta del tablero: la del proyecto o, sin proyecto, la de PhootFlow."""
    if project:
        return os.path.join(os.path.abspath(project), SUBDIR)
    return global_dir(cfg_dir)


def sha_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        bad = path + ".dañado"
        try:
            os.replace(path, bad)
        except OSError:
            pass
        return None


def _hide(path: str) -> None:
    """Oculta la carpeta .phootflow en Windows, como el resto de PhootFlow (sin fallar fuera de Windows)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x02)
    except Exception:  # noqa: BLE001
        pass


def _image_size(path: str) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return int(im.width), int(im.height)
    except Exception:  # noqa: BLE001
        return 0, 0


def _clean_item(it: dict) -> dict | None:
    if not isinstance(it, dict) or it.get("kind") not in KINDS or not it.get("id"):
        return None
    d = dict(it)
    d.setdefault("file", "")
    d["copied"] = bool(d.get("copied"))
    d.setdefault("sha", "")
    d.setdefault("title", "")
    src = d.get("source") if isinstance(d.get("source"), dict) else {}
    d["source"] = {"url": str(src.get("url") or ""), "site": str(src.get("site") or ""),
                   "author": str(src.get("author") or "")}
    d["ref_only"] = bool(d.get("ref_only", True))
    d["tags"] = [str(t) for t in d.get("tags") or [] if str(t).strip()]
    d.setdefault("notes", "")
    d["label"] = d.get("label") if d.get("label") in LABELS else ""
    d["palette"] = [str(c) for c in d.get("palette") or []]
    d["content"] = [str(c) for c in d.get("content") or []]
    d.setdefault("text", "")
    d.setdefault("color", "")
    pos = d.get("pos") if isinstance(d.get("pos"), dict) else {}
    d["pos"] = {"x": float(pos.get("x", 0)), "y": float(pos.get("y", 0)), "w": float(pos.get("w", 240)),
                "rot": float(pos.get("rot", 0)), "z": int(pos.get("z", 0))}
    d["uses"] = [u for u in d.get("uses") or [] if isinstance(u, dict)]
    d.setdefault("added", time.time())
    return d


class Board:
    """Un tablero (el de un proyecto o el general). `open` lo lee o lo crea vacío (sin escribir hasta `save`)."""

    def __init__(self, root: str, project: str = "", cfg_dir: str = ""):
        self.root = os.path.abspath(root)
        self.project = os.path.abspath(project) if project else ""
        self.cfg = cfg_dir
        self.data = {"schema": SCHEMA, "id": uuid.uuid4().hex[:12], "project": self.project,
                     "name": os.path.basename(self.project) if self.project else "Mis referencias",
                     "view": "list", "items": [], "log": []}

    # ------------------------------------------------------------------ abrir y guardar
    @classmethod
    def open(cls, project: str | None, cfg_dir: str) -> "Board":
        b = cls(board_root(project, cfg_dir), project or "", cfg_dir)
        d = _read_json(b.path)
        if isinstance(d, dict):
            for k, v in d.items():
                if k != "items":
                    b.data[k] = v
            b.data["items"] = [x for x in (_clean_item(i) for i in d.get("items") or []) if x]
            if b.data.get("view") not in VIEWS:
                b.data["view"] = "list"
        return b

    @property
    def path(self) -> str:
        return os.path.join(self.root, FILE)

    @property
    def items(self) -> list[dict]:
        return self.data["items"]

    @property
    def name(self) -> str:
        return self.data.get("name") or "Referencias"

    def save(self) -> None:
        _write_json(self.path, self.data)
        if self.project:
            _hide(os.path.join(self.project, ".phootflow"))
        if self.cfg:
            register(self.cfg, self)

    def get(self, rid: str) -> dict:
        it = next((i for i in self.items if i["id"] == rid), None)
        if it is None:
            raise RefError("Esa referencia ya no está en el tablero")
        return it

    def _log(self, what: str, rid: str = "", detail: str = "") -> None:
        log = self.data.setdefault("log", [])
        log.append({"at": time.time(), "what": what, "id": rid, "detail": detail})
        del log[:-LOG_MAX]

    # ------------------------------------------------------------------ rutas y estado
    def path_of(self, it: dict) -> str:
        if it.get("kind") != "image" or not it.get("file"):
            return ""
        return os.path.join(self.root, it["file"]) if it["copied"] else it["file"]

    def status(self, it: dict) -> str:
        """ok, missing (no está) o modified (el enlazado cambió desde que se añadió). Notas y colores: ok."""
        p = self.path_of(it)
        if it.get("kind") != "image":
            return "ok"
        if not p or not os.path.isfile(p):
            return "missing"
        if it.get("sha") and not it["copied"]:
            try:
                st = os.stat(p)
                if (round(st.st_mtime, 3), st.st_size) != tuple(it.get("stamp") or ()):
                    if sha_file(p) != it["sha"]:
                        return "modified"
                    it["stamp"] = [round(st.st_mtime, 3), st.st_size]
            except OSError:
                return "missing"
        return "ok"

    def _find_sha(self, sha: str) -> dict | None:
        return next((i for i in self.items if i.get("sha") == sha and i["kind"] == "image"), None)

    def _new(self, kind: str, **kw) -> dict:
        z = max((i["pos"]["z"] for i in self.items), default=0) + 1
        n = len(self.items)
        it = _clean_item({"id": uuid.uuid4().hex[:10], "kind": kind, "added": time.time(),
                          "pos": {"x": 40 + (n % 5) * 260, "y": 40 + (n // 5) * 220, "w": 240, "z": z}, **kw})
        self.items.append(it)
        return it

    def _fill_image(self, it: dict) -> dict:
        p = self.path_of(it)
        it["w"], it["h"] = _image_size(p)
        it["palette"] = RP.palette(p)
        try:
            st = os.stat(p)
            it["stamp"] = [round(st.st_mtime, 3), st.st_size]
        except OSError:
            pass
        return it

    # ------------------------------------------------------------------ añadir
    def add_file(self, path: str, source: dict | None = None, title: str = "") -> dict:
        """Enlaza una imagen que ya está en el disco (no se copia). Si ya estaba, devuelve la misma ficha."""
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            raise RefError("El archivo no existe")
        if os.path.splitext(path)[1].lower() not in IMAGE_EXT and not RF.kind_of(_head(path)):
            raise RefError("No es una imagen")
        sha = sha_file(path)
        old = self._find_sha(sha)
        if old:
            return old
        inside = os.path.normcase(os.path.dirname(path)) == os.path.normcase(self.root)
        it = self._new("image", file=os.path.basename(path) if inside else path, copied=inside, sha=sha,
                       title=title or os.path.splitext(os.path.basename(path))[0], source=source or {})
        self._fill_image(it)
        self._log("add", it["id"], "enlazada" if not inside else "copiada")
        return it

    def add_bytes(self, data: bytes, name: str = "", source: dict | None = None, kind: str | None = None) -> dict:
        """Copia al tablero una imagen pegada o descargada (R-1). Mismo contenido = la misma ficha."""
        kind = kind or RF.kind_of(data[:32])
        if not kind:
            raise RefError("Lo pegado no es una imagen")
        sha = hashlib.sha256(data).hexdigest()
        old = self._find_sha(sha)
        if old:
            return old
        os.makedirs(self.root, exist_ok=True)
        fname = sha[:16] + RF.EXT.get(kind, ".img")
        dest = os.path.join(self.root, fname)
        if not os.path.isfile(dest):
            tmp = dest + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, dest)
        base = os.path.splitext(os.path.basename(name or ""))[0]
        it = self._new("image", file=fname, copied=True, sha=sha, title=base or "Referencia", source=source or {})
        self._fill_image(it)
        self._log("add", it["id"], "copiada")
        return it

    def add_url(self, url: str, author: str = "", downloader=None) -> dict:
        """Descarga y copia una imagen (http(s), límite de tamaño, solo imágenes: `references.fetch`)."""
        data, kind, final = (downloader or RF.download)(url)
        name = os.path.basename(final.split("?")[0])
        return self.add_bytes(data, name, {"url": url, "site": RF.site_of(final), "author": author}, kind)

    def add_note(self, text: str) -> dict:
        it = self._new("note", text=text, ref_only=True)
        self._log("add", it["id"], "nota")
        return it

    def add_color(self, color: str, title: str = "") -> dict:
        c = color.lower()
        if not (len(c) == 7 and c[0] == "#" and all(ch in "0123456789abcdef" for ch in c[1:])):
            raise RefError("Color no válido")
        it = self._new("color", color=c, title=title or c, palette=[c])
        self._log("add", it["id"], "color")
        return it

    # ------------------------------------------------------------------ cambiar
    def update(self, rid: str, **fields) -> dict:
        it = self.get(rid)
        for k, v in fields.items():
            if k not in EDITABLE:
                raise RefError(f"No se puede cambiar «{k}»")
            if k == "label" and v not in LABELS:
                raise RefError("Color de etiqueta no válido")
            if k == "pos":
                it["pos"].update({kk: vv for kk, vv in v.items() if kk in it["pos"]})
            elif k == "tags":
                it["tags"] = list(dict.fromkeys(str(t).strip() for t in v if str(t).strip()))
            else:
                it[k] = v
        return it

    def set_source(self, rid: str, url: str = "", author: str = "") -> dict:
        it = self.get(rid)
        if url:
            RF.check_url(url)
        it["source"].update({"url": url, "site": RF.site_of(url) if url else "", "author": author})
        return it

    def set_view(self, view: str) -> None:
        if view in VIEWS:
            self.data["view"] = view

    def mark_own(self, rid: str, doc: str = "", by: str = "") -> dict:
        """«Es mía: usarla»: quita la marca «Solo referencia» y queda en el registro (R-5)."""
        it = self.get(rid)
        if it["ref_only"]:
            it["ref_only"] = False
            self._log("own", rid, f"{by or 'usuario'} · {doc}".strip(" ·"))
        return it

    def mark_reference(self, rid: str) -> dict:
        it = self.get(rid)
        if not it["ref_only"]:
            it["ref_only"] = True
            self._log("ref_only", rid)
        return it

    def place(self, rid: str, choice: str, doc: str = "") -> str | None:
        """Lo que se pondrá en el diseño: CALCO (calco bajo el lienzo), OWN (quita la marca) o None (no ponerla)."""
        it = self.get(rid)
        if choice == NONE:
            return None
        if choice not in (CALCO, OWN):
            raise RefError("Elección no válida")
        if choice == OWN:
            self.mark_own(rid, doc)
        it["uses"].append({"doc": doc, "mode": choice, "at": time.time()})
        self._log("place", rid, f"{choice} · {doc}")
        return choice

    def remove(self, rid: str) -> None:
        """Quita la ficha. Un archivo copiado se aparta a `.quitadas` (nunca se borra); uno enlazado no se toca."""
        it = self.get(rid)
        self.items.remove(it)
        if it.get("copied") and it.get("file"):
            p = os.path.join(self.root, it["file"])
            if os.path.isfile(p) and not any(i.get("file") == it["file"] and i["copied"] for i in self.items):
                os.makedirs(os.path.join(self.root, REMOVED), exist_ok=True)
                dest = os.path.join(self.root, REMOVED, it["file"])
                if os.path.exists(dest):
                    dest = os.path.join(self.root, REMOVED, f"{int(time.time())}-{it['file']}")
                shutil.move(p, dest)
        self._log("remove", rid)

    def adopt(self, it: dict, other: "Board") -> dict:
        """Trae a este tablero una ficha de otro («De otros proyectos…»): la imagen se enlaza donde está."""
        if it["kind"] == "image":
            p = other.path_of(it)
            new = self.add_file(p, dict(it["source"]), it.get("title", ""))
        elif it["kind"] == "color":
            new = self.add_color(it["color"], it.get("title", ""))
        else:
            new = self.add_note(it.get("text", ""))
        for k in ("tags", "notes", "label", "content"):
            if it.get(k) and not new.get(k):
                new[k] = list(it[k]) if isinstance(it[k], list) else it[k]
        new["ref_only"] = new["ref_only"] and it["ref_only"]
        return new

    # ------------------------------------------------------------------ IA local (R-4)
    def tag(self, tagger, rid: str | None = None) -> int:
        """Etiquetas de contenido con CLIP local (`library.content.Tagger`); solo las imágenes sin etiquetar."""
        from library import content as CT
        n = 0
        for it in self.items:
            if it["kind"] != "image" or (rid and it["id"] != rid) or (it["content"] and not rid):
                continue
            rgb = CT.load_small(self.path_of(it))
            if rgb is None:
                continue
            it["content"] = [k for k, _p in tagger.labels(rgb)]
            n += 1
        return n

    def similar(self, rid: str, limit: int = 12) -> list[tuple[dict, float]]:
        return RP.similar(self.items, rid, limit)

    # ------------------------------------------------------------------ buscar y reglas
    def find(self, text: str = "", tag: str = "", label: str = "") -> list[dict]:
        t = _norm(text)
        out = []
        for it in self.items:
            if label and it["label"] != label:
                continue
            if tag and _norm(tag) not in [_norm(x) for x in it["tags"] + it["content"]]:
                continue
            if t and t not in _norm(" ".join([it["title"], it["notes"], it["text"], it["source"]["site"],
                                              it["source"]["author"], " ".join(it["tags"]),
                                              " ".join(it["content"])])):
                continue
            out.append(it)
        return out

    def ref_only_paths(self) -> set[str]:
        return {os.path.normcase(os.path.abspath(self.path_of(i))) for i in self.items
                if i["kind"] == "image" and i["ref_only"] and self.path_of(i)}


def _head(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(32)
    except OSError:
        return b""


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


# ---------------------------------------------------------------------- índice de tableros
def _index_path(cfg_dir: str) -> str:
    return os.path.join(global_dir(cfg_dir), INDEX)


def register(cfg_dir: str, board: Board) -> None:
    p = _index_path(cfg_dir)
    d = _read_json(p) or {}
    rows = [r for r in d.get("boards") or [] if isinstance(r, dict)
            and os.path.normcase(r.get("root", "")) != os.path.normcase(board.root)]
    rows.append({"root": board.root, "project": board.project, "name": board.name, "updated": time.time()})
    _write_json(p, {"schema": SCHEMA, "boards": rows})


def boards(cfg_dir: str) -> list[Board]:
    """Todos los tableros conocidos que siguen existiendo (el general incluido si tiene algo)."""
    d = _read_json(_index_path(cfg_dir)) or {}
    out, seen = [], set()
    for r in d.get("boards") or []:
        root = r.get("root") or ""
        key = os.path.normcase(root)
        if key in seen or not os.path.isfile(os.path.join(root, FILE)):
            continue
        seen.add(key)
        b = Board(root, r.get("project") or "", cfg_dir)
        loaded = Board.open(b.project or None, cfg_dir) if b.project else Board.open(None, cfg_dir)
        if os.path.normcase(loaded.root) == key:
            out.append(loaded)
    return out


def search_all(cfg_dir: str, text: str = "", tag: str = "", label: str = "", project: str = "",
               exclude: str = "") -> list[tuple[Board, dict]]:
    """«De otros proyectos…»: fichas de todos los tableros por texto, etiqueta, color de etiqueta y proyecto."""
    from library import private as PV
    out, hidden = [], PV.roots(cfg_dir)             # las de una sesión sensible no se ofrecen en otros proyectos
    for b in boards(cfg_dir):
        if PV.inside(b.root, hidden):
            continue
        if exclude and os.path.normcase(b.root) == os.path.normcase(os.path.abspath(exclude)):
            continue
        if project and _norm(project) not in _norm(b.name):
            continue
        out += [(b, it) for it in b.find(text, tag, label)]
    return out


def ref_only_paths(cfg_dir: str) -> set[str]:
    out: set[str] = set()
    for b in boards(cfg_dir):
        out |= b.ref_only_paths()
    return out


def is_ref_only(path: str, cfg_dir: str, known: set[str] | None = None) -> bool:
    """¿Es una referencia marcada «Solo referencia» de algún tablero? (exportar y compartir la omiten)."""
    known = ref_only_paths(cfg_dir) if known is None else known
    return os.path.normcase(os.path.abspath(path)) in known


def split_shareable(paths, cfg_dir: str) -> tuple[list[str], list[str]]:
    """(lo que se puede compartir, las referencias que no). Para el aviso «N referencias no se compartirán»."""
    known = ref_only_paths(cfg_dir)
    ok, refs = [], []
    for p in paths:
        (refs if is_ref_only(p, cfg_dir, known) else ok).append(p)
    return ok, refs


def omitted_text(n: int) -> str:
    return "" if n <= 0 else ("1 referencia no se compartirá" if n == 1 else f"{n} referencias no se compartirán")
