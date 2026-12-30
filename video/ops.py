"""Lo que se le hace al montaje, sin Qt. Cada función cambia `doc` y deja la línea de tiempo cuadrada; lo que no se
puede hacer lanza `VideoError` con la frase para la persona, sin haber cambiado nada (`Editor.do` trabaja en una copia).

Un título o una voz va **pegado al trozo que tiene debajo**: si ese trozo se mueve o se acorta por delante, lo sigue. La
música no: se queda en su sitio."""
from __future__ import annotations

import os
from contextlib import contextmanager
from fractions import Fraction as F

import flow_history as FH
import video.model as M
from video.model import T, VideoError


# ------------------------------------------------------------------ lo que va pegado a la imagen
def _under(track: dict, t: F) -> dict | None:
    hit = None
    for c in track["clips"]:
        if c["start"] <= t < M.end(c):
            hit = c                            # en un paso suave, el que entra
    return hit


@contextmanager
def _stuck(doc: dict):
    main, notes = M.main_track(doc), []
    for t in doc["tracks"]:
        if t["kind"] == "title" or t["kind"] == "audio":
            for c in t["clips"]:
                u = _under(main, c["start"]) if c.get("role") != "music" else None
                if u is not None:
                    notes.append((c, u, u.get("in", F(0)) + c["start"] - u["start"]))
    yield
    M.relayout(doc)
    alive = {id(c) for c in main["clips"]}
    for c, u, src in notes:
        if id(u) in alive:
            off = src - u.get("in", F(0))
            c["start"] = u["start"] + min(max(off, F(0)), u["dur"] - M.frame_dur(doc))
    M.relayout(doc)


# ------------------------------------------------------------------ añadir
def add_media(doc: dict, rec: dict) -> str:
    """La ficha del archivo en el proyecto (una por archivo). Devuelve su id."""
    key = os.path.normcase(os.path.abspath(rec["path"]))
    for mid, m in doc["media"].items():
        if os.path.normcase(os.path.abspath(m["path"])) == key:
            m.update({k: v for k, v in rec.items() if k != "id"})
            return mid
    mid = M.new_id("m")
    doc["media"][mid] = dict(rec, id=mid, duration=T(rec.get("duration") or 0))
    return mid


def _base(doc: dict, media: str, dur, start=F(0), pos=F(0)) -> dict:
    return {"id": M.new_id(), "media": media, "in": T(pos), "dur": T(dur), "start": T(start), "volume": 1.0,
            "fade_in": F(0), "fade_out": F(0)}


def _whole(doc: dict, d: F) -> F:
    """Lo que dura un archivo, en imágenes enteras del proyecto y sin pasarse de su final."""
    r = M.fps_of(doc)
    return max(F(1), F(d * r // 1)) / r


def add_clip(doc: dict, media: str, index: int | None = None, dur=None, pos=F(0)) -> dict:
    """Un vídeo o una foto en la pista principal, en el sitio `index` (al final si None)."""
    m = doc["media"][media]
    if m["kind"] == "audio":
        raise VideoError("Es un sonido: va en la pista de música.")
    main = M.main_track(doc)
    if not main["clips"] and m["kind"] == "video" and not any(t["clips"] for t in doc["tracks"]):
        doc["fps"] = M.fps_near(float(m.get("fps") or 0))        # el primer vídeo pone las imágenes por segundo
    if m["kind"] == "photo":
        d = M.snap(doc, dur or M.PHOTO_DUR)
    else:
        left = m["duration"] - T(pos)
        if left <= 0:
            raise VideoError("Ese vídeo no llega hasta ahí.")
        d = min(M.snap(doc, dur), _whole(doc, left)) if dur else _whole(doc, left)
    c = dict(_base(doc, media, max(d, M.frame_dur(doc)), pos=pos), color=M.clean_color({}), frame={})
    with _stuck(doc):
        main["clips"].insert(len(main["clips"]) if index is None else max(0, index), c)
    return c


def _place_free(doc: dict, kind: str, c: dict, prefer: dict | None = None) -> None:
    """Pone el trozo en una pista de ese tipo donde no pise a otro; si no hay, en una nueva. La voz, la música y los sonidos no se mezclan en una
    misma pista: así cada una tiene su volumen."""
    opts = ([prefer] if prefer else []) + [t for t in M.tracks(doc, kind) if t is not prefer and all(o.get("role") == c.get("role") for o in t["clips"] if o is not c)]
    for t in opts:
        if all(c is o or M.end(c) <= o["start"] or M.end(o) <= c["start"] for o in t["clips"]):
            break
    else:
        t = M.new_track(kind)
        last = max(i for i, x in enumerate(doc["tracks"]) if x["kind"] == kind)
        doc["tracks"].insert(last + 1, t)
    if not any(c is o for o in t["clips"]):
        t["clips"].append(c)
    M.relayout(doc)


def add_title(doc: dict, text: str, start, dur=M.TITLE_DUR, style: dict | None = None) -> dict:
    c = {"id": M.new_id(), "text": str(text), "start": M.snap(doc, start), "dur": max(M.snap(doc, dur), M.frame_dur(doc)),
         "style": M.clean_style(style), "fade_in": M.snap(doc, F(1, 4)), "fade_out": M.snap(doc, F(1, 4))}
    _place_free(doc, "title", c)
    return c


def add_motion(doc: dict, rec: dict, start) -> dict:
    """Una animación de MOTION (`over.keep`) encima del vídeo, entera, desde `start`."""
    mid = add_media(doc, rec)
    m = doc["media"][mid]
    c = {"id": M.new_id(), "media": mid, "in": F(0), "start": M.snap(doc, start), "dur": _whole(doc, m["duration"]), "fade_in": F(0), "fade_out": F(0),
         "place": M.clean_place({})}
    _place_free(doc, "title", c)
    return c


def update_motion(doc: dict, rec: dict) -> int:
    """La misma animación como está ahora, en todos los sitios donde se puso. La que se enseñaba entera sigue entera. Cuántas cambian."""
    new, n = add_media(doc, rec), 0
    d = doc["media"][new]["duration"]
    for t in M.tracks(doc, "title"):
        for c in list(t["clips"]):
            old = doc["media"].get(c.get("media"))
            if old is None or old["id"] == new or os.path.normcase(old.get("orig") or "") != os.path.normcase(rec["orig"]):
                continue
            whole = not c["in"] and c["dur"] >= _whole(doc, old["duration"])
            if c["in"] >= d:
                c["in"] = F(0)
            c["media"], c["dur"] = new, _whole(doc, d) if whole else min(c["dur"], _whole(doc, d - c["in"]))
            for k in ("fade_in", "fade_out"):
                c[k] = min(c[k], c["dur"])
            _apart(doc, t, c)
            n += 1
    used = M.used_media(doc)
    for mid in [i for i, m in doc["media"].items() if m["kind"] == "motion" and i not in used]:      # su archivo se queda: deshacer lo necesita
        doc["media"].pop(mid)
    return n


def update_song(doc: dict, rec: dict) -> int:
    """La misma canción de MUSIC (`songs.keep`) como está ahora, en todos los sitios donde se puso. Si ahora dura menos, el trozo se recorta; nunca se
    alarga. Cuántos cambian."""
    new, n = add_media(doc, rec), 0
    d, key = doc["media"][new]["duration"], os.path.normcase(rec["orig"])
    mine = {i for i, m in doc["media"].items() if m.get("song") and i != new and os.path.normcase(m.get("orig") or "") == key}
    for t in M.tracks(doc, "audio"):
        for c in t["clips"]:
            if c["media"] not in mine:
                continue
            if d - c["in"] < M.frame_dur(doc):              # empezaba más allá de donde ahora acaba
                c["in"] = F(0)
            c["media"], c["dur"] = new, min(c["dur"], _whole(doc, d - c["in"]))
            for k in ("fade_in", "fade_out"):
                c[k] = min(c[k], c["dur"])
            n += 1
    for mid in mine - set(M.used_media(doc)):               # su archivo se queda: deshacer lo necesita
        doc["media"].pop(mid)
    return n


def shot_clips(doc: dict, orig: str, shot: str) -> list[dict]:
    """Los trozos que son ese plano de CINEMATICS."""
    key = os.path.normcase(os.path.abspath(orig))
    mids = {i for i, m in doc["media"].items() if m.get("shot") == shot and os.path.normcase(os.path.abspath(m.get("orig") or "")) == key}
    return [c for t in doc["tracks"] for c in t["clips"] if c.get("media") in mids]


def update_shot(doc: dict, rec: dict) -> int:
    """El mismo plano como está ahora, en todos los sitios donde se puso. El que se enseñaba entero sigue entero. Cuántos cambian."""
    clips = shot_clips(doc, rec["orig"], rec["shot"])
    if not clips:
        return 0
    new = add_media(doc, rec)
    d, n = doc["media"][new]["duration"], 0
    with _stuck(doc):
        for c in clips:
            old = doc["media"][c["media"]]
            if old["id"] == new:
                continue
            whole = not c["in"] and c["dur"] >= _whole(doc, old["duration"])
            if c["in"] >= d:
                c["in"] = F(0)
            c["media"], c["dur"] = new, _whole(doc, d) if whole else min(c["dur"], _whole(doc, d - c["in"]))
            for k in ("fade_in", "fade_out"):
                c[k] = min(c[k], c["dur"])
            n += 1
    return n


def set_place(doc: dict, cid: str, **values) -> None:
    c = M.find(doc, cid)[2]
    if "place" not in c:
        raise VideoError("Eso no es una animación.")
    c["place"] = M.clean_place(dict(c["place"], **values))


def add_sound(doc: dict, media: str, start=F(0), role: str = "music", dur=None) -> dict:
    """Música, voz o ambiente. La música se corta donde acaba el vídeo, con una bajada suave."""
    m = doc["media"][media]
    if m["duration"] <= 0:
        raise VideoError("Ese archivo no tiene sonido.")
    start, d = M.snap(doc, start), _whole(doc, m["duration"])
    if dur:
        d = min(d, M.snap(doc, dur))
    total = M.duration(doc)
    if role == "music" and M.main_track(doc)["clips"] and start < total:
        d = min(d, total - start)
    c = dict(_base(doc, media, d, start), role=role)
    if role == "music":
        c["fade_out"] = min(M.snap(doc, F(2)), M.snap(doc, d / 2))
    _place_free(doc, "audio", c)
    return c


# ------------------------------------------------------------------ cortar, partir, unir
def _limits(doc: dict, c: dict) -> F | None:
    """Hasta dónde llega el archivo del trozo; None si no tiene final (fotos y títulos)."""
    m = doc["media"].get(c.get("media"))
    return m["duration"] if m and m["kind"] != "photo" else None


def trim(doc: dict, cid: str, edge: str, delta) -> F:
    """Tira de un borde (`start` o `end`) lo que diga `delta` (positivo = hacia el final). Se para donde acaba el
    archivo y en una imagen de largo. Devuelve lo que se ha movido de verdad."""
    t, _i, c = M.find(doc, cid)
    one, d, top = M.frame_dur(doc), M.snap(doc, T(delta)), _limits(doc, c)
    if edge == "end":
        if top is not None:
            d = min(d, F((top - c["in"] - c["dur"]) * M.fps_of(doc) // 1) / M.fps_of(doc))
        d = max(d, one - c["dur"])
    else:
        d = min(d, c["dur"] - one)
        if top is not None:
            d = max(d, -(F(c["in"] * M.fps_of(doc) // 1) / M.fps_of(doc)))
        if not t.get("magnetic"):
            d = max(d, -c["start"])
    if not d:
        return d
    with _stuck(doc) if t["kind"] == "video" else _nothing():
        if edge == "end":
            c["dur"] += d
        else:
            c["dur"] -= d
            if top is not None:
                c["in"] += d
            if not t.get("magnetic"):
                c["start"] += d
        for k in ("fade_in", "fade_out"):
            c[k] = min(c[k], c["dur"])
    if t["kind"] != "video":
        _apart(doc, t, c)
    return d


@contextmanager
def _nothing():
    yield


def _apart(doc: dict, t: dict, c: dict) -> None:
    """Un título o un sonido que ha crecido o se ha movido y pisa a otro, a otra pista."""
    if any(o is not c and c["start"] < M.end(o) and o["start"] < M.end(c) for o in t["clips"]):
        t["clips"] = [o for o in t["clips"] if o is not c]
        _place_free(doc, t["kind"], c)
    M.relayout(doc)


def set_duration(doc: dict, ids: list[str], dur) -> int:
    """La misma duración para esas fotos, títulos o trozos (los vídeos, hasta donde lleguen). Cuántos cambian."""
    n = 0
    for cid in ids:
        c = M.find(doc, cid)[2]
        n += bool(trim(doc, cid, "end", M.snap(doc, dur) - c["dur"]))
    return n


def split(doc: dict, cid: str, t) -> tuple[dict, dict]:
    """Parte el trozo en el instante `t` de la línea de tiempo. No se mueve nada: se ve y se oye igual."""
    tr, i, c = M.find(doc, cid)
    t = M.snap(doc, t)
    at = t - c["start"]
    if not 0 < at < c["dur"]:
        raise VideoError("Pon el cursor dentro del trozo que quieres partir.")
    if tr.get("magnetic"):
        d = M.transitions(tr)
        if at < d[i] or (i + 1 < len(d) and c["dur"] - at < d[i + 1]):
            raise VideoError("Ahí hay un paso entre dos trozos: parte un poco antes o un poco después.")
    b = M.clone(c)
    b.update(id=M.new_id(), start=t, dur=c["dur"] - at, fade_in=F(0))
    if _limits(doc, c) is not None:
        b["in"] = c["in"] + at
    b.pop("trans", None)
    b["fade_out"] = min(b["fade_out"], b["dur"])
    c.update(dur=at, fade_out=F(0))
    c["fade_in"] = min(c["fade_in"], at)
    tr["clips"].insert(i + 1, b)
    M.relayout(doc)
    return c, b


_SAME = ("id", "start", "dur", "in", "fade_in", "fade_out", "trans")


def can_join(doc: dict, a: str, b: str) -> bool:
    ta, i, ca = M.find(doc, a)
    tb, j, cb = M.find(doc, b)
    if ta is not tb or j != i + 1 or cb.get("trans") or M.end(ca) != cb["start"]:
        return False
    if any(ca.get(k) != cb.get(k) for k in (ca.keys() | cb.keys()) - set(_SAME)):
        return False                           # otro archivo, otro color, otro volumen: al unirlos se perdería
    return _limits(doc, ca) is None or cb["in"] == ca["in"] + ca["dur"]


def join(doc: dict, a: str, b: str) -> dict:
    """Vuelve a unir dos trozos seguidos que salieron del mismo, si nada de uno se perdería en el otro."""
    if not can_join(doc, a, b):
        raise VideoError("Solo se pueden unir dos trozos seguidos del mismo archivo, sin nada quitado en medio y con los mismos ajustes.")
    t, i, c = M.find(doc, a)
    o = t["clips"].pop(i + 1)
    c["dur"] += o["dur"]
    c["fade_out"] = o["fade_out"]
    M.relayout(doc)
    return c


def remove(doc: dict, ids: list[str]) -> None:
    """Los quita del montaje (el archivo no se toca). En la principal, lo de detrás se junta."""
    want = set(ids)
    with _stuck(doc):
        for t in doc["tracks"]:
            t["clips"][:] = [c for c in t["clips"] if c["id"] not in want]
    first = {k: M.tracks(doc, k)[0]["id"] for k in M.KINDS}
    doc["tracks"][:] = [t for t in doc["tracks"] if t["clips"] or t["id"] in first.values()]


# ------------------------------------------------------------------ mover y ordenar
def move(doc: dict, cid: str, index: int) -> None:
    """Un trozo de la principal, al sitio `index` (contado sin él)."""
    t, i, c = M.find(doc, cid)
    if not t.get("magnetic"):
        raise VideoError("Este trozo se mueve por tiempo.")
    with _stuck(doc):
        t["clips"].pop(i)
        t["clips"].insert(max(0, min(index, len(t["clips"]))), c)


def move_to(doc: dict, cid: str, start) -> None:
    """Un título o un sonido, a otro instante. Si ahí pisa a otro, pasa a otra pista."""
    t, _i, c = M.find(doc, cid)
    if t.get("magnetic"):
        raise VideoError("Los trozos de la pista principal van seguidos: cámbialos de sitio entre ellos.")
    c["start"] = max(F(0), M.snap(doc, start))
    _apart(doc, t, c)


def index_at(doc: dict, t, skip: str = "") -> int:
    """El sitio de la principal donde caería un trozo soltado en `t`."""
    clips = [c for c in M.main_track(doc)["clips"] if c["id"] != skip]
    return sum(c["start"] + c["dur"] / 2 < T(t) for c in clips)


def sort(doc: dict, by: str = "date") -> None:
    """Ordena la principal por la fecha de la toma (`date`) o por el nombre del archivo (`name`). Lo que no tiene fecha
    va al final, como estaba."""
    main = M.main_track(doc)

    def key(c):
        m = doc["media"][c["media"]]
        if by == "name":
            import re
            return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", m["name"].lower()) if x], c["in"]
        return (m.get("taken") is None, m.get("taken") or 0, m["path"] if m.get("taken") is not None else ""), \
            c["in"] if m.get("taken") is not None else F(0)
    with _stuck(doc):
        main["clips"].sort(key=key)


# ------------------------------------------------------------------ ajustes
def set_transition(doc: dict, cid: str, kind: str = "dissolve", dur=M.TRANS_DUR) -> F:
    """El paso desde el trozo anterior (`""` lo quita). Devuelve lo que dura de verdad."""
    t, i, c = M.find(doc, cid)
    if not t.get("magnetic") or i == 0:
        raise VideoError("Un paso va entre dos trozos: elige el segundo.")
    with _stuck(doc):
        c.pop("trans", None)
        if kind:
            if kind not in M.TRANS:
                raise VideoError("Ese paso no existe.")
            c["trans"] = {"kind": kind, "dur": max(M.snap(doc, dur), M.frame_dur(doc))}
    return M.transitions(t)[i]


def set_volume(doc: dict, cid: str, v: float) -> None:
    c = M.find(doc, cid)[2]
    if "volume" not in c:
        raise VideoError("Un título no suena.")
    c["volume"] = min(M.MAX_VOLUME, max(0.0, float(v)))


def _sounding(doc: dict, cid: str) -> dict:
    c = M.find(doc, cid)[2]
    m = doc["media"].get(c.get("media"))
    if m is None or m["kind"] in M.SILENT:
        raise VideoError("Eso no tiene sonido.")
    return c


def set_role(doc: dict, cid: str, role: str) -> None:
    """Qué es: voz, música o un sonido. Va a una pista de los suyos."""
    t, _i, c = M.find(doc, cid)
    if t["kind"] != "audio" or role not in M.ROLES:
        raise VideoError("Eso es el sonido de un vídeo.")
    if c["role"] != role:
        c["role"] = role
        c.pop("voice", None)
        if len(t["clips"]) > 1:
            t["clips"] = [o for o in t["clips"] if o is not c]
            _place_free(doc, "audio", c)


# el volumen dibujado: puntos en segundos **del archivo**, así partir, acortar o mover no los descoloca
def set_point(doc: dict, cid: str, t, v: float, old=None) -> None:
    """Un punto en el segundo `t` del archivo; con `old`, el que estaba ahí pasa a ser este, sin saltar a los de al lado."""
    c = _sounding(doc, cid)
    pts = [p for p in c.get("points") or []]
    t = max(F(0), T(t))
    if old is not None:
        i = next((n for n, p in enumerate(pts) if p[0] == T(old)), None)
        if i is None:
            raise VideoError("Ese punto ya no está.")
        gap = F(1, 100)
        t = max(t, pts[i - 1][0] + gap) if i else t
        t = min(t, pts[i + 1][0] - gap) if i + 1 < len(pts) else t
        pts.pop(i)
    c["points"] = M.clean_points([p for p in pts if p[0] != t] + [[t, v]])


def drop_point(doc: dict, cid: str, t) -> None:
    c = _sounding(doc, cid)
    c["points"] = [p for p in c.get("points") or [] if p[0] != T(t)]
    if not c["points"]:
        c.pop("points")


def clear_points(doc: dict, cid: str) -> None:
    _sounding(doc, cid).pop("points", None)


def set_clean(doc: dict, ids: list[str], **values) -> None:
    """La limpieza de esos trozos (`sound_core.clean`). Solo es un ajuste: el archivo no se toca, y a cero vuelve a sonar como estaba."""
    from sound_core.clean import tidy
    for cid in ids:
        c = _sounding(doc, cid)
        how = tidy(dict(c.get("clean") or {}, **values))
        if how:
            c["clean"] = how
        else:
            c.pop("clean", None)


def set_even(doc: dict, gains: dict) -> None:
    """`{trozo: cuánto}`: lo que sube o baja cada uno para sonar como los demás. 1 = como estaba."""
    for cid, g in gains.items():
        c = _sounding(doc, cid)
        if abs(g - 1) < .005:
            c.pop("even", None)
        else:
            c["even"] = min(20.0, max(.05, float(g)))


def set_final(doc: dict, target: str) -> None:
    """El nivel del vídeo que se saca; «» = tal como está."""
    if target:
        if target not in M.TARGETS:
            raise VideoError("Ese nivel no existe.")
        doc["final"] = {"target": target}
    else:
        doc.pop("final", None)


# ------------------------------------------------------------------ pistas
def track(doc: dict, tid: str) -> dict:
    t = next((t for t in doc["tracks"] if t["id"] == tid), None)
    if t is None:
        raise VideoError("Esa pista ya no está en el vídeo.")
    return t


def set_track(doc: dict, tid: str, volume=None, pan=None, mute=None, solo=None, name=None) -> None:
    t = track(doc, tid)
    if t["kind"] == "title":
        raise VideoError("Los títulos no suenan.")
    if volume is not None:
        t["volume"] = min(M.MAX_VOLUME, max(0.0, float(volume)))
    if pan is not None:
        t["pan"] = min(1.0, max(-1.0, float(pan)))
    if mute is not None:
        t["mute"] = bool(mute)
    if solo is not None:
        t["solo"] = bool(solo)
    if name is not None:
        t["name"] = str(name).strip()
    for k in ("pan", "solo", "name"):
        if k in t and not t[k]:
            t.pop(k)


def track_names(doc: dict) -> dict:
    """El nombre de cada pista que suena: el que se le ha puesto, o lo que lleva."""
    out, seen = {}, {}
    for t in doc["tracks"]:
        if t["kind"] == "title":
            continue
        role = t["clips"][0].get("role") if t["clips"] else ""
        n = t.get("name") or ("Vídeo" if t["kind"] == "video" else {"voice": "Voz", "music": "Música", "ambient": "Sonidos"}.get(role, "Sonido"))
        seen[n] = seen.get(n, 0) + 1
        out[t["id"]] = n if seen[n] == 1 else f"{n} {seen[n]}"
    return out


def to_track(doc: dict, cid: str, tid: str) -> None:
    """Un sonido, a otra pista de sonido. Si ahí pisa a otro, se queda donde estaba."""
    t, _i, c = M.find(doc, cid)
    to = track(doc, tid)
    if t["kind"] != "audio" or to["kind"] != "audio":
        raise VideoError("Un sonido solo va en una pista de sonido.")
    if to is t:
        return
    if any(c["start"] < M.end(o) and o["start"] < M.end(c) for o in to["clips"]):
        raise VideoError("En esa pista ya hay otro sonido ahí.")
    t["clips"] = [o for o in t["clips"] if o is not c]
    to["clips"].append(c)
    M.relayout(doc)


# ------------------------------------------------------------------ voz grabada
def add_take(doc: dict, media: str, t0, lead=F(0), clip: str = "") -> dict:
    """Una grabación nueva. `t0` = dónde estaba el vídeo al empezar y `lead` = el segundo de la grabación en que se oía ese momento (lo que tarda en
    arrancar el sonido). Con `clip`, es otra toma de esa voz: entra elegida y las demás se guardan."""
    m = doc["media"][media]
    if clip:
        c = _sounding(doc, clip)
        c.setdefault("takes", [{"media": c["media"], "lead": F(0)}])
        now = next(x for x in c["takes"] if x["media"] == c["media"])
        # el instante de esta toma, contado como el de la que hay puesta
        c["takes"].append({"media": media, "lead": now["lead"] + T(lead) - (c["in"] + T(t0) - c["start"])})
        use_take(doc, clip, media)
        return c
    start = M.snap(doc, t0)
    pos = T(lead) + start - T(t0)
    if pos < 0:
        k = M.snap(doc, -pos + M.frame_dur(doc) / 2)
        start, pos = start + k, pos + k
    d = _whole(doc, m["duration"] - pos)
    if m["duration"] - pos < M.frame_dur(doc):
        raise VideoError("La grabación es demasiado corta.")
    c = dict(_base(doc, media, d, start, pos), role="voice", takes=[{"media": media, "lead": F(0)}])
    _place_free(doc, "audio", c)
    return c


def use_take(doc: dict, cid: str, media: str) -> None:
    """Se queda con esa toma, en el mismo sitio. Si el trozo no se había acortado, dura lo que dure la toma."""
    tr, _i, c = M.find(doc, cid)
    by = {x["media"]: x for x in c.get("takes") or []}
    if media not in by or c["media"] not in by:
        raise VideoError("Esa toma ya no está.")
    if media == c["media"]:
        return
    fr, old, new = M.frame_dur(doc), doc["media"][c["media"]], doc["media"][media]
    whole = old["duration"] - c["in"] - c["dur"] < 2 * fr
    pos = c["in"] - by[c["media"]]["lead"] + by[media]["lead"]
    if pos < 0:                                    # esta empezó más tarde
        k = M.snap(doc, -pos + fr / 2)
        c["start"], c["dur"], pos = c["start"] + k, c["dur"] - k, pos + k
    left = new["duration"] - pos
    if left < fr or not whole and c["dur"] < fr:
        raise VideoError("Esa toma no llega hasta aquí.")
    c.update(media=media, dur=_whole(doc, left) if whole else min(c["dur"], _whole(doc, left)))
    c["in"] = pos
    for k in ("fade_in", "fade_out"):
        c[k] = min(c[k], c["dur"])
    c.pop("points", None)                           # eran de la otra
    c.pop("even", None)
    _apart(doc, tr, c)


def drop_take(doc: dict, cid: str, media: str) -> None:
    """Fuera de la lista; el archivo sigue en la carpeta del proyecto."""
    c = M.find(doc, cid)[2]
    if media == c["media"]:
        raise VideoError("Es la toma que está puesta: elige antes otra.")
    c["takes"] = [x for x in c.get("takes") or [] if x["media"] != media]


def set_voice(doc: dict, cid: str, on: bool) -> None:
    """«Aquí se habla»: la música baja mientras dura el trozo."""
    c = M.find(doc, cid)[2]
    m = doc["media"].get(c.get("media"))
    if m is None or m["kind"] in M.SILENT:
        raise VideoError("Eso no tiene sonido.")
    if on:
        c["voice"] = True
    else:
        c.pop("voice", None)


def set_fades(doc: dict, cid: str, fade_in=None, fade_out=None) -> None:
    """Entrada y salida suaves. En un vídeo o una foto, de la imagen (desde negro) y del sonido a la vez."""
    c = M.find(doc, cid)[2]
    for k, v in (("fade_in", fade_in), ("fade_out", fade_out)):
        if v is not None:
            c[k] = min(max(F(0), M.snap(doc, v)), c["dur"])


def set_color(doc: dict, ids: list[str], **values) -> None:
    for cid in ids:
        t, _i, c = M.find(doc, cid)
        if t["kind"] != "video":
            raise VideoError("El color es de los vídeos y las fotos.")
        c["color"] = M.clean_color(dict(c.get("color") or {}, **values))


def set_text(doc: dict, cid: str, text: str | None = None, **style) -> None:
    c = M.find(doc, cid)[2]
    if "text" not in c:
        raise VideoError("Eso no es un título.")
    if text is not None:
        c["text"] = str(text)
    c["style"] = M.clean_style(dict(c["style"], **style))


def set_format(doc: dict, fmt: str) -> None:
    if fmt not in M.FORMATS:
        raise VideoError("Ese formato no existe.")
    doc["format"] = fmt


def set_frame(doc: dict, cid: str, **values) -> None:
    """El encuadre del trozo en el formato que se ve; cada formato recuerda el suyo."""
    t, _i, c = M.find(doc, cid)
    if t["kind"] != "video":
        raise VideoError("El encuadre es de los vídeos y las fotos.")
    c["frame"][doc["format"]] = M.clean_frame(dict(c["frame"].get(doc["format"]) or {}, **values))


def relink(doc: dict, mid: str, rec: dict) -> None:
    """El mismo archivo, que ahora está en otro sitio. Tiene que ser del mismo tipo y llegar hasta donde se usa."""
    m = doc["media"][mid]
    if rec["kind"] != m["kind"]:
        raise VideoError("No es el mismo tipo de archivo.")
    if m["kind"] != "photo":
        need = max((c["in"] + c["dur"] for t in doc["tracks"] for c in t["clips"] if c.get("media") == mid), default=F(0))
        if T(rec["duration"]) < need - M.frame_dur(doc):
            raise VideoError("Ese archivo es más corto que lo que usa el vídeo.")
    m.update({k: v for k, v in rec.items() if k != "id"})


# ------------------------------------------------------------------ con deshacer
class Editor:
    """El proyecto abierto y su historial (el común de Flow y Fashion). Todo cambio pasa por `do`."""

    model = M          # Motion pone el suyo

    def __init__(self, doc: dict):
        self.doc = self.model.normalize(self.model.to_json(doc))
        self.history = FH.History(self.model.to_json(self.doc))
        self.on_change = []
        self._base = None

    def do(self, label: str, fn, *args, key: str | None = None, **kw):
        """`fn(doc, …)` sobre una copia: si falla, el proyecto queda como estaba. `key` funde los pasos de un arrastre."""
        new = self.model.clone(self.doc)
        out = fn(new, *args, **kw)
        self.doc = new
        if self.history.commit(self.model.to_json(new), label, key):
            self._tell()
        return out

    def _back(self, d: dict | None) -> bool:
        if d is None:
            return False
        self.doc = self.model.normalize(d)
        self._tell()
        return True

    def undo(self) -> bool:
        return self._back(self.history.undo())

    def redo(self) -> bool:
        return self._back(self.history.redo())

    def _tell(self) -> None:
        for fn in list(self.on_change):
            fn()

    # ------------------------------------------------------------- mientras se arrastra
    def preview(self, fn, *args, **kw):
        """`fn` sobre lo que había al empezar a arrastrar: se ve al momento y aún no es un paso. Luego `settle` o `drop`."""
        if self._base is None:
            self._base = self.doc
        new = self.model.clone(self._base)
        out = fn(new, *args, **kw)
        self.doc = new
        self._tell()
        return out

    def settle(self, label: str) -> bool:
        """Al soltar: lo que se ve pasa a ser un paso."""
        if self._base is None:
            return False
        self._base = None
        ok = self.history.commit(self.model.to_json(self.doc), label)
        self._tell()
        return ok

    def drop(self) -> None:
        """Se deja como estaba al empezar."""
        if self._base is not None:
            self.doc, self._base = self._base, None
            self._tell()
