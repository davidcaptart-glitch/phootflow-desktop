"""Proyecto de CELEBRATION STUDIO: una celebración (sin Qt).

Diseño y fases en docs/celebration_studio_arquitectura.md. Un proyecto guarda la **organización** del evento, no
fotos: ficha (tipo, fecha, lugares, cliente y contactos, equipo, servicios, estado), cronología de momentos,
participantes, grupos, lista de fotos de grupo y consentimientos. Las fotos siguen en sus sesiones de Events y los
álbumes y galerías en Flow; aquí solo van sus referencias. Fase 2: `sources` = sesiones de Events enlazadas
(`workspaces.photo_sessions`) con quién del equipo las hizo y el desfase de hora de cada cámara (`offsets`, en
segundos), y `photo_moments` = las fotos que se han pasado a mano a otro momento (lo demás se reparte por la hora,
`celebration.photos`). Curaduría (fase 3, `celebration.curation`): `selection` = {«fuente/foto»: «in» | «out»},
solo lo que ha decidido el usuario (la propuesta no se guarda), y `story` = orden propio de los momentos en la
narrativa ([] = el del perfil). `albums`, `galleries` y `deliverables` se rellenan en las fases siguientes.

Personas: asociaciones **manuales**. El reconocimiento de caras está apagado en cada proyecto
(`privacy["face_recognition"]`) y solo se podrá encender con el consentimiento de todas las personas registradas
(`can_enable_faces`). Los menores necesitan quién firma por ellos para que un «sí» cuente (`consent_ok`).

Todo cambio pasa por funciones que mantienen las referencias: quitar una persona la quita de momentos, grupos y
fotos de grupo; quitar un lugar o alguien del equipo deja el momento sin él. `normalize` limpia lo que quede suelto
en un archivo tocado a mano.
"""
from __future__ import annotations

import copy
import datetime as dt
import os
import re
import time
import unicodedata
import uuid

import workspaces.photo_sessions as PS

FORMAT = "phootflow-celebration"
VERSION = 1
EXT = ".pfcelebration"

# ------------------------------------------------------------------ vocabulario
# Tipos de celebración (clave: (nombre, perfil por defecto)). El perfil decide momentos, papeles y servicios.
TYPES = {
    "boda": ("Boda", "boda"),
    "bautizo": ("Bautizo", "bautizo"),
    "comunion": ("Comunión", "comunion"),
    "cumple_infantil": ("Cumpleaños infantil", "cumpleanos"),
    "cumple_adulto": ("Cumpleaños adulto", "cumpleanos"),
    "quinceanera": ("Quinceañera", "quinceanera"),
    "aniversario": ("Aniversario", "general"),
    "pedida": ("Pedida de mano", "general"),
    "despedida": ("Despedida", "general"),
    "graduacion": ("Graduación", "general"),
    "familiar": ("Celebración familiar", "general"),
    "fiesta_privada": ("Fiesta privada", "general"),
    "especial": ("Evento especial", "general"),
    "otra": ("Otra celebración", "general"),
}

STATUSES = {"consulta": "Consulta", "reservado": "Reservado", "preparacion": "En preparación",
            "celebrado": "Celebrado", "edicion": "En edición", "entregado": "Entregado", "cerrado": "Cerrado",
            "cancelado": "Cancelado"}

ROLES = {
    "pareja": "Novios / pareja", "nino": "Niño o niña", "protagonista": "Protagonista", "padres": "Padres",
    "padrinos": "Padrinos", "familia": "Familia", "amigos": "Amigos", "invitados": "Invitados",
    "organizacion": "Organización", "otro": "Otro",
}

MOMENT_KINDS = {
    "preparativos": "Preparativos", "detalles": "Detalles", "llegada": "Llegada", "ceremonia": "Ceremonia",
    "anillos": "Anillos", "entrada": "Entrada", "salida": "Salida", "retratos": "Retratos",
    "familia": "Fotos familiares", "grupos": "Fotos de grupo", "coctel": "Cóctel", "banquete": "Banquete",
    "discursos": "Discursos", "tarta": "Tarta", "regalos": "Regalos", "baile": "Baile", "fiesta": "Fiesta",
    "espontaneos": "Momentos espontáneos", "exterior": "Sesión exterior", "decoracion": "Decoración",
    "vestuario": "Vestuario", "especial": "Momento especial", "otro": "Otro",
}

SHOTS = {"reportaje": "Reportaje", "retrato": "Retrato", "grupo": "Grupo", "detalle": "Detalle",
         "ambiente": "Ambiente"}
PRIORITIES = {"alta": "Alta", "media": "Media", "baja": "Baja"}
MOMENT_STATUS = {"pendiente": "Pendiente", "hecho": "Hecho", "omitido": "Omitido"}
TEAM_ROLES = {"fotografo": "Fotógrafo/a", "videografo": "Videógrafo/a", "asistente": "Asistente",
              "segundo": "Segundo fotógrafo/a", "otro": "Otro"}
GROUP_KINDS = {"familia": "Familia", "amigos": "Amigos", "grupo": "Grupo", "otro": "Otro"}
SHOT_STATUS = {"pendiente": "Pendiente", "hecha": "Hecha", "omitida": "Omitida"}
CONSENT = {"pendiente": "Pendiente", "si": "Sí", "no": "No"}

DEFAULT_MINUTES = 30        # duración de un momento sin hora de fin (para ver solapes)
MAX_TEXT = 4000
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def new_id(prefix: str = "c") -> str:
    return prefix + uuid.uuid4().hex[:10]


def new_project_id() -> str:
    return new_id("cp")


# ------------------------------------------------------------------ saneado
def _s(v, n: int = 200) -> str:
    return str(v if v is not None else "").strip()[:n]


def _choice(v, options: dict, default: str) -> str:
    return v if v in options else default


def _time(v) -> str:
    v = _s(v, 5)
    if re.fullmatch(r"\d:\d\d", v):
        v = "0" + v
    return v if _TIME.match(v) else ""


def _date(v) -> str:
    v = _s(v, 10)
    if not _DATE.match(v):
        return ""
    try:
        dt.date.fromisoformat(v)
    except ValueError:
        return ""
    return v


def _ids(v) -> list:
    out = []
    for x in v if isinstance(v, (list, tuple)) else []:
        if isinstance(x, str) and x and x not in out:
            out.append(x)
    return out


def _num(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def _id(d: dict, prefix: str) -> str:
    v = d.get("id")
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else new_id(prefix)


def _consent(c) -> dict:
    c = c if isinstance(c, dict) else {}
    return {"image": _choice(c.get("image"), CONSENT, "pendiente"),      # tomar y entregar sus fotos
            "publish": _choice(c.get("publish"), CONSENT, "pendiente"),  # publicar (redes, web, galería abierta)
            "faces": bool(c.get("faces", False)),                        # reconocimiento de caras
            "ai": bool(c.get("ai", False)),                              # usar sus fotos para entrenar IA: nunca por defecto
            "by": _s(c.get("by"), 120),                                  # quién firma (la persona o su tutor)
            "date": _date(c.get("date")),
            "turn": c["turn"] if type(c.get("turn")) is int else 0,      # veces que se ha devuelto: retirarlo de nuevo vuelve a avisar
            "notes": _s(c.get("notes"), MAX_TEXT)}


# Cada colección: (prefijo de id, saneado de una ficha)
def _place(d: dict) -> dict:
    return {"id": _id(d, "l"), "name": _s(d.get("name")) or "Lugar", "address": _s(d.get("address"), 300),
            "notes": _s(d.get("notes"), MAX_TEXT)}


def _contact(d: dict) -> dict:
    return {"id": _id(d, "k"), "name": _s(d.get("name")) or "Contacto", "relation": _s(d.get("relation"), 80),
            "phone": _s(d.get("phone"), 40), "email": _s(d.get("email"), 120), "notes": _s(d.get("notes"), MAX_TEXT)}


def _member(d: dict) -> dict:
    return {"id": _id(d, "e"), "name": _s(d.get("name")) or "Sin nombre",
            "role": _choice(d.get("role"), TEAM_ROLES, "fotografo"), "camera": _s(d.get("camera"), 80),
            "notes": _s(d.get("notes"), MAX_TEXT)}


def _service(d: dict) -> dict:
    return {"id": _id(d, "s"), "name": _s(d.get("name")) or "Servicio", "included": bool(d.get("included", True)),
            "notes": _s(d.get("notes"), MAX_TEXT)}


def _participant(d: dict) -> dict:
    return {"id": _id(d, "p"), "name": _s(d.get("name")) or "Sin nombre",
            "role": _choice(d.get("role"), ROLES, "invitados"), "minor": bool(d.get("minor", False)),
            "notes": _s(d.get("notes"), MAX_TEXT), "consent": _consent(d.get("consent"))}


def _group(d: dict) -> dict:
    return {"id": _id(d, "g"), "name": _s(d.get("name")) or "Grupo", "kind": _choice(d.get("kind"), GROUP_KINDS, "grupo"),
            "members": _ids(d.get("members")), "notes": _s(d.get("notes"), MAX_TEXT)}


def _moment(d: dict) -> dict:
    return {"id": _id(d, "m"), "name": _s(d.get("name")) or MOMENT_KINDS.get(d.get("kind"), "Momento"),
            "kind": _choice(d.get("kind"), MOMENT_KINDS, "otro"), "start": _time(d.get("start")),
            "end": _time(d.get("end")), "place": d.get("place") if isinstance(d.get("place"), str) else "",
            "people": _ids(d.get("people")), "groups": _ids(d.get("groups")),
            "shot": _choice(d.get("shot"), SHOTS, "reportaje"),
            "priority": _choice(d.get("priority"), PRIORITIES, "media"),
            "assignee": d.get("assignee") if isinstance(d.get("assignee"), str) else "",
            "status": _choice(d.get("status"), MOMENT_STATUS, "pendiente"), "notes": _s(d.get("notes"), MAX_TEXT)}


def _group_shot(d: dict) -> dict:
    return {"id": _id(d, "f"), "title": _s(d.get("title")) or "Foto de grupo", "members": _ids(d.get("members")),
            "groups": _ids(d.get("groups")), "roles": [r for r in _ids(d.get("roles")) if r in ROLES],
            "moment": d.get("moment") if isinstance(d.get("moment"), str) else "",
            "status": _choice(d.get("status"), SHOT_STATUS, "pendiente"), "notes": _s(d.get("notes"), MAX_TEXT)}


COLLECTIONS = {"places": _place, "contacts": _contact, "team": _member, "services": _service,
               "participants": _participant, "groups": _group, "moments": _moment, "group_shots": _group_shot}
LABELS = {"places": "lugar", "contacts": "contacto", "team": "persona del equipo", "services": "servicio",
          "participants": "participante", "groups": "grupo", "moments": "momento", "group_shots": "foto de grupo"}


def _minutes(t: str) -> int | None:
    return int(t[:2]) * 60 + int(t[3:]) if t else None


DAY_START = 6 * 60   # antes de esta hora, en una cronología que sigue por la tarde, es ya la madrugada siguiente


def clock(doc: dict, t: str) -> int | None:
    """Minutos desde las 0:00 del día del evento: «00:30» de una boda que empieza por la tarde es 24:30."""
    m = _minutes(t)
    if m is not None and m < DAY_START and any(
            (x := _minutes(o["start"])) is not None and x >= 12 * 60 for o in doc["moments"]):
        m += 24 * 60
    return m


def sort_moments(doc: dict) -> None:
    """Orden de la cronología: por hora (la madrugada después de la noche); los que no tienen hora, al final en el
    orden en que estaban."""
    # las claves antes de ordenar: mientras `sort` trabaja, la lista está vacía para `clock`
    key = {m["id"]: (clock(doc, m["start"]) is None, clock(doc, m["start"]) or 0, i)
           for i, m in enumerate(doc["moments"])}
    doc["moments"].sort(key=lambda m: key[m["id"]])


def _clean_refs(doc: dict) -> None:
    ids = {k: {x["id"] for x in doc[k]} for k in COLLECTIONS}
    for g in doc["groups"]:
        g["members"] = [p for p in g["members"] if p in ids["participants"]]
    for m in doc["moments"]:
        m["people"] = [p for p in m["people"] if p in ids["participants"]]
        m["groups"] = [g for g in m["groups"] if g in ids["groups"]]
        if m["place"] not in ids["places"]:
            m["place"] = ""
        if m["assignee"] not in ids["team"]:
            m["assignee"] = ""
    for f in doc["group_shots"]:
        f["members"] = [p for p in f["members"] if p in ids["participants"]]
        f["groups"] = [g for g in f["groups"] if g in ids["groups"]]
        if f["moment"] not in ids["moments"]:
            f["moment"] = ""
    for src in doc.get("sources", []):
        if src["team"] not in ids["team"]:
            src["team"] = ""
    sids = {src["id"] for src in doc.get("sources", [])}
    pm = doc.get("photo_moments", {})
    for k in [k for k, v in pm.items() if k.split("/", 1)[0] not in sids or (v and v not in ids["moments"])]:
        del pm[k]
    sel = doc.get("selection", {})
    for k in [k for k in sel if k.split("/", 1)[0] not in sids]:
        del sel[k]
    who = doc.get("who", {})
    for k in list(who):
        who[k] = {p: x for p, x in who[k].items() if p in ids["participants"]}
        if not who[k] or k.split("/", 1)[0] not in sids:
            del who[k]
    if "story" in doc:
        doc["story"] = [m for m in dict.fromkeys(doc["story"]) if m in ids["moments"]]


# ------------------------------------------------------------------ fuentes de fotos (fase 2)
MAX_OFFSET = 7 * 24 * 3600   # un reloj de cámara puede ir días mal (batería cambiada), no más


def _source(d: dict) -> dict | None:
    """Una sesión de Events enlazada (`photo_sessions.clean`) + quién del equipo la hizo y el desfase de hora de
    cada cámara de la carpeta ({«Marca Modelo»: segundos}; lo que falta es 0)."""
    s = PS.clean(d)
    if s is None:
        return None
    offs = d.get("offsets") if isinstance(d.get("offsets"), dict) else {}
    s["team"] = d.get("team") if isinstance(d.get("team"), str) else ""
    s["offsets"] = {str(k)[:80]: int(max(-MAX_OFFSET, min(MAX_OFFSET, _num(v, 0)))) for k, v in offs.items()
                    if isinstance(k, str) and _num(v, 0)}
    return s


def _photo_moments(v) -> dict:
    """{«fuente/foto»: momento} de las fotos pasadas a mano; «» = a mano fuera de cualquier momento."""
    if not isinstance(v, dict):
        return {}
    return {k: m for k, m in v.items() if isinstance(k, str) and "/" in k and len(k) < 300 and isinstance(m, str)}


PICKS = {"in": "Elegida", "out": "Fuera"}


def _selection(v) -> dict:
    """{«fuente/foto»: «in» | «out»}: lo que el usuario ha decidido en la curaduría (lo propuesto no se guarda)."""
    if not isinstance(v, dict):
        return {}
    return {k: p for k, p in v.items() if isinstance(k, str) and "/" in k and len(k) < 300 and p in PICKS}


def normalize(doc: dict) -> dict:
    """Completa y sanea un proyecto leído de disco (o recién creado). No inventa fichas ni borra las buenas."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un proyecto de CELEBRATION STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = _id(d, "cp")
    d["name"] = _s(d.get("name"), 120) or "Celebración sin título"
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["type"] = _choice(d.get("type"), TYPES, "otra")
    d["profile"] = _s(d.get("profile"), 60) or TYPES[d["type"]][1]
    d["date"] = _date(d.get("date"))
    d["status"] = _choice(d.get("status"), STATUSES, "consulta")
    c = d.get("client") if isinstance(d.get("client"), dict) else {}
    d["client"] = {"name": _s(c.get("name"), 120), "notes": _s(c.get("notes"), MAX_TEXT)}
    for k, fn in COLLECTIONS.items():
        seen, items = set(), []
        for x in d.get(k) or []:
            if isinstance(x, dict):
                x = fn(x)
                if x["id"] not in seen:
                    seen.add(x["id"])
                    items.append(x)
        d[k] = items
    seen, srcs = set(), []
    for x in d.get("sources") or []:
        x = _source(x) if isinstance(x, dict) else None
        if x and x["id"] not in seen and os.path.normcase(x["folder"]) not in seen:
            seen |= {x["id"], os.path.normcase(x["folder"])}
            srcs.append(x)
    d["sources"] = srcs
    d["photo_moments"] = _photo_moments(d.get("photo_moments"))
    d["selection"] = _selection(d.get("selection"))
    d["story"] = [x for x in d.get("story") or [] if isinstance(x, str)]
    d["story_order"] = _choice(d.get("story_order"), STORY_ORDERS, "own" if d["story"] else "profile")
    w = d.get("who")                                  # galería: quién sale en cada foto, dicho a mano
    d["who"] = {k: {p: bool(x) for p, x in v.items()} for k, v in w.items() if isinstance(k, str) and "/" in k
                and isinstance(v, dict)} if isinstance(w, dict) else {}
    _clean_refs(d)
    sort_moments(d)
    p = d.get("privacy") if isinstance(d.get("privacy"), dict) else {}
    d["privacy"] = {"face_recognition": bool(p.get("face_recognition", False)),
                    "retention_until": _date(p.get("retention_until")), "notes": _s(p.get("notes"), MAX_TEXT)}
    # referencias de las fases siguientes (álbumes y galerías de Flow, entregas)
    for k in ("albums", "galleries", "deliverables"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["notes"] = _s(d.get("notes"), MAX_TEXT * 4)
    return d


# ------------------------------------------------------------------ crear
def new_project(name: str = "Celebración sin título", type_: str = "boda", date: str = "",
                profile: dict | None = None) -> dict:
    """Proyecto nuevo. Con `profile` (celebration.profiles) se rellenan cronología, servicios y fotos de grupo."""
    now = time.time()
    doc = normalize({"format": FORMAT, "version": VERSION, "id": new_project_id(), "name": name, "created": now,
                     "modified": now, "type": type_, "date": date, "status": "consulta"})
    if profile:
        apply_profile(doc, profile)
    return doc


def apply_profile(doc: dict, profile: dict, replace: bool = False) -> dict:
    """Aplica un perfil: momentos, servicios y fotos de grupo que aún no estén (por nombre). Con `replace`, la
    cronología, los servicios y la lista de fotos de grupo se sustituyen; personas, lugares y equipo no se tocan."""
    doc["profile"] = profile.get("id") or doc["profile"]
    if replace:
        doc["moments"], doc["services"], doc["group_shots"] = [], [], []
    have = {_key(m["name"]) for m in doc["moments"]}
    for m in profile.get("moments", []):
        if _key(m.get("name", "")) not in have:
            doc["moments"].append(_moment(dict(m, id=None)))
    have = {_key(s["name"]) for s in doc["services"]}
    for s in profile.get("services", []):
        name = s if isinstance(s, str) else s.get("name", "")
        if _key(name) not in have:
            doc["services"].append(_service({"name": name}))
    have = {_key(f["title"]) for f in doc["group_shots"]}
    for f in profile.get("group_shots", []):
        if _key(f.get("title", "")) not in have:
            doc["group_shots"].append(_group_shot({"title": f.get("title"), "roles": f.get("roles")}))
    sort_moments(doc)
    return doc


# ------------------------------------------------------------------ fichas (todas las colecciones)
def item(doc: dict, coll: str, iid: str) -> dict | None:
    return next((x for x in doc[coll] if x["id"] == iid), None)


def add(doc: dict, coll: str, **fields) -> dict:
    fields.pop("id", None)
    x = COLLECTIONS[coll](fields)
    doc[coll].append(x)
    _clean_refs(doc)
    if coll == "moments":
        sort_moments(doc)
    return x


def update(doc: dict, coll: str, iid: str, **fields) -> dict:
    """Cambia campos de una ficha (lo que no se pasa no se toca). `consent` se mezcla con el de ahora."""
    x = item(doc, coll, iid)
    if x is None:
        raise KeyError(iid)
    fields.pop("id", None)
    if coll == "participants" and isinstance(fields.get("consent"), dict):
        fields["consent"] = dict(x["consent"], **fields["consent"])
    new = COLLECTIONS[coll](dict(x, **fields))
    new["id"] = x["id"]
    if coll == "participants" and consent_state(new) not in (consent_state(x), "no"):
        new["consent"]["turn"] = x["consent"]["turn"] + 1
    x.clear()
    x.update(new)
    _clean_refs(doc)
    if coll == "moments":
        sort_moments(doc)
    return x


def remove(doc: dict, coll: str, iid: str) -> bool:
    """Quita la ficha y todas sus referencias (de momentos, grupos y fotos de grupo)."""
    x = item(doc, coll, iid)
    if x is None:
        return False
    doc[coll].remove(x)
    _clean_refs(doc)
    return True


def move(doc: dict, coll: str, iid: str, step: int) -> bool:
    """Sube o baja una ficha en su lista (la cronología se ordena por hora: solo mueve las que no la tienen o
    tienen la misma)."""
    lst = doc[coll]
    x = item(doc, coll, iid)
    if x is None:
        return False
    i = lst.index(x)
    j = max(0, min(len(lst) - 1, i + step))
    if i == j:
        return False
    lst.insert(j, lst.pop(i))
    if coll == "moments":
        sort_moments(doc)
    return lst.index(x) != i


def source(doc: dict, sid: str) -> dict | None:
    return next((s for s in doc["sources"] if s["id"] == sid), None)


def link_source(doc: dict, folder: str, label: str = "", team: str = "", origin: str = "link") -> dict:
    """Enlaza una carpeta de sesión de Events (no se copia ni se toca nada). La persona del equipo pone el nombre
    de quien hizo las fotos. Si ya estaba enlazada, devuelve la que había."""
    member = item(doc, "team", team) if team else None
    lst = list(doc["sources"])
    s = PS.link(lst, folder, label=label, photographer=member["name"] if member else "", origin=origin)
    if s in doc["sources"]:
        return s
    s = _source(dict(s, team=team if member else ""))
    doc["sources"].append(s)
    return s


def update_source(doc: dict, sid: str, label: str | None = None, team: str | None = None) -> dict:
    s = source(doc, sid)
    if s is None:
        raise KeyError(sid)
    if label is not None:
        s["label"] = str(label).strip()[:120] or os.path.basename(s["folder"])
    if team is not None:
        member = item(doc, "team", team)
        s["team"] = member["id"] if member else ""
        s["photographer"] = member["name"] if member else ""
    return s


def moved_source(doc: dict, sid: str, folder: str) -> str:
    """La carpeta de una fuente está ahora en `folder`: se conserva todo (elegidas, momentos a mano, desfase, quién sale) y
    las entregas que estaban dentro se apuntan en su sitio nuevo. Devuelve la carpeta de antes."""
    s = source(doc, sid)
    if s is None:
        raise KeyError(sid)
    if os.path.isdir(s["folder"]):
        raise ValueError(f"«{s['label']}» sigue en su sitio: no hace falta cambiarla.")
    pre = sid + "/"
    names = {k[len(pre):] for d in ("selection", "photo_moments", "who") for k in doc[d] if k.startswith(pre)}
    here = sum(os.path.isfile(os.path.join(folder, n)) for n in names)
    if names and os.path.isdir(folder) and here * 2 < len(names):       # otra tarjeta también puede tener un DSC0001
        raise ValueError(f"En esa carpeta solo están {here} de las {len(names)} fotos con las que ya has trabajado. Elige la que tenías "
                         f"enlazada como «{s['label']}».")
    old = s["folder"]
    PS.relink(doc["sources"], s, folder)
    for e in doc["deliverables"]:
        for k in ("dest", "zip"):
            e[k] = rebase(e.get(k) or "", old, s["folder"])
        for f in e.get("files") or []:
            f["path"] = rebase(f["path"], old, s["folder"])
    return old


def rebase(path: str, old: str, new: str) -> str:
    """`path` con la carpeta nueva, si estaba dentro de la de antes y allí ya no está."""
    if not path or os.path.exists(path) or not os.path.normcase(path).startswith(os.path.normcase(old) + os.sep):
        return path
    return os.path.join(new, os.path.relpath(path, old))


def remove_source(doc: dict, sid: str) -> bool:
    """Deja de enlazar la carpeta (las fotos y su trabajo en Events no se tocan) y olvida sus fotos movidas a mano."""
    s = source(doc, sid)
    if s is None:
        return False
    doc["sources"].remove(s)
    _clean_refs(doc)
    return True


def set_offset(doc: dict, sid: str, camera: str, seconds: float) -> None:
    """Desfase de hora de una cámara de la fuente: lo que hay que sumar a su reloj para ir a la hora real."""
    s = source(doc, sid)
    if s is None:
        raise KeyError(sid)
    v = int(round(max(-MAX_OFFSET, min(MAX_OFFSET, seconds))))
    if v:
        s["offsets"][camera] = v
    else:
        s["offsets"].pop(camera, None)


def assign_photos(doc: dict, keys, moment: str | None) -> None:
    """Pasa fotos a mano a un momento («» = a ninguno); None = que vuelvan a repartirse por la hora."""
    if moment and item(doc, "moments", moment) is None:
        raise KeyError(moment)
    for k in keys:
        if moment is None:
            doc["photo_moments"].pop(k, None)
        else:
            doc["photo_moments"][k] = moment


def set_pick(doc: dict, keys, state: str | None) -> None:
    """Curaduría: «in» = elegida, «out» = fuera, None = sin decidir (vuelve a lo propuesto)."""
    if state is not None and state not in PICKS:
        raise ValueError(state)
    for k in keys:
        if state is None:
            doc["selection"].pop(k, None)
        else:
            doc["selection"][k] = state


STORY_ORDERS = {"profile": "El del perfil", "time": "Por la hora", "own": "El mío"}


def set_story(doc: dict, moment_ids) -> None:
    """Orden propio de la narrativa ([] = el del perfil). Los momentos que falten se añaden después por su orden."""
    ids = {m["id"] for m in doc["moments"]}
    doc["story"] = [m for m in dict.fromkeys(moment_ids) if m in ids]
    doc["story_order"] = "own" if doc["story"] else "profile"


def set_story_order(doc: dict, order: str) -> None:
    """Con qué orden se cuenta. El propio se guarda aunque se mire otro, para poder volver a él."""
    if order not in STORY_ORDERS:
        raise ValueError(order)
    doc["story_order"] = order


# ------------------------------------------------------------------ personas
def _key(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def find_people(doc: dict, query: str = "", role: str = "", group: str = "") -> list[dict]:
    """Participantes que coinciden con el texto (sin tildes ni mayúsculas; también en las notas), el papel y el
    grupo."""
    q = _key(query)
    members = set(item(doc, "groups", group)["members"]) if group and item(doc, "groups", group) else None
    out = []
    for p in doc["participants"]:
        if role and p["role"] != role:
            continue
        if members is not None and p["id"] not in members:
            continue
        if q and q not in _key(p["name"] + " " + p["notes"]):
            continue
        out.append(p)
    return out


def groups_of(doc: dict, pid: str) -> list[dict]:
    return [g for g in doc["groups"] if pid in g["members"]]


def moments_of(doc: dict, pid: str) -> list[dict]:
    """Momentos en los que está una persona: nombrada en el momento o dentro de uno de sus grupos."""
    gids = {g["id"] for g in groups_of(doc, pid)}
    return [m for m in doc["moments"] if pid in m["people"] or gids & set(m["groups"])]


def shot_people(doc: dict, shot: dict) -> list[dict]:
    """Quién sale en una foto de grupo: los nombrados, los de sus grupos y los de sus papeles, sin repetir."""
    ids = list(shot["members"])
    for gid in shot["groups"]:
        g = item(doc, "groups", gid)
        ids += g["members"] if g else []
    ids += [p["id"] for p in doc["participants"] if p["role"] in shot["roles"]]
    seen, out = set(), []
    for i in ids:
        p = item(doc, "participants", i)
        if p and i not in seen:
            seen.add(i)
            out.append(p)
    return out


# ------------------------------------------------------------------ consentimientos y privacidad
def consent_ok(p: dict, what: str) -> bool:
    """¿Hay un «sí» válido para `what` (image, publish)? En un menor solo vale si consta quién firma."""
    c = p["consent"]
    return c.get(what) == "si" and (not p["minor"] or bool(c["by"]))


def consent_state(p: dict) -> str:
    """Resumen para la lista: «ok» (puede publicarse), «private» (fotos sí, publicar no), «no», «pending» o
    «tutor» (un menor con «sí» pero sin quién firma)."""
    c = p["consent"]
    if p["minor"] and "si" in (c["image"], c["publish"]) and not c["by"]:
        return "tutor"
    if c["image"] == "no":
        return "no"
    if consent_ok(p, "image") and consent_ok(p, "publish"):
        return "ok"
    if consent_ok(p, "image") and c["publish"] == "no":
        return "private"
    return "pending"


CONSENT_TEXT = {"ok": "Puede publicarse", "private": "Solo entrega privada", "no": "Sin permiso de imagen",
                "pending": "Consentimiento pendiente", "tutor": "Menor: falta quién firma"}


def publish_blockers(doc: dict) -> list[dict]:
    """Personas registradas cuyas fotos no se pueden publicar (todo lo que no es «ok»). La galería pública de la
    fase 6 las dejará fuera; las privadas, solo las de «no»."""
    return [p for p in doc["participants"] if consent_state(p) != "ok"]


def can_enable_faces(doc: dict) -> tuple[bool, list[dict]]:
    """El reconocimiento de caras solo se enciende si todas las personas registradas lo han aceptado (y, en los
    menores, consta quién firma). Devuelve (se puede, quién falta)."""
    missing = [p for p in doc["participants"] if not p["consent"]["faces"] or (p["minor"] and not p["consent"]["by"])]
    return (bool(doc["participants"]) and not missing), missing


def set_face_recognition(doc: dict, on: bool) -> None:
    if on:
        ok, missing = can_enable_faces(doc)
        if not ok:
            names = ", ".join(p["name"] for p in missing[:5]) + ("…" if len(missing) > 5 else "")
            raise ValueError("Para activar el reconocimiento de caras tienen que haberlo aceptado todas las personas "
                             "registradas" + (f". Falta: {names}." if names else " (aún no hay ninguna)."))
    doc["privacy"]["face_recognition"] = bool(on)


# ------------------------------------------------------------------ cronología
def overlaps(doc: dict) -> list[tuple[dict, dict]]:
    """Momentos del mismo responsable que se pisan (sin hora de fin cuentan `DEFAULT_MINUTES`)."""
    def span(m):
        a = clock(doc, m["start"])
        b = clock(doc, m["end"]) if m["end"] else None
        if b is not None and b <= a:
            b += 24 * 60
        return a, (b if b is not None and b > a else a + DEFAULT_MINUTES)
    timed = [m for m in doc["moments"] if m["start"] and m["assignee"] and m["status"] != "omitido"]
    out = []
    for i, a in enumerate(timed):
        for b in timed[i + 1:]:
            if a["assignee"] != b["assignee"]:
                continue
            (a0, a1), (b0, b1) = span(a), span(b)
            if a0 < b1 and b0 < a1:
                out.append((a, b))
    return out


def next_moments(doc: dict, now: dt.datetime | None = None, n: int = 3) -> list[dict]:
    """Lo siguiente que toca el día del evento: los pendientes desde la hora actual (otro día: los primeros)."""
    pend = [m for m in doc["moments"] if m["status"] == "pendiente"]
    now = now or dt.datetime.now()
    if doc["date"] == now.date().isoformat():
        cur = now.hour * 60 + now.minute
        pend = [m for m in pend if _minutes(m["start"]) is None or _minutes(m["start"]) >= cur - DEFAULT_MINUTES]
    return pend[:n]


def days_left(doc: dict, today: dt.date | None = None) -> int | None:
    if not doc["date"]:
        return None
    return (dt.date.fromisoformat(doc["date"]) - (today or dt.date.today())).days


# ------------------------------------------------------------------ estado del flujo
HAPPENED = ("galleries", "deliverables")                # lo que ya se ha hecho fuera: deshacer no lo cambia
# Pasos de la producción de una celebración. AVAILABLE = los que existen en esta versión (fases 1 a 3); el resto se ve,
# pero no se pulsa (docs/celebration_studio_arquitectura.md §4).
STEPS = (("event", "Ficha"), ("timeline", "Cronología"), ("people", "Personas"), ("consent", "Consentimientos"),
         ("photos", "Fotos"), ("selection", "Selección"), ("gallery", "Galería"), ("album", "Álbum"),
         ("delivery", "Entrega"))
AVAILABLE = {"event", "timeline", "people", "consent", "photos", "selection", "gallery", "album", "delivery"}


def count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def pipeline(doc: dict) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente que toca), «todo» o «unavailable»."""
    people = doc["participants"]
    pend = [p for p in people if consent_state(p) in ("pending", "tutor")]
    done = {"event": bool(doc["date"] and doc["places"]),
            "timeline": bool(doc["moments"]),
            "people": bool(people),
            "consent": bool(people) and not pend,
            "photos": bool(doc["sources"]), "selection": any(v == "in" for v in doc["selection"].values()),
            "gallery": bool(doc["galleries"]),
            "album": bool(doc["albums"]), "delivery": bool(doc["deliverables"])}
    detail = {"event": "" if done["event"] else ("Falta la fecha" if not doc["date"] else "Falta un lugar"),
              "timeline": count(len(doc["moments"]), "momento") if doc["moments"] else "Añade los momentos",
              "people": count(len(people), "persona") if people else "Añade a los protagonistas",
              "consent": count(len(pend), "permiso pendiente", "permisos pendientes") if pend else ("" if people else "Sin personas"),
              "photos": count(len(doc["sources"]), "carpeta") if doc["sources"] else "Enlaza las sesiones de Events",
              "selection": (count(sum(v == "in" for v in doc["selection"].values()), "elegida")
                            if done["selection"] else "Elige las fotos de cada momento"), "gallery": "Envía lo elegido" if done["selection"] and not doc["galleries"] else "", 
              "album": "Hazlo con lo elegido" if done["selection"] and not doc["albums"] else "",
              "delivery": "Prepara la carpeta para el cliente" if doc["sources"] and not doc["deliverables"] else ""}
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
    ms = doc["moments"]
    states = [consent_state(p) for p in doc["participants"]]
    return {"type": TYPES[doc["type"]][0], "date": doc["date"], "status": STATUSES[doc["status"]],
            "moments": len(ms), "moments_done": sum(m["status"] == "hecho" for m in ms),
            "participants": len(doc["participants"]), "minors": sum(p["minor"] for p in doc["participants"]),
            "groups": len(doc["groups"]), "group_shots": len(doc["group_shots"]),
            "group_shots_done": sum(f["status"] == "hecha" for f in doc["group_shots"]),
            "consent": {k: states.count(k) for k in CONSENT_TEXT}, "overlaps": len(overlaps(doc)),
            "face_recognition": doc["privacy"]["face_recognition"]}


def list_summary(doc: dict) -> dict:
    """Lo que la lista de proyectos enseña sin abrirlos."""
    return {"type": doc["type"], "date": doc["date"], "status": doc["status"], "client": doc["client"]["name"]}
