"""Fotos para tiendas online de PRODUCT STUDIO (fase 5, D-332; lámina «ProductLuzTienda», vistas 4 a 6). Sin Qt.

- **Perfiles de tienda como datos** (`assets/product/tiendas.json`; los del usuario en `product\\tiendas\\<id>.json`
  mandan por id): proporción, lado largo, mínimo, fondo, relleno, con la **página oficial** (`url`) y la fecha en que
  se comprobó (`checked`). `verified` = lo confirmado en esa página; lo demás se enseña como «sin comprobar»
  (`unverified`). Una tienda que no se pudo leer (Amazon pide iniciar sesión) va entera «sin comprobar».
- **Qué foto va** (`sources`): principal = el recorte sobre blanco puro; secundaria y promocional = las escenas
  (se rehacen desde el recorte con los ajustes guardados y la proporción de la tienda: el producto nunca se
  remuestrea en la escena); detalle = la foto de partida. Varias tiendas y proporciones a la vez (`plan`).
- **Revisión** (`review`) antes de guardar: tamaño (contra la tienda y la categoría), fondo blanco en las cuatro
  esquinas, cuánto ocupa el producto, si se sale del cuadro (eso **impide** guardar) y **fidelidad**: el producto
  comparado punto por punto con el recorte reducido igual.
- **Lote** (`Batch`): todos los productos a la vez, con cancelar y reanudar (estado en `<carpeta>/Tienda/
  .phootflow_tienda.json`); nunca pisa un archivo que no hizo PhootFlow («-2»); `outdated` = lo guardado cuya
  foto o escena cambió después (se avisa; nada se rehace solo). `csv_rows` = la lista para la tienda.
- **Nada se sube** a ninguna tienda: los archivos quedan en `<carpeta>/Tienda/<tienda>/`.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import re
import threading

import cv2
import numpy as np

import product.model as PM
import product.scene as SC
from textos import claro

TIENDA = "Tienda"
STATE = ".phootflow_tienda.json"
ROLES = {"principal": ("Principal", "Recorte, fondo blanco"), "secundaria": ("Secundaria", "Escena"),
         "promocional": ("Promocional", "Otra escena"), "detalle": ("Detalle", "La foto de partida")}
DEFAULT_ROLES = ("principal", "secundaria", "promocional")
FIELDS = {"aspect": "proporción", "long_px": "lado largo", "min_px": "mínimo", "max_px": "máximo",
          "fill": "cuánto ocupa el producto", "background": "fondo", "width_px": "ancho"}
WHITE_TOL = 0                # «blanco puro» = 255, 255, 255
FIDELITY_TOL = 3             # diferencia máxima (0..255) en el interior del producto tras reducir
JPEG_Q = 92
FIT_AIR = 0.04               # aire que deja «Encajarlo» a cada lado


# ------------------------------------------------------------------ perfiles
def builtin_path() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "product",
                        "tiendas.json")


def user_dir(cfg: str) -> str:
    return os.path.join(cfg, "product", "tiendas")


def stores(cfg: str | None = None) -> dict[str, dict]:
    """{id: perfil} con los incluidos y los del usuario (mandan por id)."""
    with open(builtin_path(), encoding="utf-8") as f:
        out = {s["id"]: _clean(s) for s in json.load(f)["stores"]}
    d = user_dir(cfg) if cfg else ""
    if d and os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n.endswith(".json"):
                try:
                    with open(os.path.join(d, n), encoding="utf-8") as f:
                        s = json.load(f)
                    s.setdefault("id", n[:-5])
                    out[s["id"]] = _clean(dict(out.get(s["id"], {}), **s, own=True))
                except (OSError, ValueError):
                    continue
    return out


def _clean(s: dict) -> dict:
    s = dict(s)
    s["aspect"] = s.get("aspect") if s.get("aspect") in SC.ASPECTS else "1:1"
    s["long_px"] = int(max(200, min(8000, float(s.get("long_px") or 2000))))
    s["min_px"] = int(s.get("min_px") or 0)
    s["background"] = "white" if s.get("background") == "white" else "any"
    s["verified"] = [k for k in s.get("verified") or [] if k in FIELDS]
    return s


def save_store(cfg: str, s: dict) -> str:
    """Guarda un perfil propio (o el cambio de uno incluido) con lo que el usuario escribió."""
    os.makedirs(user_dir(cfg), exist_ok=True)
    p = os.path.join(user_dir(cfg), f"{PM.safe_name(s['id'])}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    return p


def unverified(s: dict) -> list[str]:
    """Lo de la tienda que no se confirmó en su página (para que se vea). Vacío = todo comprobado o propio."""
    if s.get("own") and not s.get("url"):
        return []
    keys = [k for k in ("aspect", "long_px", "min_px", "fill", "background") if s.get(k) not in (None, 0, "any")]
    return [FIELDS[k] for k in keys if k not in s.get("verified", [])]


def checked_text(s: dict) -> str:
    if s.get("own") and not s.get("url"):
        return "Medida tuya"
    miss = unverified(s)
    when = "/".join(reversed((s.get("checked") or "?").split("-")))
    if not s.get("verified"):
        return f"Sin comprobar (revisado {when})" + (f": {s['why_unverified']}" if s.get("why_unverified") else "")
    return f"Comprobado en su página el {when}" + (f" · sin comprobar: {', '.join(miss)}" if miss else "")


# ------------------------------------------------------------------ fuentes
def _cutouts(p: dict) -> list[dict]:
    return [im for im in p["images"] if im["process"] == "cutout"]


def sources(doc: dict, pid: str) -> dict[str, dict]:
    """{papel: {"kind": cutout|scene|photo, "image": ficha, "cutout": ficha del recorte o None}} lo que hay."""
    p = PM.product(doc, pid)
    if p is None:
        return {}
    out = {}
    cuts = _cutouts(p)
    if cuts:
        main = next((c for c in cuts if (PM.image(doc, pid, c["derived_from"]) or {}).get("role") == "principal"),
                    cuts[0])
        out["principal"] = {"kind": "cutout", "image": main, "cutout": main}
    scenes = [im for im in p["images"] if im["process"] == "scene"]
    promo = [s for s in scenes if s["role"] == "promocional"]
    if scenes:
        first = next((s for s in scenes if s not in promo), scenes[0])
        out["secundaria"] = {"kind": "scene", "image": first, "cutout": PM.image(doc, pid, first["derived_from"])}
        second = promo[0] if promo else next((s for s in scenes if s is not first), None)
        if second is not None:
            out["promocional"] = {"kind": "scene", "image": second,
                                  "cutout": PM.image(doc, pid, second["derived_from"])}
    photos = [im for im in p["images"] if not im["process"]]
    if photos:
        ph = next((im for im in photos if im["role"] == "principal"), photos[0])
        out["detalle"] = {"kind": "photo", "image": ph, "cutout": None}
    return out


def missing(doc: dict, pid: str, roles) -> list[str]:
    """Lo que falta para esos papeles («Falta el recorte», «Falta una escena»)."""
    have = sources(doc, pid)
    need = {"principal": "Falta el recorte", "secundaria": "Falta una escena", "promocional": "Falta otra escena",
            "detalle": "Falta la foto"}
    return [need[r] for r in roles if r not in have]


# ------------------------------------------------------------------ plan y nombres
def folder(doc: dict) -> str:
    return os.path.join(doc["folder"], TIENDA)


NAME = "{referencia}_{foto}"       # cómo se llaman si no dices otra cosa
NAME_FIELDS = {"referencia": "Referencia", "producto": "Producto", "tienda": "Tienda", "foto": "Foto"}


def name_error(pattern: str) -> str:
    """Por qué no vale un nombre («» = vale): sin el producto o sin la foto, dos archivos se llamarían igual."""
    used = set(re.findall(r"\{([^{}]*)\}", pattern))
    if used - set(NAME_FIELDS):
        return "No se conoce «" + "», «".join(sorted(used - set(NAME_FIELDS))) + "»."
    if "foto" not in used:
        return "Falta {foto}: la principal y la secundaria se llamarían igual."
    if not used & {"referencia", "producto"}:
        return "Falta {referencia} o {producto}: todos los productos se llamarían igual."
    return ""


def name_pattern(doc: dict, st: dict | None = None) -> str:
    """El de este proyecto (en el archivo de la tienda, junto a sus fotos) o el de siempre."""
    got = ((st or load_state(doc)) if doc.get("folder") else {}).get("names")
    return got if isinstance(got, str) and not name_error(got) else NAME


def set_name_pattern(doc: dict, pattern: str) -> None:
    """Para las que se guarden desde ahora: las ya guardadas conservan su nombre."""
    if name_error(pattern):
        raise ValueError(name_error(pattern))
    _change(doc, lambda st: st.update(names=pattern))


def file_name(p: dict, role: str, pattern: str = NAME, store: str = "") -> str:
    vals = {"referencia": p.get("sku") or p.get("name") or "producto", "producto": p.get("name") or "producto",
            "tienda": store, "foto": role}
    # cada dato, saneado y con su tope: uno largo no se come el papel de la foto
    name = re.sub(r"\{([^{}]*)\}", lambda m: PM.safe_name(vals[m[1]]), re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", pattern))
    return re.sub(r"\s+", " ", name).strip(" .") + ".jpg"


def plan(doc: dict, store_ids, roles=DEFAULT_ROLES, cfg: str | None = None, pids=None,
         state: dict | None = None) -> list[dict]:
    """Un trabajo por producto × tienda × papel que tenga fuente. Las tiendas que solo piden la principal
    (`roles` del perfil) solo la llevan."""
    st, names = stores(cfg), name_pattern(doc, state)
    jobs = []
    for p in doc["products"]:
        if pids is not None and p["id"] not in pids:
            continue
        have = sources(doc, p["id"])
        for sid in store_ids:
            s = st.get(sid)
            if s is None:
                continue
            for r in roles:
                if r not in have or (s.get("roles") and r not in s["roles"]):
                    continue
                jobs.append({"pid": p["id"], "store": sid, "role": r,
                             "dest": os.path.join(folder(doc), PM.safe_name(s["name"]),
                                                  file_name(p, r, names, s["name"]))})
    return jobs


# ------------------------------------------------------------------ hacer una imagen
def _read_rgba(path: str) -> np.ndarray:
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if a is None:
        raise ValueError(f"No se puede leer {os.path.basename(path)}.")
    if a.ndim == 2:
        a = cv2.cvtColor(a, cv2.COLOR_GRAY2BGRA)
    elif a.shape[2] == 3:
        a = cv2.cvtColor(a, cv2.COLOR_BGR2BGRA)
    if a.dtype != np.uint8:
        a = (a / 257).astype(np.uint8)
    return cv2.cvtColor(a, cv2.COLOR_BGRA2RGBA)


def _fill(cat: dict, s: dict) -> float:
    pre = (cat or {}).get("preflight") or {}
    hi = float(pre.get("fill_max", 85)) / 100
    if s.get("fill"):
        hi = min(hi, float(s["fill"][1]))
    return max(0.3, hi)


def make(doc: dict, job: dict, cfg: str | None = None) -> dict:
    """La imagen del trabajo (RGB uint8, ya a la medida de la tienda) y lo necesario para revisarla."""
    import product.profiles as PP
    s = stores(cfg)[job["store"]]
    p = PM.product(doc, job["pid"])
    src = sources(doc, job["pid"])[job["role"]]
    cat = PP.get(cfg, PM.effective_category(doc, p))
    import product.cutout as CO
    kind = src["kind"]
    if kind == "scene" and CO.edited(PM.image_path(doc, src["image"])):
        kind = "retouched"                      # la escena, con lo que le hiciste en Edits
    cut = _read_rgba(PM.image_path(doc, src["cutout"])) if src["cutout"] and kind != "retouched" else None
    if src["kind"] == "cutout":
        fill = _fill(cat, s)
        st = dict(SC.DEFAULTS, background="white" if s["background"] == "white" else "blanco",
                  aspect=s["aspect"], scale=fill, floor=0.5 + fill / 2, x=0.5, contact=0, cast=0, reflect=0)
        img, lay = SC.render(cut, st)
    elif kind == "scene":
        st = dict(src["cutout"].get("scene") or SC.DEFAULTS, aspect=s["aspect"])
        if fitted(doc, job):
            st = fit_settings(cut, st)
        img, lay = SC.render(cut, st)
    else:
        # la foto como la dejaste (Studio, Edits), también RAW y de lado
        img, lay = _fit_photo(CO.load(PM.image_path(doc, src["image"])), s["aspect"]), None
    full = img
    img = _to_size(img, s)
    return {"img": img, "full_shape": full.shape[:2], "lay": lay, "cutout": cut, "store": s, "category": cat,
            "kind": kind, "src_sig": source_sig(doc, job)}


def fit_settings(cut: np.ndarray, settings: dict) -> dict:
    """La misma escena con el producto entero dentro y aire alrededor (`FIT_AIR`). El producto no se toca ni se
    reduce: se ve más fondo y, si hace falta, se aparta del borde."""
    s = SC.clean(settings) or dict(SC.DEFAULTS)
    ph, pw = SC.crop_to_alpha(cut).shape[:2]
    room = 1 - 2 * FIT_AIR
    s["scale"] = max(0.15, min(s["scale"], room, room * SC.ASPECTS[s["aspect"]] * ph / pw))
    lay = SC.layout(ph, pw, s)
    half, tall = pw / lay["w"] / 2, ph / lay["h"]
    # uno muy alargado no deja tanto aire: centrado
    s["x"] = min(max(s["x"], half + FIT_AIR), 1 - half - FIT_AIR) if half + FIT_AIR < 0.5 else 0.5
    s["floor"] = min(max(s["floor"], tall + FIT_AIR), 1 - FIT_AIR)
    return s


def fitted(doc: dict, job: dict, st: dict | None = None) -> bool:
    return bool(doc.get("folder")) and _key(job) in ((st or load_state(doc)).get("fit") or [])


def set_fitted(doc: dict, job: dict, on: bool = True) -> None:
    """«Encajarlo»: solo esta foto de esta tienda; la escena de «Escena» y las demás tiendas siguen igual."""
    def fn(st):
        keys = set(st.get("fit") or [])
        (keys.add if on else keys.discard)(_key(job))
        st["fit"] = sorted(keys)
    _change(doc, fn)


def _fit_photo(rgb: np.ndarray, aspect: str) -> np.ndarray:
    """La foto entera en la proporción, con el borde de su propio color (no se recorta nada del producto)."""
    r = SC.ASPECTS[aspect]
    h, w = rgb.shape[:2]
    H, W = (h, int(round(h * r))) if w / h < r else (int(round(w / r)), w)
    edge = np.median(np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]), 0)
    out = np.empty((H, W, 3), np.uint8)
    out[:] = edge.astype(np.uint8)
    y0, x0 = (H - h) // 2, (W - w) // 2
    out[y0:y0 + h, x0:x0 + w] = rgb
    return out


def _to_size(img: np.ndarray, s: dict) -> np.ndarray:
    """Al lado largo de la tienda, **sin ampliar nunca** (si es más pequeña, la revisión lo dice)."""
    h, w = img.shape[:2]
    f = min(1.0, s["long_px"] / max(h, w))
    if s.get("width_px"):
        f = min(f, s["width_px"] / w)
    if f >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)


# ------------------------------------------------------------------ revisión
def review(res: dict) -> list[dict]:
    """[{"key", "level": ok|warn|block, "title", "text"}]. Un «block» impide guardar."""
    img, s, cat = res["img"], res["store"], res["category"] or {}
    out = []
    h, w = img.shape[:2]
    long_side = max(h, w)
    pre = cat.get("preflight") or {}
    need = max(int(pre.get("min_long_px") or 0) if res["kind"] != "photo" else 0, s.get("min_px") or 0,
               s["long_px"] if s.get("width_px") is None else 0)
    if long_side < need:
        out.append({"key": "size", "level": "warn", "title": f"Es algo pequeña: {long_side} px",
                    "text": f"Se pide {need} px. Se vería bien, con menos zoom. PhootFlow no la amplía solo."})
    else:
        out.append({"key": "size", "level": "ok", "title": f"{w} × {h} px", "text": "La medida de la tienda."})
    if s["background"] == "white":
        c = np.array([img[0, 0], img[0, -1], img[-1, 0], img[-1, -1]], int)
        ok = bool((c >= 255 - WHITE_TOL).all())
        out.append({"key": "white", "level": "ok" if ok else "warn",
                    "title": "Fondo blanco puro" if ok else "El fondo no es blanco puro",
                    "text": "255, 255, 255 en las cuatro esquinas." if ok else
                    "La tienda pide blanco puro en la principal."})
    lay = res["lay"]
    if lay is not None:
        sh, sw = res["full_shape"]
        part = lay["ph"] / sh
        lo, hi = float(pre.get("fill_min", 0)) / 100, float(pre.get("fill_max", 100)) / 100
        pct = round(part * 100)
        inside = round(lo * 100) <= pct <= round(hi * 100)
        out.append({"key": "fill", "level": "ok" if inside else "warn",
                    "title": f"El producto ocupa el {round(part * 100)} % del alto",
                    "text": (f"Entre el {round(lo * 100)} y el {round(hi * 100)} %, lo que pide la categoría."
                             if lo or hi < 1 else "")})
        cut_off = lay["x0"] <= 0 or lay["y0"] <= 0 or lay["x0"] + lay["pw"] >= sw or lay["y0"] + lay["ph"] >= sh
        if cut_off and _touches(res):
            out.append({"key": "fits", "level": "block", "title": "El producto se sale del cuadro",
                        "text": f"En {s['aspect']} queda cortado: no se guarda hasta arreglarlo."})
        diff = fidelity(res)
        out.append({"key": "fidelity", "level": "ok" if diff <= FIDELITY_TOL else "block",
                    "title": "El producto es el de tu foto" if diff <= FIDELITY_TOL else "El producto ha cambiado",
                    "text": "Comparado punto por punto con el recorte: ninguna diferencia." if diff <= FIDELITY_TOL
                    else f"Diferencia de {diff} sobre 255 con el recorte: no se guarda."})
    if res["kind"] == "retouched":
        out.append({"key": "retouched", "level": "warn", "title": "Lleva tu retoque de Edits",
                    "text": "No se compara con el recorte. Mira que el producto salga entero y, si la tienda pide otra forma "
                            "que la escena, que el margen quede bien."})
    return out


def _touches(res: dict) -> bool:
    lay, cut = res["lay"], SC.crop_to_alpha(res["cutout"])
    a = cut[..., 3] > 8
    sh, sw = res["full_shape"]
    return bool((lay["x0"] <= 0 and a[:, 0].any()) or (lay["y0"] <= 0 and a[0].any())
                or (lay["x0"] + lay["pw"] >= sw and a[:, -1].any()) or (lay["y0"] + lay["ph"] >= sh and a[-1].any()))


def fidelity(res: dict) -> int:
    """Mayor diferencia en el interior opaco del producto entre la imagen y el recorte reducido igual."""
    lay, cut, img = res["lay"], SC.crop_to_alpha(res["cutout"]), res["img"]
    sh, sw = res["full_shape"]
    f = img.shape[0] / sh
    canvas = np.zeros((sh, sw, 3), np.uint8)
    canvas[lay["y0"]:lay["y0"] + lay["ph"], lay["x0"]:lay["x0"] + lay["pw"]] = cut[..., :3]
    mask = np.zeros((sh, sw), np.uint8)
    mask[lay["y0"]:lay["y0"] + lay["ph"], lay["x0"]:lay["x0"] + lay["pw"]] = (cut[..., 3] == 255) * 255
    if f < 1:
        canvas = cv2.resize(canvas, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
        mask = cv2.resize(mask, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA)
    inner = cv2.erode((mask == 255).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if not inner.any():
        return 0
    return int(np.abs(img[inner].astype(int) - canvas[inner].astype(int)).max())


def can_save(checks: list[dict]) -> bool:
    return not any(c["level"] == "block" for c in checks)


# ------------------------------------------------------------------ guardar y lote
def source_sig(doc: dict, job: dict, st: dict | None = None) -> str:
    """Huella de lo que hace la imagen: archivos de partida (tamaño y fecha) + ajustes de escena + perfil."""
    src = sources(doc, job["pid"]).get(job["role"])
    if src is None:
        return ""
    parts = []
    for im in (src["image"], src["cutout"]):
        if im:
            a = doc["assets"].get(im["asset"], {})
            size, mtime = a.get("size"), a.get("mtime")
            try:                                # el archivo de ahora, no el de cuando se añadió
                f = os.stat(a["path"])
                if f.st_size != size or abs(f.st_mtime - float(mtime or 0)) >= 0.01:
                    size, mtime = f.st_size, f.st_mtime
            except (OSError, KeyError):
                pass
            parts.append([size, mtime, im.get("scene")])
            if im["process"] != "cutout":
                import product.cutout as CO
                if CO.edited(a.get("path", "")):
                    parts.append(CO.look(a["path"]))
    parts.append(job["store"])
    if fitted(doc, job, st):
        parts.append("fit")
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def load_state(doc: dict) -> dict:
    try:
        with open(os.path.join(folder(doc), STATE), encoding="utf-8") as f:
            st = json.load(f)
        if isinstance(st, dict):
            st.setdefault("made", {})
            _here(doc, st)
            return st
    except (OSError, ValueError):
        pass
    return {"made": {}, "batch": None}


def _here(doc: dict, st: dict) -> None:
    """Si la carpeta del proyecto se movió, lo apuntado se busca en la de ahora (la ruta desde «Tienda» es la misma). Sin
    esto se guardaba todo otra vez con «-2», o en la carpeta de antes."""
    root = folder(doc)
    base = os.path.normcase(os.path.abspath(root)) + os.sep
    jobs = [(v, "path") for v in st["made"].values()] + [(j, "dest") for j in (st.get("batch") or {}).get("jobs") or []]
    for d, k in jobs:
        p = d.get(k) or ""
        if os.path.normcase(os.path.abspath(p)).startswith(base):
            continue
        parts = p.replace("/", os.sep).split(os.sep)
        if TIENDA in parts:
            i = len(parts) - 1 - parts[::-1].index(TIENDA)
            d[k] = os.path.join(root, *parts[i + 1:])


_LOCK = threading.RLock()


def _change(doc: dict, fn) -> dict:
    """Cambia el apunte de la tienda sin pisar lo que otro hilo haya apuntado mientras («Hacer todas» y la ventana)."""
    with _LOCK:
        st = load_state(doc)
        fn(st)
        save_state(doc, st)
        return st


def save_state(doc: dict, st: dict) -> None:
    os.makedirs(folder(doc), exist_ok=True)
    p = os.path.join(folder(doc), STATE)
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(p + ".part", p)


def _key(job: dict) -> str:
    return f"{job['pid']}|{job['store']}|{job['role']}"


def target(doc: dict, job: dict, st: dict) -> str:
    """Dónde va: la de antes si la hizo PhootFlow; si hay otro archivo con ese nombre, «-2», «-3»… (nunca pisa)."""
    old = st["made"].get(_key(job), {}).get("path")
    if old and os.path.exists(old):
        return old
    dest, (base, ext), n = job["dest"], os.path.splitext(job["dest"]), 2
    # también la de otro producto que se llame igual: antes la pisaba, por ser de PhootFlow
    while os.path.exists(dest):
        dest, n = f"{base}-{n}{ext}", n + 1
    return dest


def keep(doc: dict, job: dict, res: dict) -> str:
    """Guarda la foto y la apunta en el acto: si el programa se corta, se sabe qué está hecho."""
    out = []
    _change(doc, lambda st: out.append(write(doc, job, res, st)))
    return out[0]


def write(doc: dict, job: dict, res: dict, st: dict) -> str:
    """Guarda el JPG (sRGB) y lo apunta como hecho por PhootFlow."""
    from PIL import Image
    import jpeg_out
    dest = target(doc, job, st)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + ".part", "wb") as f:
        jpeg_out.save(Image.fromarray(res["img"]), f, quality=JPEG_Q, optimize=True, subsampling=0)
    os.replace(dest + ".part", dest)
    st["made"][_key(job)] = {"path": dest, "sig": res["src_sig"], "pid": job["pid"], "store": job["store"],
                             "role": job["role"]}
    return dest


def outdated(doc: dict) -> list[dict]:
    """Lo guardado cuya foto, recorte o escena cambió después: se avisa, no se rehace solo."""
    st = load_state(doc)
    out = []
    for k, v in st["made"].items():
        job = {"pid": v["pid"], "store": v["store"], "role": v["role"], "dest": v["path"]}
        if PM.product(doc, v["pid"]) is None or not os.path.exists(v["path"]):
            continue
        if source_sig(doc, job, st) != v["sig"]:
            out.append(job)
    return out


def saved_for(doc: dict, pid: str, st: dict | None = None) -> list[str]:
    return [v["path"] for v in (st or load_state(doc))["made"].values() if v["pid"] == pid and os.path.exists(v["path"])]


class Batch:
    """El lote: hace y guarda los trabajos en orden; lo que se para se sigue luego (`resume`). Los que la revisión
    bloquea no se guardan y quedan en `blocked`. `run` es seguro en un hilo; `cancel` para tras el que está."""

    def __init__(self, doc: dict, jobs: list[dict] | None = None, cfg: str | None = None):
        self.doc, self.cfg = copy.deepcopy(doc), cfg        # tú puedes seguir cambiando cosas mientras
        st = load_state(doc)
        if jobs is None:
            b = st.get("batch") or {}
            jobs = b.get("jobs") or []
            self.done = set(b.get("done") or [])
        else:
            self.done = set()
        self.jobs = [copy.deepcopy(j) for j in jobs]
        self.blocked: list[tuple[dict, str]] = []
        self.errors: list[tuple[dict, str]] = []
        self._cancel = threading.Event()
        _change(doc, self._note)

    def _note(self, st: dict) -> None:
        st["batch"] = None if len(self.done) == len(self.jobs) else {"jobs": self.jobs, "done": sorted(self.done)}

    @classmethod
    def pending(cls, doc: dict) -> int:
        b = load_state(doc).get("batch") or {}
        return len(b.get("jobs") or []) - len(b.get("done") or [])

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self, progress=None) -> int:
        """Hace lo que falte. `progress(hechos, total, trabajo)`. Devuelve los guardados ahora."""
        n = 0
        for i, job in enumerate(self.jobs):
            if self._cancel.is_set():
                break
            k = _key(job)
            if k in self.done:
                continue
            try:
                res = make(self.doc, job, self.cfg)
                checks = review(res)
                if can_save(checks):
                    keep(self.doc, job, res)
                    n += 1
                else:
                    self.blocked.append((job, next(c["title"] for c in checks if c["level"] == "block")))
            except Exception as e:  # noqa: BLE001 — una foto que falla no para el lote
                self.errors.append((job, claro(e)))
                if isinstance(e, OSError) and not os.path.isdir(self.doc["folder"]):
                    self._cancel.set()          # la carpeta ya no está: nada más saldría
                    break
            self.done.add(k)
            _change(self.doc, self._note)
            if progress:
                progress(len(self.done), len(self.jobs), job)
        return n


def csv_rows(doc: dict, cfg: str | None = None) -> list[list[str]]:
    st = load_state(doc)
    rows = [["producto", "sku", "tienda", "foto", "archivo"]]
    names = {sid: s["name"] for sid, s in stores(cfg).items()}
    for v in st["made"].values():
        p = PM.product(doc, v["pid"])
        if p and os.path.exists(v["path"]):
            rows.append([p["name"], p.get("sku", ""), names.get(v["store"], v["store"]), ROLES[v["role"]][0],
                         os.path.relpath(v["path"], doc["folder"])])
    return rows


def write_csv(doc: dict, path: str, cfg: str | None = None) -> str:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f, delimiter=";").writerows(csv_rows(doc, cfg))
    return path
