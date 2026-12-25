"""Fotos de una celebración (sin Qt, sin abrir fotos): lo que Events sabe de cada sesión enlazada, con la hora
corregida de cada cámara y el momento de la cronología al que pertenece (fase 2 de
docs/celebration_studio_arquitectura.md).

- Las fotos y su trabajo siguen en sus sesiones de Events: aquí solo se **leen** su caché de análisis
  (`<salida>/.phootflow/analisis.json`: hora con subsegundos, marca y modelo, nitidez, caras), su revisión
  (`revision.json`: conservar, revisada, favorita) y su miniatura (`<foto>.thumb.jpg`). Una sesión sin analizar no
  tiene horas: hay que analizarla en Events.
- Hora corregida = reloj de la cámara + el desfase de esa cámara en la fuente (`source["offsets"]`). Dos cámaras se
  sincronizan eligiendo una foto de cada una que sea el mismo instante (`sync_offset`).
- Momento de una foto: el que la contiene por la hora (entre su inicio y su fin, o el inicio del siguiente; si se
  solapan, el que empezó más tarde: los anillos dentro de la ceremonia), salvo que se haya pasado a mano
  (`doc["photo_moments"]`). Nada se decide sin poder cambiarlo.
- Personas: sin reconocimiento de caras. «Fotos de una persona» = las de los momentos en que está (nombrada, por sus
  grupos o en una foto de grupo de ese momento): asociaciones manuales de la cronología.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from collections import Counter

import celebration.model as CM
import workspaces.photo_sessions as PS

NO_MOMENT = ""                       # clave del grupo de fotos fuera de cualquier momento
OPEN_END = 3 * 60                    # el último momento sin hora de fin dura esto (minutos)
CLOCK_WARN = 2 * 3600                # una cámara cuyas fotos caen tan lejos del evento: ¿reloj mal puesto?
_CACHE: dict = {}                    # archivo → (mtime, tamaño, datos): no se relee lo que no ha cambiado


def _load(path: str):
    try:
        st = os.stat(path)
    except OSError:
        _CACHE.pop(path, None)
        return None
    hit = _CACHE.get(path)
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = None
    _CACHE[path] = (st.st_mtime, st.st_size, data)
    return data


def camera_name(meta: dict) -> str:
    """«Marca Modelo» sin repetir la marca («NIKON CORPORATION» + «NIKON Z 6_2» → «NIKON Z 6_2»)."""
    make = str((meta or {}).get("make") or "").strip()
    model = str((meta or {}).get("model") or "").strip()
    if not model:
        return make or "Cámara desconocida"
    first = make.split()[0].lower() if make else ""
    return model if not make or model.lower().startswith(first) else f"{make.split()[0]} {model}"


def _when(v) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(v) if isinstance(v, str) and v else None
    except ValueError:
        return None


def read_source(src: dict) -> list[dict]:
    """Las fotos analizadas de una fuente: {key, source, name, when (reloj de la cámara), camera, keep, fav,
    reviewed, sharp, faces, thumb}. Sin abrir ni tocar las fotos."""
    work = os.path.join(PS.out_dir(src), ".phootflow")
    rows = _load(os.path.join(work, "analisis.json"))
    rev = _load(os.path.join(work, "revision.json"))
    rev = rev if isinstance(rev, dict) else {}
    try:
        have = set(os.listdir(work)) if isinstance(rows, dict) else set()      # una vez, no una pregunta por foto
    except OSError:
        have = set()
    out = []
    for name, row in (rows.items() if isinstance(rows, dict) else ()):
        data = row.get("data") if isinstance(row, dict) else None
        if not isinstance(data, dict):
            continue
        r = rev.get(name) if isinstance(rev.get(name), dict) else {}
        thumb = name + ".thumb.jpg"
        out.append({"key": f"{src['id']}/{name}", "source": src["id"], "name": name, "when": _when(data.get("when")),
                    "camera": camera_name(data.get("meta") if isinstance(data.get("meta"), dict) else {}),
                    "keep": bool(r.get("keep", data.get("keep", True))), "fav": bool(r.get("fav", False)),
                    "reviewed": bool(r.get("reviewed", False)), "sharp": float(data.get("sharp") or 0),
                    "faces": int(data.get("faces") or 0), "thumb": os.path.join(work, thumb) if thumb in have else "",
                    "face_sharp": float(data.get("face_sharp") or 0), "dhash": int(data.get("dhash") or 0),
                    "eyes_open": float(data.get("eyes_open", 1.0) if data.get("eyes_open") is not None else 1.0),
                    "warn": str(data.get("warn") or ""), "reason": str(r.get("reason") or data.get("reason") or "")})
    return out


def tell_apart(photos: list[dict], group, labels, name="name") -> None:
    """`title` = cómo se lee cada foto. Con el mismo nombre en dos carpetas (dos cámaras, dos fotógrafos) se añade de cuál es:
    la cámara si es distinta; si no, la sesión. `group(p)` = su sesión; `labels` = {sesión: nombre}."""
    by: dict = {}
    for p in photos:
        by.setdefault(p[name].lower(), []).append(p)
    for ps in by.values():
        cams = {p["camera"] for p in ps}
        own = len(cams) == len(ps) and "" not in cams
        for p in ps:
            p["title"] = p[name] if len(ps) == 1 else f"{p[name]} · {p['camera'] if own else labels.get(group(p), '') or p['camera']}"


def collect(doc: dict) -> list[dict]:
    """Todas las fotos analizadas de todas las fuentes, con `time` = hora corregida, ordenadas por ella (las que no
    tienen hora, al final)."""
    out = []
    for src in doc["sources"]:
        for p in read_source(src):
            off = src["offsets"].get(p["camera"], 0)
            p["time"] = p["when"] + dt.timedelta(seconds=off) if p["when"] else None
            out.append(p)
    out.sort(key=lambda p: (p["time"] is None, p["time"] or dt.datetime.min, p["key"]))
    tell_apart(out, lambda p: p["source"], {s["id"]: s["label"] for s in doc["sources"]})
    return out


def lost(doc: dict) -> list[dict]:
    """Fuentes de las que ya hay algo decidido y hoy no se puede leer nada: carpeta movida, disco sin conectar o el trabajo de
    Events borrado. Mientras falten no se puede saber qué sobra: ni se quitan sus fotos de lo compartido ni de la entrega."""
    used = {k.split("/", 1)[0] for d in ("selection", "photo_moments", "who") for k in doc.get(d) or {}}
    used |= {str(k).split("/", 1)[0] for g in doc["galleries"] for k in g.get("photos") or []}
    used |= {str(f.get("source")).split("/", 1)[0] for e in doc["deliverables"] for f in e.get("files") or []}
    return [s for s in doc["sources"] if s["id"] in used and (not os.path.isdir(s["folder"]) or not _load(
        os.path.join(PS.out_dir(s), ".phootflow", "analisis.json")))]


def lost_text(doc: dict) -> str:
    """Lo mismo, en una frase; "" si no falta ninguna."""
    ls = lost(doc)
    if not ls:
        return ""
    return ("No encuentro las fotos de " + " ni de ".join(f"«{s['label']}»" for s in ls) + ". Conecta su disco o, en «Fotos», "
            "di dónde está ahora su carpeta. Hasta entonces no se quita ni se cambia nada.")


def cameras(photos: list[dict]) -> list[tuple[str, str, int]]:
    """(fuente, cámara, nº de fotos) de lo que hay."""
    c = Counter((p["source"], p["camera"]) for p in photos)
    return [(s, cam, n) for (s, cam), n in sorted(c.items())]


# ------------------------------------------------------------------ momentos
def base_date(doc: dict, photos: list[dict]) -> dt.date | None:
    """El día del evento: el de la ficha o, sin fecha, el día con más fotos (sin contar la madrugada)."""
    if doc["date"]:
        return dt.date.fromisoformat(doc["date"])
    days = Counter((p["time"] - dt.timedelta(minutes=CM.DAY_START)).date() for p in photos if p["time"])
    return days.most_common(1)[0][0] if days else None


def spans(doc: dict, day: dt.date | None) -> list[tuple[dict, dt.datetime, dt.datetime]]:
    """(momento, desde, hasta) de los momentos con hora que no se han omitido."""
    if day is None:
        return []
    zero = dt.datetime.combine(day, dt.time())
    timed = [m for m in doc["moments"] if m["start"] and m["status"] != "omitido"]
    out = []
    for i, m in enumerate(timed):
        a = CM.clock(doc, m["start"])
        b = CM.clock(doc, m["end"]) if m["end"] else None
        if b is not None and b <= a:
            b += 24 * 60
        if b is None:
            nxt = next((CM.clock(doc, n["start"]) for n in timed[i + 1:] if CM.clock(doc, n["start"]) > a), None)
            b = nxt if nxt is not None else a + OPEN_END
        out.append((m, zero + dt.timedelta(minutes=a), zero + dt.timedelta(minutes=b)))
    return out


def assign(doc: dict, photos: list[dict]) -> dict:
    """{clave de foto: id del momento o NO_MOMENT}: por la hora, salvo lo pasado a mano."""
    sp = spans(doc, base_date(doc, photos))
    out = {}
    for p in photos:
        if p["key"] in doc["photo_moments"]:
            out[p["key"]] = doc["photo_moments"][p["key"]]
            continue
        t, best = p["time"], None
        if t is not None:
            for m, a, b in sp:
                if a <= t < b and (best is None or a >= best[1]):
                    best = (m, a)
        out[p["key"]] = best[0]["id"] if best else NO_MOMENT
    return out


def by_moment(doc: dict, photos: list[dict], assigned: dict | None = None) -> list[tuple[dict | None, list]]:
    """Las fotos agrupadas en el orden de la cronología; al final, las que no son de ningún momento (None)."""
    assigned = assign(doc, photos) if assigned is None else assigned
    groups: dict = {m["id"]: [] for m in doc["moments"]}
    groups[NO_MOMENT] = []
    for p in photos:
        groups.setdefault(assigned.get(p["key"], NO_MOMENT), []).append(p)
    return [(m, groups[m["id"]]) for m in doc["moments"]] + [(None, groups[NO_MOMENT])]


def moment_counts(doc: dict, photos: list[dict], assigned: dict | None = None) -> dict:
    """{momento: (fotos, conservadas, favoritas)} para la cronología."""
    return {m["id"] if m else NO_MOMENT: (len(ps), sum(p["keep"] for p in ps), sum(p["fav"] for p in ps))
            for m, ps in by_moment(doc, photos, assigned)}


def person_moments(doc: dict, pid: str) -> set:
    """Momentos de una persona: nombrada, por sus grupos o en una foto de grupo de ese momento."""
    ids = {m["id"] for m in CM.moments_of(doc, pid)}
    ids |= {f["moment"] for f in doc["group_shots"]
            if f["moment"] and any(p["id"] == pid for p in CM.shot_people(doc, f))}
    return ids


def select(doc: dict, photos: list[dict], assigned: dict, moment: str | None = None, source: str = "",
           camera: str = "", person: str = "", kept: bool = False, fav: bool = False) -> list[dict]:
    """Filtro de la vista unificada. `moment` None = todos; NO_MOMENT = los de ningún momento."""
    pm = person_moments(doc, person) if person else None
    out = []
    for p in photos:
        mid = assigned.get(p["key"], NO_MOMENT)
        if moment is not None and mid != moment:
            continue
        if (source and p["source"] != source) or (camera and p["camera"] != camera):
            continue
        if pm is not None and mid not in pm:
            continue
        if (kept and not p["keep"]) or (fav and not p["fav"]):
            continue
        out.append(p)
    return out


# ------------------------------------------------------------------ relojes
def sync_offset(doc: dict, ref: dict, other: dict) -> int:
    """Las dos fotos son el mismo instante: ajusta el desfase de la cámara de `other` para que su hora corregida
    sea la de `ref`. Devuelve el desfase nuevo en segundos."""
    if ref["when"] is None or other["when"] is None:
        raise ValueError("Alguna de las dos fotos no tiene hora: analiza su sesión en Events.")
    if (ref["source"], ref["camera"]) == (other["source"], other["camera"]):
        raise ValueError("Las dos fotos son de la misma cámara: elige una de cada cámara.")
    ref_src = CM.source(doc, ref["source"])
    ref_time = ref["when"] + dt.timedelta(seconds=ref_src["offsets"].get(ref["camera"], 0))
    secs = int(round((ref_time - other["when"]).total_seconds()))
    if abs(secs) > CM.MAX_OFFSET:
        raise ValueError("Las dos fotos se llevan más de una semana: no parecen el mismo instante.")
    CM.set_offset(doc, other["source"], other["camera"], secs)
    return secs


def clock_warnings(doc: dict, photos: list[dict]) -> list[str]:
    """Cámaras cuyas fotos caen lejos de la cronología o de la fecha del evento (¿reloj mal puesto?)."""
    day = base_date(doc, photos)
    sp = spans(doc, day)
    if day is None:
        return []
    if sp:
        a, b = min(x[1] for x in sp), max(x[2] for x in sp)
    else:
        a = dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=CM.DAY_START)
        b = a + dt.timedelta(hours=24)
    names = {s["id"]: s["label"] for s in doc["sources"]}
    out = []
    for sid, cam, _n in cameras(photos):
        ts = sorted(p["time"] for p in photos if p["source"] == sid and p["camera"] == cam and p["time"])
        if not ts:
            continue
        mid = ts[len(ts) // 2]
        if mid < a - dt.timedelta(seconds=CLOCK_WARN) or mid > b + dt.timedelta(seconds=CLOCK_WARN):
            out.append(f"{cam} ({names.get(sid, sid)}): sus fotos caen el {mid:%d/%m a las %H:%M}, lejos de la "
                       "cronología. ¿Tiene la hora mal puesta? Sincronízala con otra cámara.")
    return out


def summary(doc: dict, photos: list[dict] | None = None) -> dict:
    photos = collect(doc) if photos is None else photos
    assigned = assign(doc, photos)
    return {"photos": len(photos), "kept": sum(p["keep"] for p in photos), "favs": sum(p["fav"] for p in photos),
            "no_time": sum(p["time"] is None for p in photos),
            "no_moment": sum(assigned[p["key"]] == NO_MOMENT for p in photos),
            "cameras": len(cameras(photos)), "manual": len(doc["photo_moments"])}
