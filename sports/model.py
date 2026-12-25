"""Club de SPORTS STUDIO (sin Qt): un archivo `.pfsports` por club u organización (decisión de David).

Cada club lleva lo suyo y nada más, así que los datos de clubes distintos no se mezclan y el archivo se puede
copiar a otro PC (`store.import_file`). Contenido:

- Ficha: nombre, tipo (`ORG_KINDS`), ciudad, colores, disciplinas, contacto, notas.
- `seasons`: temporadas («2026/27») con inicio y fin; `current` = la que se ve por defecto.
- `teams`: equipos de una temporada, con disciplina, categoría (`catalog.categories`), género, colores y entrenador.
- `athletes`: deportistas con equipos, dorsal, posición, menor de edad, tutor, id externo (licencia) y
  **consentimiento** (el mismo modelo de CELEBRATION: imagen, publicar, caras, IA —nunca por defecto—, quién firma;
  un menor sin quién firma no cuenta). `active` = sigue en el club (una baja no borra la ficha).
- `events`: partidos, pruebas, carreras o entrenamientos de una temporada, con equipos del club, rival, lugar,
  competición, jornada, resultado, `match` (alineación, goles o puntos, parciales: `sports.match`) y las **sesiones de Events** enlazadas (`workspaces.photo_sessions`: enlazar no
  copia ni mueve; importar copia y nunca borra el origen). Las fotos se analizan, revisan y exportan en Events.
- `privacy.face_recognition`: encendido de fábrica (D-348); un club que se apagó a mano sigue apagado. Además manda el
  interruptor general de PhootFlow (Ajustes › Privacidad). No hace falta el permiso de nadie: tenerlo es cosa de quien
  usa el programa. `privacy.no_faces` = ids de los deportistas marcados «No reconocer»: a esos ni se les guarda una
  referencia ni se les propone (`can_recognize`, la única puerta). `face_auth` es un **registro opcional** del permiso
  firmado (`face_auth_ok` dice si está al día: temporada, quién firma, texto en vigor `face_text`; en un menor firma su
  tutor); retirarlo marca además «No reconocer».
- `log`: registro de solo añadir de lo que importa (consentimientos, importar plantillas, sesiones, caras), con
  fecha; se guarda con el club y viaja con él.
- `galleries`, `orders`: vacíos hasta sus fases (5 y 6).
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import os
import re
import time
import uuid

import celebration.model as CM          # consentimiento: el mismo modelo, no un tercero
import sports.catalog as SC
import sports.match as SM          # datos del partido para los packs (D-406)
from workspaces import photo_sessions as PS

FORMAT = "phootflow-sports"
VERSION = 1
EXT = ".pfsports"

ORG_KINDS = {"club": "Club", "escuela": "Escuela deportiva", "colegio": "Colegio", "federacion": "Federación",
             "liga": "Liga u organizador", "fotografo": "Mi trabajo como fotógrafo/a", "otro": "Otro"}
GENDERS = {"": "—", "masculino": "Masculino", "femenino": "Femenino", "mixto": "Mixto"}
EVENT_KINDS = {"partido": "Partido", "torneo": "Torneo", "prueba": "Prueba", "carrera": "Carrera",
               "combate": "Combate", "entrenamiento": "Entrenamiento", "sesion": "Sesión de fotos", "otro": "Otro"}
EVENT_STATUS = {"previsto": "Previsto", "jugado": "Jugado", "aplazado": "Aplazado", "cancelado": "Cancelado"}
CONSENT = CM.CONSENT
CONSENT_TEXT = CM.CONSENT_TEXT
LABELS = {"seasons": "temporada", "teams": "equipo", "athletes": "deportista", "events": "evento"}
MAX_TEXT = 4000
MAX_LOG = 2000
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def new_id(prefix: str = "s") -> str:
    return prefix + uuid.uuid4().hex[:10]


# ------------------------------------------------------------------ saneado
def _s(v, n: int = 200) -> str:
    return str(v if v is not None else "").strip()[:n]


def _choice(v, options: dict, default: str) -> str:
    return v if v in options else default


def _date(v) -> str:
    v = _s(v, 10)
    try:
        return dt.date.fromisoformat(v).isoformat() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""
    except ValueError:
        return ""


def _time(v) -> str:
    v = _s(v, 5)
    if re.fullmatch(r"\d:\d\d", v):
        v = "0" + v
    return v if _TIME.match(v) else ""


def _num(v, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else v


def _ids(v) -> list:
    out = []
    for x in v if isinstance(v, (list, tuple)) else []:
        if isinstance(x, str) and x and x not in out:
            out.append(x)
    return out


def _id(d: dict, prefix: str) -> str:
    v = d.get("id")
    return v if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,40}", v) else new_id(prefix)


def _list(v, n: int = 40) -> list:
    if isinstance(v, str):
        v = v.replace(";", ",").split(",")
    return [x for x in (_s(y, n) for y in v or []) if x] if isinstance(v, (list, tuple, str)) else []


def valid_date(v: str) -> bool:
    return bool(_date(v)) and _date(v) == v


def season_name(year: int) -> str:
    """Temporada que empieza en `year`: «2026/27»."""
    return f"{year}/{(year + 1) % 100:02d}"


def default_season(today: dt.date | None = None) -> dict:
    """La temporada en curso (de septiembre a agosto)."""
    today = today or dt.date.today()
    y = today.year if today.month >= 9 else today.year - 1
    return {"name": season_name(y), "start": f"{y}-09-01", "end": f"{y + 1}-08-31"}


def _season(d: dict) -> dict:
    out = {"id": _id(d, "t"), "name": _s(d.get("name"), 40) or "Temporada", "start": _date(d.get("start")),
           "end": _date(d.get("end")), "notes": _s(d.get("notes"), MAX_TEXT)}
    if out["start"] and out["end"] and out["end"] < out["start"]:
        out["end"] = ""
    return out


def _team(d: dict) -> dict:
    cats = SC.categories()
    return {"id": _id(d, "e"), "name": _s(d.get("name"), 120) or "Equipo", "season": _s(d.get("season"), 40),
            "sport": _s(d.get("sport"), 40) or SC.DEFAULT, "category": _choice(d.get("category"), cats, "otra")
            if d.get("category") else "", "gender": _choice(d.get("gender"), GENDERS, ""),
            "colors": _s(d.get("colors"), 120), "coach": _s(d.get("coach"), 120), "notes": _s(d.get("notes"), MAX_TEXT)}


def _athlete(d: dict) -> dict:
    by = _num(d.get("birth_year"))
    by = int(by) if by and 1900 <= by <= 2200 else None
    return {"id": _id(d, "d"), "name": _s(d.get("name"), 120) or "Deportista", "teams": _ids(d.get("teams")),
            "number": _s(d.get("number"), 6), "position": _s(d.get("position"), 60), "birth_year": by,
            "minor": bool(d.get("minor", False)), "guardian": _s(d.get("guardian"), 120),
            "external_id": _s(d.get("external_id"), 60), "active": bool(d.get("active", True)),
            "consent": CM._consent(d.get("consent")), "face_auth": _face_auth(d.get("face_auth")),
            "notes": _s(d.get("notes"), MAX_TEXT)}


# Permiso de caras por persona (D-315, D-345), opcional desde D-348: lo que se acepta al firmar. El texto en vigor del club es
# `face_text(doc)`: el que propone PhootFlow (`FACE_TERMS`) o el del propio club (`set_face_text`). Cada permiso
# guarda la versión y la **huella** (SHA-256) del texto firmado: así se sabe qué firmó cada uno.
# Nadie ha revisado legalmente el texto de PhootFlow: `FACE_NOTE` va siempre con él y no se dice otra cosa.
FACE_TEXT = "phootflow-1"
FACE_NOTE = "Texto propuesto por PhootFlow. Compruébalo antes de usarlo con tu club."
FACE_TERMS = ("Usar de 1 a 5 fotos suyas para proponer en qué fotos sale. Lo confirma siempre una persona.",
              "De cada foto se guardan unos números que describen su cara, cifrados. La foto no se guarda.",
              "Todo se hace en el ordenador del fotógrafo, que es el responsable de estos datos.",
              "Vale para esta temporada. Después se borra.",
              "Se puede retirar cuando se quiera, y se borra en ese momento.",
              "Si se dice que no, sus fotos se buscan igual: por la equipación o a mano.")
MAX_FACE_TEXT = 6000
# Qué es del deportista quien firma. En un menor, nunca «él mismo».
RELATIONS = {"self": "Él o ella", "mother": "Su madre", "father": "Su padre", "guardian": "Su tutor legal"}


def _face_auth(v) -> dict:
    v = v if isinstance(v, dict) else {}
    return {"granted": bool(v.get("granted", False)), "by": _s(v.get("by"), 120), "date": _date(v.get("date")),
            "text": _s(v.get("text"), 40), "sha": _s(v.get("sha"), 64), "season": _s(v.get("season"), 40), "revoked": _date(v.get("revoked")),
            "relation": v.get("relation") if v.get("relation") in RELATIONS else "",
            "paper": bool(v.get("paper", False))}


def _terms(v) -> list[str]:
    """Las líneas de un texto de permiso, sin vacías ni viñetas."""
    lines = v.splitlines() if isinstance(v, str) else [str(x) for x in v or []]
    out = [re.sub(r"^[•\-*]\s+", "", " ".join(x.split())) for x in lines]
    return [x for x in out if x]


def text_sha(terms) -> str:
    """Huella de un texto de permiso: cambia si cambia una sola letra."""
    return hashlib.sha256("\n".join(terms).encode("utf-8")).hexdigest()


def _face_texts(v) -> list[dict]:
    """Los textos propios del club, del primero al último (los firmados se conservan para «Ver lo firmado»)."""
    out = []
    for x in v if isinstance(v, list) else []:
        t = _terms(x.get("terms")) if isinstance(x, dict) else []
        if t:
            out.append({"version": _s(x.get("version"), 40) or f"club-{len(out) + 1}", "terms": t,
                        "sha": text_sha(t), "date": _date(x.get("date"))})
    return out


def _event(d: dict) -> dict:
    sessions, folders = [], set()
    for s in d.get("sessions") or []:
        s = PS.clean(s)
        if s and os.path.normcase(s["folder"]) not in folders:
            folders.add(os.path.normcase(s["folder"]))
            sessions.append(s)
    return {"id": _id(d, "p"), "name": _s(d.get("name"), 160), "kind": _choice(d.get("kind"), EVENT_KINDS, "partido"),
            "season": _s(d.get("season"), 40), "sport": _s(d.get("sport"), 40), "date": _date(d.get("date")),
            "time": _time(d.get("time")), "place": _s(d.get("place"), 200), "competition": _s(d.get("competition"), 120),
            "round": _s(d.get("round"), 60), "teams": _ids(d.get("teams")), "rival": _s(d.get("rival"), 120),
            "rival_colors": _s(d.get("rival_colors"), 120),
            "home": bool(d.get("home", True)), "score": _s(d.get("score"), 40),
            "status": _choice(d.get("status"), EVENT_STATUS, "previsto"), "sessions": sessions,
            "match": SM.clean(d.get("match")), "notes": _s(d.get("notes"), MAX_TEXT)}


COLLECTIONS = {"seasons": _season, "teams": _team, "athletes": _athlete, "events": _event}


def _clean_refs(d: dict) -> None:
    """Quita referencias a lo que ya no existe (una temporada borrada deja sus equipos sin temporada, no los borra)."""
    seasons = {s["id"] for s in d["seasons"]}
    teams = {t["id"] for t in d["teams"]}
    for t in d["teams"]:
        if t["season"] not in seasons:
            t["season"] = ""
    for a in d["athletes"]:
        a["teams"] = [x for x in a["teams"] if x in teams]
    for e in d["events"]:
        if e["season"] not in seasons:
            e["season"] = ""
        e["teams"] = [x for x in e["teams"] if x in teams]
    if d["current"] not in seasons:
        d["current"] = d["seasons"][-1]["id"] if d["seasons"] else ""


def normalize(doc: dict) -> dict:
    """Completa y sanea un club leído de disco (o recién creado). Conserva las claves que no conoce."""
    if not isinstance(doc, dict) or doc.get("format") not in (None, FORMAT):
        raise ValueError("No es un club de SPORTS STUDIO.")
    if int(_num(doc.get("version"), VERSION)) > VERSION:
        raise ValueError("Este club es de una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    d = copy.deepcopy(doc)
    d["format"], d["version"] = FORMAT, VERSION
    d["id"] = _id(d, "sc")
    d["name"] = _s(d.get("name"), 120) or "Club sin nombre"
    now = time.time()
    d["created"] = _num(d.get("created"), now)
    d["modified"] = _num(d.get("modified"), d["created"])
    d["kind"] = _choice(d.get("kind"), ORG_KINDS, "club")
    d["city"] = _s(d.get("city"), 120)
    d["colors"] = _s(d.get("colors"), 120)
    d["crest"] = _s(d.get("crest"), 1000)          # escudo del club (ruta); sin él, sus iniciales (sports.match)
    d["sports"] = _list(d.get("sports"))
    c = d.get("contact") if isinstance(d.get("contact"), dict) else {}
    d["contact"] = {"name": _s(c.get("name"), 120), "phone": _s(c.get("phone"), 40), "email": _s(c.get("email"), 120)}
    seen: set = set()
    for coll, fn in COLLECTIONS.items():
        out = []
        for x in d.get(coll) or []:
            if isinstance(x, dict):
                x = fn(x)
                if x["id"] not in seen:
                    seen.add(x["id"])
                    out.append(x)
        d[coll] = out
    d["current"] = _s(d.get("current"), 40)
    # una carpeta de sesión pertenece a un solo evento del club
    folders: set = set()
    for e in d["events"]:
        keep = []
        for s in e["sessions"]:
            k = os.path.normcase(s["folder"])
            if k not in folders:
                folders.add(k)
                keep.append(s)
        e["sessions"] = keep
    _clean_refs(d)
    p = d.get("privacy") if isinstance(d.get("privacy"), dict) else {}
    d["privacy"] = {"face_recognition": bool(p["face_recognition"]) if "no_faces" in p and "face_recognition" in p
                    else not _hand_off(d.get("log")), "notes": _s(p.get("notes"), MAX_TEXT),
                    "face_texts": _face_texts(p.get("face_texts")), "face_own": bool(p.get("face_own", False)),
                    # antes de D-348 no había marca: quien retiró su permiso dijo que no
                    "no_faces": _ids(p.get("no_faces")) if "no_faces" in p else
                    [a["id"] for a in d["athletes"] if a["face_auth"]["revoked"]]}
    d["privacy"]["face_own"] = d["privacy"]["face_own"] and bool(d["privacy"]["face_texts"])
    d["log"] = [{"t": _num(x.get("t"), 0.0), "action": _s(x.get("action"), 60), "detail": _s(x.get("detail"), 400)}
                for x in d.get("log") or [] if isinstance(x, dict)][-MAX_LOG:]
    for k in ("galleries", "orders"):
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)]
    d["notes"] = str(d.get("notes") or "")[:20000]
    return d


def new_club(name: str = "Club sin nombre", kind: str = "club", sports: list | None = None,
             today: dt.date | None = None) -> dict:
    now = time.time()
    season = _season(default_season(today))
    return normalize({"format": FORMAT, "version": VERSION, "id": new_id("sc"), "name": name, "kind": kind,
                      "created": now, "modified": now, "sports": sports or [], "seasons": [season],
                      "current": season["id"]})


# ------------------------------------------------------------------ registro
def log(doc: dict, action: str, detail: str = "", when: float | None = None) -> None:
    """Añade una línea al registro (nunca se edita ni se borra una anterior)."""
    doc["log"].append({"t": time.time() if when is None else when, "action": _s(action, 60), "detail": _s(detail, 400)})
    del doc["log"][:-MAX_LOG]


# ------------------------------------------------------------------ fichas
def item(doc: dict, coll: str, iid: str) -> dict | None:
    return next((x for x in doc[coll] if x["id"] == iid), None)


def add(doc: dict, coll: str, **fields) -> dict:
    fields.pop("id", None)
    if coll in ("teams", "events") and "season" not in fields:
        fields["season"] = doc["current"]
    x = COLLECTIONS[coll](fields)
    doc[coll].append(x)
    if coll == "seasons" and not doc["current"]:
        doc["current"] = x["id"]
    _clean_refs(doc)
    return x


def update(doc: dict, coll: str, iid: str, **fields) -> dict:
    """Cambia campos de una ficha (lo que no se pasa no se toca). `consent` se mezcla con el que había y el cambio
    queda en el registro."""
    x = item(doc, coll, iid)
    if x is None:
        raise KeyError(iid)
    fields.pop("id", None)
    fields.pop("sessions", None)          # las sesiones solo cambian con link_session / unlink_session
    fields.pop("face_auth", None)         # la autorización de caras solo con grant_faces / revoke_faces
    before = dict(x.get("consent") or {})
    if coll == "athletes" and isinstance(fields.get("consent"), dict):
        fields["consent"] = dict(x["consent"], **fields["consent"])
    new = COLLECTIONS[coll](dict(x, **fields))
    new["id"] = x["id"]
    if coll == "events":
        new["sessions"] = x["sessions"]
    x.clear()
    x.update(new)
    _clean_refs(doc)
    if coll == "athletes":
        changed = [k for k in ("image", "publish", "faces", "ai", "by") if before.get(k) != x["consent"].get(k)]
        if changed:
            log(doc, "consentimiento", f"{x['name']}: " + ", ".join(
                f"{_CONSENT_LOG[k]} {_yes(x['consent'][k])}" for k in changed))
    return x


_CONSENT_LOG = {"image": "imagen", "publish": "publicar", "faces": "caras", "ai": "IA", "by": "firma"}


def _yes(v) -> str:
    if isinstance(v, bool):
        return "sí" if v else "no"
    return CONSENT[v].lower() if v in CONSENT else (v or "—")


def remove(doc: dict, coll: str, iid: str) -> bool:
    """Quita la ficha y sus referencias. Un evento con sesiones solo deja de enlazarlas: las fotos no se tocan."""
    x = item(doc, coll, iid)
    if x is None:
        return False
    doc[coll].remove(x)
    _clean_refs(doc)
    if coll == "athletes":
        log(doc, "baja", f"Ficha de {x['name']} quitada")
    return True


# ------------------------------------------------------------------ consultas
def _key(s: str) -> str:
    return CM._key(s)


def teams_in(doc: dict, season: str | None = None) -> list[dict]:
    """Equipos de una temporada (por defecto la actual); los que no tienen temporada salen siempre."""
    season = doc["current"] if season is None else season
    return [t for t in doc["teams"] if not season or t["season"] in (season, "")]


def events_in(doc: dict, season: str | None = None) -> list[dict]:
    """Eventos de una temporada ordenados por fecha y hora (los que no tienen fecha, al final)."""
    season = doc["current"] if season is None else season
    rows = [e for e in doc["events"] if not season or e["season"] in (season, "")]
    return sorted(rows, key=lambda e: (not e["date"], e["date"], e["time"], e["name"]))


def athletes_of(doc: dict, team: str | None = None, active_only: bool = False) -> list[dict]:
    rows = [a for a in doc["athletes"] if (team is None or team in a["teams"]) and (a["active"] or not active_only)]
    return sorted(rows, key=lambda a: (_num(a["number"], 1e9), _key(a["name"])))


def find_athletes(doc: dict, text: str, team: str | None = None) -> list[dict]:
    """Por nombre (sin tildes), dorsal exacto, posición o id externo."""
    t = _key(text)
    rows = athletes_of(doc, team)
    if not t:
        return rows
    return [a for a in rows if t in _key(a["name"]) or t == _key(a["number"]) or t in _key(a["position"])
            or (a["external_id"] and t == _key(a["external_id"]))]


def event_title(doc: dict, e: dict) -> str:
    """«Infantil A – Rival» o el nombre puesto a mano."""
    if e["name"]:
        return e["name"]
    ours = " + ".join(t["name"] for t in doc["teams"] if t["id"] in e["teams"]) or doc["name"]
    if e["rival"]:
        return f"{ours} – {e['rival']}" if e["home"] else f"{e['rival']} – {ours}"
    return f"{ours} · {EVENT_KINDS[e['kind']].lower()}"


def next_events(doc: dict, today: dt.date | None = None, n: int = 3) -> list[dict]:
    today = (today or dt.date.today()).isoformat()
    return [e for e in events_in(doc, "") if e["date"] >= today and e["status"] == "previsto"][:n]


def number_clashes(doc: dict) -> list[tuple[dict, str, list[dict]]]:
    """Dorsales repetidos dentro de un mismo equipo (activos): [(equipo, dorsal, deportistas)]."""
    out = []
    for t in doc["teams"]:
        by: dict = {}
        for a in athletes_of(doc, t["id"], active_only=True):
            if a["number"]:
                by.setdefault(a["number"], []).append(a)
        out += [(t, n, xs) for n, xs in by.items() if len(xs) > 1]
    return out


# ------------------------------------------------------------------ consentimientos y privacidad
consent_ok = CM.consent_ok
consent_state = CM.consent_state


def publish_blockers(doc: dict) -> list[dict]:
    """Deportistas activos cuyas fotos no pueden publicarse (todo lo que no es «ok»). Las galerías (fase 5) los
    dejarán fuera."""
    return [a for a in doc["athletes"] if a["active"] and consent_state(a) != "ok"]


def minors_without_signature(doc: dict) -> list[dict]:
    return [a for a in doc["athletes"] if a["minor"] and not a["consent"]["by"]]


def face_text(doc: dict) -> dict:
    """El texto de permiso en vigor: {"version", "terms", "sha", "own"}. `own` = es el del club."""
    p = doc["privacy"]
    if p.get("face_own") and p.get("face_texts"):
        x = p["face_texts"][-1]
        return {"version": x["version"], "terms": list(x["terms"]), "sha": x["sha"], "own": True}
    return {"version": FACE_TEXT, "terms": list(FACE_TERMS), "sha": text_sha(FACE_TERMS), "own": False}


def face_text_by(doc: dict, sha: str) -> dict | None:
    """El texto con esa huella (el que firmó alguien), aunque ya no sea el vigente. None si no se conserva."""
    if sha and sha == text_sha(FACE_TERMS):
        return {"version": FACE_TEXT, "terms": list(FACE_TERMS), "sha": sha, "own": False}
    return next((dict(x, own=True) for x in doc["privacy"].get("face_texts") or [] if x["sha"] == sha), None)


def text_mark(t: dict) -> str:
    """Cómo se nombra un texto en la hoja y en pantalla: versión y principio de la huella."""
    return f"{t['version']} · huella {t['sha'][:12]}"


def set_face_text(doc: dict, text: str | None, today: dt.date | None = None) -> int:
    """Pone el texto del club (una línea por punto) o, con None, vuelve al de PhootFlow. Los permisos firmados con
    otro texto dejan de estar al día en el registro. Devuelve cuántos."""
    had = [a for a in doc["athletes"] if face_auth_ok(doc, a, today)[0]]
    p = doc["privacy"]
    before = face_text(doc)["sha"]
    if text is None:
        p["face_own"] = False
    else:
        terms = _terms(text)
        if not terms:
            raise ValueError("Escribe qué se acepta: el texto está vacío.")
        if sum(len(x) for x in terms) > MAX_FACE_TEXT:
            raise ValueError(f"El texto es demasiado largo (como mucho, {MAX_FACE_TEXT} letras).")
        sha = text_sha(terms)
        if not (p["face_own"] and p["face_texts"][-1]["sha"] == sha):
            old = next((x for x in p["face_texts"] if x["sha"] == sha), None)
            if old:                                    # uno de antes: el mismo texto conserva su versión
                p["face_texts"].remove(old)
            nums = [int(m.group(1)) for x in p["face_texts"] if (m := re.fullmatch(r"club-(\d+)", x["version"]))]
            p["face_texts"].append(old or {"version": f"club-{max(nums, default=0) + 1}", "terms": terms, "sha": sha,
                                           "date": (today or dt.date.today()).isoformat()})
            p["face_own"] = True
    now = face_text(doc)
    if now["sha"] != before:
        log(doc, "caras", f"Texto del permiso cambiado: {text_mark(now)}")
    return sum(1 for a in had if not face_auth_ok(doc, a, today)[0])


HAND_OFF, HAND_ON = "Reconocimiento de caras apagado", "Reconocimiento de caras activado"


def _hand_off(rows) -> bool:
    """¿Se apagó a mano en este club, antes de D-348? Lo dice su registro: lo último fue apagarlo (que se apagara solo,
    porque nadie tenía el permiso, lleva otra frase y no cuenta)."""
    last = [x.get("detail") for x in rows or [] if isinstance(x, dict) and x.get("detail") in (HAND_OFF, HAND_ON)]
    return bool(last) and last[-1] == HAND_OFF


def can_recognize(doc: dict, a: dict | None) -> tuple[bool, str]:
    """¿Se puede reconocer a esa persona por la cara? (sí o no, y por qué no). La única puerta: con «No reconocer» no se
    calcula ni se guarda su referencia, ni se propone."""
    if a is None or not a.get("active", True):
        return False, "Está de baja en el club."
    if a["id"] in doc["privacy"]["no_faces"]:
        return False, "Está marcado «No reconocer»."
    return True, ""


def set_no_faces(doc: dict, aid: str, on: bool) -> None:
    """Marca o quita «No reconocer». `sports.faces.sync` borra después lo que hubiera de su cara."""
    a = item(doc, "athletes", aid)
    if a is None:
        raise KeyError(aid)
    ids = doc["privacy"]["no_faces"]
    if on == (aid in ids):
        return
    ids.append(aid) if on else ids.remove(aid)
    log(doc, "caras", f"{a['name']}: " + ("no reconocer" if on else "se le vuelve a reconocer"))


def keep_faces_privacy(new: dict, current: dict) -> dict:
    """Deshacer o volver a una versión nunca quita un «No reconocer», ni devuelve un permiso retirado, ni enciende o apaga
    las caras, ni quita líneas del registro. Cambia `new` (el estado al que se vuelve) según `current` (el de ahora)."""
    for a in new["athletes"]:
        cur = item(current, "athletes", a["id"])
        if cur is not None and cur["face_auth"]["revoked"]:
            a["face_auth"] = copy.deepcopy(cur["face_auth"])
    for k in ("face_recognition", "no_faces", "face_texts", "face_own"):
        new["privacy"][k] = copy.deepcopy(current["privacy"][k])
    new["log"] = copy.deepcopy(current["log"])
    return new


def face_auth_ok(doc: dict, a: dict, today: dt.date | None = None) -> tuple[bool, str]:
    """¿Está al día el permiso apuntado de `a`? (sí o no, y por qué no). Es solo el registro: reconocer no depende de
    esto (`can_recognize`)."""
    f = a.get("face_auth") or {}
    today = (today or dt.date.today()).isoformat()
    if not a.get("active", True):
        return False, "Está de baja en el club."
    if not f.get("granted"):
        return False, "Sin permiso de caras apuntado."
    if f.get("revoked"):
        return False, "Retiró la autorización."
    if f.get("sha") != face_text(doc)["sha"]:
        return False, "La firmó con otro texto."
    if not f.get("by") or not f.get("date"):
        return False, "Falta quién firma o la fecha."
    if a.get("minor") and (_key(f["by"]) == _key(a["name"])
                           or f.get("relation") not in ("mother", "father", "guardian")):
        return False, "Es menor de edad: tiene que firmar su tutor."
    s = item(doc, "seasons", f.get("season") or "")
    if s is None or s["id"] != doc["current"]:
        return False, "Es de otra temporada."
    if s["end"] and s["end"] < today:
        return False, "La temporada ha acabado."
    if not s["end"] and f["date"] < _year_before(today):      # temporada sin fecha de fin: un año, no para siempre
        return False, "Hace más de un año que se firmó y la temporada no tiene fecha de fin."
    return True, ""


def _year_before(day: str) -> str:
    return (dt.date.fromisoformat(day) - dt.timedelta(days=366)).isoformat()


def grant_problems(doc: dict, a: dict, by: str, date: str, relation: str = "", paper: bool = True,
                   text: str = "") -> list[str]:
    """Lo que falta para guardar la autorización («Si falta algo, no deja guardar»). Vacío = se puede."""
    out = []
    by, date = _s(by, 120), _date(date)
    if a["minor"]:
        if not by or _key(by) == _key(a["name"]) or relation == "self":
            out.append(f"{a['name']} es menor de edad: firma su tutor.")
        elif relation not in ("mother", "father", "guardian"):
            out.append(f"Falta qué es de {a['name']} quien firma (madre, padre o tutor legal).")
    if not by or not date:
        out.append("Hace falta quién firma y la fecha.")
    if text and text != face_text(doc)["version"]:
        out.append("Ese no es el texto de autorización vigente.")
    if not paper:
        out.append("Marca que lo ha firmado y que tienes el papel.")
    if not doc["current"]:
        out.append("El club no tiene temporada actual.")
    return out


def grant_faces(doc: dict, aid: str, by: str, date: str, text: str = "", relation: str = "",
                paper: bool = True) -> dict:
    """Apunta la autorización de caras de un deportista para la temporada actual. En un menor firma su madre, su
    padre o su tutor legal (`relation`), nunca él mismo. Lanza ValueError si falta algo o el texto no es el vigente.
    PhootFlow no guarda el papel escaneado: solo quién, cuándo, qué es y qué versión del texto."""
    a = item(doc, "athletes", aid)
    if a is None:
        raise KeyError(aid)
    if not a["minor"] and not relation:
        relation = "self" if _key(by) == _key(a["name"]) else ""
    probs = grant_problems(doc, a, by, date, relation, paper, text)
    if probs:
        raise ValueError(" ".join(probs))
    t = face_text(doc)
    a["face_auth"] = _face_auth({"granted": True, "by": _s(by, 120), "date": _date(date), "text": t["version"],
                                 "sha": t["sha"],
                                 "season": doc["current"], "relation": relation, "paper": paper})
    log(doc, "caras", f"{a['name']}: autorización de caras dada (firma {_s(by, 120)}, texto {text_mark(t)})")
    set_no_faces(doc, aid, False)
    return a


def signed(doc: dict, a: dict) -> dict:
    """«Ver lo firmado»: quién, qué es, cuándo, qué versión del texto, para qué temporada y si se retiró.
    PhootFlow no guarda copia escaneada del papel (lo decide David)."""
    f = a["face_auth"]
    season = item(doc, "seasons", f["season"]) if f["season"] else None
    t = face_text_by(doc, f["sha"])
    return {"granted": f["granted"], "by": f["by"], "relation": RELATIONS.get(f["relation"], ""),
            "date": f["date"], "text": f["text"], "sha": f["sha"], "current_text": f["sha"] == face_text(doc)["sha"],
            "terms": t["terms"] if t else [], "own": bool(t and t["own"]),
            "season": season["name"] if season else "", "revoked": f["revoked"], "paper": f["paper"]}


def revoke_faces(doc: dict, aid: str, today: dt.date | None = None) -> dict:
    """Retira el permiso y marca «No reconocer». `sports.faces.sync` borra después lo que hubiera de su cara."""
    a = item(doc, "athletes", aid)
    if a is None:
        raise KeyError(aid)
    if a["face_auth"]["granted"] and not a["face_auth"]["revoked"]:
        a["face_auth"]["revoked"] = (today or dt.date.today()).isoformat()
        log(doc, "caras", f"{a['name']}: autorización de caras retirada")
        set_no_faces(doc, aid, True)
    return a


def set_face_recognition(doc: dict, on: bool) -> None:
    if doc["privacy"]["face_recognition"] != bool(on):
        doc["privacy"]["face_recognition"] = bool(on)
        log(doc, "caras", HAND_ON if on else HAND_OFF)


# ------------------------------------------------------------------ sesiones de Events
def event_of_folder(doc: dict, folder: str) -> dict | None:
    k = os.path.normcase(os.path.normpath(os.path.abspath(folder)))
    return next((e for e in doc["events"] if any(os.path.normcase(s["folder"]) == k for s in e["sessions"])), None)


def link_session(doc: dict, eid: str, folder: str, photographer: str = "", origin: str = "link") -> dict:
    """Enlaza una carpeta de sesión de Events a un evento (no se copia ni se toca). Una carpeta, un evento."""
    e = item(doc, "events", eid)
    if e is None:
        raise KeyError(eid)
    other = event_of_folder(doc, folder)
    if other is not None and other is not e:
        raise ValueError(f"Esa carpeta ya está en «{event_title(doc, other)}».")
    n = len(e["sessions"])
    s = PS.link(e["sessions"], folder, photographer=photographer, origin=origin)
    if len(e["sessions"]) > n:                      # ya estaba: no se anota otra vez
        log(doc, "sesion", f"{event_title(doc, e)}: " + ("importada" if origin == "import" else "enlazada") +
            f" {s['folder']}")
    return s


def unlink_session(doc: dict, eid: str, sid: str) -> bool:
    """Quita el enlace. Las fotos y lo editado siguen en su carpeta."""
    e = item(doc, "events", eid)
    s = next((x for x in e["sessions"] if x["id"] == sid), None) if e else None
    if s is None:
        return False
    e["sessions"].remove(s)
    log(doc, "sesion", f"{event_title(doc, e)}: quitada {s['folder']}")
    return True


def lost(doc: dict) -> list[tuple[dict, dict]]:
    """[(evento, sesión)] cuya carpeta no se encuentra."""
    return [(e, s) for e in doc["events"] for s in e["sessions"] if not os.path.isdir(s["folder"])]


def lost_text(doc: dict) -> str:
    gone = lost(doc)
    if not gone:
        return ""
    names = ", ".join(f"«{s['label']}»" for _e, s in gone[:3]) + ("…" if len(gone) > 3 else "")
    return (f"No encuentro la carpeta de {names}: lo hecho con sus fotos no se ve hasta que digas dónde está, en «Eventos»")


def missing_like(doc: dict, folder: str) -> tuple[dict, dict] | None:
    """(evento, sesión) que no se encuentra y es la de `folder`: lo clasificado dentro dice de qué partido es."""
    import sports.assign as SA
    club, event = SA.owner(PS.default_out(folder))
    gone = [(e, s) for e, s in lost(doc) if club == doc["id"] and e["id"] == event]
    same = [x for x in gone if os.path.basename(x[1]["folder"]).casefold() == os.path.basename(folder).casefold()]
    return (same or gone or [None])[0] if len(gone) == 1 or same else None


def moved_session(doc: dict, e: dict, s: dict, folder: str) -> str:
    """La carpeta de una sesión está ahora en `folder`: cambia solo dónde está. Devuelve la de antes."""
    import sports.assign as SA
    if os.path.isdir(s["folder"]):
        raise ValueError(f"«{s['label']}» sigue en su sitio: no hace falta cambiarla.")
    if os.path.isdir(folder):
        other = event_of_folder(doc, folder)
        if other is not None:
            raise ValueError(f"Esa carpeta ya está en «{event_title(doc, other)}».")
        club, event = SA.owner(PS.default_out(folder))
        if club and (club, event) != (doc["id"], e["id"]):
            raise ValueError(f"Las fotos de esa carpeta son de otro partido. Elige la que tenías enlazada como «{s['label']}».")
    old = s["folder"]
    PS.relink(e["sessions"], s, folder)
    log(doc, "sesion", f"{event_title(doc, e)}: la carpeta está ahora en {s['folder']}")
    return old


def keep_on_restore(new: dict, current: dict) -> dict:
    """Volver a una versión nunca devuelve un permiso que hoy es un «no» ni la carpeta de antes de moverla."""
    for a in current["athletes"]:
        if consent_state(a) == "no" or "no" in (a["consent"]["image"], a["consent"]["publish"]):
            x = item(new, "athletes", a["id"])
            if x is None:                                    # sin su ficha no se sabría que no puede salir
                new["athletes"].append(copy.deepcopy(a))
            else:
                x["consent"] = copy.deepcopy(a["consent"])
    where = {s["id"]: s for s in all_sessions(current)}
    for s in all_sessions(new):
        if s["id"] in where:
            s["folder"], s["out"] = where[s["id"]]["folder"], where[s["id"]]["out"]
    _clean_refs(new)
    return new


def athlete_labels(doc: dict, athletes: list[dict]) -> list[str]:
    """«Lucía García (9)»; si dos se leen igual, con su equipo y, si hace falta, un número."""
    out = [a["name"] + (f" ({a['number']})" if a["number"] else "") for a in athletes]
    for i, a in enumerate(athletes):
        if out.count(out[i]) > 1:
            t = ", ".join(t["name"] for t in doc["teams"] if t["id"] in a["teams"])
            out[i] += f" · {t}" if t else ""
    seen: dict = {}
    for i, x in enumerate(out):
        seen[x] = seen.get(x, 0) + 1
        if seen[x] > 1:
            out[i] = f"{x} · {seen[x]}"
    return out


def import_folder_name(doc: dict, e: dict) -> str:
    """«2026-12-15 Infantil A – Rival» sin caracteres prohibidos en Windows."""
    name = " ".join(x for x in (e["date"], event_title(doc, e)) if x)
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .") or "Evento"


session_stats = PS.stats
totals = PS.totals


def all_sessions(doc: dict) -> list[dict]:
    return [s for e in doc["events"] for s in e["sessions"]]


# ------------------------------------------------------------------ estado del flujo
STEPS = (("club", "Club"), ("teams", "Equipos"), ("athletes", "Deportistas"), ("consent", "Consentimientos"),
         ("events", "Eventos"), ("photos", "Fotos"), ("analysis", "Análisis"), ("classify", "Clasificar"),
         ("galleries", "Galerías"))
AVAILABLE = {"club", "teams", "athletes", "consent", "events", "photos", "analysis", "classify"}   # galerías: fase 5


def pipeline(doc: dict, stats: list[dict] | None = None) -> list[dict]:
    """Estado real de cada paso: «done», «next» (lo siguiente que toca), «todo» o «unavailable»."""
    t = totals(stats if stats is not None else [session_stats(s) for s in all_sessions(doc)])
    active = [a for a in doc["athletes"] if a["active"]]
    pending = [a for a in active if consent_state(a) in ("pending", "tutor")]
    classified = sum(1 for s in all_sessions(doc) if os.path.isfile(os.path.join(PS.out_dir(s), ".phootflow",
                                                                                 "sports.json")))
    done = {"club": bool(doc["name"] and (doc["sports"] or doc["city"])), "teams": bool(teams_in(doc)),
            "athletes": bool(active), "consent": bool(active) and not pending, "events": bool(events_in(doc)),
            "photos": t["photos"] > 0, "analysis": t["analyzed"] > 0, "classify": classified > 0,
            "galleries": bool(doc["galleries"])}
    detail = {"club": doc["city"] or "Pon la ciudad y los deportes",
              "teams": count(len(teams_in(doc)), "equipo") if teams_in(doc) else "Añade los equipos de la temporada",
              "athletes": count(len(active), "deportista") if active else "Añade o importa la plantilla",
              "consent": count(len(pending), "pendiente") if pending else "Todos con respuesta",
              "events": count(len(events_in(doc)), "evento") if events_in(doc) else "Añade los partidos o pruebas",
              "photos": f"{count(t['photos'], 'foto')} en {count(t['sessions'], 'sesión', 'sesiones')}" if t["photos"]
              else "Importa o enlaza las fotos de un evento",
              "analysis": count(t["analyzed"], "analizada") if t["analyzed"] else "Abre la sesión en EVENTS",
              "classify": count(classified, "sesión clasificada", "sesiones clasificadas") if classified
              else "Sugerir equipo y deportista de cada foto", "galleries": "Todavía no están en esta versión"}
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
    """Lo que enseña la lista de clubes (sin leer las sesiones)."""
    season = item(doc, "seasons", doc["current"])
    return {"kind": doc["kind"], "city": doc["city"], "season": season["name"] if season else "",
            "teams": len(teams_in(doc)), "athletes": sum(1 for a in doc["athletes"] if a["active"]),
            "events": len(doc["events"])}


def search(rows: list[dict], text: str) -> list[dict]:
    t = _key(text)
    if not t:
        return rows
    return [r for r in rows if t in _key(" ".join(str(r.get(k, "")) for k in ("name", "city", "season")))
            or t in _key(ORG_KINDS.get(r.get("kind"), ""))]
