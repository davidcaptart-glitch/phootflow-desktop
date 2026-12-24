"""Cerrar el evento: la sesión entera pasa por Events como si se abriera ahora la carpeta (sin Qt).

    p = plan(sesion, ajustes)                       # calcula y dice qué cambiaría; no toca ninguna decisión
    accept(p, aspect=LIVE, per={"DSC1.ARW": SESSION})   # lo aplica

`plan` hace lo mismo y en el mismo orden que «Analizar» de Events (`app.Worker.analyze`; una prueba lo compara): recortes con
el tipo de sesión, una sola curva y color, brillo igualado con las fotos de antes y de después. Aprovecha el análisis ya hecho.

- **Descartes:** solo se proponen. Lo que Events descartaría (movidas, ojos cerrados, repetidas) se entrega salvo que alguien lo
  descarte; queda escrito en `live["keep"]` para que Events tampoco lo quite al abrir la carpeta. Se siguen sin entregar las
  quemadas y las negras que el directo ya apartó, las ilegibles y las dañadas.
- **Aspecto:** las que cambiarían se entregan «igualadas con toda la sesión» (`SESSION`) o «como se vieron en directo»
  (`LIVE`: mismo brillo, curva, color y recorte), todas o foto a foto. Si alguien le cambió a mano la luz, el color o el
  recorte, va siempre como se vio (`locked`). Aceptarla no es un ajuste: se entrega, y se puede igualar.
- **Tamaño:** nada de esto usa el JPG del directo: la entrega la revela a tamaño completo la exportación de siempre, con
  `p.photos` y `p.st`. La carpeta «Directo» no se toca.

Se puede cerrar más de una vez: el siguiente `plan` solo cuenta lo que cambia desde el cierre anterior.
"""
from __future__ import annotations

import copy
import dataclasses
import datetime as dt
import hashlib
import json
import os
import threading
import time

from . import develop as D
from . import session as L
from . import store as ST
from . import watch as W

EV_SEEN = 0.15              # cambios menores de esto no se notan
CROP_SEEN = 0.02
CURVE_SEEN = 2.0            # diferencia de la curva (L de Lab)
RESCUE, CROP, LIGHT, LOOK = "rescue", "crop", "light", "look"
SESSION, LIVE = "session", "live"
WATCH_MINUTES = 30


@dataclasses.dataclass
class Plan:
    session: object
    photos: list                # las de la sesión, como se entregarían (con `keep`)
    st: object                  # ajustes con el estilo ya calibrado, para exportar
    detected: str = ""          # tipo de evento, si el estilo era «Automático»
    changes: list = dataclasses.field(default_factory=list)     # [{key, name, what, before, after, aspect}]
    proposed: dict = dataclasses.field(default_factory=dict)    # archivo -> por qué se propone descartarla (y se entrega)
    locked: set = dataclasses.field(default_factory=set)        # ajustadas o retocadas a mano: su aspecto no se toca
    look_changed: bool = False  # la curva o el color de la sesión cambian a la vista
    unreadable: list = dataclasses.field(default_factory=list)
    damaged: list = dataclasses.field(default_factory=list)     # archivos rotos o que no llegaron enteros
    missing: list = dataclasses.field(default_factory=list)     # ya no están en la carpeta
    late: list = dataclasses.field(default_factory=list)        # tardías sin decidir: no entran
    unfinished: int = 0         # fotos que aún están llegando o esperan en la cola
    redo: list = dataclasses.field(default_factory=list)        # ya exportadas que hay que volver a exportar
    before: dict = dataclasses.field(default_factory=dict)      # archivo -> cómo se vio (o cómo quedó en el cierre anterior)
    after: dict = dataclasses.field(default_factory=dict)       # archivo -> igualada con toda la sesión
    styles: dict = dataclasses.field(default_factory=dict)      # huella -> estilo
    base: dict = dataclasses.field(default_factory=dict)        # archivo -> lo que propone Events, sin lo decidido
    reasons: dict = dataclasses.field(default_factory=dict)     # archivo -> por qué la descartaría Events
    rows: dict = dataclasses.field(default_factory=dict)        # archivo -> fila que se escribirá al aceptar

    def counts(self) -> dict:
        """Cifras del resumen. `unseen`: se entregan sin que nadie las haya mirado."""
        out = [p for p in self.photos if p.keep and not p.error]
        off = [p for p in self.photos if not p.keep and not p.error]
        return {"total": len(self.photos), "deliver": len(out), "unseen": sum(not p.reviewed for p in out),
                "proposed": len(self.proposed), "discarded": sum(p.reviewed for p in off),
                "aside": sum(not p.reviewed for p in off), "changes": len(self.changes), "locked": len(self.locked),
                "unreadable": len(self.unreadable), "damaged": len(self.damaged), "missing": len(self.missing),
                "late": len(self.late), "unfinished": self.unfinished, "redo": len(self.redo),
                "faces": self.session.faces.on}

    def text(self) -> str:
        """Para registros y pruebas; la ventana usa `counts()`."""
        c = self.counts()
        t = [f"Se entregan {c['deliver']}", f"{c['unseen']} sin mirar" if c["unseen"] else "",
             f"{c['proposed']} propuestas para descartar" if c["proposed"] else "",
             f"{c['changes']} cambian de aspecto" if c["changes"] else "",
             f"{c['redo']} ya exportadas se volverían a exportar" if c["redo"] else "",
             f"{c['unreadable']} no se pueden leer" if c["unreadable"] else "",
             f"{c['damaged']} archivos dañados" if c["damaged"] else "",
             f"{c['late']} llegaron después de cerrar" if c["late"] else "",
             f"{c['unfinished']} aún están llegando" if c["unfinished"] else ""]
        return ", ".join(x for x in t if x)


def events_pass(photos: list, st, work_dir: str, progress=None, cancelled=lambda: False, lock=None, on_base=None) -> str:
    """Lo que hace «Analizar» de Events, sin las caras de «Personas». Deja las fotos y `st.style` listos para exportar;
    devuelve el tipo detectado. `on_base()` se llama con lo que propone Events, antes de poner lo decidido."""
    import engine as E
    import session_setup as SSU
    import styles as S
    E.load_session(photos, st, work_dir)
    todo = sum(not p.thumb for p in photos)
    E.analyze_many(photos, st, st.workers, (lambda i: progress(i + 1, len(photos))) if progress and todo else None,
                   cancelled, people=False)
    if cancelled():
        return ""
    if todo:
        with lock or threading.Lock():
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
    if on_base:
        on_base()
    E.load_review(photos, work_dir)
    SSU.apply_rules(photos, st.smart_crop, st.auto_enhance)
    return detected


def _style_id(style: dict) -> str:
    return hashlib.sha1(json.dumps(style, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _state(ph, look: str) -> dict:
    return {"keep": ph.keep, "best": ph.best, "crop": [round(float(v), 6) for v in ph.crops.get(ph.best, (0, 0, 1, 1))],
            "ev": round(ph.ev, 4), "look": ph.live.get("look") if ph.live_style else look}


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


def _seen(a: dict, b: dict, styles: dict) -> list[str]:
    """Qué se nota entre dos aspectos de la misma foto."""
    what = []
    if max(abs(x - y) for x, y in zip(a["crop"], b["crop"])) > CROP_SEEN:
        what.append(CROP)
    if abs(a["ev"] - b["ev"]) > EV_SEEN:
        what.append(LIGHT)
    if a["look"] != b["look"] and _looks_differ(styles.get(a["look"]) or {}, styles.get(b["look"]) or {}):
        what.append(LOOK)
    return what


def adjusted(row: dict, suggested: str = "") -> bool:
    """¿Alguien le ha cambiado a mano la luz, el color o el recorte? Aceptarla, descartarla o marcarla favorita no lo es. El
    recorte de una fila de Events solo cuenta si está revisada y no es el sugerido: Events los guarda todos."""
    return bool(row.get("crop") or "best" in ((row.get("live") or {}).get("hand") or ())
                or (row.get("reviewed") and row.get("best") and suggested and row["best"] != suggested)
                or any(row.get(k) for k in ("look", "bw_style", "bokeh", "speed", "retouch"))
                or row.get("lut_strength") is not None)


def plan(session, st=None, progress=None, cancelled=lambda: False) -> Plan | None:
    """Qué cambiaría al cerrar. `st`: los ajustes de Events (por defecto, los del directo). None si se cancela."""
    was_paused = session.paused
    session.pause()
    try:
        while session._busy and session._threads and not cancelled():
            time.sleep(0.05)
        if cancelled():
            return None
        return _plan(session, st, progress, cancelled)
    finally:
        if not was_paused:
            session.resume()


def _plan(session, st, progress, cancelled) -> Plan | None:
    import engine as E
    st = dataclasses.replace(st or dataclasses.replace(session.st, style=dict(session._base),
                                                       style_name="" if session.auto else session.st.style_name),
                             cache_dir=session.st.cache_dir)
    st.style = dict(st.style)
    session._save_all()
    with session._lk:
        session._sync_rows()
        p = Plan(session, [], st)
        files = session.watch.files
        for k, ph in sorted(session.photos.items(), key=lambda kv: kv[0].lower()):
            f = files.get(k.lower())
            if ph.live.get("out"):
                if k in session.late():
                    p.late.append(k)
            elif f is None or f.gone or not os.path.exists(ph.path):
                p.missing.append(k)
            elif f.status == W.READY:
                p.photos.append(E.Photo(path=ph.path, extras=list(ph.extras), name=ph.name, same_name=ph.same_name))
        p.damaged = sorted(f.name for f in files.values() if f.status == W.BROKEN)
        s = session.status()
        p.unfinished = s["arriving"] + s[L.QUEUED] + s[L.WORKING]
        # cómo se han visto: lo del directo o, si ya se cerró una vez, cómo quedaron entonces
        look = _style_id(session.st.style)
        p.styles = dict(E.live_looks(session.wd), **{look: dict(session.st.style)})
        closed = session.store.section("closed")
        for k, ph in session.photos.items():
            if k in closed and closed[k].get("look") in p.styles:
                p.before[k] = closed[k]
            elif ph.thumb and ((session.rec.get(k) or {}).get("out") or session.rec[k].get("state") == L.ASIDE):
                p.before[k] = _state(ph, look)

    def base():
        eyes = [copy.copy(x) for x in p.photos]
        E.cull(eyes, dataclasses.replace(st, cull_eyes=True))
        for ph, e in zip(p.photos, eyes):
            key = os.path.basename(ph.path)
            p.base[key] = {"keep": ph.keep, "reason": ph.reason, "ev": ph.ev, "best": ph.best, "crops": dict(ph.crops)}
            old = p.before.get(key)
            why = ph.reason if not ph.keep else e.reason if not e.keep else ""
            # propuesta: lo que no es una quemada o negra que el directo ya hubiera apartado
            if why and (session._why_code(why) or (old and old["keep"])):
                p.reasons[key] = why

    p.detected = events_pass(p.photos, st, session.wd, progress, cancelled, session._save_lk, base)
    if cancelled():
        return None
    now = _style_id(st.style)
    p.styles[now] = dict(st.style)
    with session._lk:
        _settle(p, SESSION, {}, now)
    return p


def _put(ph, base: dict, row: dict, looks: dict, st) -> None:
    """Deja la foto como la abriría Events con esa fila."""
    import engine as E
    import session_setup as SSU
    ph.keep, ph.reason, ph.reviewed = base["keep"], base["reason"], False
    ph.ev, ph.best, ph.crops = base["ev"], base["best"], dict(base["crops"])
    E.apply_review_row(ph, row, looks)
    SSU.apply_rules([ph], st.smart_crop, st.auto_enhance)


def _as_seen(old: dict) -> dict:
    """Lo que se apunta en `Photo.live` para entregarla como se vio."""
    import engine as E
    return {"ev": old["ev"], "look": old["look"], "crop": [old["best"], None if old["best"] == E.CUSTOM_CROP else old["crop"]]}


def _settle(p: Plan, aspect: str, per: dict, look: str) -> None:
    """Calcula cómo queda cada foto con lo elegido. No escribe nada."""
    import engine as E
    s = p.session
    p.changes, p.proposed, p.locked, p.unreadable, p.redo, p.rows, p.after = [], {}, set(), [], [], {}, {}
    closed, exported = s.store.section("closed"), E.exported_names(s.out)
    for ph in p.photos:
        key = os.path.basename(ph.path)
        if ph.error:
            p.unreadable.append(key)
            continue
        row = dict(s.rows.get(key) or {})
        was = row.pop("live", None) or {}
        live = {"hand": was["hand"]} if was.get("hand") else {}
        if key in p.reasons and not row.get("reviewed"):
            p.proposed[key] = live["keep"] = p.reasons[key]
        _put(ph, p.base[key], dict(row, live=dict(live)), {}, p.st)
        new = p.after[key] = _state(ph, look)
        old = p.before.get(key)
        retouched = D.retouched(s.folder, ph.path)
        if retouched or adjusted(dict(row, live=was), p.base[key]["best"]):
            p.locked.add(key)
        choice = SESSION
        if old and not retouched:                       # lo de Studio o Edits ya sale con su propio aspecto
            what = _seen(old, new, p.styles)
            if key in p.locked:
                choice = LIVE
            elif key in per:
                choice = per[key]
            elif was.get("look"):
                choice = LIVE                           # ya se eligió en un cierre anterior
            elif what:
                choice = aspect
            if new["keep"] and key not in p.locked and not (was.get("look") and choice == LIVE):
                what = ([RESCUE] if not old["keep"] else []) + what
                if what:
                    p.changes.append({"key": key, "name": ph.name, "what": what, "before": old, "after": new,
                                      "aspect": choice})
        if choice == LIVE:
            live.update(_as_seen(old))
        if live:
            row["live"] = live
        _put(ph, p.base[key], row, p.styles, p.st)
        if row or key in s.rows:
            p.rows[key] = row
        if key in exported and ph.keep and not retouched:
            final = _state(ph, look)
            if key not in closed or _seen(closed[key], final, p.styles):
                p.redo.append(key)
    p.look_changed = any(LOOK in c["what"] for c in p.changes)


def accept(p: Plan, aspect: str = SESSION, per: dict | None = None, late: str = L.ASK, minutes: float = WATCH_MINUTES,
           keep_faces: bool = False) -> None:
    """Aplica el cierre. `aspect`: cómo se entregan las que cambiarían; `per` = {archivo: aspecto} manda sobre él.
    `late`: qué hacer con lo que llegue en los `minutes` siguientes (ASK avisa y espera; ADD lo revela como siempre; STOP no mira
    más la carpeta). Las caras de este evento se borran salvo con `keep_faces`, que las deja agrupadas de nuevo."""
    import engine as E
    s, per = p.session, dict(per or {})
    if {aspect, *per.values()} - {SESSION, LIVE} or late not in (L.ASK, L.ADD, L.STOP):
        raise ValueError("Opción de cierre desconocida")
    hand = sorted(set(per) & p.locked)
    if hand:
        raise ValueError(f"{', '.join(hand)}: ajustada a mano, no se cambia")
    look = _style_id(p.st.style)
    with s._lk:
        s._sync_rows()                                  # lo decidido entre el resumen y «Aceptar» también cuenta
        _settle(p, aspect, per, look)
        used = {r["live"]["look"] for r in p.rows.values() if (r.get("live") or {}).get("look")} | {look}
        looks = dict(E.live_looks(s.wd), **{k: p.styles[k] for k in used})
        if p.redo:
            forget_exported(s.out, set(p.redo))
        ST.write_atomic(os.path.join(s.wd, E.LIVE_LOOKS), json.dumps(looks).encode("utf-8"))
        changed = [k for k, r in p.rows.items() if s.rows.get(k) != (r or None)]
        if changed:
            for k in changed:
                s._set_row(k, p.rows[k] or None)
            s._write_rows()
            s._undo = []
            for k in changed:
                s._apply_row(k)
        new = [("closed", os.path.basename(ph.path), _state(ph, look)) for ph in p.photos if not ph.error] + [
            ("meta", "closed_at", dt.datetime.now().isoformat(timespec="seconds")), ("meta", "late_mode", late),
            ("meta", "late_until", 0 if late == L.STOP else s.now() + minutes * 60),
            # la entrega queda apuntada a la vez: si el programa muere aquí mismo, al volver se sigue (`deliver.PENDING`)
            ("meta", "delivery", "pending")] + [("delivered", k, None) for k in s.store.section("delivered")]
        old = [(sec, k, s.store.get(sec, k)) for sec, k, _ in new]
        for x in new:
            s.store.put(*x)
        try:
            s.store.flush()
        except OSError:                                 # no consta en el disco: sigue abierto también aquí
            for x in old:
                s.store.put(*x)
            raise
        known = {os.path.basename(x.path) for x in p.photos} | set(p.missing)
        came = [k for k, x in s.photos.items() if k not in known and not x.live.get("out")]
        if came and late != L.ADD:                      # entró después de hacer el resumen
            s._hold_late(came)
        s._flush()
        s._touch()
    if keep_faces:
        s.faces.regroup()
    else:
        s.faces.turn_off()


def refresh(p: Plan, per: dict | None = None) -> dict:
    """Pone el resumen al día con lo decidido después de hacerlo, sin rehacer el análisis. Devuelve `per` sin lo que ya no
    se puede elegir (ajustada a mano entretanto)."""
    s = p.session
    with s._lk:
        s._sync_rows()
        _settle(p, SESSION, {}, _style_id(p.st.style))
        per = {k: v for k, v in (per or {}).items() if k not in p.locked}
        _settle(p, SESSION, per, _style_id(p.st.style))
    return per


def arrived_since(p: Plan) -> list[str]:
    """Llegadas después del resumen: no están en él. Al aceptar se tratan como llegadas tras cerrar."""
    s = p.session
    with s._lk:
        known = {os.path.basename(x.path) for x in p.photos} | set(p.missing)
        return [k for k, x in s.photos.items() if k not in known and not x.live.get("out")]


def render(p: Plan, key: str, aspect: str, long_side: int):
    """Una foto con uno de los dos aspectos, como saldría en la entrega pero pequeña (RGB 0..1). Tarda: fuera de la ventana."""
    ph = copy.copy(next(x for x in p.photos if os.path.basename(x.path) == key))
    row = {k: v for k, v in (p.session.rows.get(key) or {}).items() if k != "live"}
    live = dict(_as_seen(p.before[key])) if aspect == LIVE else {}
    _put(ph, p.base[key], dict(row, live=live), p.styles, p.st)
    return D.develop(ph, p.st, p.session.folder, long_side, key=ph.path + "#cierre")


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
