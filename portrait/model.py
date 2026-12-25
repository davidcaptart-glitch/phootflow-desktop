"""Proyecto de PORTRAIT STUDIO (sin Qt).

Un proyecto es **una sesión de retrato** con su cliente. Guarda datos y relaciones, no fotos:

- las fotos son sesiones de Events (carpetas con sus RAW/JPG y su salida «Editadas») enlazadas por ruta con
  `workspaces.photo_sessions` (enlazar no copia ni mueve nada; importar copia y nunca borra el origen);
- las referencias visuales (moodboard) son fichas de `flow_assets` (ruta, fecha y tamaño), por referencia;
- revelado y retoque viven donde siempre: los JSON de Studio y Edits junto a cada foto.

Lo propio del retrato: tipo (un perfil de `portrait.profiles`), fecha y lugar, cliente, shot list, vestuario,
fondos, esquema de iluminación, notas y privacidad (proyecto sensible y consentimientos).

Valoración (decisión de David, 15/12/2026): las estrellas y la marca de **Studio** son la única; aquí no se guarda
ninguna. `galleries` (lo que se manda para elegir) y `deliveries` (lo entregado, con la lista exacta de archivos
generados) los escribe `portrait.delivery`; `privacy.consent` lleva los usos, hasta cuándo valen y lo retirado.
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

import flow_assets as FA
from workspaces import photo_sessions as PS

FORMAT = "phootflow-portrait"
VERSION = 1
EXT = ".pfportrait"

# Esquemas de iluminación de retrato y fuentes de luz (datos: los usan los perfiles, la planificación y, en la
# fase 4, el analizador de luz para decir qué esquema reconoce en una foto)
LIGHTING = {
    "": "Sin decidir",
    "rembrandt": "Rembrandt", "loop": "Loop", "butterfly": "Butterfly (Paramount)", "split": "Split",
    "clamshell": "Clamshell", "broad": "Luz ancha (broad)", "short": "Luz corta (short)", "rim": "Rim light",
    "backlight": "Contraluz", "high_key": "Clave alta", "low_key": "Clave baja", "natural": "Luz natural",
    "window": "Luz de ventana", "multi": "Esquema de varias luces",
}
MODIFIERS = {
    "softbox": "Softbox", "octabox": "Octabox", "beauty_dish": "Beauty dish", "stripbox": "Stripbox",
    "umbrella": "Paraguas", "reflector": "Reflector", "bare": "Flash directo", "fresnel": "Fresnel",
    "led_panel": "Panel LED", "sun": "Sol", "window": "Ventana", "overcast": "Cielo cubierto",
}
LIGHT_ROLES = {"key": "Principal", "fill": "Relleno", "rim": "Recorte", "hair": "Pelo", "background": "Fondo",
               "kicker": "Kicker"}
# Estado de cada toma de la shot list y del proyecto
SHOT_STATUS = {"todo": "Pendiente", "done": "Hecha", "skip": "Descartada"}
STATUSES = {"planned": "Planificada", "shot": "Disparada", "selection": "En selección", "retouch": "En retoque",
            "delivered": "Entregada", "archived": "Archivada"}
REF_KINDS = ("photo", "image", "design", "vector", "pdf", "document")
CONSENT_USES = {"ai": "Procesar con IA", "portfolio": "Portfolio del fotógrafo", "social": "Redes sociales",
                "corporate": "Web y comunicación de su empresa", "casting": "Casting y comp card",
                "print": "Exposición o impresión publicitaria"}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_RATIO = re.compile(r"^\d{1,2}:\d{1,2}$")


def new_id(prefix: str = "r") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_project(name: str = "Sesión de retrato", kind: str = "studio", date: str = "",
                profile: dict | None = None) -> dict:
    """Proyecto nuevo. Con `profile` (de portrait.profiles) parte de su shot list, sus fondos y su luz; un
    perfil sensible (boudoir) deja el proyecto marcado como sensible."""
    now = time.time()
    doc = {"format": FORMAT, "version": VERSION, "id": new_id("rp"), "name": name, "created": now,
           "modified": now, "type": kind, "date": date or time.strftime("%Y-%m-%d")}
    if profile:
        doc["type"] = profile["id"]
        doc["shots"] = [{"title": s["title"], "ratio": s.get("ratio", ""), "notes": s.get("notes", "")}
                        for s in profile.get("shots", [])]
        doc["backgrounds"] = [{"name": b} for b in profile.get("backgrounds", [])]
        doc["lighting"] = {"scheme": (profile.get("lighting") or [""])[0]}
        doc["privacy"] = {"sensitive": bool(profile.get("sensitive"))}
    return normalize(doc)


# ------------------------------------------------------------------ saneado
def _num(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def _text(v, limit: int = 200) -> str:
    return str(v or "").strip()[:limit]


def _date(v) -> str:
    v = _text(v, 10)
    if not _DATE.match(v):
        return ""
    try:
        time.strptime(v, "%Y-%m-%d")
    except ValueError:
        return ""
    return v


def valid_date(v) -> bool:
    return bool(v) and _date(v) == v


def _time(v) -> str:
    v = _text(v, 5)
    return v if _TIME.match(v) else ""


def _id(v, prefix: str) -> str:
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else new_id(prefix)


def _ratio(v) -> str:
    v = _text(v, 5)
    return v if _RATIO.match(v) else ""


def _shot(s) -> dict | None:
    if not isinstance(s, dict) or not _text(s.get("title")):
        return None
    return {"id": _id(s.get("id"), "s"), "title": _text(s.get("title"), 160), "ratio": _ratio(s.get("ratio")),
            "notes": _text(s.get("notes"), 2000),
            "status": s.get("status") if s.get("status") in SHOT_STATUS else "todo"}


def _item(x, prefix: str) -> dict | None:
    """Prenda de vestuario o fondo: {id, name, notes, done}."""
    if not isinstance(x, dict) or not _text(x.get("name")):
        return None
    return {"id": _id(x.get("id"), prefix), "name": _text(x.get("name"), 160), "notes": _text(x.get("notes"), 2000),
            "done": bool(x.get("done"))}


def _light(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    mod = x.get("modifier") if x.get("modifier") in MODIFIERS else ""
    role = x.get("role") if x.get("role") in LIGHT_ROLES else ""
    if not (mod or role):
        return None
    ang = _num(x.get("angle"), 0.0)
    return {"id": _id(x.get("id"), "l"), "role": role or "key", "modifier": mod or "softbox",
            "angle": round(((ang + 180.0) % 360.0) - 180.0, 1),          # grados: 0 = de frente, + = a la izquierda
            "height": round(min(max(_num(x.get("height"), 0.0), -90.0), 90.0), 1),  # grados sobre los ojos
            "power": round(min(max(_num(x.get("power"), 1.0), 0.0), 10.0), 2),     # relativo (la principal = 1)
            "notes": _text(x.get("notes"), 500)}


def _ref(r, assets: dict) -> dict | None:
    if not isinstance(r, dict) or r.get("asset") not in assets:
        return None
    return {"id": _id(r.get("id"), "m"), "asset": r["asset"], "note": _text(r.get("note"), 500),
            "added": _num(r.get("added"), time.time())}


def _consent(c) -> dict:
    c = c if isinstance(c, dict) else {}
    uses = c.get("uses") if isinstance(c.get("uses"), dict) else {}
    gone = c.get("withdrawn") if isinstance(c.get("withdrawn"), dict) else {}
    return {"uses": {k: bool(uses.get(k)) for k in CONSENT_USES}, "date": _date(c.get("date")),
            "until": _date(c.get("until")),                       # hasta cuándo vale ("" = sin fecha de fin)
            "withdrawn": {k: _date(gone.get(k)) for k in CONSENT_USES if _date(gone.get(k)) and not uses.get(k)},
            "by": _text(c.get("by"), 120), "notes": _text(c.get("notes"), 2000)}


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). Las claves que no conoce se conservan."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de PORTRAIT STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = _id(d.get("id"), "rp")
    d["name"] = _text(d.get("name"), 120) or "Sesión de retrato"
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["type"] = _text(d.get("type"), 40).lower() or "studio"   # el perfil puede no existir aquí: se conserva
    d["status"] = d.get("status") if d.get("status") in STATUSES else "planned"
    d["date"] = _date(d.get("date"))
    d["start"], d["end"] = _time(d.get("start")), _time(d.get("end"))
    d["location"] = _text(d.get("location"), 200)
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"name": _text(c.get("name"), 120), "company": _text(c.get("company"), 120),
                   "email": _text(c.get("email"), 160), "phone": _text(c.get("phone"), 40),
                   "notes": _text(c.get("notes"), 4000)}
    d["people"] = [p for p in (_text(x, 120) for x in d.get("people") or []) if p]
    d["photographer"] = _text(d.get("photographer"), 120)
    seen: set = set()

    def uniq(items):
        out = []
        for x in items:
            if x and x["id"] not in seen:
                seen.add(x["id"])
                out.append(x)
        return out

    d["shots"] = uniq(_shot(s) for s in d.get("shots") or [])
    d["wardrobe"] = uniq(_item(x, "w") for x in d.get("wardrobe") or [])
    d["backgrounds"] = uniq(_item(x, "b") for x in d.get("backgrounds") or [])
    lg = d.get("lighting") if isinstance(d.get("lighting"), dict) else {}
    d["lighting"] = {"scheme": lg.get("scheme") if lg.get("scheme") in LIGHTING else "",
                     "lights": uniq(_light(x) for x in lg.get("lights") or []),
                     "notes": _text(lg.get("notes"), 4000)}
    d["assets"] = {k: v for k, v in (d.get("assets") or {}).items()
                   if isinstance(k, str) and isinstance(v, dict) and v.get("path")} \
        if isinstance(d.get("assets"), dict) else {}
    d["references"] = uniq(_ref(r, d["assets"]) for r in d.get("references") or [])
    sess = []
    for s in d.get("sessions") or []:
        s = PS.clean(s)
        if s and s["id"] not in seen and all(os.path.normcase(s["folder"]) != os.path.normcase(o["folder"])
                                             for o in sess):
            seen.add(s["id"])
            sess.append(s)
    d["sessions"] = sess
    p = d.get("privacy") if isinstance(d.get("privacy"), dict) else {}
    d["privacy"] = {"sensitive": bool(p.get("sensitive")), "consent": _consent(p.get("consent")),
                    "log": [x for x in p.get("log") or [] if isinstance(x, dict)][-500:]}
    for k in ("galleries", "deliveries"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["notes"] = _text(d.get("notes"), 20000)
    d["tags"] = sorted({t for t in (_text(x, 40).lower() for x in d.get("tags") or []) if t})
    return d


# ------------------------------------------------------------------ listas (shot list, vestuario, fondos, luces)
LISTS = {"shots": (_shot, "s"), "wardrobe": (lambda x: _item(x, "w"), "w"),
         "backgrounds": (lambda x: _item(x, "b"), "b")}


def find(doc: dict, key: str, iid: str) -> dict | None:
    items = doc["lighting"]["lights"] if key == "lights" else doc[key]
    return next((x for x in items if x["id"] == iid), None)


def add(doc: dict, key: str, **fields) -> dict:
    """Añade a `shots`, `wardrobe`, `backgrounds` o `lights`. ValueError si falta lo mínimo (título o nombre)."""
    if key == "lights":
        x = _light(fields)
        items = doc["lighting"]["lights"]
    else:
        x = LISTS[key][0](fields)
        items = doc[key]
    if x is None:
        raise ValueError("Falta el título." if key == "shots" else "Falta el nombre.")
    items.append(x)
    return x


def update(doc: dict, key: str, iid: str, **fields) -> dict:
    x = find(doc, key, iid)
    if x is None:
        raise KeyError(iid)
    clean = _light if key == "lights" else LISTS[key][0]
    new = clean(dict(x, **fields))
    if new is None:
        raise ValueError("Falta el título." if key == "shots" else "Falta el nombre.")
    new["id"] = x["id"]
    x.clear()
    x.update(new)
    return x


def remove(doc: dict, key: str, iid: str) -> bool:
    items = doc["lighting"]["lights"] if key == "lights" else doc[key]
    x = find(doc, key, iid)
    if x is None:
        return False
    items.remove(x)
    return True


def move(doc: dict, key: str, iid: str, step: int) -> bool:
    items = doc["lighting"]["lights"] if key == "lights" else doc[key]
    x = find(doc, key, iid)
    if x is None:
        return False
    i = items.index(x)
    j = max(0, min(len(items) - 1, i + step))
    if i == j:
        return False
    items.insert(j, items.pop(i))
    return True


def apply_lighting_preset(doc: dict, scheme: str) -> list[dict]:
    """Pone el esquema y, si aún no hay luces, las de su receta (`LIGHT_RECIPES`)."""
    if scheme not in LIGHTING:
        raise ValueError(f"Esquema desconocido: {scheme}")
    doc["lighting"]["scheme"] = scheme
    if not doc["lighting"]["lights"]:
        for spec in LIGHT_RECIPES.get(scheme, ()):
            doc["lighting"]["lights"].append(_light(spec))
    return doc["lighting"]["lights"]


# Recetas de partida: ángulo horizontal (0 = eje de cámara, + = izquierda del sujeto visto desde cámara), altura
# sobre los ojos y potencia relativa. Son las posiciones de manual de cada esquema, no medidas de una foto.
LIGHT_RECIPES = {
    "rembrandt": ({"role": "key", "modifier": "softbox", "angle": 45, "height": 40, "power": 1.0},
                  {"role": "fill", "modifier": "reflector", "angle": -45, "height": 0, "power": 0.25}),
    "loop": ({"role": "key", "modifier": "softbox", "angle": 30, "height": 30, "power": 1.0},
             {"role": "fill", "modifier": "reflector", "angle": -30, "height": 0, "power": 0.35}),
    "butterfly": ({"role": "key", "modifier": "beauty_dish", "angle": 0, "height": 45, "power": 1.0},),
    "clamshell": ({"role": "key", "modifier": "beauty_dish", "angle": 0, "height": 40, "power": 1.0},
                  {"role": "fill", "modifier": "reflector", "angle": 0, "height": -35, "power": 0.4}),
    "split": ({"role": "key", "modifier": "stripbox", "angle": 90, "height": 10, "power": 1.0},),
    "broad": ({"role": "key", "modifier": "octabox", "angle": 45, "height": 30, "power": 1.0},),
    "short": ({"role": "key", "modifier": "octabox", "angle": -45, "height": 30, "power": 1.0},),
    "rim": ({"role": "key", "modifier": "softbox", "angle": 35, "height": 30, "power": 1.0},
            {"role": "rim", "modifier": "stripbox", "angle": 150, "height": 20, "power": 0.8},
            {"role": "rim", "modifier": "stripbox", "angle": -150, "height": 20, "power": 0.8}),
    "backlight": ({"role": "rim", "modifier": "bare", "angle": 180, "height": 20, "power": 1.0},
                  {"role": "fill", "modifier": "reflector", "angle": 0, "height": -10, "power": 0.5}),
    "high_key": ({"role": "key", "modifier": "octabox", "angle": 0, "height": 30, "power": 1.0},
                 {"role": "background", "modifier": "umbrella", "angle": 160, "height": 0, "power": 1.5},
                 {"role": "background", "modifier": "umbrella", "angle": -160, "height": 0, "power": 1.5}),
    "low_key": ({"role": "key", "modifier": "stripbox", "angle": 60, "height": 30, "power": 1.0},),
    "window": ({"role": "key", "modifier": "window", "angle": 60, "height": 10, "power": 1.0},
               {"role": "fill", "modifier": "reflector", "angle": -60, "height": 0, "power": 0.3}),
    "natural": ({"role": "key", "modifier": "overcast", "angle": 20, "height": 40, "power": 1.0},),
}


# ------------------------------------------------------------------ referencias (moodboard)
def add_reference(doc: dict, path: str, note: str = "") -> dict:
    """Añade un archivo como referencia visual, por referencia (no se copia ni se toca). Si ya estaba, devuelve
    la que había."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"No existe el archivo: {path}")
    kind = FA.kind_for(path)
    if kind not in REF_KINDS:
        raise ValueError("Solo se pueden añadir fotos, imágenes, diseños o documentos como referencia.")
    aid = FA.asset_id(path)
    for r in doc["references"]:
        if r["asset"] == aid:
            return r
    FA.place(doc, FA.asset_record(path, module="file", kind=kind))
    r = _ref({"asset": aid, "note": note}, doc["assets"])
    doc["references"].append(r)
    return r


def remove_reference(doc: dict, rid: str) -> bool:
    r = next((x for x in doc["references"] if x["id"] == rid), None)
    if r is None:
        return False
    doc["references"].remove(r)
    if all(x["asset"] != r["asset"] for x in doc["references"]):
        doc["assets"].pop(r["asset"], None)
    return True


def reference_path(doc: dict, r: dict) -> str:
    return doc["assets"][r["asset"]]["path"]


def reference_links(doc: dict) -> dict:
    """{id de referencia: «ok» | «modified» | «missing»}."""
    return {r["id"]: FA.link_status(doc["assets"][r["asset"]]) for r in doc["references"]}


# ------------------------------------------------------------------ sesiones de fotos (Events)
def link_session(doc: dict, folder: str, label: str = "", photographer: str = "", origin: str = "link") -> dict:
    return PS.link(doc["sessions"], folder, label=label, photographer=photographer or doc["photographer"],
                   origin=origin)


def _worked(doc: dict, s: dict) -> set:
    """Nombres de las fotos de esa carpeta que ya se han enviado o entregado."""
    pre = os.path.normcase(s["folder"]) + os.sep
    ps = [p for g in doc["galleries"] for p in g.get("photos") or []]
    ps += [f.get("source") or "" for e in doc["deliveries"] for f in e.get("files") or []]
    return {os.path.relpath(p, s["folder"]) for p in ps if isinstance(p, str) and os.path.normcase(p).startswith(pre)}


def moved_session(doc: dict, sid: str, folder: str) -> str:
    """La carpeta de unas fotos está ahora en `folder`: cambia el enlace y lo apuntado de lo ya enviado y entregado. Lo
    valorado y retocado va dentro de la carpeta, así que sigue como estaba. Devuelve la carpeta de antes."""
    s = next((x for x in doc["sessions"] if x["id"] == sid), None)
    if s is None:
        raise KeyError(sid)
    if os.path.isdir(s["folder"]):
        raise ValueError(f"«{s['label']}» sigue en su sitio: no hace falta cambiarla.")
    names = _worked(doc, s)
    here = sum(os.path.isfile(os.path.join(folder, n)) for n in names)
    if names and here * 2 < len(names):
        raise ValueError(f"En esa carpeta solo están {here} de las {len(names)} fotos que ya habías enviado o entregado. "
                         f"Elige la que tenías enlazada como «{s['label']}».")
    old = s["folder"]
    PS.relink(doc["sessions"], s, folder)
    new = s["folder"]
    for g in doc["galleries"]:
        g["photos"] = [PS.rebase(p, old, new) for p in g.get("photos") or []]
        g["sigs"] = {PS.rebase(p, old, new): v for p, v in (g.get("sigs") or {}).items()}
    for e in doc["deliveries"]:
        e["sigs"] = {PS.rebase(p, old, new): v for p, v in (e.get("sigs") or {}).items()}
        for f in e.get("files") or []:
            f["path"] = PS.rebase(f["path"], old, new)
            f["source"] = PS.rebase(f.get("source") or "", old, new)
    return old


def lost(doc: dict) -> list[dict]:
    """Carpetas enlazadas que hoy no se encuentran (movidas o en un disco sin conectar)."""
    return [s for s in doc["sessions"] if not os.path.isdir(s["folder"])]


def lost_text(doc: dict) -> str:
    ls = lost(doc)
    if not ls:
        return ""
    return ("No encuentro las fotos de " + " ni de ".join(f"«{s['label']}»" for s in ls) + ". Conecta su disco o, en «Fotos», "
            "di dónde está ahora su carpeta. Hasta entonces no se envía ni se entrega nada: se quitarían del enlace.")


def count(n: int, one: str, many: str = "") -> str:
    """«1 foto», «3 fotos»."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def keep_happened(doc: dict, now: dict) -> dict:
    """Al deshacer o volver a una versión, lo que ya ha pasado no cambia: lo enviado, lo entregado, el registro y dónde están
    hoy las carpetas."""
    for k in ("galleries", "deliveries"):
        doc[k] = now[k]
    doc["privacy"]["log"] = now["privacy"]["log"]
    here = {s["id"]: s for s in now["sessions"]}
    for s in doc["sessions"]:
        if s["id"] in here:
            s["folder"], s["out"] = here[s["id"]]["folder"], here[s["id"]]["out"]
    return doc


def unlink_session(doc: dict, sid: str) -> bool:
    s = next((x for x in doc["sessions"] if x["id"] == sid), None)
    if s is None:
        return False
    doc["sessions"].remove(s)
    return True


def import_folder_name(doc: dict) -> str:
    """Carpeta para las fotos importadas: «AAAA-MM-DD Nombre» sin caracteres que Windows no admite."""
    base = re.sub(r'[<>:"/\\|?*]+', " ", f"{doc['date']} {doc['name']}".strip()).strip(" .") or "Retrato"
    return base[:100]


# ------------------------------------------------------------------ privacidad
# Cómo se lee cada operación en el registro de Privacidad.
LOG_NAMES = {"consent": "Autorizado", "consent_withdrawn": "Permiso retirado", "sensitive": "Sesión sensible",
             "share": "Compartido", "unshare": "Acceso quitado", "unshare_pending": "Acceso pendiente de quitar",
             "delivery": "Entrega", "copies_deleted": "Copias borradas", "faces_forgotten": "Caras olvidadas",
             "ai": "IA en este equipo", "assistant": "Asistente", "light": "Luz y color", "retouch": "Retoque"}


def set_consent(doc: dict, uses: dict | None = None, date: str = "", by: str = "", notes: str | None = None,
                until: str | None = None) -> dict:
    """Anota lo autorizado. Quitar un uso que estaba dado es **retirarlo**: queda con su fecha y en el registro (lo ya
    compartido lo dice `portrait.privacy.affected`)."""
    c = doc["privacy"]["consent"]
    after = dict(c["uses"], **(uses or {}))
    gone = dict(c["withdrawn"], **{k: time.strftime("%Y-%m-%d") for k, v in c["uses"].items() if v and not after[k]})
    new = _consent({"uses": after, "date": date or c["date"], "by": by or c["by"], "withdrawn": gone,
                    "until": c["until"] if until is None else until,
                    "notes": c["notes"] if notes is None else notes})
    doc["privacy"]["consent"] = new
    for k in CONSENT_USES:
        if c["uses"][k] and not new["uses"][k]:
            log(doc, "consent_withdrawn", CONSENT_USES[k])
    log(doc, "consent", ", ".join(CONSENT_USES[k] for k, v in new["uses"].items() if v) or "ninguno")
    return new


def consent_ok(doc: dict, use: str, today: str = "") -> tuple[bool, str]:
    """(vigente, motivo si no) del permiso para un uso. `use` "" = no hace falta (la copia del propio cliente)."""
    if not use:
        return True, ""
    c = doc["privacy"]["consent"]
    today = today or time.strftime("%Y-%m-%d")
    what = f"«{CONSENT_USES.get(use, use)}»"
    if not c["uses"].get(use):
        when = c["withdrawn"].get(use)
        return False, (f"El permiso para {what} se retiró el {_es(when)}." if when else
                       f"Falta el permiso del cliente para {what}: anótalo en Privacidad.")
    if c["until"] and today > c["until"]:
        return False, f"El permiso para {what} caducó el {_es(c['until'])}."
    if c["date"] and today < c["date"]:
        return False, f"El permiso para {what} empieza el {_es(c['date'])}."
    return True, ""


def _es(d: str) -> str:
    return "/".join(reversed(d.split("-"))) if d else ""


def ai_allowed(doc: dict) -> bool:
    """¿Se puede procesar con IA? En un proyecto sensible solo con el consentimiento marcado; en los demás, sí
    (la IA de PhootFlow es local: nada sale del equipo)."""
    p = doc["privacy"]
    return p["consent"]["uses"]["ai"] if p["sensitive"] else True


def log(doc: dict, action: str, detail: str = "") -> dict:
    """Registro de operaciones sensibles (consentimientos, exportar, compartir, borrar). Solo crece."""
    e = {"t": time.time(), "action": _text(action, 40), "detail": _text(detail, 500)}
    doc["privacy"]["log"].append(e)
    del doc["privacy"]["log"][:-500]
    return e


# ------------------------------------------------------------------ estado del flujo
# Pasos del retrato (docs/portrait_studio_arquitectura.md §7). `AVAILABLE` dice cuáles existen en esta versión.
STEPS = (("plan", "Planificación"), ("photos", "Fotos"), ("selection", "Selección"), ("retouch", "Retoque"),
         ("light", "Luz, color y fondo"), ("delivery", "Entrega"))
AVAILABLE = {"plan", "photos", "selection", "retouch", "light", "delivery"}


def pipeline(doc: dict, stats: list[dict] | None = None, picked: int = 0, retouched: int = 0,
             lit: int = 0) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo que toca), «todo» o «unavailable» (llega en otra fase).
    `picked`: fotos elegidas (⚑) en la selección de las sesiones, si se ha contado; `retouched`: fotos con el
    retoque de Portrait, si se ha contado; `lit`: fotos con luz o fondo de Portrait."""
    tot = PS.totals(stats or [])
    shots = doc["shots"]
    shots_done = sum(1 for s in shots if s["status"] == "done")
    done = {"plan": bool(shots or doc["lighting"]["scheme"] or doc["references"]),
            "photos": tot["photos"] > 0,
            "selection": picked > 0 or tot["reviewed"] > 0,
            "retouch": retouched > 0,
            "light": lit > 0,
            "delivery": bool(doc["deliveries"]) or doc["status"] == "delivered"}
    detail = {"plan": f"{shots_done}/{len(shots)} tomas" if shots else "Lista de tomas, luz y referencias",
              "photos": f"{count(tot['photos'], 'foto')} en {count(tot['sessions'], 'carpeta')}" if tot["sessions"]
              else "Enlaza o importa las fotos",
              "selection": (count(picked, "elegida") if picked else f"{count(tot['reviewed'], 'revisada')} en Events")
              if picked or tot["reviewed"] else "Elige las mejores",
              "retouch": count(retouched, "retocada") if retouched else "Natural, Editorial o Beauty",
              "light": f"{lit} con luz o fondo" if lit else "Leer la luz, piel y fondo",
              "delivery": count(sum(len(x.get("files") or []) for x in doc["deliveries"]), "archivo listo", "archivos listos")
              if doc["deliveries"] else "En galería, a la espera del cliente" if doc["galleries"]
              else "Galería para elegir y entrega final"}
    out, nxt = [], done["delivery"]          # entregada: el retoque o la luz que no lleve ya no son lo que toca
    for key, label in STEPS:
        if done[key]:
            state = "done"
        elif key not in AVAILABLE:
            state = "unavailable"
        elif not nxt:
            state, nxt = "next", True
        else:
            state = "todo"
        out.append({"key": key, "label": label, "state": state, "detail": detail[key]})
    return out


def summary(doc: dict) -> dict:
    return {"type": doc["type"], "status": doc["status"], "date": doc["date"], "client": doc["client"]["name"],
            "sensitive": doc["privacy"]["sensitive"], "sessions": len(doc["sessions"]), "shots": len(doc["shots"]),
            "shots_done": sum(1 for s in doc["shots"] if s["status"] == "done"),
            "references": len(doc["references"])}
