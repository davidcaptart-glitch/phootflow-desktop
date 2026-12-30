"""El proyecto de VIDEO (`.pfvideo`), sin Qt.

    doc = {id, name, format: "16:9", fps: "25", media: {id: ficha}, tracks: [pista]}
    ficha = {id, kind: video|photo|audio|motion, path, name, size, mtime, duration, w, h, fps, sound}
    pista = {id, kind: video|title|audio, magnetic, volume, mute, clips: [trozo]}
    trozo = {id, start, dur, …}   en vídeo: media, in, volume, fade_in, fade_out, color, frame, trans
                                  en título: text, style, fade_in, fade_out; o una animación de MOTION: media, in, place {x, y, size}, fade_in, fade_out
                                  en sonido: media, in, volume, fade_in, fade_out, role, takes (otras tomas de la misma voz)
    en vídeo y sonido, además: points [[segundo del archivo, 0…2]] (volumen dibujado), clean (limpieza, `sound_core.clean`), even (igualado con los demás)
    pista de sonido o vídeo: pan −1…1, solo, name        doc["final"] = {"target": «» | social | voice | tv}
    ficha con `own` = vive en la carpeta del proyecto: la voz grabada, en `voz/<own>`; la copia fija de una animación (`video.over`), en `animaciones/<own>`

- **Los tiempos son segundos exactos**: en memoria `Fraction`, en el archivo texto («7/25»). Nunca decimales, que se van
  sumando y descuadran la imagen y el sonido. En la línea de tiempo todo cae en una imagen (`snap`).
- La pista principal es la primera de vídeo, `magnetic`: sus trozos van seguidos y los huecos se cierran solos
  (`relayout`). Un paso suave (`trans`) monta el trozo sobre el final del anterior: acorta el total lo que dura.
- Los archivos van **por referencia**: ni se copian ni se tocan; `media_state` dice si falta uno o si ha cambiado.
- Es el mismo proyecto para el modo sencillo y el profesional: lo que esta versión no conoce se conserva tal cual, y
  lo que no se entiende se aparta en `set_aside`, no se tira.
"""
from __future__ import annotations

import copy
import os
import time
import uuid
from fractions import Fraction as F

EXT = ".pfvideo"
VERSION = 1
FORMATS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
FPS = ("24", "25", "30000/1001", "30", "50", "60000/1001", "60")
KINDS = ("video", "title", "audio")
TRANS = ("dissolve", "black")              # paso suave · por negro
ROLES = ("music", "voice", "ambient")
TARGETS = ("social", "voice", "tv")        # el nivel final (`video.sound.TARGETS`); sin él, tal como está
COLOR_KEYS = ("light", "temp", "contrast", "sat")      # −100…100
SILENT = ("photo", "motion")
PHOTO_DUR = F(4)
TITLE_DUR = F(3)
TRANS_DUR = F(1, 2)
MAX_VOLUME = 2.0
TIMES = ("start", "dur", "in", "fade_in", "fade_out")
STYLE = {"font": "Arial", "size": 9.0, "color": "#FFFFFF", "x": 0.5, "y": 0.82, "align": "center", "shadow": True}


class VideoError(ValueError):
    """Lo que no se puede hacer, dicho para la persona."""


def new_id(kind: str = "c") -> str:
    return f"{kind}-{uuid.uuid4().hex[:12]}"


def new_project_id() -> str:
    return new_id("vid")


# ------------------------------------------------------------------ tiempos
def T(v) -> F:
    """Un tiempo exacto: `Fraction`, entero o texto («7/25»). Un decimal es un error de quien llama: `near`."""
    if isinstance(v, bool) or isinstance(v, float):
        raise TypeError(f"Los tiempos van en fracciones, no en decimales: {v!r}")
    return v if isinstance(v, F) else F(v)


def near(seconds: float) -> F:
    """Lo que viene de fuera en decimales (la posición del ratón, un contenedor de vídeo), como fracción."""
    return F(seconds).limit_denominator(1_000_000)


def fps_of(doc: dict) -> F:
    return F(doc["fps"])


def frame_dur(doc: dict) -> F:
    return 1 / fps_of(doc)


def frame_at(doc: dict, t) -> int:
    """La imagen que se ve en `t`."""
    return int(T(t) * fps_of(doc) // 1)


def snap(doc: dict, t) -> F:
    """`t` en la imagen más cercana."""
    r = fps_of(doc)
    return F((T(t) * r + F(1, 2)) // 1) / r


def fps_near(v: float) -> str:
    """Las imágenes por segundo del proyecto para un vídeo de `v`: las más parecidas; 50 y 60 van a la mitad."""
    if not v or v <= 0:
        return "25"
    if v > 45:
        v /= 2
    return min(("24", "25", "30000/1001", "30"), key=lambda s: abs(float(F(s)) - v))


# ------------------------------------------------------------------ crear y leer
def new_track(kind: str, **kw) -> dict:
    return dict({"id": new_id("t"), "kind": kind, "volume": 1.0, "mute": False, "clips": []}, **kw)


def new_project(name: str = "", fmt: str = "16:9", fps: str = "25") -> dict:
    now = time.time()
    return normalize({"id": new_project_id(), "name": name or "Vídeo sin título", "format": fmt, "fps": fps,
                      "created": now, "modified": now})


def _num(v, d: float, lo: float, hi: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if v == v else d


def _time(v, d) -> F:
    try:
        return T(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return T(d)


def clean_color(c) -> dict:
    c = c if isinstance(c, dict) else {}
    out = dict(c)
    for k in COLOR_KEYS:
        out[k] = _num(c.get(k), 0.0, -100, 100)
    out["look"] = str(c.get("look") or "")
    out["amount"] = _num(c.get("amount"), 100.0, 0, 100)
    return out


def clean_style(s) -> dict:
    s = s if isinstance(s, dict) else {}
    out = dict(STYLE, **s)
    out["size"] = _num(out["size"], STYLE["size"], 1, 60)
    out["x"], out["y"] = _num(out["x"], 0.5, 0, 1), _num(out["y"], 0.82, 0, 1)
    if out["align"] not in ("left", "center", "right"):
        out["align"] = "center"
    return out


def clean_frame(v) -> dict:
    v = v if isinstance(v, dict) else {}
    return dict(v, x=_num(v.get("x"), 0.5, 0, 1), y=_num(v.get("y"), 0.5, 0, 1), zoom=_num(v.get("zoom"), 1.0, 1, 8),
                fit=v.get("fit") if v.get("fit") in ("fill", "whole") else "fill")


def clean_place(v) -> dict:
    """El sitio de una animación: su centro (0…1) y su tamaño (1 = llena el vídeo)."""
    v = v if isinstance(v, dict) else {}
    return dict(v, x=_num(v.get("x"), 0.5, -1, 2), y=_num(v.get("y"), 0.5, -1, 2), size=_num(v.get("size"), 1.0, 0.05, 4))


def clean_points(v) -> list:
    """Los puntos del volumen, en orden y sin repetir instante."""
    out = {}
    for x in v if isinstance(v, (list, tuple)) else ():
        try:
            out[max(F(0), T(x[0]))] = _num(x[1], 1.0, 0, MAX_VOLUME)
        except (TypeError, ValueError, ZeroDivisionError, IndexError, KeyError):
            pass
    return [[k, out[k]] for k in sorted(out)]


def _takes(v, media: dict) -> list:
    out = []
    for x in v if isinstance(v, (list, tuple)) else ():
        if isinstance(x, dict) and x.get("media") in media and x["media"] not in [o["media"] for o in out]:
            out.append(dict(x, lead=_time(x.get("lead", 0), 0)))
    return out


def _clip(c: dict, kind: str, media: dict) -> dict | None:
    """El trozo con sus tiempos en fracciones; None si no se entiende (sin duración o sin su archivo)."""
    if not isinstance(c, dict):
        return None
    try:
        dur, start, pos = T(c.get("dur")), T(c.get("start", 0)), T(c.get("in", 0))
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if dur <= 0 or start < 0 or pos < 0 or ((kind != "title" or "media" in c) and c.get("media") not in media):
        return None
    out = dict(c, id=str(c.get("id") or new_id()), start=start, dur=dur)
    for k in ("fade_in", "fade_out"):
        out[k] = max(F(0), _time(c.get(k, 0), 0))
    motion = c.get("media") in media and media[c["media"]]["kind"] == "motion"
    if motion != (kind == "title" and "media" in c):      # una animación va encima; lo demás, en su pista
        return None
    if motion:
        out["in"], out["place"] = pos, clean_place(c.get("place"))
        return out
    if kind == "title":
        out["text"] = str(c.get("text") or "")
        out["style"] = clean_style(c.get("style"))
        return out
    out["in"] = pos
    out["volume"] = _num(c.get("volume"), 1.0, 0, MAX_VOLUME)
    from sound_core.clean import tidy
    for k, v in (("points", clean_points(c.get("points"))), ("clean", tidy(c.get("clean"))), ("takes", _takes(c.get("takes"), media)),
                 ("even", _num(c.get("even"), 1.0, .05, 20))):
        if v and v != 1.0:
            out[k] = v
        else:
            out.pop(k, None)
    if kind == "audio":
        out["role"] = c.get("role") if c.get("role") in ROLES else "music"
        return out
    out["color"] = clean_color(c.get("color"))
    out["frame"] = {f: clean_frame(v) for f, v in (c.get("frame") or {}).items()} if isinstance(c.get("frame"), dict) else {}
    tr = c.get("trans")
    if isinstance(tr, dict) and tr.get("kind") in TRANS and _time(tr.get("dur"), 0) > 0:
        out["trans"] = dict(tr, dur=T(tr["dur"]))
    elif "trans" in out:
        out.pop("trans")
    return out


def normalize(d: dict) -> dict:
    """El proyecto tal como lo usa el motor. No quita nada: lo desconocido sigue y lo ilegible va a `set_aside`."""
    if not isinstance(d, dict):
        raise ValueError("No es un proyecto de vídeo.")
    if _num(d.get("version"), VERSION, 0, 1e9) > VERSION:
        raise ValueError("Este vídeo se guardó con una versión más nueva de PhootFlow. Actualiza para abrirlo.")
    out = dict(d, app="phootflow-video", version=VERSION)
    out["id"] = str(d.get("id") or new_project_id())
    out["name"] = str(d.get("name") or "Vídeo sin título")
    out["format"] = d.get("format") if d.get("format") in FORMATS else "16:9"
    out["fps"] = str(d.get("fps")) if str(d.get("fps")) in FPS else "25"
    for k in ("created", "modified"):
        out[k] = _num(d.get(k), time.time(), 0, 1e12)
    aside = list(d.get("set_aside") or [])
    media = {}
    for mid, m in (d.get("media") or {}).items():
        if isinstance(m, dict) and m.get("kind") in ("video", "photo", "audio", "motion") and m.get("path"):
            media[str(mid)] = dict(m, id=str(mid), duration=_time(m.get("duration", 0), 0))
        else:
            aside.append({"what": "media", "id": mid, "data": m})
    out["media"] = media
    tracks, seen = [], set()
    for t in d.get("tracks") or []:
        if not isinstance(t, dict) or t.get("kind") not in KINDS:
            aside.append({"what": "track", "data": t})
            continue
        clips = []
        for c in t.get("clips") or []:
            n = _clip(c, t["kind"], media)
            if n is None:
                aside.append({"what": "clip", "track": t.get("id"), "data": c})
                continue
            if n["id"] in seen:
                n["id"] = new_id()
            seen.add(n["id"])
            clips.append(n)
        tracks.append(dict(t, id=str(t.get("id") or new_id("t")), volume=_num(t.get("volume"), 1.0, 0, MAX_VOLUME),
                           mute=bool(t.get("mute")), clips=clips))
        n = tracks[-1]
        for k, v in (("pan", _num(t.get("pan"), 0.0, -1, 1)), ("solo", bool(t.get("solo")))):
            if v:
                n[k] = v
            else:
                n.pop(k, None)
    if not any(t["kind"] == "video" for t in tracks):
        tracks.insert(0, new_track("video", magnetic=True))
    for k in ("title", "audio"):
        if not any(t["kind"] == k for t in tracks):
            tracks.append(new_track(k))
    out["tracks"] = tracks
    fin = d.get("final")
    if isinstance(fin, dict) and fin.get("target") in TARGETS:
        out["final"] = dict(fin)
    else:
        out.pop("final", None)
    if aside:
        out["set_aside"] = aside
    relayout(out)
    return out


def to_json(v):
    """El proyecto con los tiempos como texto: lo que se guarda y lo que entiende el historial."""
    if isinstance(v, F):
        return str(v)
    if isinstance(v, dict):
        return {k: to_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_json(x) for x in v]
    return v


def clone(doc: dict) -> dict:
    return copy.deepcopy(doc)


# ------------------------------------------------------------------ archivos por referencia
def media_state(m: dict) -> str:
    """ok · missing (no está) · modified (está, pero ya no es el mismo)."""
    try:
        st = os.stat(m["path"])
    except OSError:
        return "missing"
    if m.get("size") is not None and (st.st_size != m["size"] or abs(st.st_mtime - (m.get("mtime") or 0)) > 2):
        return "modified"
    return "ok"


def used_media(doc: dict) -> set[str]:
    pod = doc.get("podcast") or {}
    return {c["media"] for t in doc["tracks"] for c in t["clips"] if c.get("media")} | {s["media"] for s in [*pod.get("cams", ()), *pod.get("mics", ())]}


def missing(doc: dict) -> list[dict]:
    """Los archivos que hacen falta y no están."""
    used = used_media(doc)
    return [m for mid, m in doc["media"].items() if mid in used and media_state(m) == "missing"]


# ------------------------------------------------------------------ la línea de tiempo
def main_track(doc: dict) -> dict:
    return next(t for t in doc["tracks"] if t["kind"] == "video")


def tracks(doc: dict, kind: str) -> list[dict]:
    return [t for t in doc["tracks"] if t["kind"] == kind]


def find(doc: dict, cid: str) -> tuple[dict, int, dict]:
    """(pista, posición, trozo)."""
    for t in doc["tracks"]:
        for i, c in enumerate(t["clips"]):
            if c["id"] == cid:
                return t, i, c
    raise VideoError("Ese trozo ya no está en el vídeo.")


def end(c: dict) -> F:
    return c["start"] + c["dur"]


def transitions(track: dict) -> list[F]:
    """Lo que dura de verdad el paso de cada trozo desde el anterior: nunca más de lo que dejan los dos."""
    out, prev = [], None
    for c in track["clips"]:
        d = F(0)
        if prev is not None and c.get("trans"):
            d = max(F(0), min(c["trans"]["dur"], prev["dur"] - out[-1], c["dur"]))
        out.append(d)
        prev = c
    return out


def relayout(doc: dict) -> None:
    """Cierra los huecos de las pistas magnéticas. La principal lo es siempre salvo que se diga lo contrario."""
    main = main_track(doc)
    main.setdefault("magnetic", True)
    for t in doc["tracks"]:
        if t.get("magnetic") and t["kind"] == "video":
            at = F(0)
            for c, d in zip(t["clips"], transitions(t)):
                c["start"] = at - d
                at = end(c)
        else:
            t["clips"].sort(key=lambda c: c["start"])


def duration(doc: dict) -> F:
    """Lo que dura el vídeo: hasta el final de la imagen; la música que sobra no lo alarga. Sin imagen, lo que haya."""
    v = [end(c) for t in tracks(doc, "video") for c in t["clips"]]
    return max(v or [end(c) for t in doc["tracks"] for c in t["clips"]] or [F(0)])


def frames(doc: dict) -> int:
    """Cuántas imágenes tiene el vídeo entero."""
    n = duration(doc) * fps_of(doc)
    return -int(-n // 1)


def size_for(fmt: str, short: int = 1080) -> tuple[int, int]:
    w, h = FORMATS[fmt]
    k = F(min(short, 1080), 1080)
    return int(w * k) // 2 * 2, int(h * k) // 2 * 2


def list_summary(d: dict) -> dict:
    return {"format": d["format"], "duration": str(duration(d)), "clips": len(main_track(d)["clips"]), "talk": bool(d.get("podcast"))}
