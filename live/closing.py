"""Cerrar el evento: la sesión entera pasa por Events como si se abriera ahora la carpeta (sin Qt).

    p = plan(sesion, ajustes)        # calcula y dice qué cambiaría; no toca ninguna decisión
    accept(p, reject={"DSC1.ARW"})   # lo aplica; lo rechazado se queda como estaba en el directo, como decisión a mano

`plan` hace lo mismo y en el mismo orden que «Analizar» de Events (`app.Worker.analyze`; una prueba lo compara): recortes con
el tipo de sesión, una sola curva y color, brillo igualado con las fotos de antes y de después, y descartes comparando toda la
sesión. Aprovecha el análisis ya hecho. Lo decidido a mano nunca cambia ni sale en la lista.

Se puede cerrar más de una vez: si llegan fotos después, el siguiente `plan` solo cuenta lo que cambia desde el cierre
anterior. La entrega la hace después la exportación de siempre con `p.photos` y `p.st`; la carpeta «Directo» no se toca.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import os
import time

from . import session as L
from . import store as ST

EV_SEEN = 0.15              # cambios menores de esto no se notan
CROP_SEEN = 0.02
CURVE_SEEN = 2.0            # diferencia de la curva (L de Lab)
DISCARD, RESCUE, CROP, LIGHT = "discard", "rescue", "crop", "light"


@dataclasses.dataclass
class Plan:
    session: object
    photos: list                # como las dejaría Events al abrir la carpeta entera
    st: object                  # ajustes con el estilo ya calibrado, para exportar
    changes: list               # [{key, name, what: [...], reason, before, after}]
    detected: str = ""          # tipo de evento, si el estilo era «Automático»
    look_changed: bool = False  # la curva o el color de la sesión cambian a la vista
    unreadable: list = dataclasses.field(default_factory=list)
    unfinished: int = 0         # fotos que aún están llegando o esperan en la cola
    redo: list = dataclasses.field(default_factory=list)    # ya exportadas que hay que volver a exportar

    def text(self) -> str:
        n = {w: sum(w in c["what"] for c in self.changes) for w in (DISCARD, RESCUE, CROP, LIGHT)}
        t = [f"{n[DISCARD]} se descartarían" if n[DISCARD] else "", f"{n[RESCUE]} se recuperarían" if n[RESCUE] else "",
             f"{n[CROP]} cambian de recorte" if n[CROP] else "", f"{n[LIGHT]} cambian de brillo" if n[LIGHT] else "",
             "cambia el color de la sesión" if self.look_changed else "",
             f"{len(self.redo)} ya exportadas se volverían a exportar" if self.redo else "",
             f"{len(self.unreadable)} no se pueden leer" if self.unreadable else "",
             f"{self.unfinished} aún están llegando" if self.unfinished else ""]
        return ", ".join(x for x in t if x) or "No cambia nada"


def events_pass(photos: list, st, work_dir: str, progress=None, cancelled=lambda: False, lock=None) -> str:
    """Lo que hace «Analizar» de Events. Deja las fotos y `st.style` listos para exportar; devuelve el tipo detectado."""
    import engine as E
    import session_setup as SSU
    import styles as S
    E.load_session(photos, st, work_dir)
    todo = sum(not p.thumb for p in photos)
    E.analyze_many(photos, st, st.workers, (lambda i: progress(i + 1, len(photos))) if progress and todo else None,
                   cancelled)
    if cancelled():
        return ""
    faces = E.face_pass_many(photos, st.workers, None, cancelled)
    if todo or faces:
        with lock or L.threading.Lock():
            E.save_session(photos, st, work_dir)
    detected = ""
    if st.style_name in ("", S.AUTO):
        detected = S.detect_scene(photos)[0]
        st.style, st.style_name = dict(S.PRESETS[detected]), detected
    E.smart_crops(photos, st.style_name if st.style_name in S.PRESETS else S.detect_scene(photos)[0])
    for p in photos:
        p.ev = p.ev_auto
    st.style = dict(st.style, **E.calibrate_session(photos, st))
    E.cull(photos, st)
    E.load_review(photos, work_dir)
    SSU.apply_rules(photos, st.smart_crop, st.auto_enhance)
    return detected


def _state(ph) -> dict:
    return {"keep": ph.keep, "best": ph.best, "crop": [round(float(v), 4) for v in ph.crops.get(ph.best, (0, 0, 1, 1))],
            "ev": round(ph.ev, 3)}


def _look(style: dict) -> dict:
    return {k: style.get(k) for k in ("lut", "chroma", "tint", "warmth", "contrast", "saturation", "black", "cube", "bw",
                                      "ev_bias")}


def _looks_differ(a: dict, b: dict) -> bool:
    la, lb = a.get("lut") or [], b.get("lut") or []
    if len(la) != len(lb) or any(abs(x - y) > CURVE_SEEN for x, y in zip(la, lb)):
        return True
    for k, seen in (("chroma", 0.05), ("tint", 1.0), ("warmth", 1.0), ("contrast", 0.05), ("saturation", 0.05),
                    ("black", 0.02), ("ev_bias", 0.1)):
        if abs(float(a.get(k) or 0) - float(b.get(k) or 0)) > seen:
            return True
    return (a.get("cube") or "", bool(a.get("bw"))) != (b.get("cube") or "", bool(b.get("bw")))


def plan(session, st=None, progress=None, cancelled=lambda: False) -> Plan | None:
    """Qué cambiaría al cerrar. `st`: los ajustes de Events (por defecto, los del directo). None si se cancela."""
    import engine as E
    was_paused = session.paused
    session.pause()
    try:
        while session._busy and session._threads and not cancelled():
            time.sleep(0.05)
        if cancelled():
            return None
        return _plan(session, st, progress, cancelled, E)
    finally:
        if not was_paused:
            session.resume()


def _plan(session, st, progress, cancelled, E) -> Plan | None:
    st = dataclasses.replace(st or dataclasses.replace(session.st, style=dict(session._base),
                                                       style_name="" if session.auto else session.st.style_name),
                             cache_dir=session.st.cache_dir)
    st.style = dict(st.style)
    session._save_all()
    photos = E.list_photos(session.folder)
    detected = events_pass(photos, st, session.wd, progress, cancelled, session._save_lk)
    if cancelled():
        return None
    with session._lk:
        closed = session.store.section("closed")
        before = {k: _state(p) for k, p in session.photos.items()
                  if p.thumb and (session.rec.get(k) or {}).get("state") in (L.DONE, L.ASIDE)}
        look = session.store.get("meta", "closed_look") or _look(session.st.style)
        s = session.status()
    before.update({k: v for k, v in closed.items() if k in before})
    p = Plan(session, photos, st, [], detected, _looks_differ(look, _look(st.style)),
             unfinished=s["arriving"] + s[L.QUEUED] + s[L.WORKING])
    exported = E.exported_names(session.out)
    for ph in photos:
        key = os.path.basename(ph.path)
        if ph.error:
            p.unreadable.append(key)
            continue
        old, new = before.get(key), _state(ph)
        if old is None:
            continue                                    # no salió en el directo: no hay nada que cambie
        what = []
        if not ph.reviewed and old["keep"] != new["keep"]:
            what.append(RESCUE if new["keep"] else DISCARD)
        by_hand = "best" in (session.rows.get(key) or {})
        if new["keep"] and not by_hand and max(abs(a - b) for a, b in zip(old["crop"], new["crop"])) > CROP_SEEN:
            what.append(CROP)
        if new["keep"] and abs(old["ev"] - new["ev"]) > EV_SEEN:
            what.append(LIGHT)
        if what:
            p.changes.append({"key": key, "name": ph.name, "what": what, "reason": ph.reason, "before": old, "after": new})
        if key in exported and new["keep"] and (p.look_changed or CROP in what or LIGHT in what):
            p.redo.append(key)
    return p


def accept(p: Plan, reject=()) -> None:
    """Aplica el cierre. `reject`: fotos (archivos) cuyo descarte, rescate o recorte no se quiere: se quedan como en el
    directo y constan como decididas a mano. El brillo y el color son de toda la sesión: no se rechazan foto a foto."""
    import engine as E
    s, by_key = p.session, {c["key"]: c for c in p.changes}
    final = {os.path.basename(ph.path): ph for ph in p.photos}
    for key in reject:
        c = by_key[key]
        kw = {}
        if DISCARD in c["what"] or RESCUE in c["what"]:
            kw["keep"] = c["before"]["keep"]
        if (CROP in c["what"] or kw.get("keep")) and c["before"]["best"] in final[key].crops:
            kw["best"] = c["before"]["best"]
        if kw:
            s.decide(key, **kw)
            E.apply_review_row(final[key], s.rows[key])
    with s._lk:
        if p.redo:
            forget_exported(s.out, set(p.redo))
        for key, ph in final.items():
            if not ph.error:
                s.store.put("closed", key, _state(ph))
        s.store.put("meta", "closed_look", _look(p.st.style))
        s.store.put("meta", "closed_at", dt.datetime.now().isoformat(timespec="seconds"))
        s.store.flush()


def late(session) -> list[str]:
    """Fotos que han llegado después del último cierre ([] si no se ha cerrado)."""
    if not session.store.get("meta", "closed_at"):
        return []
    closed = session.store.section("closed")
    with session._lk:
        return [k for k, ph in session.photos.items() if k not in closed and not ph.error]


def forget_exported(out_dir: str, keys: set) -> None:
    """Quita unas fotos de la lista de exportadas para que la próxima exportación las rehaga (sustituye a la anterior)."""
    import engine as E
    path = E._done_file(out_dir)
    try:
        with open(path, encoding="utf-8") as f:
            left = [x for x in f.read().splitlines() if x.strip() and x.strip() not in keys]
    except OSError:
        return
    ST.write_atomic(path, "".join(x + "\n" for x in left).encode("utf-8"))
