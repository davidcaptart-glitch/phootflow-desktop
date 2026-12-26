"""Plantillas propias de GRAPHICS (D-433, pieza 4; lámina «VersionesPlantillas», hojas 6-9). Sin Qt.

Una plantilla es un diseño (con sus versiones, si se quiere) **sin tus fotos dentro**: queda el hueco. Los textos se
quedan de ejemplo. Dice qué puede cambiar quien la use (campos) y qué no (bloqueos). Como los packs de diseños
(`packs/engine`), pero de cualquier diseño, con carpetas.

    %APPDATA%\\PhootFlow\\diseños\\plantillas_propias\\<id>.pftemplate   (JSON, este equipo)

    {"format": FORMAT, "version": 1, "id", "name", "folder", "rev", "created", "modified", "uses",
     "design": diseño sin fotos, "fields": [{"key", "label", "hint", "ids", "locked"}], "palette": [colores],
     "club_colors": bool, "made": [{"design", "path", "rev"}], "revs": {rev: diseño de esa revisión}}

Un diseño hecho con una plantilla lleva `d["from_template"] = {"id", "rev", "free"}`; `free` = le quitaste los
bloqueos (va por su cuenta). «Entregado» = exportado o compartido (`d["delivered"]`, lo apunta quien exporta):
nunca se pone al día solo (`made_states`). Cambiar la plantilla no cambia nada hecho: `update_made` solo pone al
día lo que se elija, conservando lo rellenado, y devuelve cómo estaba (`undo_made` lo deshace de una vez).
"""
from __future__ import annotations

import copy
import json
import os
import time

FORMAT = "phootflow-graphics-template"
VERSION = 1
EXT = ".pftemplate"
# los campos de la lámina (hoja 6), por el papel de cada cosa (`graphics_relayout.roles`)
FIELDS = (("title", "Título", "Hasta 2 líneas; si no cabe, baja la letra", ("title",), False),
          ("info", "Fecha y lugar", "Texto", ("info",), False),
          ("photo", "Foto", "Un recorte de persona o una foto entera", ("person",), False),
          ("colors", "Los colores", "Se eligen entre los de la marca", ("bg",), False),
          ("sponsor", "Patrocinador", "Logo. Si se deja vacío, no se ve", ("sponsor",), False),
          ("crest", "Escudo del club", "Ni moverlo ni cambiarlo", ("logo",), True),
          ("style", "Letras, efectos y sitio de cada cosa", "Así sale siempre igual", (), True))
COLOR_KEYS = ("fill", "color", "stroke", "outline")
PHOTO_KEYS = ("path", "src", "cut_src", "credit", "crop")


def _now() -> float:
    return round(time.time(), 1)


def folder_of(cfg_dir: str) -> str:
    import graphics_engine as G
    p = os.path.join(G.designs_dir(cfg_dir), "plantillas_propias")
    os.makedirs(p, exist_ok=True)
    return p


def _path(cfg_dir: str, tid: str) -> str:
    return os.path.join(folder_of(cfg_dir), tid + EXT)


def _write(path: str, data: dict) -> str:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def _elements(d: dict) -> list:
    import graphics_versions as GV
    return GV._elements(d)


# ------------------------------------------------------------------ hacer una plantilla

def palette(d: dict, n: int = 3) -> list[str]:
    """Los colores principales del diseño, del más usado al menos (los que se cambian por los de cada club)."""
    count: dict = {}
    for e in _elements(d):
        for k in COLOR_KEYS:
            c = e.get(k)
            if isinstance(c, str) and c.startswith("#") and len(c) >= 7:
                c = c[:7].upper()
                count[c] = count.get(c, 0) + _area(e)
    return [c for c, _ in sorted(count.items(), key=lambda t: -t[1])][:n]


def _area(e) -> float:
    return max(1.0, float(e.get("w") or 0) * float(e.get("h") or 0))


def fields_of(d: dict) -> list[dict]:
    """Los campos que tiene este diseño, con sus elementos y si van bloqueados de partida."""
    import graphics_relayout as GR
    import graphics_versions as GV
    rl = GR.roles(GV.stored(d))
    out = []
    for key, label, hint, roles, locked in FIELDS:
        ids = [i for i, r in rl.items() if r in roles]
        if key == "style" or ids:
            out.append({"key": key, "label": label, "hint": hint, "ids": ids, "locked": locked})
    return out


def _strip_photos(d: dict, ids) -> None:
    """Tu foto no se guarda dentro: queda el hueco (el sitio, el tamaño y el nombre)."""
    for e in _elements(d):
        if e.get("id") in ids and e.get("type") == "image":
            for k in PHOTO_KEYS:
                e.pop(k, None)
            e["slot"] = "photo"


def make(d: dict, name: str, folder: str = "", fields: list[dict] | None = None, with_versions: bool = True,
         club_colors: bool = True) -> dict:
    """«Guardar como plantilla» (sin escribir): el diseño sin fotos, con sus campos y bloqueos."""
    import graphics_versions as GV
    src = GV.stored(d)
    fl = copy.deepcopy(fields) if fields is not None else fields_of(src)
    design = copy.deepcopy(src)
    if not with_versions:
        design.pop("versions", None)
        design.pop("version_added", None)
    for k in ("from_template", "delivered", "series"):
        design.pop(k, None)
    photo_ids = {i for f in fl if f["key"] == "photo" for i in f["ids"]}
    _strip_photos(design, photo_ids)
    import graphics_engine as G
    t = {"format": FORMAT, "version": VERSION, "id": G.new_id(), "name": name.strip() or "Plantilla",
         "folder": folder.strip(), "rev": 1, "created": _now(), "modified": _now(), "uses": 0, "design": design,
         "fields": fl, "palette": palette(design), "club_colors": bool(club_colors), "made": [], "revs": {}}
    return t


def save(cfg_dir: str, t: dict) -> str:
    t["modified"] = _now()
    return _write(_path(cfg_dir, t["id"]), t)


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        t = json.load(f)
    if not isinstance(t, dict) or t.get("format") != FORMAT or not isinstance(t.get("design"), dict):
        raise ValueError("No es una plantilla de PhootFlow")
    import graphics_engine as G
    G.ensure_pages(t["design"])         # del disco, la página activa es una copia aparte: que sea la misma
    t.setdefault("fields", [])
    t.setdefault("made", [])
    t.setdefault("revs", {})
    t.setdefault("folder", "")
    t.setdefault("rev", 1)
    return t


def get(cfg_dir: str, tid: str) -> dict:
    """Una plantilla tuya o, si no, del catálogo (una tuya con el mismo id manda)."""
    p = _path(cfg_dir, tid)
    own = load(p) if os.path.exists(p) else None
    if own is not None and not is_catalog(own):
        return own
    for t in catalog():
        if t["id"] == tid:
            t = copy.deepcopy(t)
            if own is not None:                       # la que trae el programa, con lo que hiciste con ella
                t.update({k: own[k] for k in ("made", "uses") if k in own})
            return t
    if own is not None:                               # ya no viene con el programa: vale la que usaste
        return own
    raise OSError(f"No está la plantilla {tid}")


# ------------------------------------------------------------------ el catálogo (D-434/D-435)
# Plantillas que trae PhootFlow, de solo lectura: `*.pftemplate` sueltas o archivos de datos `*.json` con muchas
# (`CATALOG_FORMAT`, ver docs/graphics_plantillas_formato.md). Se leen una vez por fecha del archivo.
CATALOG_FORMAT = "phootflow-graphics-template-catalog"
CATALOG_DIRS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "graphics", "plantillas")]
_CACHE: dict = {}                    # ruta → (fecha, [plantillas])


def _fold(text: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn")


def from_entry(entry: dict, base: str) -> dict:
    """Una entrada de un archivo de datos → plantilla. O trae la plantilla entera («design» + «fields»…) o un
    diseño de Graphics aparte («design_file», relativo al archivo de datos) y lo demás se deduce como al guardar."""
    import graphics_engine as G
    if not entry.get("id") or not str(entry["id"]).replace("-", "").replace("_", "").isalnum():
        raise ValueError("Cada plantilla del catálogo necesita un «id» estable (letras, números, - y _)")
    if isinstance(entry.get("design"), dict):
        design = copy.deepcopy(entry["design"])
    else:
        with open(os.path.join(base, entry["design_file"]), encoding="utf-8") as f:
            design = json.load(f)
    G.ensure_pages(design)
    t = make(design, entry.get("name") or design.get("name") or "Plantilla", entry.get("folder", ""),
             entry.get("fields"), with_versions=True, club_colors=entry.get("club_colors", True))
    locks = entry.get("locked")
    if isinstance(locks, list):
        for f in t["fields"]:
            f["locked"] = f["key"] in locks
    t.update(id=str(entry["id"]), rev=int(entry.get("rev") or 1), trade=entry.get("trade", ""),
             tags=list(entry.get("tags") or []), examples=dict(entry.get("examples") or {}),
             origin="catalog", modified=float(entry.get("modified") or 0))
    t["examples"] = _examples(t, base)
    for k in ("use", "use_name", "space", "notice"):  # para qué es (se filtra por ello) y un aviso para quien la use
        if entry.get(k):
            t[k] = str(entry[k])
    if isinstance(entry.get("origin"), dict):         # de dónde sale el diseño (proyecto y licencia)
        t["credit"] = dict(entry["origin"])
    if entry.get("palette"):
        t["palette"] = [str(c) for c in entry["palette"]]
    if entry.get("thumb"):
        t["thumb"] = os.path.join(base, entry["thumb"])
    return t


PHOTO_FIELDS = ("photo", "photo2", "photo3", "crest", "sponsor")


def _examples(t: dict, base: str) -> dict:
    """Los ejemplos con sus rutas enteras (son relativas al archivo de datos) y en `photos` = {id del hueco: foto}."""
    out = dict(t.get("examples") or {})

    def full(v):
        return v if os.path.isabs(v) else os.path.join(base, v)
    several = [full(v) for v in out.pop("photos", None) or [] if isinstance(v, str)] if isinstance(out.get("photos"), list) else []
    photos = {}
    for k in PHOTO_FIELDS:
        v = out.get(k)
        if isinstance(v, str) and v:
            out[k] = full(v)
        ids = (field(t, k) or {}).get("ids") or []
        for n, i in enumerate(ids):
            if k == "photo" and several:
                photos[i] = several[n % len(several)]
            elif isinstance(out.get(k), str) and out[k]:
                photos[i] = out[k]
    if photos:
        out["photos"] = photos
    return out


def _read_catalog_file(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    base = os.path.dirname(path)
    if isinstance(data, dict) and data.get("format") == FORMAT:
        t = load(path)
        t.setdefault("origin", "catalog")
        return [t]
    if not isinstance(data, dict) or data.get("format") != CATALOG_FORMAT:
        return []
    out = []
    for entry in data.get("templates") or []:
        try:
            t = from_entry(entry, base)
        except (OSError, ValueError, KeyError, TypeError):
            continue                                   # una mal escrita no tumba las demás
        t.setdefault("trade", data.get("trade", ""))
        out.append(t)
    return out


def catalog(trade: str | None = None) -> list[dict]:
    """Las plantillas del catálogo (las repetidas por id: la primera)."""
    out, seen = [], set()
    for d in CATALOG_DIRS:
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not (f.endswith(EXT) or f.endswith(".json")):
                continue
            p = os.path.join(d, f)
            try:
                stamp = os.path.getmtime(p)
                if _CACHE.get(p, (None,))[0] != stamp:
                    _CACHE[p] = (stamp, _read_catalog_file(p))
            except (OSError, ValueError):
                continue
            for t in _CACHE[p][1]:
                if t["id"] not in seen and (trade is None or t.get("trade", "") == trade):
                    seen.add(t["id"])
                    out.append(t)
    return out


def trades() -> list[tuple[str, int]]:
    """Las categorías del catálogo por oficio: [(oficio, cuántas)]."""
    n: dict = {}
    for t in catalog():
        k = t.get("trade") or "Otras"
        n[k] = n.get(k, 0) + 1
    return sorted(n.items(), key=lambda kv: kv[0].lower())


def uses(ts: list[dict]) -> list[tuple[str, int]]:
    """Para qué son esas plantillas: [(uso, cuántas)], por orden alfabético."""
    n: dict = {}
    for t in ts:
        if t.get("use_name"):
            n[t["use_name"]] = n.get(t["use_name"], 0) + 1
    return sorted(n.items(), key=lambda kv: _fold(kv[0]))


def matches(t: dict, query: str) -> bool:
    """Buscar sin tildes ni mayúsculas en el nombre, las etiquetas, el oficio y la carpeta; todas las palabras."""
    hay = _fold(" ".join([t.get("name", ""), t.get("trade", ""), t.get("folder", ""), t.get("use_name", "")] + list(t.get("tags") or [])))
    return all(w in hay for w in _fold(query).split())


def search(cfg_dir: str, query: str = "", folder: str | None = None, trade: str | None = None,
           mine: bool = True, cat: bool = True) -> list[dict]:
    """Lo que enseña «Mis plantillas»: las tuyas (de una carpeta) y las del catálogo (de un oficio)."""
    own = all_templates(cfg_dir)
    used = {t["id"]: t for t in own if is_catalog(t)}   # las del catálogo que ya usaste: siguen en el catálogo
    out = []
    if mine and trade is None:
        out += [t for t in own if t["id"] not in used and (folder is None or t.get("folder", "") == folder)]
    if cat and folder is None:
        have = {t["id"] for t in own} - set(used)
        out += [dict(t, uses=used[t["id"]].get("uses", 0)) if t["id"] in used else t
                for t in catalog(trade) if t["id"] not in have]
    return [t for t in out if not query or matches(t, query)]


def is_catalog(t: dict) -> bool:
    return t.get("origin") == "catalog"


def to_mine(cfg_dir: str, tid: str) -> dict:
    """Una del catálogo, a tus plantillas (para cambiarla, renombrarla o moverla): una copia con otro id."""
    import graphics_engine as G
    t = get(cfg_dir, tid)
    t.update(id=G.new_id(), origin="", made=[], uses=0, created=_now(), folder=t.get("folder") or t.get("trade", ""))
    t.pop("thumb", None)
    save(cfg_dir, t)
    return t


def thumb_file(cfg_dir: str, t: dict) -> str:
    """La miniatura en caché (`.miniaturas/<id>-<rev>-<fecha>.png`): con cientos, se pinta una vez y solo las que
    se ven. Una del catálogo puede traer la suya (`thumb`)."""
    if t.get("thumb") and os.path.exists(t["thumb"]):
        return t["thumb"]
    if is_catalog(t):                                 # guardada al usarla: la carpeta del programa pudo cambiar
        for c in catalog():
            if c["id"] == t["id"] and c.get("thumb") and os.path.exists(c["thumb"]):
                return c["thumb"]
    d = os.path.join(folder_of(cfg_dir), ".miniaturas")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{t['id']}-{t.get('rev', 1)}-{int(float(t.get('modified') or 0))}.png")


def all_templates(cfg_dir: str, folder: str | None = None) -> list[dict]:
    """Tus plantillas (las dañadas se saltan), de la más nueva a la más vieja; `folder` = solo esa carpeta. Se leen
    una vez por fecha del archivo (con cientos, abrir «Mis plantillas» no las vuelve a leer)."""
    out = []
    base = folder_of(cfg_dir)
    for f in sorted(os.listdir(base)):
        if f.endswith(EXT):
            p = os.path.join(base, f)
            try:
                stamp = os.path.getmtime(p)
                if _CACHE.get(p, (None,))[0] != stamp:
                    _CACHE[p] = (stamp, [load(p)])
                t = copy.deepcopy(_CACHE[p][1][0])
            except (OSError, ValueError):
                continue
            if folder is None or t.get("folder", "") == folder:
                out.append(t)
    return sorted(out, key=lambda t: -float(t.get("modified") or 0))


def folders(cfg_dir: str) -> list[tuple[str, int]]:
    """[(carpeta, cuántas)] («» = sin carpeta), más las vacías que se crearon (`carpetas.json`)."""
    n: dict = {}
    for t in all_templates(cfg_dir):
        if is_catalog(t):
            continue                                  # usada, pero no es tuya
        n[t.get("folder", "")] = n.get(t.get("folder", ""), 0) + 1
    for f in _empty_folders(cfg_dir):
        n.setdefault(f, 0)
    return sorted(n.items(), key=lambda kv: (kv[0] == "", kv[0].lower()))


def _folders_file(cfg_dir: str) -> str:
    return os.path.join(folder_of(cfg_dir), "carpetas.json")


def _empty_folders(cfg_dir: str) -> list[str]:
    try:
        with open(_folders_file(cfg_dir), encoding="utf-8") as f:
            return [x for x in json.load(f) if isinstance(x, str)]
    except (OSError, ValueError):
        return []


def new_folder(cfg_dir: str, name: str) -> None:
    name = name.strip()
    if name and name not in _empty_folders(cfg_dir):
        _write(_folders_file(cfg_dir), _empty_folders(cfg_dir) + [name])


def rename(cfg_dir: str, tid: str, name: str) -> None:
    t = get(cfg_dir, tid)
    t["name"] = name.strip() or t["name"]
    save(cfg_dir, t)


def move(cfg_dir: str, tid: str, folder: str) -> None:
    t = get(cfg_dir, tid)
    t["folder"] = folder.strip()
    save(cfg_dir, t)


def duplicate(cfg_dir: str, tid: str) -> dict:
    import graphics_engine as G
    t = get(cfg_dir, tid)
    t.update(id=G.new_id(), name=t["name"] + " (copia)", made=[], uses=0, created=_now())
    save(cfg_dir, t)
    return t


def remove(cfg_dir: str, tid: str) -> str:
    """Borrar = apartarla en `.quitadas` (se puede recuperar a mano); lo hecho con ella no cambia. Las del catálogo
    no se borran."""
    src = _path(cfg_dir, tid)
    if not os.path.exists(src):
        raise OSError("Las plantillas del catálogo no se borran")
    dst_dir = os.path.join(folder_of(cfg_dir), ".quitadas")
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, os.path.basename(src))
    os.replace(src, dst)
    return dst


# ------------------------------------------------------------------ usarla (hoja 8)

def field(t: dict, key: str) -> dict | None:
    return next((f for f in t.get("fields") or [] if f["key"] == key), None)


def _recolor(d: dict, old: list[str], new: list[str]) -> None:
    mp = {o.upper(): n for o, n in zip(old, new) if n}
    if not mp:
        return

    def swap(c):
        if isinstance(c, str) and c[:7].upper() in mp:
            return mp[c[:7].upper()] + c[7:]
        return c
    for e in _elements(d):
        for k in COLOR_KEYS:
            if k in e:
                e[k] = swap(e[k])
        g = e.get("grad")
        if isinstance(g, dict):
            for k in ("c1", "c2"):
                if k in g:
                    g[k] = swap(g[k])
        for r in e.get("runs") or []:
            if "color" in r:
                r["color"] = swap(r["color"])


def _set_text(e: dict, text: str) -> None:
    top = _top(e)
    e["text"] = text
    e.pop("runs", None)
    _fit_at(e, top)


def _top(e: dict) -> float | None:
    """Dónde empieza la letra pintada (no su caja), si va derecha y tiene hueco fijo."""
    import graphics_engine as G
    if not e.get("fit_h") or e.get("rot") or not str(e.get("text") or "").strip():
        return None
    try:
        return e["y"] + G.text_outline(e).boundingRect().top()
    except Exception:
        return None


def _fit_at(e: dict, top: float | None) -> None:
    """La letra baja para caber y sigue empezando a la misma altura (una letra muy grande lleva aire encima)."""
    import graphics_engine as G
    before = float(e.get("size") or 0)
    G.fit_text(e)
    now = _top(e) if top is not None and float(e["size"]) < before - .01 else None
    if now is not None and now < top:
        e["y"] = round(e["y"] + top - now, 2)


def echoes(by: dict, ids: list) -> list:
    """El título y sus ecos: los textos del campo que dicen lo mismo que el primero cambian con él."""
    return [i for i in ids if by[i].get("text") == by[ids[0]].get("text")]


def _set_qr(d: dict, e: dict, link: str) -> None:
    """Otro enlace: se dibuja otra vez el código, con sus colores."""
    import graphics_engine as G
    back, dark = (e["paths"][0]["fill"] if len(e["paths"]) > 1 else ""), e["paths"][-1]["fill"]
    new = G.qr_el(d, link, dark, back)
    e.update(paths=new["paths"], viewbox=new["viewbox"], qr=link)


def _refit(d: dict, by: dict, was: dict) -> None:
    """En cada medida, la letra baja lo justo para que el texto nuevo quepa en su sitio."""
    for v in d.get("versions") or []:
        for i, g in (v.get("place") or {}).items():
            e = by.get(i)
            if e and e.get("type") == "text" and g.get("fit_h") and e.get("text") != was.get(i):
                q = {**e, **g, **((v.get("own") or {}).get(i) or {})}
                _fit_at(q, _top({**q, "text": was.get(i)}))
                g.update({k: q[k] for k in ("size", "size_max", "h", "y") if k in q})


def fill(t: dict, values: dict) -> dict:
    """Un diseño nuevo desde la plantilla: `values` = {"title", "info" (lista de líneas, una por texto),
    "photo" (ruta), "colors" (lista), "sponsor" (ruta o "" = no se ve), "texts" {id: texto} y "photos" {id: ruta o "" =
    el hueco} = cada cosa por su elemento (mandan sobre lo anterior), "qr" (enlace)}. Lo que no se da se queda como en la
    plantilla. Los bloqueados quedan bloqueados en el lienzo. La plantilla no cambia."""
    import graphics_engine as G
    import graphics_versions as GV
    d = G.ensure_pages(copy.deepcopy(t["design"]))
    d["id"] = G.new_id()
    by = GV._by_id(d)
    was = {i: e.get("text") for i, e in by.items()}
    for f in t.get("fields") or []:
        key, ids = f["key"], [i for i in f["ids"] if i in by]
        v = values.get(key)
        if key == "title" and v and ids:
            for i in echoes(by, ids):
                _set_text(by[i], str(v))
        elif key == "info" and v:
            lines = v if isinstance(v, list) else [v]
            for i, line in zip(sorted(ids, key=lambda i: by[i]["y"]), lines):
                _set_text(by[i], str(line))
        elif key in ("photo", "sponsor") and v is not None and ids:
            for i in ids:
                e = by[i]
                if v:
                    e.update(path=v, src=v, hidden=False)
                    e.pop("slot", None)
                elif key == "sponsor":
                    e["hidden"] = True             # vacío: no se ve
        elif key == "colors" and v:
            _recolor(d, t.get("palette") or [], list(v))
        if not f.get("locked"):
            for i in ids:
                if i in (values.get("texts") or {}) and by[i].get("type") == "text":
                    _set_text(by[i], str(values["texts"][i]))
                if i in (values.get("photos") or {}) and by[i].get("type") == "image":
                    p = values["photos"][i]
                    if p:
                        by[i].update(path=p, src=p, hidden=False)
                        by[i].pop("slot", None)
                    else:
                        for k in PHOTO_KEYS:
                            by[i].pop(k, None)
                        by[i].setdefault("slot", "logo" if key in ("crest", "sponsor") else "photo")
                if key == "qr" and v and by[i].get("qr") and v != by[i]["qr"]:
                    _set_qr(d, by[i], str(v))
        if f.get("locked"):
            for i in (ids if key != "style" else []):
                by[i]["locked"] = True
    _refit(d, by, was)
    d["from_template"] = {"id": t["id"], "rev": t.get("rev", 1), "free": False, "values": copy.deepcopy(values)}
    d.pop("delivered", None)
    d["name"] = (values.get("title") or t["name"]).replace("\n", " ")[:80]
    return d


def own_examples(d: dict, folder: str) -> None:
    """Las fotos de ejemplo que se quedaron puestas pasan a la carpeta de tus diseños (`ejemplos`): la del programa
    cambia de sitio al actualizar."""
    import shutil
    base = [os.path.normcase(os.path.abspath(c)) + os.sep for c in CATALOG_DIRS]
    for e in _elements(d):
        p = e.get("path") if e.get("type") == "image" else ""
        if p and os.path.isfile(p) and os.path.normcase(os.path.abspath(p)).startswith(tuple(base)):
            dst = os.path.join(folder, "ejemplos", os.path.basename(p))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.isfile(dst):
                shutil.copy2(p, dst)
            e.update(path=dst, src=dst)


def fits(t: dict, key: str, text: str) -> bool:
    """«cabe»: el texto entra sin bajar la letra de la mitad (hoja 8)."""
    import graphics_engine as G
    import graphics_versions as GV
    f = field(t, key)
    if not f or not f["ids"]:
        return True
    e = copy.deepcopy(GV._by_id(t["design"]).get(f["ids"][0]) or {})
    if not e:
        return True
    top = float(e.get("size_max") or e.get("size") or 1)
    e["text"] = text
    e.pop("runs", None)
    if not e.get("fit_h"):
        e["fit_h"] = e.get("h")
    G.fit_text(e)
    return float(e["size"]) >= top * 0.5


def note_made(t: dict, d: dict, path: str) -> None:
    t.setdefault("made", []).append({"design": d["id"], "path": path, "rev": t.get("rev", 1)})
    t["uses"] = int(t.get("uses") or 0) + 1


def unlock(d: dict) -> None:
    """«Quitar bloqueos en este diseño»: va por su cuenta (no se pone al día con la plantilla)."""
    for e in _elements(d):
        e["locked"] = False
    if isinstance(d.get("from_template"), dict):
        d["from_template"]["free"] = True


def mark_delivered(d: dict) -> None:
    """Al exportar: puede ser la entrega o una prueba para mirarla; por eso al cambiar la plantilla sale sin marcar
    pero se puede elegir (`update_made(…, chosen=True)`), y la marca se quita con `undeliver`."""
    d["delivered"] = _now()


def undeliver(d: dict) -> bool:
    """«Quitar la marca de entregado»."""
    return d.pop("delivered", None) is not None


# ------------------------------------------------------------------ cambiarla (hoja 9)

def revise(t: dict, new_design: dict) -> dict:
    """La plantilla cambia (otra revisión). Lo hecho antes no se toca."""
    old = copy.deepcopy(t)
    t.setdefault("revs", {})[str(t.get("rev", 1))] = copy.deepcopy(t["design"])
    fresh = make(new_design, t["name"], t.get("folder", ""), with_versions=bool(new_design.get("versions")),
                 club_colors=t.get("club_colors", True))
    locks = {f["key"]: f.get("locked") for f in t.get("fields") or []}
    for f in fresh["fields"]:
        if f["key"] in locks:
            f["locked"] = locks[f["key"]]
    t.update(design=fresh["design"], fields=fresh["fields"], palette=t.get("palette") or fresh["palette"],
             rev=int(t.get("rev", 1)) + 1, modified=_now())
    return old


def changes(old_design: dict, new_design: dict) -> list[str]:
    """«Lo que has cambiado»: qué entra, qué sale y qué cambia de sitio o de aspecto."""
    import graphics_versions as GV
    import graphics_relayout as GR
    a, b = GV._by_id(old_design), GV._by_id(new_design)
    out = []
    where = {"sponsor": "abajo a la derecha", "logo": "arriba a la izquierda", "badge": "arriba a la derecha",
             "info": "abajo", "title": "arriba", "person": "en el centro"}
    rl = GR.roles(new_design)
    for i, e in b.items():
        if i not in a:
            out.append(f"Entra {GV.label(e)}, {where.get(rl.get(i), 'en su sitio')}.")
    for i, e in a.items():
        if i not in b:
            out.append(f"Sale {GV.label(e)}.")
    moved = [GV.label(b[i]) for i in a if i in b and GV.geometry(a[i]) != GV.geometry(b[i])]
    looks = [GV.label(b[i]) for i in a if i in b and
             {k: v for k, v in a[i].items() if k not in GV.GEO_KEYS and k not in ("text", "runs")} !=
             {k: v for k, v in b[i].items() if k not in GV.GEO_KEYS and k not in ("text", "runs")}]
    if moved:
        out.append("Cambia de sitio o de tamaño: " + ", ".join(moved) + ".")
    if looks:
        out.append("Cambia el aspecto de: " + ", ".join(looks) + ".")
    return out


def made_states(cfg_dir: str, t: dict, pending: bool = False) -> list[dict]:
    """Los diseños que salieron de la plantilla: {"design", "path", "name", "state": update|current|delivered|free|
    gone, "text"}. «update» = se puede poner al día (sin entregar y con sus bloqueos). `pending` = la plantilla está
    a punto de cambiar (hoja 9): lo que está al día con la de ahora también se pondría al día."""
    import graphics_engine as G
    out = []
    for m in t.get("made") or []:
        p = m.get("path")
        try:
            d = G.load(p)
        except (OSError, ValueError, TypeError):
            out.append(dict(m, name="", state="gone", text="Ya no está"))
            continue
        ft = d.get("from_template") or {}
        if d.get("delivered"):
            st, txt = "delivered", "Exportado: no lo marco por si ya lo entregaste"
        elif ft.get("free"):
            st, txt = "free", "Va por su cuenta"
        elif int(ft.get("rev") or 0) >= int(t.get("rev", 1)) + (1 if pending else 0):
            st, txt = "current", "Al día"
        else:
            st, txt = "update", "Se pondrá al día"
        when = time.strftime("%d/%m", time.localtime(d["delivered"])) if d.get("delivered") else ""
        out.append(dict(m, name=d.get("name", ""), state=st,
                        text=(f"Exportado el {when}: no lo marco por si ya lo entregaste" if when else txt),
                        delivered=bool(d.get("delivered"))))
    return out


def update_made(cfg_dir: str, t: dict, paths: list[str], chosen: bool = False) -> list[tuple[str, dict]]:
    """Pone al día solo los diseños elegidos (nunca uno suelto; uno exportado, solo si la persona lo eligió:
    `chosen`): la plantilla nueva con lo que cada uno tenía rellenado. Devuelve [(ruta, diseño de antes)] para
    `undo_made`."""
    import graphics_engine as G
    undo = []
    for p in paths:
        try:
            d = G.load(p)
        except (OSError, ValueError):
            continue
        ft = d.get("from_template") or {}
        if (d.get("delivered") and not chosen) or ft.get("free") or ft.get("id") != t["id"]:
            continue
        new = fill(t, ft.get("values") or {})
        new.update(id=d["id"], name=d.get("name", new["name"]))
        if d.get("delivered"):
            new["delivered"] = d["delivered"]          # ya exportado: lo sigue diciendo
        undo.append((p, d))
        _write(p, new)
        for m in t.get("made") or []:
            if m.get("path") == p:
                m["rev"] = t.get("rev", 1)
    return undo


def undo_made(undo: list[tuple[str, dict]]) -> None:
    """«Ponerlos al día se deshace de una vez»."""
    for p, d in undo:
        _write(p, d)


# ------------------------------------------------------------------ llevarla a otro equipo

def export(t: dict, path: str) -> str:
    """«Exportar plantilla»: sin fotos ni datos dentro (ni lo hecho con ella, ni las revisiones de antes; los textos
    de los campos se cambian por su nombre)."""
    out = copy.deepcopy(t)
    out.update(made=[], revs={}, uses=0)
    by = {}
    for e in _elements(out["design"]):
        by[e.get("id")] = e
    for f in out["fields"]:
        if f["key"] in ("title", "info"):
            for i in f["ids"]:
                if i in by:
                    by[i]["text"] = f["label"]
                    by[i].pop("runs", None)
    for e in _elements(out["design"]):
        if e.get("type") == "image":                # ni fotos ni logos de nadie: queda el hueco
            for k in PHOTO_KEYS:
                e.pop(k, None)
            e["slot"] = "photo" if not e.get("locked") else "logo"
    if not path.endswith(EXT):
        path += EXT
    return _write(path, out)


def import_file(cfg_dir: str, path: str, folder: str = "Importadas") -> dict:
    """Importar: nunca pisa (si el id ya existe, otro), a la carpeta «Importadas»."""
    import graphics_engine as G
    t = load(path)
    if os.path.exists(_path(cfg_dir, t["id"])):
        t["id"] = G.new_id()
    t.update(folder=folder, made=[], revs={}, uses=0)
    save(cfg_dir, t)
    return t
