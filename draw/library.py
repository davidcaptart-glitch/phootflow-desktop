"""Biblioteca de pinceles (sin Qt): incluidos, propios, favoritos, recientes e importar/exportar `.pfbrush`.

- Incluidos: `assets/pinceles/*.json` (packs: `{"pack", "name", "license", "brushes": [...]}`).
- Propios: `<cfg>\\pinceles\\<id>.json`, uno por pincel; uno con el id de un incluido lo sustituye (borrarlo lo
  restaura), como en Academy. Puntas y granos de imagen de los propios: `<cfg>\\pinceles\\recursos\\<sha16>.<ext>`.
- Estado: `<cfg>\\pinceles\\_estado.json` (favoritos, recientes limitados a `RECENT`, el activo).
- `.pfbrush` / `.pfbrushpack`: zip con `pack.json` (`{"schema", "brushes"}`) y los PNG/JPG que nombran sus `src`
  (rutas relativas dentro del zip). Al importar: origen «importado», sin pisar ids (sufijo), recursos con su huella;
  nada fuera de la lista de extensiones, sin rutas que salgan del zip y con tamaño limitado.
"""
from __future__ import annotations

import hashlib
import json
import os
import trash
import re
import zipfile

from draw import brush as BR
from textos import claro

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN_DIR = os.path.join(HERE, "assets", "pinceles")
RECENT = 12
RES_EXT = (".png", ".jpg", ".jpeg")
MAX_RES = 8 * 1024 * 1024        # por recurso
MAX_PACK = 64 * 1024 * 1024      # el zip entero descomprimido
_ID_RE = re.compile(r"[^a-z0-9._-]+")


def safe_id(text: str) -> str:
    s = _ID_RE.sub("-", (text or "").strip().lower()).strip("-.")
    return s[:60] or "pincel"


class Library:
    def __init__(self, cfg_dir: str, builtin_dir: str = BUILTIN_DIR):
        self.dir = os.path.join(cfg_dir, "pinceles")
        self.res_dir = os.path.join(self.dir, "recursos")
        self.builtin_dir = builtin_dir
        self.builtin: dict[str, dict] = {}
        self.user: dict[str, dict] = {}
        self.packs: dict[str, str] = {}
        self.warnings: list[str] = []
        self.state = {"favorites": [], "recent": [], "active": ""}
        self.reload()

    # ---- carga
    def reload(self) -> None:
        self.builtin, self.user, self.warnings = {}, {}, []
        if os.path.isdir(self.builtin_dir):
            for f in sorted(os.listdir(self.builtin_dir)):
                if f.endswith(".json"):
                    self._load_pack(os.path.join(self.builtin_dir, f))
        if os.path.isdir(self.dir):
            for f in sorted(os.listdir(self.dir)):
                if not f.endswith(".json") or f.startswith("_"):
                    continue
                path = os.path.join(self.dir, f)
                try:
                    with open(path, encoding="utf-8") as fh:
                        b, warn = BR.clean(json.load(fh))
                except (OSError, ValueError) as e:
                    self.warnings.append(f"{f}: {claro(e)}")
                    self._quarantine(path)
                    continue
                if not b["id"]:
                    continue
                b.setdefault("origin", "propio")
                self.user[b["id"]] = b
                self.warnings += [f"{b['id']}: {w}" for w in warn]
        try:
            with open(os.path.join(self.dir, "_estado.json"), encoding="utf-8") as fh:
                st = json.load(fh)
            if isinstance(st, dict):
                self.state.update({k: st[k] for k in ("favorites", "recent", "active") if k in st})
        except (OSError, ValueError):
            pass

    def _load_pack(self, path: str) -> None:
        try:
            with open(path, encoding="utf-8") as fh:
                pk = json.load(fh)
        except (OSError, ValueError) as e:
            self.warnings.append(f"{os.path.basename(path)}: {claro(e)}")
            return
        pid = pk.get("pack") or os.path.splitext(os.path.basename(path))[0]
        self.packs[pid] = pk.get("name", pid)
        for raw in pk.get("brushes", []):
            b, warn = BR.clean(raw)
            if not b["id"]:
                continue
            b["origin"] = "incluido"
            b.setdefault("pack", pid)
            b.setdefault("license", pk.get("license", ""))
            self.builtin[b["id"]] = b
            self.warnings += [f"{b['id']}: {w}" for w in warn]

    def _quarantine(self, path: str) -> None:
        try:
            os.replace(path, path + ".dañado")
        except OSError:
            pass

    # ---- consultas
    def ids(self) -> list[str]:
        return list(dict.fromkeys(list(self.builtin) + list(self.user)))

    def raw(self, bid: str) -> dict | None:
        return self.user.get(bid) or self.builtin.get(bid)

    def get(self, bid: str) -> dict | None:
        """La definición completa (con su `based_on` resuelto) o None."""
        b = self.raw(bid)
        return None if b is None else BR.resolve(b, self.raw)

    def all(self) -> list[dict]:
        return [self.get(i) for i in self.ids()]

    def categories(self) -> list[str]:
        return sorted({b.get("category") or "Otros" for b in self.all()})

    def search(self, text: str = "", category: str = "", favorites: bool = False) -> list[dict]:
        t = (text or "").strip().lower()
        out = []
        for b in self.all():
            if category and (b.get("category") or "Otros") != category:
                continue
            if favorites and b["id"] not in self.state["favorites"]:
                continue
            hay = " ".join([b.get("name", ""), b.get("category", ""), " ".join(b.get("tags", []))]).lower()
            if t and t not in hay:
                continue
            out.append(b)
        return out

    def is_modified(self, bid: str) -> bool:
        """¿Es un incluido con copia propia encima?"""
        return bid in self.builtin and bid in self.user

    # ---- cambios
    def _write(self, b: dict) -> None:
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, safe_id(b["id"]) + ".json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(b, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def save(self, b: dict) -> dict:
        """Guarda un pincel propio (o la versión propia de un incluido). Devuelve lo guardado."""
        c, _ = BR.clean(b)
        if not c["id"]:
            c["id"] = self.new_id(c["name"])
        c["id"] = safe_id(c["id"])
        if c["id"] in self.builtin and c.get("origin") == "incluido":
            c["origin"] = "propio"
        c.setdefault("origin", "propio")
        self._write(c)
        self.user[c["id"]] = c
        return c

    def new_id(self, name: str) -> str:
        base = "mio." + safe_id(name)
        i, out = 2, base
        while out in self.builtin or out in self.user:
            out = f"{base}-{i}"
            i += 1
        return out

    def duplicate(self, bid: str, name: str | None = None) -> dict | None:
        b = self.get(bid)
        if b is None:
            return None
        c = dict(b)
        c.pop("based_on", None)
        c["name"] = name or f"{b['name']} (copia)"
        c["id"] = self.new_id(c["name"])
        c["origin"] = "propio"
        return self.save(c)

    def make_preset(self, base_id: str, name: str, over: dict) -> dict | None:
        """Preset = un pincel con `based_on` y solo lo que cambia (`over`)."""
        if self.raw(base_id) is None:
            return None
        return self.save({"id": self.new_id(name), "name": name, "based_on": base_id, "over": dict(over),
                          "category": (self.get(base_id) or {}).get("category", ""), "origin": "propio"})

    def delete(self, bid: str) -> bool:
        """Borra el propio (un incluido modificado vuelve a ser el de serie). Los incluidos no se borran."""
        if bid not in self.user:
            return False
        try:
            trash.remove(os.path.join(self.dir, safe_id(bid) + ".json"))
        except OSError:
            pass
        del self.user[bid]
        for k in ("favorites", "recent"):
            if bid not in self.builtin and bid in self.state[k]:
                self.state[k].remove(bid)
        self.save_state()
        return True

    # ---- estado
    def save_state(self) -> None:
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, "_estado.json")
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(self.state, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)

    def toggle_favorite(self, bid: str) -> bool:
        fav = self.state["favorites"]
        on = bid not in fav
        if on:
            fav.append(bid)
        else:
            fav.remove(bid)
        self.save_state()
        return on

    def used(self, bid: str) -> None:
        r = [x for x in self.state["recent"] if x != bid]
        self.state["recent"] = [bid] + r[:RECENT - 1]
        self.state["active"] = bid
        self.save_state()

    def recent(self) -> list[dict]:
        return [self.get(i) for i in self.state["recent"] if self.raw(i) is not None]

    # ---- recursos (puntas y granos de imagen)
    def add_resource(self, path: str) -> str:
        """Copia una imagen a `recursos\\<sha16>.<ext>` y devuelve la ruta nueva (sin duplicar)."""
        ext = os.path.splitext(path)[1].lower()
        if ext not in RES_EXT:
            raise ValueError("Las puntas y los granos son imágenes PNG o JPG")
        with open(path, "rb") as fh:
            data = fh.read()
        return self._store_resource(data, ext)

    def _store_resource(self, data: bytes, ext: str) -> str:
        if len(data) > MAX_RES:
            raise ValueError("La imagen es demasiado grande para una punta o un grano")
        os.makedirs(self.res_dir, exist_ok=True)
        out = os.path.join(self.res_dir, hashlib.sha256(data).hexdigest()[:16] + ext)
        if not os.path.exists(out):
            with open(out + ".tmp", "wb") as fh:
                fh.write(data)
            os.replace(out + ".tmp", out)
        return out

    # ---- .pfbrush
    def export(self, ids: list[str], path: str) -> int:
        """Escribe un `.pfbrush` (uno) o `.pfbrushpack` (varios) con sus recursos. Devuelve cuántos."""
        brushes, files = [], {}
        for bid in ids:
            b = self.get(bid)
            if b is None:
                continue
            b = json.loads(json.dumps(b))
            b.pop("based_on", None)
            for part in ("tip", "grain"):
                d = b.get(part)
                src = d.get("src") if isinstance(d, dict) else None
                if src and os.path.isfile(src):
                    name = "recursos/" + os.path.basename(src)
                    files[name] = src
                    d["src"] = name
            brushes.append(b)
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("pack.json", json.dumps({"schema": BR.SCHEMA, "brushes": brushes}, ensure_ascii=False,
                                               indent=1))
            for name, src in files.items():
                z.write(src, name)
        os.replace(tmp, path)
        return len(brushes)

    def import_file(self, path: str) -> list[dict]:
        """Importa un `.pfbrush`/`.pfbrushpack` o un pincel de otro programa (`draw.foreign`: .abr, Procreate,
        GIMP): devuelve los pinceles añadidos (nunca pisa uno que ya existe)."""
        from draw import foreign as FG
        if FG.is_foreign(path):
            return self.import_foreign(path)
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise ValueError("No es un paquete de pinceles de PhootFlow") from None
        with z:
            if sum(i.file_size for i in z.infolist()) > MAX_PACK:
                raise ValueError("El paquete de pinceles es demasiado grande")
            try:
                pk = json.loads(z.read("pack.json").decode("utf-8"))
            except KeyError:
                raise ValueError("No es un paquete de pinceles de PhootFlow (falta pack.json)") from None
            names = set(z.namelist())
            out = []
            for raw in pk.get("brushes", []):
                b, _ = BR.clean(raw)
                for part in ("tip", "grain"):
                    d = b.get(part)
                    src = d.get("src") if isinstance(d, dict) else None
                    if not src:
                        continue
                    ext = os.path.splitext(src)[1].lower()
                    norm = src.replace("\\", "/")
                    if norm not in names or ext not in RES_EXT or norm.startswith("/") or ".." in norm.split("/"):
                        d.pop("src", None)       # recurso que falta o no se admite: se queda sin él
                        if part == "tip":
                            d["kind"] = "round"
                        else:
                            b["grain"] = None
                        continue
                    d["src"] = self._store_resource(z.read(norm), ext)
                b.pop("based_on", None)
                bid = safe_id(b.get("id") or b.get("name"))
                if bid in self.builtin or bid in self.user:
                    bid = self.new_id(b.get("name") or bid)
                b["id"] = bid
                b["origin"] = "importado"
                out.append(self.save(b))
        return out


    def import_foreign(self, path: str) -> list[dict]:
        """Pinceles de Photoshop, Procreate o GIMP (`draw.foreign.read`): punta y grano a los recursos, pack = el
        nombre del archivo, «importado»."""
        from draw import foreign as FG
        pack = os.path.splitext(os.path.basename(path))[0]
        out = []
        for f in FG.read(path):
            b, _ = BR.clean(dict(f.brush, id="x", name=f.name or pack))
            if f.tip_png:
                b["tip"] = dict(b.get("tip") or {}, kind="image", src=self._store_resource(f.tip_png, ".png"))
            if f.grain_png and isinstance(b.get("grain"), dict):
                b["grain"] = dict(b["grain"], src=self._store_resource(f.grain_png, ".png"))
            elif not f.grain_png:
                b["grain"] = None
            b["id"] = self.new_id(f.name or pack)
            b["origin"] = "importado"
            b["pack"] = pack
            out.append(self.save(b))
        return out

def unused_resources(lib: Library) -> list[str]:
    """Recursos propios que ya no usa ningún pincel (para limpiar)."""
    used = set()
    for b in lib.user.values():
        for part in ("tip", "grain"):
            d = b.get(part)
            if isinstance(d, dict) and d.get("src"):
                used.add(os.path.normcase(os.path.abspath(d["src"])))
    if not os.path.isdir(lib.res_dir):
        return []
    return [p for p in (os.path.join(lib.res_dir, f) for f in os.listdir(lib.res_dir))
            if os.path.normcase(os.path.abspath(p)) not in used]

