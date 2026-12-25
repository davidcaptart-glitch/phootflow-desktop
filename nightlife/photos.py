"""Las fotos de una noche (sin Qt, sin abrir ninguna): lo que Events sabe de cada sesión enlazada y de quién es cada
franja.

- `collect` lee la caché de análisis y la revisión de Events (`analisis.json`, `revision.json`), sin tocarlas.
- `window`/`in_window`: la actuación de un artista por su hora (la noche empieza a mediodía: la 01:00 es de esa noche).
  Sin caras: una foto «es de su actuación» porque se hizo mientras tocaba, y así se dice."""
from __future__ import annotations

import datetime as dt
import os
from collections import Counter

import nightlife.model as NM
import ratings as RT
from celebration.photos import _load, _when, camera_name, tell_apart
from workspaces import photo_sessions as PS

NOON = 12 * 60
OPEN_END = 3 * 60            # el último artista sin hora de fin: esto (minutos)


def _f(v, d=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def read_session(s: dict) -> list[dict]:
    """Las fotos analizadas de una sesión. Una sin analizar no sale: no se sabe ni su hora."""
    out = PS.out_dir(s)
    work = os.path.join(out, ".phootflow")
    rows, rev = _load(os.path.join(work, "analisis.json")), _load(os.path.join(work, "revision.json"))
    if not isinstance(rows, dict):
        return []
    rev = rev if isinstance(rev, dict) else {}
    have, sess = _names(work), dict(s, out=out)
    marked = _names(os.path.join(s["folder"], ".phootflow", "studio"))
    stems = Counter(os.path.splitext(n)[0].lower() for n in rows)
    res = []
    for name, row in rows.items():
        a = row.get("data") if isinstance(row, dict) else None
        if not isinstance(a, dict):
            continue
        r = rev.get(name) if isinstance(rev.get(name), dict) else {}
        stem, ext = os.path.splitext(name)
        path = os.path.join(s["folder"], name)
        boxes = [b for b in a.get("face_boxes") or [] if isinstance(b, (list, tuple)) and len(b) >= 4]
        fav = bool(r.get("fav"))
        if not fav and name + ".json" in marked:
            fav = RT.read(path)["flag"] == 1
        thumb, prev = name + ".thumb.jpg", a.get("preview_path") or ""
        meta = a.get("meta") if isinstance(a.get("meta"), dict) else {}
        res.append({
            "key": f"{s['id']}/{name}", "name": name, "path": path, "session": sess,
            "stem": f"{stem}_{ext[1:]}" if stems[stem.lower()] > 1 else stem,
            "time": _when(a.get("when")), "camera": camera_name(meta), "exposure": _exposure(meta.get("exposure")),
            "thumb": os.path.join(work, thumb) if thumb in have else "", "preview": prev,
            "keep": bool(r.get("keep", True)) if r.get("reviewed") else True, "reviewed": bool(r.get("reviewed")),
            "reason": str(r.get("reason") or ""), "fav": fav,
            "sharp": _f(a.get("sharp")), "face_sharp": _f(a.get("face_sharp")), "clipped": _f(a.get("clipped")),
            "ev_raw": _f(a.get("ev_raw")), "eyes_open": _f(a.get("eyes_open"), 1.0), "dhash": int(a.get("dhash") or 0),
            "faces": int(a.get("faces") or 0), "face_w": sorted((abs(b[2] - b[0]) for b in boxes), reverse=True),
            "person": any(o and str(o[0]).lower() in ("persona", "person") for o in a.get("objects") or [])})
    return res


def _names(folder: str) -> set:
    try:
        return set(os.listdir(folder))
    except OSError:
        return set()


def _exposure(v) -> float:
    """Segundos de exposición, venga como venga del EXIF («1/8», [Ratio], 0.125). 0 = no se sabe."""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else 0
    try:
        a, _, b = str(v).strip("[] ").partition("/")
        return float(a) / float(b or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def collect(doc: dict) -> list[dict]:
    out = [p for s in doc["sessions"] for p in read_session(s)]
    out.sort(key=lambda p: (p["time"] is None, p["time"] or dt.datetime.min, p["key"]))
    tell_apart(out, lambda p: p["session"]["id"], {s["id"]: s["label"] for s in doc["sessions"]}, "stem")
    return out


def lost(doc: dict) -> list[dict]:
    """Sesiones con algo ya decidido o enviado que hoy no se pueden leer: carpeta movida, disco sin conectar o el trabajo
    de Events borrado. Mientras falten, sus fotos parecerían sobrar: no se quita ni se rehace nada."""
    used = NM.used_sessions(doc)
    return [s for s in doc["sessions"] if s["id"] in used and (not os.path.isdir(s["folder"]) or not isinstance(
        _load(os.path.join(PS.out_dir(s), ".phootflow", "analisis.json")), dict))]


def lost_text(doc: dict) -> str:
    ls = lost(doc)
    if not ls:
        return ""
    return ("No encuentro las fotos de " + " ni de ".join(f"«{s['label']}»" for s in ls) + ". Conecta su disco o, en «Fotos», "
            "di dónde está ahora su carpeta. Hasta entonces no se quita ni se cambia nada.")


# ------------------------------------------------------------------ la hora
def _minutes(t: str) -> int | None:
    if not t:
        return None
    h, m = t.split(":")
    n = int(h) * 60 + int(m)
    return n + 24 * 60 if n < NOON else n


def night(doc: dict, photos: list[dict]) -> dt.date | None:
    """El día en que empieza la noche: el de la ficha o, sin fecha, el de más fotos."""
    if doc["date"]:
        return dt.date.fromisoformat(doc["date"])
    days = Counter((p["time"] - dt.timedelta(minutes=NOON)).date() for p in photos if p["time"])
    return days.most_common(1)[0][0] if days else None


def window(doc: dict, artist: dict) -> tuple[int, int] | None:
    """(desde, hasta) en minutos desde las 00:00 del día en que empieza la noche. None sin hora de inicio."""
    a, b = _minutes(artist["start"]), _minutes(artist["end"])
    if a is None:
        return None
    if b is None:
        later = [m for x in doc["artists"] if x["stage"] == artist["stage"] and
                 (m := _minutes(x["start"])) is not None and m > a]
        b = min(later) if later else a + OPEN_END
    return a, b if b > a else b + 24 * 60


def in_window(p: dict, day: dt.date | None, win: tuple[int, int] | None) -> bool:
    """¿Se hizo en esa franja? En un festival de varios días vale la franja de cualquiera de sus noches."""
    if p["time"] is None or win is None or day is None:
        return False
    m = (p["time"] - dt.datetime.combine(day, dt.time())).total_seconds() / 60
    return win[0] <= m < win[1]


def hours(win: tuple[int, int] | None) -> str:
    return " a ".join(f"{m // 60 % 24:02d}:{m % 60:02d}" for m in win) if win else ""


def clock_note(doc: dict, photos: list[dict], day: dt.date | None) -> str:
    """Si casi nada cae en las actuaciones, la cámara puede tener mal la hora."""
    wins = [w for a in doc["artists"] if (w := window(doc, a))]
    timed = [p for p in photos if p["time"]]
    if not wins or not timed or day is None:
        return ""
    hit = sum(any(in_window(p, day, w) for w in wins) for p in timed)
    if hit > 0.1 * len(timed):
        return ""
    mid = timed[len(timed) // 2]["time"]
    return (f"Casi ninguna foto cae en las actuaciones: la mayoría son del {mid:%d/%m a las %H:%M}. Mira la fecha y las "
            "horas en «Evento» o la hora de la cámara.")
