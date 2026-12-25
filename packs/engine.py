"""El pack (sin Qt): piezas × medidas con huecos enlazados a los datos, retoques a mano y avisos.

Documento `.pfpack` (JSON):

    {"format": "phootflow-pack", "version": 1, "id", "name", "kind": "match", "style": "grada",
     "source": {"kind": "sports", "club": ruta del .pfsports, "event": id} | {"kind": "manual"},
     "data": {...},                     # la última lectura de los datos (`match_data.from_sports`)
     "sizes": ["post", "story", "poster"],
     "pieces": {pieza: {"on": True, "slots": {hueco: {"seen": valor que enseña, "hand": None | valor a mano,
                                                     "box": None | [x, y, w, h] movido a mano (0..1),
                                                     "left": False}}}},          # «Dejarla así» con el dato que falta
     "photos": {pieza: [rutas]}, "names": {"rival_short": ""}}

Reglas:
- Un hueco enlazado enseña lo que **vio** (`seen`) la última vez que se aplicaron los datos. Si los datos cambian,
  `pending` dice qué cambia y en qué piezas, **sin tocar nada**; `apply` lo pone en las piezas que digas («Cambiar en
  estas», «Una por una»); «Ahora no» = no llamar a `apply`.
- Lo cambiado a mano (`hand`) **nunca** se pisa: `pending` lo cuenta aparte («Tu titular se queda») y `relink` lo
  vuelve a enlazar.
- Falta un dato obligatorio → `missing` lo dice con su frase y dos salidas: ponerlo o «Dejarla así» (`leave`): el
  hueco sale limpio, nunca un «00:00».
- Un nombre que no cabe → `fit` lo encoge hasta un límite; si aun así no se lee, `long_names` pide un nombre corto
  (`names`), que solo cambia lo que se ve en las piezas, no el dato de SPORTS.
"""
from __future__ import annotations

import copy
import json
import os
import time
import uuid

from packs import kinds as K

FORMAT = "phootflow-pack"
VERSION = 1
EXT = ".pfpack"
SIZES = {"post": {"name": "Post", "ratio": "4:5", "w": 1080, "h": 1350, "unit": "px"},
         "story": {"name": "Historia", "ratio": "9:16", "w": 1080, "h": 1920, "unit": "px"},
         "poster": {"name": "Cartel", "ratio": "A3", "w": 297, "h": 420, "unit": "mm"}}
SIZE_ORDER = ("post", "story", "poster")
MIN_FIT = 0.7          # un nombre se encoge como mucho al 70 % antes de pedir uno corto
MISSING_TEXT = {"time": "Falta la hora. {pieza} sale sin ella: queda el hueco limpio, no un «00:00».",
                "date": "Falta la fecha. {pieza} sale sin ella.",
                "rival": "Falta el rival. {pieza} sale sin su nombre.",
                "score": "Falta el resultado. {pieza} no se puede hacer sin él.",
                "lineup": "Falta la alineación. {pieza} sale sin jugadores.",
                "mvp": "Falta el jugador del partido. {pieza} sale sin nombre.",
                "club": "Falta el nombre del club."}
ACTIONS = {"time": "Poner la hora", "date": "Poner la fecha", "rival": "Poner el rival", "score": "Poner el resultado",
           "lineup": "Poner la alineación", "mvp": "Elegir al jugador", "club": "Poner el nombre"}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _slot_state(value) -> dict:
    return {"seen": copy.deepcopy(value), "hand": None, "box": None, "left": False}


def data_value(pack: dict, bind: str | None):
    """El valor de un dato para un hueco. «photo:<pieza>» = las fotos elegidas de esa pieza."""
    if bind is None:
        return None
    if bind.startswith("photo:"):
        return list(pack.get("photos", {}).get(bind[6:], []))
    if bind == "rival" and pack.get("names", {}).get("rival_short"):
        return pack["names"]["rival_short"]
    return copy.deepcopy(pack.get("data", {}).get(bind, ""))


def new_pack(kind: str, style: str, data: dict, source: dict | None = None, name: str = "") -> dict:
    k = K.kind(kind)
    pack = {"format": FORMAT, "version": VERSION, "id": new_id(), "name": name or k["name"], "kind": kind,
            "style": style, "source": source or {"kind": "manual"}, "data": copy.deepcopy(data),
            "sizes": list(SIZE_ORDER), "pieces": {}, "photos": {}, "names": {"rival_short": ""},
            "created": time.time(), "modified": time.time()}
    for p in k["pieces"]:
        pack["pieces"][p["id"]] = {"on": True, "slots": {
            s["id"]: _slot_state(data_value(pack, s["bind"]) if s["bind"] else s["text"]) for s in p["slots"]}}
    return pack


def normalize(pack: dict) -> dict:
    """Sanea un pack leído de disco y completa los huecos que falten (un tipo de pack con huecos nuevos)."""
    if not isinstance(pack, dict) or pack.get("format") not in (None, FORMAT):
        raise ValueError("No es un pack de PhootFlow.")
    if int(pack.get("version") or VERSION) > VERSION:
        raise ValueError("Este pack es de una versión más nueva de PhootFlow.")
    p = copy.deepcopy(pack)
    k = K.kind(p.get("kind") or "match")
    p.update(format=FORMAT, version=VERSION, kind=k["id"])
    p["id"] = str(p.get("id") or new_id())
    p["name"] = str(p.get("name") or k["name"])[:120]
    p["style"] = str(p.get("style") or "grada")
    p["sizes"] = [s for s in p.get("sizes") or SIZE_ORDER if s in SIZES] or list(SIZE_ORDER)
    p["data"] = p.get("data") if isinstance(p.get("data"), dict) else {}
    p["photos"] = {str(a): [str(x) for x in b if x] for a, b in (p.get("photos") or {}).items() if isinstance(b, list)}
    p["names"] = {"rival_short": str((p.get("names") or {}).get("rival_short") or "")[:40]}
    p["source"] = p.get("source") if isinstance(p.get("source"), dict) else {"kind": "manual"}
    pieces = p.get("pieces") if isinstance(p.get("pieces"), dict) else {}
    out = {}
    for pc in k["pieces"]:
        cur = pieces.get(pc["id"]) if isinstance(pieces.get(pc["id"]), dict) else {}
        sl = cur.get("slots") if isinstance(cur.get("slots"), dict) else {}
        state = {}
        for s in pc["slots"]:
            x = sl.get(s["id"]) if isinstance(sl.get(s["id"]), dict) else None
            if x is None:
                x = _slot_state(data_value(p, s["bind"]) if s["bind"] else s["text"])
            box = x.get("box")
            state[s["id"]] = {"seen": x.get("seen"), "hand": x.get("hand"), "left": bool(x.get("left")),
                              "box": [float(v) for v in box] if isinstance(box, list) and len(box) == 4 else None}
        out[pc["id"]] = {"on": bool(cur.get("on", True)), "slots": state}
    p["pieces"] = out
    return p


# ------------------------------------------------------------------ lo que se ve
def value(pack: dict, pid: str, sid: str):
    """Lo que enseña un hueco: lo puesto a mano; si no, lo que vio de los datos; «Dejarla así» = vacío."""
    st = pack["pieces"][pid]["slots"][sid]
    if st["hand"] is not None:
        return st["hand"]
    return st["seen"]


def is_hand(pack: dict, pid: str, sid: str) -> bool:
    st = pack["pieces"][pid]["slots"][sid]
    return st["hand"] is not None or st["box"] is not None


def set_hand(pack: dict, pid: str, sid: str, val) -> None:
    """Escribir a mano en un hueco: ya no lo cambia un dato nuevo."""
    pack["pieces"][pid]["slots"][sid]["hand"] = copy.deepcopy(val)
    _touch(pack)


def move(pack: dict, pid: str, sid: str, box: list[float] | None) -> None:
    """Mover o cambiar de tamaño un hueco a mano (x, y, w, h en 0..1 de la pieza); None = a su sitio."""
    pack["pieces"][pid]["slots"][sid]["box"] = [float(v) for v in box] if box else None
    _touch(pack)


def relink(pack: dict, pid: str, sid: str, keep_box: bool = True) -> None:
    """«Volver a enlazar»: el hueco vuelve a enseñar el dato de ahora."""
    s = K.slots(pack["kind"], pid)[sid]
    st = pack["pieces"][pid]["slots"][sid]
    st["hand"] = None
    if not keep_box:
        st["box"] = None
    st["seen"] = data_value(pack, s["bind"]) if s["bind"] else s["text"]
    _touch(pack)


def set_photos(pack: dict, pid: str, paths: list[str]) -> None:
    """Las fotos de una pieza; los huecos de foto de esa pieza las enseñan al momento (no son un dato de SPORTS)."""
    pack.setdefault("photos", {})[pid] = [str(p) for p in paths]
    for s in K.piece(pack["kind"], pid)["slots"]:
        if s["bind"] == f"photo:{pid}":
            pack["pieces"][pid]["slots"][s["id"]]["seen"] = list(paths)
    _touch(pack)


def set_short_name(pack: dict, text: str) -> None:
    """Un nombre corto del rival solo para las piezas («Valdehierro»). Vacío = el nombre entero."""
    pack.setdefault("names", {})["rival_short"] = (text or "").strip()[:40]
    apply(pack, pack["data"], keys=["rival"])


def set_on(pack: dict, pid: str, on: bool) -> None:
    pack["pieces"][pid]["on"] = bool(on)
    _touch(pack)


def _touch(pack: dict) -> None:
    pack["modified"] = time.time()


# ------------------------------------------------------------------ datos nuevos
def pending(pack: dict, new_data: dict | None = None) -> list[dict]:
    """Lo que cambiaría con los datos de ahora, sin tocar nada. Una fila por dato:
    {"key", "old", "new", "pieces": [piezas que lo cambiarían], "kept": [(pieza, hueco) retocadas a mano]}."""
    probe = dict(pack, data=new_data if new_data is not None else pack["data"])
    rows: dict[str, dict] = {}
    for pc in K.kind(pack["kind"])["pieces"]:
        for s in pc["slots"]:
            b = s["bind"]
            if not b or b.startswith("photo:"):
                continue
            st = pack["pieces"][pc["id"]]["slots"][s["id"]]
            new = data_value(probe, b)
            if new == st["seen"]:
                continue
            row = rows.setdefault(b, {"key": b, "old": st["seen"], "new": new, "pieces": [], "kept": []})
            if st["hand"] is not None:
                row["kept"].append((pc["id"], s["id"]))
            elif pc["id"] not in row["pieces"]:
                row["pieces"].append(pc["id"])
    return list(rows.values())


def apply(pack: dict, new_data: dict, keys: list[str] | None = None, pieces: list[str] | None = None) -> dict:
    """Guarda los datos nuevos y los pone en los huecos enlazados de `pieces` (todas si None) para `keys` (todos si
    None). Lo puesto a mano no se toca. Devuelve {"changed": [(pieza, hueco)], "kept": [(pieza, hueco)]}."""
    pack["data"] = copy.deepcopy(new_data)
    out = {"changed": [], "kept": []}
    for pc in K.kind(pack["kind"])["pieces"]:
        if pieces is not None and pc["id"] not in pieces:
            continue
        for s in pc["slots"]:
            b = s["bind"]
            if not b or b.startswith("photo:") or (keys is not None and b not in keys):
                continue
            st = pack["pieces"][pc["id"]]["slots"][s["id"]]
            new = data_value(pack, b)
            if new == st["seen"]:
                continue
            if st["hand"] is not None:
                out["kept"].append((pc["id"], s["id"]))
                continue
            st["seen"], st["left"] = new, False
            out["changed"].append((pc["id"], s["id"]))
    _touch(pack)
    return out


# ------------------------------------------------------------------ lo que falta y lo que no cabe
def _empty(v) -> bool:
    if isinstance(v, dict):
        return not (v.get("path") or v.get("initials"))
    return v in (None, "", [], {})


OPTIONAL_NAMES = {"score": "Marcador", "scorers": "Goleadores", "rival_scorers": "Goles del rival",
                  "table": "Clasificación", "note": "Lo que hizo el mejor jugador", "crest_rival": "Escudo del rival",
                  "sepia": "Fotos viradas a sepia",
                  "kid_photos": "Fotos con permiso en lugar de los dibujos"}


def optional(st: dict) -> dict:
    """Huecos que el estilo deja encender y apagar con un clic, con cómo vienen de fábrica ({hueco: True|False}).
    Vale para cualquier estilo: Cantera trae marcador, goleadores y clasificación apagados."""
    return dict((st or {}).get("optional") or {})


def shown(pack: dict, st: dict, sid: str) -> bool:
    """Si un hueco se ve en las piezas: lo elegido en este pack o, si no, lo del estilo. Lo que no es opcional, sí."""
    opt = optional(st)
    if sid not in opt:
        return True
    return bool(pack.get("shown", {}).get(sid, opt[sid]))


def set_shown(pack: dict, sid: str, on: bool) -> None:
    pack.setdefault("shown", {})[sid] = bool(on)
    _touch(pack)


def missing(pack: dict, st: dict | None = None) -> list[dict]:
    """Datos obligatorios que faltan en las piezas encendidas: {"piece", "slot", "key", "text", "action"}.
    Lo que se dejó así a propósito (`leave`) o se apagó en el estilo (`shown`) no se vuelve a decir."""
    out = []
    style = st
    for pc in K.kind(pack["kind"])["pieces"]:
        if not pack["pieces"][pc["id"]]["on"]:
            continue
        for s in pc["slots"]:
            st = pack["pieces"][pc["id"]]["slots"][s["id"]]
            if not s["required"] or st["left"] or not _empty(value(pack, pc["id"], s["id"])):
                continue
            if style is not None and not shown(pack, style, s["id"]):
                continue
            key = s["bind"] or s["id"]
            out.append({"piece": pc["id"], "slot": s["id"], "key": key,
                        "text": MISSING_TEXT.get(key, "Falta «{hueco}» en {pieza}.").format(
                            pieza=f"La {pc['name'].lower()}" if pc["id"] == "previa" else pc["name"], hueco=s["id"]),
                        "action": ACTIONS.get(key, "Ponerlo")})
    return out


def leave(pack: dict, pid: str, sid: str) -> None:
    """«Dejarla así»: la pieza sale sin ese dato, con el hueco limpio."""
    pack["pieces"][pid]["slots"][sid]["left"] = True
    _touch(pack)


def text_width(text: str, size: float) -> float:
    """Ancho aproximado de una línea de letra de cartel (mayúsculas anchas): sirve para decidir sin dibujar."""
    w = 0.0
    for ch in text:
        w += 0.3 if ch == " " else 0.5 if ch in "il.,'1|" else 0.62 if ch.isupper() or ch.isdigit() else 0.52
    return w * size


def fit(text: str, box_w: float, size: float, min_ratio: float = MIN_FIT, measure=None) -> dict:
    """Encoger un texto de una línea hasta que quepa en `box_w`: {"size", "ok", "ratio"}. `ok` = cabe sin bajar de
    `min_ratio` del tamaño del estilo. `measure(text, size)` = el ancho real si quien llama lo sabe medir."""
    measure = measure or text_width
    w = measure(text, size)
    if w <= box_w or not text:
        return {"size": size, "ok": True, "ratio": 1.0}
    ratio = box_w / w
    return {"size": size * max(ratio, min_ratio), "ok": ratio >= min_ratio, "ratio": ratio}


def long_names(pack: dict, boxes: dict) -> list[dict]:
    """Nombres que no se leen ni encogidos. `boxes` = {(pieza, hueco, medida): (ancho, tamaño)} que da el estilo al
    colocar. Devuelve un aviso por nombre con lo que sale de cada forma («Entero: no se lee» / «Con «X»»)."""
    seen, out = set(), []
    for (pid, sid, size_id), (w, sz) in boxes.items():
        v = value(pack, pid, sid)
        if not isinstance(v, str) or not v or v in seen:
            continue
        if not fit(v.upper(), w, sz)["ok"]:
            seen.add(v)
            out.append({"text": v, "piece": pid, "slot": sid, "size": size_id,
                        "message": f"«{v}» se encoge hasta un límite; si no se lee, te pido un nombre corto. "
                                   "Ese nombre solo se usa en las piezas.",
                        "suggest": suggest_short(v)})
    return out


def suggest_short(name: str) -> str:
    """Una propuesta de nombre corto: la palabra más larga que no sea de relleno («Unión Valdehierro del Monte» →
    «Valdehierro»). La decide el usuario."""
    words = [w for w in name.split() if w.lower() not in {"de", "del", "la", "el", "los", "las", "y", "club",
                                                          "unión", "union", "deportivo", "atlético", "atletico",
                                                          "c.d.", "u.d.", "cd", "ud", "cf", "sd"}]
    return max(words, key=len) if words else name


# ------------------------------------------------------------------ guardar
def save(pack: dict, path: str) -> str:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return normalize(json.load(f))


def as_template(pack: dict) -> dict:
    """«Guardar como pack»: las piezas, sus medidas, el estilo, los retoques y dónde va cada dato y cada foto, **sin**
    resultados, nombres, dorsales ni fotos de nadie. Lo escrito a mano en un hueco enlazado a un dato se quita (es un
    dato); lo escrito en un texto fijo («¡REMONTADA!») y lo movido se queda."""
    t = normalize(pack)
    t.update(id=new_id(), data={}, photos={}, names={"rival_short": ""}, source={"kind": "manual"})
    t["template"] = True
    for k in ("blocked", "cutouts"):                       # rutas de fotos de este partido
        t.pop(k, None)
    for pc in K.kind(t["kind"])["pieces"]:
        for s in pc["slots"]:
            st = t["pieces"][pc["id"]]["slots"][s["id"]]
            st["left"] = False
            if s["bind"]:
                st["seen"] = [] if s["kind"] in ("list", "photo") else ""
                st["hand"] = None
    return t


def from_template(tpl: dict, data: dict, source: dict | None = None, name: str = "") -> dict:
    """Una jornada nueva desde un pack guardado: sus retoques y su estilo con los datos de ahora."""
    p = normalize(tpl)
    p.pop("template", None)
    p.update(id=new_id(), source=source or {"kind": "manual"}, name=name or p["name"], created=time.time())
    apply(p, data)
    return p


def packs_dir(cfg_dir: str) -> str:
    """«Mis packs»: `%APPDATA%\\PhootFlow\\packs\\<id>.pfpack` (solo en este equipo)."""
    return os.path.join(cfg_dir, "packs")


def save_template(cfg_dir: str, pack: dict, name: str = "") -> str:
    t = as_template(pack) if not pack.get("template") else normalize(pack)
    if name:
        t["name"] = name.strip()[:120] or t["name"]
    os.makedirs(packs_dir(cfg_dir), exist_ok=True)
    return save(t, os.path.join(packs_dir(cfg_dir), t["id"] + EXT))


def list_templates(cfg_dir: str, kind: str | None = None) -> list[dict]:
    """Los packs guardados (los dañados se saltan), del más nuevo al más viejo."""
    out, d = [], packs_dir(cfg_dir)
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(EXT):
            try:
                t = load(os.path.join(d, f))
            except (OSError, ValueError, KeyError):
                continue
            if kind is None or t["kind"] == kind:
                out.append(t)
    return sorted(out, key=lambda t: -float(t.get("modified") or 0))
