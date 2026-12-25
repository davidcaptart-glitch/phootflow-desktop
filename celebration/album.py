"""CELEBRATION STUDIO, álbum desde la Selección (D-328, D-330; sin ventanas).

El álbum es un documento normal de FLOW (`flow\\documentos`), maquetado con el motor común (`flow_story`), así que se crea,
se cambia y se saca en PDF aquí sin tener FLOW; solo retocarlo a mano pide el módulo (`flow_reason`). En la celebración
solo va su apunte (`doc["albums"]`); lo demás, en el documento:

- `page["cel"]` = {kind cover|opener|photos, chapter (momento), geo (huella de los marcos, para saber si se retocó)};
- `doc["celebration"]` = {project, size, density, keys {recurso: clave de la foto}, sigs {clave: huella de su edición},
  seen (lo que había al hacerlo o al decir «Dejarlo así»)}.

Las fotos entran con su acabado (`portrait.delivery`): la entrega de Events tal cual o, si no la hay, un JPG a tamaño
completo en la carpeta del proyecto. Los originales no se tocan. Nada se rehace solo: `changes` dice qué ha cambiado."""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import time

import celebration.curation as CU
import celebration.delivery as CD
import celebration.model as CM
import flow_assets as FA
import flow_model as FM
import flow_store as FS
import flow_story as ST

SIZES = {"30x30": ("30 × 30 cm", "Cuadrado", "Álbum 30×30 cm"), "30x20": ("30 × 20 cm", "Apaisado", "Álbum apaisado 30×20 cm"),
         "20x20": ("20 × 20 cm", "Cuadrado pequeño", "Álbum 20×20 cm")}
STYLES = {"airy": ("Aireado", "una o dos por página"), "normal": ("Normal", "de dos a cuatro"),
          "dense": ("Muchas fotos", "tres o cuatro")}
MIN_MM, MAX_MM = 100, 600
TITLE_FONT = "Georgia"
UNDO = 40
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


class AlbumError(ValueError):
    pass


class Busy(AlbumError):
    """El álbum tiene cambios sin guardar en FLOW: aquí solo se mira."""


def nice_date(d: str) -> str:
    try:
        x = dt.date.fromisoformat(d)
    except ValueError:
        return ""
    return f"{x.day} de {MONTHS[x.month - 1]} de {x.year}"


def size_mm(size: str) -> tuple[float, float]:
    """«30x20» o «250x300mm» (a medida) → milímetros."""
    if size in SIZES:
        p = FM.preset(SIZES[size][2])
        return float(p[2]), float(p[3])
    try:
        w, h = (float(v) for v in size.removesuffix("mm").split("x"))
    except ValueError:
        raise AlbumError("Medida desconocida.") from None
    if not (MIN_MM <= min(w, h) and max(w, h) <= MAX_MM):
        raise AlbumError(f"El ancho y el alto van de {MIN_MM // 10} a {MAX_MM // 10} cm.")
    return w, h


def size_name(size: str) -> str:
    return SIZES[size][0] if size in SIZES else "{:g} × {:g} cm".format(*(v / 10 for v in size_mm(size)))


def blank(name: str, size: str) -> dict:
    if size in SIZES:
        d = FM.new_document(name, FM.MULTIPAGE, preset_name=SIZES[size][2])
    else:
        import graphics_engine as G
        w, h = size_mm(size)
        d = FM.new_document(name, FM.MULTIPAGE, w=w, h=h, unit="mm")
        m = G.mm_to_px(min(w, h) * 0.05)
        d["layout"].update(margins=[m] * 4, bleed=round(G.mm_to_px(3), 2), columns=1, spreads=True)
    return d


# ------------------------------------------------------------------ fotos
def _hash(path: str, drop=()) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        for k in drop:
            d.pop(k, None)
        return hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]
    except (OSError, ValueError, AttributeError):
        return ""


def signature(row: dict) -> str:
    """Huella del acabado de una foto. Las estrellas y el ♥ no son una edición."""
    import edits_engine as EE
    import ratings as RT
    how, src = CD.finished(row)
    try:
        s = os.stat(src)
        st = f"{s.st_size}-{s.st_mtime_ns}"
    except OSError:
        st = "falta"
    if how in ("edits", "studio"):
        folder = os.path.dirname(row["path"])
        st += _hash(RT.settings_path(row["path"]), RT.MARK_KEYS) + _hash(EE.doc_path(folder, row["path"]))
    return f"{how}:{st}"


def prepare(cfg: str, doc: dict, row: dict) -> tuple[str, str]:
    """(JPG acabado a tamaño completo, huella). La entrega de Events se usa donde está."""
    import celebration.store as CS
    import portrait.delivery as PD
    sig = signature(row)
    how, src = CD.finished(row)
    if how == "missing":
        raise AlbumError(f"No se encuentra «{row['name']}».")
    if how == "events":
        return src, sig
    d = os.path.join(CS.project_dir(cfg, doc["id"]), "album")
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, f"{row['stem']}-{hashlib.sha1((row['key'] + sig).encode()).hexdigest()[:10]}.jpg")
    if not os.path.isfile(out):
        tmp = out[:-4] + ".tmp.jpg"
        PD.render(row, tmp)
        os.replace(tmp, out)
    return out, sig


def prepare_all(cfg: str, doc: dict, rows: list[dict], progress=None, cancel=lambda: False) -> dict:
    """{clave: (archivo, huella)}. Cancelar lanza `AlbumError`; lo ya preparado queda para la próxima vez."""
    out = {}
    for i, r in enumerate(rows):
        if cancel():
            raise AlbumError("Cancelado.")
        out[r["key"]] = prepare(cfg, doc, r)
        if progress:
            progress(i + 1, len(rows))
    return out


def img_size(path: str) -> tuple[int, int]:
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
        return (h, w) if im.getexif().get(274) in (5, 6, 7, 8) else (w, h)


def asset_of(key: str) -> str:
    return "cel" + hashlib.sha1(key.encode()).hexdigest()[:16]


def _rec(row: dict, path: str, score: float) -> dict:
    r = FA.asset_record(path, "events", "photo", row["stem"], score=score)
    r["id"] = asset_of(row["key"])
    return r


def chapters(rows: list[dict], doc: dict) -> list[dict]:
    """[{chapter, name, rows}] de `delivery.rows` (ya en el orden de la historia)."""
    names = {m["id"]: m["name"] for m in doc["moments"]}
    out: list[dict] = []
    for r in rows:
        if not out or out[-1]["chapter"] != r["moment"]:
            out.append({"chapter": r["moment"], "name": names.get(r["moment"], ""), "rows": []})
        out[-1]["rows"].append(r)
    return out


def estimate(doc: dict, rows: list[dict], scores: dict, size: str, density: str, aspects: dict | None = None) -> dict:
    """{pages, loss} sin maquetar nada: páginas que saldrían y parte de cada foto que se recorta de media."""
    d = blank("", size)
    _x, _y, aw, ah = ST.area(d, 0)
    pages, losses = 1, []
    for c in chapters(rows, doc):
        ps = [{"aspect": (aspects or {}).get(r["key"], 1.5), "score": scores.get(r["key"], 0.0)} for r in c["rows"]]
        pages += 1
        for pg in ST.plan(ps, aw / ah, density):
            pages += 1
            for p, cell in zip(pg["photos"], pg["cells"]):
                _a, _b, w, h = ST.cell_box(d, 0, cell)
                losses.append(ST._crop_loss(p["aspect"], w / h))
    return {"pages": pages, "loss": sum(losses) / len(losses) if losses else 0.0}


# ------------------------------------------------------------------ apertura y portada
def _opener(d: dict, i: int, rec: dict, title: str, sub: str = "") -> None:
    """Foto a sangre, un velo oscuro abajo y el título en blanco."""
    w, h = FM.page_size(d, d["pages"][i])
    b, m = float(d["layout"]["bleed"]), min(w, h)
    FA.place(d, rec)
    FM.add_frame(d, i, -b, -b, w + 2 * b, h + 2 * b, asset=rec["id"], path=rec["path"], name=rec["name"])
    FM.add_shape(d, i, "rect", x=-b, y=h * 0.5, w=w + 2 * b, h=h * 0.5 + b, stroke_w=0.0, name="Velo",
                 grad={"c1": "#00000000", "c2": "#000000B8", "angle": 90})
    t = FM.add_text(d, i, title, "title", font=TITLE_FONT, bold=False, color="#FFFFFF", size=round(m * 0.075, 1))
    _fit(t, w, h, 0.80)
    if sub or title == "":
        s = FM.add_text(d, i, sub, "subtitle", font=TITLE_FONT, color="#FFFFFF", size=round(m * 0.026, 1))
        s.update(x=w * 0.08, w=w * 0.84, y=t["y"] + t["h"] + m * 0.012)


def _fit(t: dict, w: float, h: float, at: float) -> None:
    """El título cabe en dos líneas como mucho y acaba siempre a la misma altura."""
    import graphics_engine as G
    t.update(x=w * 0.08, w=w * 0.84)
    base = float(t["size"])
    for k in (1, .85, .7, .55, .42):
        t["size"] = round(base * k, 1)
        t["h"] = G.text_height(t)
        if t["h"] <= t["size"] * 2.6:
            break
    t["y"] = h * (at + 0.08) - t["h"]


# ------------------------------------------------------------------ el álbum
def _geo(pg: dict) -> str:
    v = [[e.get("asset") is not None and e["type"] == "image", *(round(float(e.get(k) or 0)) for k in
                                                               ("x", "y", "w", "h", "rot"))]
         for e in pg["elements"] if e.get("type") == "image"]
    return hashlib.sha1(json.dumps([v, len(pg["elements"])]).encode()).hexdigest()[:12]



class Album:
    """Un álbum abierto. Cada cambio se guarda al momento y se deshace con `undo`."""

    def __init__(self, cfg: str, d: dict):
        self.cfg, self.d = cfg, d
        self.path = FS.doc_path(cfg, d["id"])
        self.back: list[str] = []
        self.stamp = self._mtime()

    # -------------------------------------------------------------- abrir y guardar
    @classmethod
    def open(cls, cfg: str, entry: dict) -> "Album":
        path = FS.doc_path(cfg, entry["doc"])
        if not os.path.isfile(path):
            raise AlbumError("El documento del álbum ya no está.")
        d = FS.read(path)
        if not isinstance(d.get("celebration"), dict):
            raise AlbumError("Ese documento no es un álbum de CELEBRATION.")
        return cls(cfg, d)

    def _mtime(self) -> int:
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0

    def busy(self) -> bool:
        return FS.recovery(self.path) is not None

    def reload(self) -> bool:
        """Si se ha guardado en FLOW, lo vuelve a leer (y lo de deshacer de aquí ya no vale)."""
        if self._mtime() == self.stamp:
            return False
        self.d, self.back = FS.read(self.path), []
        self.stamp = self._mtime()
        return True

    def _begin(self) -> None:
        if self.busy():
            raise Busy("El álbum tiene cambios sin guardar en FLOW. Guárdalos allí o descártalos.")
        self.reload()
        self.back = self.back[1 - UNDO:] + [json.dumps(self.d)]

    def _end(self) -> None:
        FS.save(self.cfg, self.d)
        self.stamp = self._mtime()

    def undo(self) -> bool:
        if not self.back or self.busy() or self.reload():
            return False
        self.d = json.loads(self.back.pop())
        self._end()
        return True

    def keep_version(self, label: str) -> None:
        FS.snapshot(self.cfg, self.d, label)

    # -------------------------------------------------------------- leer
    @property
    def info(self) -> dict:
        return self.d["celebration"]

    def key(self, el: dict) -> str:
        return self.info["keys"].get(el.get("asset") or "", "")

    def frames(self, i: int) -> list[dict]:
        """Las fotos de la página, en su orden."""
        return [e for e in self.d["pages"][i]["elements"] if e.get("type") == "image" and self.key(e)]

    def kind(self, i: int) -> str:
        return (self.d["pages"][i].get("cel") or {}).get("kind", "")

    def index(self) -> list[dict]:
        """Capítulos en el orden del álbum: {chapter, name, pages [índices], opener (índice), photos n.º}."""
        out: list[dict] = []
        for i, pg in enumerate(self.d["pages"]):
            c = pg.get("cel") or {}
            mid = c.get("chapter")
            if mid and (not out or out[-1]["chapter"] != mid):
                out.append({"chapter": mid, "name": "", "pages": [], "opener": None, "photos": 0})
            if not out or c.get("kind") == "cover":
                continue
            out[-1]["pages"].append(i)                        # lo añadido en FLOW va con el capítulo de antes
            if c.get("kind") == "opener":
                out[-1].update(opener=i, name=self.title(i))
            else:
                out[-1]["photos"] += len(self.frames(i))
        for c in out:
            c["name"] = c["name"] or self.d["pages"][c["pages"][0]].get("section", "")
        return out

    def places(self) -> dict:
        """{clave: página} de las fotos de dentro (sin portada ni aperturas)."""
        out: dict = {}
        for i in range(len(self.d["pages"])):
            if self.kind(i) not in ("cover", "opener"):
                for e in self.frames(i):
                    out.setdefault(self.key(e), i)
        return out

    def title_el(self, i: int, role: str = "title") -> dict | None:
        return next((e for e in self.d["pages"][i]["elements"] if e.get("type") == "text" and e.get("role") == role), None)

    def title(self, i: int, role: str = "title") -> str:
        e = self.title_el(i, role)
        return e["text"] if e else ""

    def touched(self, i: int) -> bool:
        """¿Se retocó a mano en FLOW la colocación de esta página?"""
        pg = self.d["pages"][i]
        return "cel" not in pg or _geo(pg) != pg["cel"].get("geo")

    def forms(self, i: int) -> list[tuple[str, list]]:
        return list(ST.LAYOUTS.get(len(self.frames(i)), [])) if self.kind(i) == "photos" else []

    def form(self, i: int) -> int:
        """Qué forma tiene ahora la página (−1 = otra)."""
        fr = self.frames(i)
        for n, (_name, cells) in enumerate(self.forms(i)):
            if all(max(abs(a - e[k]) for a, k in zip(ST.cell_box(self.d, i, c), "xywh")) < 2 for e, c in zip(fr, cells)):
                return n
        return -1

    # -------------------------------------------------------------- cambiar
    def _put(self, el: dict, row: dict, files: dict, score: float = 0.0) -> None:
        path, sig = files[row["key"]]
        rec = _rec(row, path, score)
        FA.place(self.d, rec)
        self.info["keys"][rec["id"]] = row["key"]
        self.info["sigs"][row["key"]] = sig
        el.update(asset=rec["id"], path=path, name=rec["name"], fx=0.5, fy=0.5, zoom=1.0)

    def replace(self, i: int, eid: str, row: dict, files: dict) -> int | None:
        """Pone otra foto en un marco. Dentro del álbum, si la nueva ya está, se cambian de sitio (devuelve la página
        de la otra). La portada y las aperturas no quitan la foto de su página."""
        self._begin()
        el = next((e for e in self.frames(i) if e["id"] == eid), None)
        if el is None:
            raise AlbumError("Esa foto ya no está en la página.")
        other = None
        if self.kind(i) not in ("cover", "opener") and self.key(el) != row["key"]:
            j = self.places().get(row["key"])
            if j is not None:
                o = next(e for e in self.frames(j) if self.key(e) == row["key"])
                o.update({k: el[k] for k in ("asset", "path", "name")}, fx=0.5, fy=0.5, zoom=1.0)
                other = j
        self._put(el, row, files)
        self._end()
        return other

    def redo_page(self, i: int, n: int) -> None:
        """Otra forma para las mismas fotos. Lo demás de la página (textos añadidos en FLOW…) se queda."""
        fr, forms = self.frames(i), self.forms(i)
        if not 0 <= n < len(forms):
            raise AlbumError("Esa forma no vale para esta página.")
        self._begin()
        fr = self.frames(i)
        if self.touched(i):
            self.keep_version("Antes de rehacer una página")
        for e, c in zip(fr, forms[n][1]):
            x, y, w, h = ST.cell_box(self.d, i, c)
            e.update(x=x, y=y, w=w, h=h, rot=0.0, fx=0.5, fy=0.5, zoom=1.0)
        self.d["pages"][i]["cel"]["geo"] = _geo(self.d["pages"][i])
        self._end()

    def set_title(self, i: int, text: str, role: str = "title") -> None:
        self._begin()
        e = self.title_el(i, role)
        if e is None:
            raise AlbumError("Esta página no tiene título.")
        w, h = FM.page_size(self.d, self.d["pages"][i])
        e["text"] = text.strip()[:200]
        e.pop("runs", None)
        if role == "title" and not self.touched(i):
            e["size"] = round(min(w, h) * 0.075, 1)
            _fit(e, w, h, 0.80)
            s = self.title_el(i, "subtitle")
            if s is not None:
                s["y"] = e["y"] + e["h"] + min(w, h) * 0.012
        if self.kind(i) == "opener":
            mid = self.d["pages"][i]["cel"]["chapter"]
            for pg in self.d["pages"]:
                if (pg.get("cel") or {}).get("chapter") == mid:
                    pg["section"] = e["text"]
        self._end()

    def _lay(self, given: list[dict], at: int, scores: dict, files: dict, openers: bool = True) -> None:
        """Maqueta capítulos [{chapter, name, rows, opener (fila)}] detrás de la página `at`."""
        giv = [dict(c, recs=[_rec(r, files[r["key"]][0], scores.get(r["key"], 0.0)) for r in c["rows"]]) for c in given]

        def page(d, j, c):
            r = c.get("opener") or max(c["rows"], key=lambda r: scores.get(r["key"], 0.0))
            _opener(d, j, _rec(r, files[r["key"]][0], 0), c["name"])
        res = ST.build(self.d, [], at=at, density=self.info["density"], given=giv, chapter_pages=openers,
                       chapter_page=page, size_of=img_size)
        for c in given:
            for r in c["rows"] + ([c["opener"]] if c.get("opener") else []):
                self.info["keys"][asset_of(r["key"])] = r["key"]
                self.info["sigs"][r["key"]] = files[r["key"]][1]
        first = set()
        for pg in self.d["pages"]:
            n = res["chapter_of"].get(pg["id"])
            if n is not None:
                kind = "opener" if openers and n not in first else "photos"
                first.add(n)
                pg["cel"] = {"kind": kind, "chapter": given[n]["chapter"], "geo": _geo(pg)}

    def used(self) -> list[str]:
        """Claves de todas las fotos del álbum, sin repetir."""
        return list(dict.fromkeys(self.key(e) for i in range(len(self.d["pages"])) for e in self.frames(i)))

    def restyle(self, size: str, density: str, by_key: dict, files: dict, scores: dict) -> None:
        """Otro tamaño u otro estilo con las mismas fotos, capítulos, aperturas y títulos. Se maqueta de nuevo: los
        retoques hechos en FLOW se pierden, y antes se guarda una versión."""
        if density not in STYLES:
            raise AlbumError("Estilo desconocido.")
        d = blank(self.d["name"], size)
        self._begin()
        self.keep_version("Antes de cambiar el tamaño o el estilo")
        old, given = self.index(), []
        cover = next((i for i in range(len(self.d["pages"])) if self.kind(i) == "cover"), None)
        for c in old:
            op = self.frames(c["opener"]) if c["opener"] is not None else []
            rows = [by_key[k] for i in c["pages"] if i != c["opener"] for e in self.frames(i) if (k := self.key(e)) in by_key]
            if rows:
                given.append({"chapter": c["chapter"], "name": c["name"], "rows": rows,
                              "opener": by_key.get(self.key(op[0])) if op else None})
        head = (by_key.get(self.key(self.frames(cover)[0])) if cover is not None and self.frames(cover) else None,
                self.title(cover) if cover is not None else self.d["name"],
                self.title(cover, "subtitle") if cover is not None else "")
        for k in ("id", "name", "created"):
            d[k] = self.d[k]
        for k in ("spec", "brand"):
            if k in self.d:
                d[k] = self.d[k]
        d["celebration"] = dict(self.info, size=size, density=density, keys={}, sigs={})
        self.d = d
        self._cover(head[0] or given[0]["rows"][0], files, head[1], head[2])
        self._lay(given, 0, scores, files)
        self._end()

    def _cover(self, row: dict, files: dict, title: str, sub: str) -> None:
        pg = self.d["pages"][0]
        _opener(self.d, 0, _rec(row, files[row["key"]][0], 0), title, sub or " ")
        self.info["keys"][asset_of(row["key"])] = row["key"]
        self.info["sigs"][row["key"]] = files[row["key"]][1]
        pg["cel"] = {"kind": "cover", "chapter": "", "geo": _geo(pg)}

    # -------------------------------------------------------------- lo que ha cambiado
    def changes(self, doc: dict, rows: list[dict], by_key: dict, picked=None) -> list[dict]:
        """Avisos [{kind, id, keys, chapters, …}] respecto a la Selección, la edición y los permisos. No toca nada.
        `rows` = las que tocan al álbum; `picked` = claves de todas las elegidas, si el álbum es solo de una parte."""
        seen, out = self.info["seen"], []
        now, place = [r["key"] for r in rows], self.places()
        have, still = set(self.used()), set(now) | set(picked or ())
        new = [k for k in now if k not in have and k not in seen["selection"]]
        if new:
            out.append({"kind": "new", "keys": new, "chapters": list(dict.fromkeys(by_key[k]["moment"] for k in new))})
        import celebration.photos as CPH
        away = {s["id"] for s in CPH.lost(doc)}                # sin su carpeta no se sabe: no es que se hayan quitado
        gone = [k for k in have if k not in still and k not in seen["gone"] and k.split("/", 1)[0] not in away]
        if gone:
            gone.sort(key=lambda k: place.get(k, 0))
            out.append({"kind": "gone", "keys": gone, "chapters": self._chapters_of(gone)})
        ed = [k for k in have if k in by_key and signature(by_key[k]) not in
              (self.info["sigs"].get(k), seen["edited"].get(k))]
        if ed:
            out.append({"kind": "edited", "keys": sorted(ed, key=lambda k: place.get(k, 0)),
                        "chapters": self._chapters_of(ed)})
        mine = [c["chapter"] for c in self.index()]
        story = [m for m in seen_order(doc, rows) if m[0] in mine]
        want = [m[0] for m in story]
        have_order = [m for m in mine if m in want]
        names = {c["chapter"]: c["name"] for c in self.index()}
        renamed = [m for m in story if m[1] != seen["names"].get(m[0]) and m[1] != names.get(m[0])]
        if (want != have_order and [list(m) for m in story] != seen["order"]) or renamed:
            moved = [a for a, b in zip(want, have_order) if a != b][:1]
            out.append({"kind": "order", "keys": [], "chapters": moved or [m[0] for m in renamed], "renamed": bool(renamed),
                        "moved": want != have_order})
        who = doc.get("who") or {}
        for p in CD.refuses(doc, "mail"):
            turn = p["consent"]["turn"]                      # los avisos vistos de antes llevan solo el id
            if f"{p['id']}@{turn}" in seen["people"] or (not turn and p["id"] in seen["people"]):
                continue
            ms = CPH.person_moments(doc, p["id"])
            ks = [k for k in have if who.get(k, {}).get(p["id"]) is not False and
                  (who.get(k, {}).get(p["id"]) or (k in by_key and by_key[k]["moment"] in ms))]
            if ks:
                out.append({"kind": "person", "id": p["id"], "name": p["name"], "why": CD.why_not(p, "mail"), "chapters": self._chapters_of(ks),
                            "keys": sorted(ks, key=lambda k: place.get(k, 0)),
                            "sure": all(who.get(k, {}).get(p["id"]) for k in ks)})
        return out

    def _chapters_of(self, keys) -> list[str]:
        place, idx, ks = self.places(), self.index(), set(keys)
        pages = {place[k] for k in ks if k in place} | {c["opener"] for c in idx if c["opener"] is not None
                                                       and any(self.key(e) in ks for e in self.frames(c["opener"]))}
        return [c["chapter"] for c in idx if pages & set(c["pages"])]

    def leave(self, note: dict, doc: dict, rows: list[dict], by_key: dict) -> None:
        """«Dejarlo así»: ese aviso no vuelve hasta que cambie otra cosa."""
        self._begin()
        s, k = self.info["seen"], note["kind"]
        if k == "new":
            s["selection"] = sorted(set(s["selection"]) | set(note["keys"]))
        elif k == "gone":
            s["gone"] = sorted(set(s["gone"]) | set(note["keys"]))
        elif k == "edited":
            s["edited"].update({x: signature(by_key[x]) for x in note["keys"]})
        elif k == "order":
            o = seen_order(doc, rows)
            s["order"], s["names"] = [list(m) for m in o if m[0] in {c["chapter"] for c in self.index()}], dict(o)
        elif k == "person":
            p = next(x for x in doc["participants"] if x["id"] == note["id"])
            s["people"].append(f"{p['id']}@{p['consent']['turn']}")     # si lo devuelve y lo retira otra vez, se avisa
        self._end()

    def add(self, keys: list[str], doc: dict, rows: list[dict], files: dict, scores: dict) -> list[int]:
        """Las nuevas, en páginas al final de su capítulo (o en un capítulo nuevo, en su sitio de la historia)."""
        self._begin()
        ks, before = set(keys), {pg["id"] for pg in self.d["pages"]}
        for c in chapters([r for r in rows if r["key"] in ks], doc):
            idx = self.index()
            cur = next((x for x in idx if x["chapter"] == c["chapter"]), None)
            if cur is not None:
                self._lay([dict(c, name=cur["name"])], cur["pages"][-1], scores, files, openers=False)
                continue
            order = [m[0] for m in seen_order(doc, rows)]
            prev = [x for x in idx if x["chapter"] in order and order.index(x["chapter"]) < order.index(c["chapter"])]
            self._lay([c], prev[-1]["pages"][-1] if prev else 0, scores, files)
        self._end()
        return [i for i, pg in enumerate(self.d["pages"]) if pg["id"] not in before]

    def update_photos(self, keys: list[str], files: dict) -> None:
        """Pone la edición de ahora en las fotos; las páginas se quedan igual."""
        self._begin()
        for k in keys:
            path, sig = files[k]
            FA.relink(self.d, asset_of(k), path)
            self.info["sigs"][k] = sig
        self._end()

    def moved(self, old: str, new: str) -> int:
        """Una carpeta de fotos ha cambiado de sitio: el álbum busca las suyas en el nuevo. No es un paso de deshacer."""
        todo = [(aid, p) for aid, key in self.info["keys"].items() for p in {
            CM.rebase(e.get("path") or "", old, new) for pg in self.d["pages"] for e in pg["elements"]
            if e.get("asset") == aid and e.get("path")} if p.startswith(new) and os.path.isfile(p)]
        if todo and not self.busy():
            self.reload()
            for aid, p in todo:
                FA.relink(self.d, aid, p)
            self._end()
            self.back = []                                    # los pasos de antes llevan la carpeta que ya no existe
            return len(todo)
        return 0

    def follow_story(self, doc: dict, rows: list[dict]) -> None:
        """Pone los capítulos en el orden (y con los nombres) de la historia; las páginas, tal cual."""
        self._begin()
        o = seen_order(doc, rows)
        order, idx = [m[0] for m in o], self.index()
        pages, first = self.d["pages"], idx[0]["pages"][0] if idx else 0
        blocks = {c["chapter"]: [pages[i] for i in c["pages"]] for c in idx}
        want = iter(sorted((c["chapter"] for c in idx if c["chapter"] in order), key=order.index))
        self.d["pages"] = pages[:first] + [pg for c in idx for pg in
                                           blocks[next(want) if c["chapter"] in order else c["chapter"]]]
        old, names = self.info["seen"]["names"], dict(o)
        self.info["seen"].update(order=[], names=names)
        ren = [(c["opener"], names[c["chapter"]]) for c in self.index() if c["opener"] is not None and
               c["chapter"] in names and c["name"] == old.get(c["chapter"]) != names[c["chapter"]]]
        self._end()
        n = len(self.back)
        for i, t in ren:
            self.set_title(i, t)
        del self.back[n:]                                     # todo es un solo paso de deshacer

    # -------------------------------------------------------------- imprenta
    def add_blank(self, n: int) -> None:
        """Páginas en blanco al final, para lo que pide la imprenta."""
        self._begin()
        for _ in range(n):
            j = FM.add_page(self.d)
            self.d["pages"][j]["cel"] = {"kind": "blank", "chapter": "", "geo": _geo(self.d["pages"][j])}
        self._end()

    def missing_pages(self, profile: dict) -> int:
        m = int(profile.get("page_multiple") or 1)
        return -len([1 for pg in self.d["pages"] if not pg.get("cover")]) % m

    def check(self, profile: dict, cache=None) -> list[dict]:
        import graphics_engine as G
        import production as PR
        return PR.preflight(self.d, profile, cache or G.ImageCache())

    def export_pdf(self, path: str, profile: dict, progress=None) -> dict | None:
        """El PDF de imprenta de siempre (None si se cancela). La puerta es la de la versión gratuita que ya existe, con
        los límites de STUDIO como el resto de CELEBRATION: no pide FLOW (D-328)."""
        import graphics_engine as G
        import production as PR
        why = pdf_blocked()
        if why:
            raise AlbumError(why)
        d = copy.deepcopy(self.d)
        rep = PR.export_print_pdf(d, path, G.ImageCache(), profile, progress=progress)
        if rep is not None:
            import library.exports as LE
            LE.record_export(path, self.path, "celebration", cfg_dir=self.cfg)
        return rep


def pdf_blocked() -> str:
    import free_export as FE
    return FE.blocked("studio", FE.PRINT, "El PDF de imprenta")


def flow_reason(ent) -> str:
    """"" si «Retocar en FLOW» se puede; si no, por qué. Es lo único del álbum que pide FLOW."""
    from workspaces import gate as WG
    a = WG.env_access("flow", ent)
    return "" if a.ok else a.message


def seen_order(doc: dict, rows: list[dict]) -> list[tuple[str, str]]:
    return [(c["chapter"], c["name"]) for c in chapters(rows, doc)]


def score_of(photos: list[dict], scores: dict) -> dict:
    return {p["key"]: float(scores.get(p["key"], {}).get("score", 0.0)) for p in photos}


def cover_row(doc: dict, rows: list[dict], scores: dict) -> dict:
    """La que se propone de portada: la mejor de los retratos; si no hay, la mejor."""
    kinds = {m["id"]: m["kind"] for m in doc["moments"]}
    best = [r for r in rows if kinds.get(r["moment"]) in ("retratos", "exterior")] or rows
    return max(best, key=lambda r: scores.get(r["key"], 0.0))


def create(cfg: str, doc: dict, rows: list[dict], files: dict, scores: dict, size: str = "30x30",
           density: str = "normal", scope: str = "picked") -> tuple[Album, dict]:
    """Maqueta el álbum con lo elegido. Devuelve (álbum, apunte para `doc["albums"]`)."""
    if not rows:
        raise AlbumError("Elige antes las fotos en «Selección».")
    if density not in STYLES:
        raise AlbumError("Estilo desconocido.")
    d = blank(f"Álbum · {doc['name']}"[:120], size)
    o = seen_order(doc, rows)
    d["celebration"] = {"project": doc["id"], "size": size, "density": density, "scope": scope, "keys": {}, "sigs": {},
                        "seen": {"selection": [], "gone": [], "edited": {}, "order": [], "names": dict(o), "people": []}}
    a = Album(cfg, d)
    a._cover(cover_row(doc, rows, scores), files, doc["name"], nice_date(doc["date"]))
    a._lay(chapters(rows, doc), 0, scores, files)
    a._end()
    return a, {"id": CM.new_id("a"), "doc": d["id"], "name": d["name"], "at": time.time()}


def entry_of(doc: dict) -> dict | None:
    return next((e for e in reversed(doc["albums"]) if e.get("doc")), None)
