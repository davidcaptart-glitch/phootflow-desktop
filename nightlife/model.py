"""Evento de NIGHTLIFE STUDIO (sin Qt).

Un evento guarda **datos y relaciones**, no fotos: las fotos son sesiones de Events (una carpeta con sus RAW/JPG y
su salida «Editadas»), enlazadas por su ruta. Enlazar una sesión no copia ni mueve nada. «Importar fotos» sí copia
(nunca mueve ni borra) desde una tarjeta o carpeta a una carpeta nueva, que queda enlazada.

Enlazar, contar (fotos, analizadas, revisadas, conservadas, exportadas) e importar es común a los workspaces de
fotografía: `workspaces.photo_sessions`.

A quién se entrega sale de la ficha (promotora, sala, artistas) más `recipients`; `galleries`, `deliveries`, `withdrawn` y
`pending` son lo que ya se ha hecho (`HAPPENED`: Ctrl+Z no lo toca).
`privacy` lleva desde ya «evento privado» y «hay menores» (marca manual; nunca se estima la edad con IA).
Diseño: docs/nightlife_studio_arquitectura.md.
"""
from __future__ import annotations

import copy
import os
import re
import time
import uuid

from celebration.model import count, rebase
from workspaces import photo_sessions as PS

FORMAT = "phootflow-nightlife"
VERSION = 1
EXT = ".pfnight"

EVENT_TYPES = {
    "club": "Discoteca", "club_night": "Club", "concert": "Concierto", "festival": "Festival", "rave": "Rave",
    "dj_set": "Sesión de DJ", "electronic": "Música electrónica", "live_music": "Música en directo",
    "private_party": "Fiesta privada", "corporate": "Evento corporativo nocturno", "beach_club": "Beach club",
    "afterparty": "Afterparty", "cultural": "Evento cultural", "show": "Actuación o espectáculo",
}
DEFAULT_TYPE = "club"
CULL_KINDS = ("club", "concert", "festival", "press")      # tipo de noche del descarte (`nightlife.cull`)
CULL_OF = {"concert": "concert", "live_music": "concert", "show": "concert", "cultural": "concert", "festival": "festival"}
PER_NIGHT = {"sessions": list, "unlinked": list, "galleries": list, "deliveries": list, "pending": list, "withdrawn": dict,
             "minor_photos": dict, "said": dict, "cull": dict}      # lo de esas fotos: otra noche en la misma sala empieza sin ello
HAPPENED = ("galleries", "deliveries", "withdrawn", "pending")      # lo que ya pasó: deshacer no lo cambia
ROLES = {"artist": "Artista", "dj": "DJ", "band": "Grupo", "host": "Presentador", "performer": "Actuación"}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def new_id(prefix: str = "n") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_event(name: str = "Evento sin título", kind: str = DEFAULT_TYPE, date: str = "") -> dict:
    now = time.time()
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id("ne"), "name": name, "created": now,
                      "modified": now, "type": kind, "date": date or time.strftime("%Y-%m-%d")})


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
    """¿Es una fecha real AAAA-MM-DD?"""
    return bool(v) and _date(v) == v


def _time(v) -> str:
    v = _text(v, 5)
    return v if _TIME.match(v) else ""


def _id(v, prefix: str) -> str:
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else new_id(prefix)


def _artist(a) -> dict | None:
    if not isinstance(a, dict) or not _text(a.get("name")):
        return None
    return {"id": _id(a.get("id"), "a"), "name": _text(a.get("name"), 120),
            "role": a.get("role") if a.get("role") in ROLES else "artist",
            "start": _time(a.get("start")), "end": _time(a.get("end")), "stage": _text(a.get("stage"), 80),
            "notes": _text(a.get("notes"), 2000)}


def _slot(s) -> dict | None:
    if not isinstance(s, dict) or not (_text(s.get("label")) or _time(s.get("start"))):
        return None
    return {"id": _id(s.get("id"), "h"), "label": _text(s.get("label"), 120), "start": _time(s.get("start")),
            "end": _time(s.get("end")), "stage": _text(s.get("stage"), 80)}


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _recipient(r) -> dict | None:
    """Alguien más a quien se entrega (la promotora, la sala y los artistas salen de la ficha)."""
    if not isinstance(r, dict) or not _text(r.get("name")):
        return None
    return {"id": _id(r.get("id"), "r"), "name": _text(r.get("name"), 120)}


def normalize(doc: dict) -> dict:
    """Completa y sanea un evento leído de disco (o recién creado). No inventa ni borra sesiones."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un evento de NIGHTLIFE STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este evento es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = _id(d.get("id"), "ne")
    d["name"] = _text(d.get("name"), 120) or "Evento sin título"
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["type"] = d.get("type") if d.get("type") in EVENT_TYPES else DEFAULT_TYPE
    d["date"] = _date(d.get("date"))
    d["end_date"] = _date(d.get("end_date"))
    if d["end_date"] and d["date"] and d["end_date"] < d["date"]:
        d["end_date"] = ""
    v = d.get("venue") if isinstance(d.get("venue"), dict) else {}
    d["venue"] = {"name": _text(v.get("name"), 120), "room": _text(v.get("room"), 120),
                  "location": _text(v.get("location"), 200)}
    for k in ("promoter", "organizer"):
        d[k] = _text(d.get(k), 120)
    d["photographers"] = [p for p in (_text(x, 120) for x in d.get("photographers") or []) if p]
    d["tags"] = sorted({t for t in (_text(x, 40).lower() for x in d.get("tags") or []) if t})
    seen: set = set()

    def uniq(items):
        out = []
        for x in items:
            if x and x["id"] not in seen:
                seen.add(x["id"])
                out.append(x)
        return out

    d["artists"] = uniq(_artist(a) for a in d.get("artists") or [])
    d["schedule"] = uniq(_slot(s) for s in d.get("schedule") or [])
    sessions, folders = [], set()
    for s in d.get("sessions") or []:
        s = PS.clean(s)
        if s and s["id"] not in seen and os.path.normcase(s["folder"]) not in folders:
            seen.add(s["id"])
            folders.add(os.path.normcase(s["folder"]))
            sessions.append(s)
    d["sessions"] = sessions
    p = d.get("privacy") if isinstance(d.get("privacy"), dict) else {}
    d["privacy"] = {"private": bool(p.get("private", False)), "minors": bool(p.get("minors", False)),
                    "notes": str(p.get("notes") or "")[:2000]}
    for k in ("galleries", "deliveries"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["recipients"] = uniq(_recipient(x) for x in d.get("recipients") or [])
    d["emails"] = {str(k): _text(v, 400) for k, v in _dict(d.get("emails")).items() if _text(v)}
    d["said"] = {str(k): {str(f): bool(x) for f, x in v.items()} for k, v in _dict(d.get("said")).items()
                 if isinstance(v, dict) and v}
    d["minor_photos"] = {str(k): _text(v, 120) for k, v in _dict(d.get("minor_photos")).items()}
    d["withdrawn"] = {str(k): {"at": _num(v.get("at"), now), "who": _text(v.get("who"), 120), "id": _text(v.get("id"), 40)}
                      for k, v in _dict(d.get("withdrawn")).items() if isinstance(v, dict)}
    d["pending"] = [x for x in d.get("pending") or [] if isinstance(x, dict) and x.get("link")]
    d["unlinked"] = [x for x in d.get("unlinked") or [] if isinstance(x, dict) and isinstance(x.get("folder"), str) and
                     isinstance(x.get("names"), dict) and isinstance(x.get("id"), str)]
    c = _dict(d.get("cull"))
    d["cull"] = {"kind": c.get("kind") if c.get("kind") in CULL_KINDS else CULL_OF.get(d["type"], "club"),
                 **{k: bool(c.get(k, True)) for k in ("flash", "motion", "dark")},
                 "mine": {str(k): bool(v) for k, v in _dict(c.get("mine")).items()}}
    d["notes"] = str(d.get("notes") or "")[:20000]   # sin recortar espacios: se escribe tecla a tecla
    return d


# ------------------------------------------------------------------ artistas y horario
def _find(items: list, iid: str) -> dict | None:
    return next((x for x in items if x["id"] == iid), None)


def add_artist(doc: dict, name: str, role: str = "artist", start: str = "", end: str = "", stage: str = "") -> dict:
    a = _artist({"name": name, "role": role, "start": start, "end": end, "stage": stage})
    if a is None:
        raise ValueError("El artista necesita un nombre.")
    doc["artists"].append(a)
    return a


def add_slot(doc: dict, label: str, start: str = "", end: str = "", stage: str = "") -> dict:
    s = _slot({"label": label, "start": start, "end": end, "stage": stage})
    if s is None:
        raise ValueError("La franja necesita un nombre o una hora.")
    doc["schedule"].append(s)
    return s


def set_item(doc: dict, key: str, iid: str, **fields) -> dict:
    """Cambia un artista (`key`="artists") o una franja («schedule»), saneando como al leer."""
    x = _find(doc[key], iid)
    if x is None:
        raise KeyError(iid)
    new = (_artist if key == "artists" else _slot)(dict(x, **fields))
    if new is None:
        raise ValueError("Falta el nombre.")
    x.clear()
    x.update(new)
    return x


def remove_item(doc: dict, key: str, iid: str) -> bool:
    x = _find(doc[key], iid)
    if x is None:
        return False
    doc[key].remove(x)
    return True


def sorted_schedule(doc: dict) -> list[dict]:
    """Franjas por hora; las de después de medianoche (antes de las 12:00) van al final, como en una noche."""
    def key(s):
        t = s["start"]
        if not t:
            return (2, "")
        return (1 if t < "12:00" else 0, t)
    return sorted(doc["schedule"], key=key)


# ------------------------------------------------------------------ sesiones de Events (workspaces.photo_sessions)
def session(doc: dict, sid: str) -> dict | None:
    return _find(doc["sessions"], sid)


def link_session(doc: dict, folder: str, label: str = "", photographer: str = "", out: str = "",
                 origin: str = "link") -> dict:
    """Enlaza una carpeta de sesión (no se copia ni se toca). Si ya estaba enlazada devuelve la que había."""
    s = PS.link(doc["sessions"], folder, label=label, photographer=photographer, out=out, origin=origin)
    _again(doc, s)
    if photographer and photographer not in doc["photographers"]:
        doc["photographers"].append(photographer)
    return s


def unlink_session(doc: dict, sid: str) -> bool:
    """Quita el enlace. Las fotos y lo editado siguen en su carpeta. Se recuerda qué fotos eran las retiradas y las de menores:
    si la carpeta se vuelve a enlazar, siguen sin poder salir."""
    s = session(doc, sid)
    names = {n: _size(os.path.join(s["folder"], n)) for n in _names_of(doc, sid)} if s else {}
    if names:
        doc["unlinked"].append({"id": sid, "folder": s["folder"], "names": names})
    return remove_item(doc, "sessions", sid)


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return -1                                             # no se sabe


def _keys(doc: dict):
    """Todas las claves «sesión/foto» de las que se ha decidido algo."""
    yield from doc["withdrawn"]
    yield from doc["minor_photos"]
    yield from doc["cull"]["mine"]
    for v in doc["said"].values():
        yield from v
    for g in doc["galleries"]:
        yield from g.get("photos") or []


def _names_of(doc: dict, sid: str) -> set:
    return {k.split("/", 1)[1] for k in _keys(doc) if k.startswith(sid + "/")}


def used_sessions(doc: dict) -> set:
    used = {k.split("/", 1)[0] for k in _keys(doc)}
    src = [os.path.normcase(f.get("source") or "") for e in doc["deliveries"] for f in e.get("files") or []]
    return used | {s["id"] for s in doc["sessions"] if any(x.startswith(os.path.normcase(s["folder"]) + os.sep) for x in src)}


def same_photos(folder: str, names: dict) -> bool:
    """¿Están en `folder` casi todas esas fotos ({nombre: tamaño, −1 = no se sabe})? Otra tarjeta también tiene un DSC0001."""
    hit = sum((n := _size(os.path.join(folder, x))) >= 0 and size in (-1, n) for x, size in names.items())
    return bool(names) and hit * 2 >= len(names)


def _again(doc: dict, s: dict) -> None:
    """La carpeta recién enlazada es una que ya estuvo: recupera su id, del que cuelga lo que se decidió."""
    for x in doc["unlinked"]:
        if same_photos(s["folder"], x["names"]) and not any(y["id"] == x["id"] for y in doc["sessions"]):
            s["id"] = x["id"]
            doc["unlinked"].remove(x)
            return


def missing_like(doc: dict, folder: str) -> dict | None:
    """La sesión que no se encuentra y cuyas fotos están en `folder`."""
    return next((s for s in doc["sessions"] if not os.path.isdir(s["folder"]) and
                 same_photos(folder, dict.fromkeys(_names_of(doc, s["id"]), -1))), None)


def moved_session(doc: dict, sid: str, folder: str) -> str:
    """La carpeta de una sesión está ahora en `folder`: cambia solo dónde está. Devuelve la de antes."""
    s = session(doc, sid)
    if s is None:
        raise KeyError(sid)
    if os.path.isdir(s["folder"]):
        raise ValueError(f"«{s['label']}» sigue en su sitio: no hace falta cambiarla.")
    names = dict.fromkeys(_names_of(doc, sid), -1)
    if names and os.path.isdir(folder) and not same_photos(folder, names):
        raise ValueError("En esa carpeta no están las fotos con las que ya has trabajado. Elige la que tenías enlazada como "
                         f"«{s['label']}».")
    old = s["folder"]
    PS.relink(doc["sessions"], s, folder)
    new = s["folder"]
    for e in doc["deliveries"]:
        e["folder"] = rebase(e.get("folder") or "", old, new)
        for k in ("last", "sent"):
            e[k] = [rebase(p, old, new) for p in e.get(k) or []]
        for f in e.get("files") or []:
            f["path"], f["source"] = rebase(f["path"], old, new), rebase(f["source"], old, new)
    for x in doc["pending"]:
        x["paths"] = sorted(os.path.normcase(rebase(p, old, new)) for p in x.get("paths") or [])
    return old


session_stats = PS.stats
totals = PS.totals
import_photos = PS.import_photos


def import_folder_name(doc: dict, label: str = "") -> str:
    """Nombre de carpeta para importar: «2026-12-15 Nombre del evento[ - etiqueta]» sin caracteres prohibidos."""
    name = " ".join(x for x in (doc["date"], doc["name"]) if x)
    if label:
        name += " - " + label
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .") or "Evento"


# ------------------------------------------------------------------ estado del flujo
STEPS = (("event", "Evento"), ("photos", "Fotos"), ("analysis", "Análisis"), ("look", "Look"),
         ("export", "Exportación"), ("delivery", "Galería y entrega"))
AVAILABLE = {"event", "photos", "analysis", "look", "export", "delivery"}


def with_look(s: dict) -> bool:
    """¿La sesión lleva ya un preset o un look, entera o en alguna foto? Lo que guardó Events, sin tocarlo."""
    import nightlife.photos as NP
    work = os.path.join(PS.out_dir(s), ".phootflow")
    st, rev = (NP._load(os.path.join(work, f)) for f in ("ajustes.json", "revision.json"))
    st = st if isinstance(st, dict) else {}
    st = st.get("values") if isinstance(st.get("values"), dict) else st
    return st.get("look") not in (None, "", "Natural") or any(
        isinstance(r, dict) and r.get("look") for r in (rev.values() if isinstance(rev, dict) else ()))


def pipeline(doc: dict, stats: list[dict] | None = None) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente que toca), «todo» o «unavailable»."""
    t = totals(stats if stats is not None else [session_stats(s) for s in doc["sessions"]])
    looks = sum(with_look(s) for s in doc["sessions"])
    done = {"event": bool(doc["name"] and (doc["date"] or doc["venue"]["name"])),
            "photos": t["photos"] > 0, "analysis": t["analyzed"] > 0, "look": looks > 0 or t["exported"] > 0,
            "export": t["exported"] > 0, "delivery": bool(doc["deliveries"] or doc["galleries"])}
    detail = {"event": " · ".join(x for x in (doc["date"], doc["venue"]["name"]) if x) or "Pon la fecha o el recinto",
              "photos": f"{count(t['photos'], 'foto')} en {count(t['sessions'], 'sesión', 'sesiones')}" if t["photos"]
              else "Importa o enlaza una sesión",
              "analysis": count(t["analyzed"], "analizada") + (", " + count(t["kept"], "conservada") if t["kept"] else "")
              if t["analyzed"]
              else "Abre la sesión en EVENTS",
              "look": count(looks, "sesión", "sesiones") + " con preset" if looks else "Elige uno en «Fotos», con «Presets de noche…»",
              "export": count(t["exported"], "exportada") if t["exported"]
              else "Exporta desde EVENTS",
              "delivery": f"{count(len(doc['galleries']), 'galería')}, {count(len(doc['deliveries']), 'entrega')}"
              if doc["galleries"] or doc["deliveries"] else "Envía una galería o prepara una entrega"}
    out, nxt = [], False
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
    """Lo que enseña la lista de eventos (sin leer las sesiones)."""
    return {"type": doc["type"], "date": doc["date"], "venue": doc["venue"]["name"], "sessions": len(doc["sessions"]),
            "artists": len(doc["artists"])}


def search(rows: list[dict], text: str) -> list[dict]:
    """Filtra la lista de eventos por nombre, recinto, tipo o fecha."""
    t = text.strip().lower()
    if not t:
        return rows
    return [r for r in rows if t in " ".join(str(r.get(k, "")) for k in ("name", "venue", "date")).lower()
            or t in EVENT_TYPES.get(r.get("type"), "").lower()]
