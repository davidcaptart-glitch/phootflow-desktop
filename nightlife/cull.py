"""Descarte nocturno (N5, sin Qt): lo que de noche se hace a propósito no es un fallo.

Events propone descartar lo quemado, lo movido y lo oscuro. Aquí se vuelve a mirar cada una de esas:

- **Flash directo**: quemada, pero no del todo, con gente o con el fondo negro alrededor.
- **Movimiento**: sin nitidez, pero el rastro va en una dirección (un arrastre) o la exposición fue larga, y se
  reconoce a alguien.
- **Oscuridad**: muy oscura, pero hay una silueta o una luz.

Lo que no llega a eso y tampoco está vacío se queda y se marca **«Dudosa»**: el programa mide la foto, no adivina la
intención. Se propone descartar solo lo que no tiene nada nítido, lo quemado del todo, lo negro, los ojos cerrados y las
repetidas de una ráfaga. En un concierto o un festival, cantar con los ojos cerrados tampoco es un fallo: dudosa.

**Es una propuesta.** `propose` no escribe nada de la sesión; `accept` lo lleva a la revisión de Events (solo a las
fotos que nadie ha revisado a mano) y `undo_accept` lo devuelve. Nunca se mueve ni se borra un archivo."""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import engine as E
from workspaces import photo_sessions as PS
from textos import coma

KINDS = {"club": "Discoteca", "concert": "Concierto", "festival": "Festival", "press": "Prensa: solo nítidas"}
WHY = {"flash": "Flash directo", "motion": "Movimiento", "dark": "Oscuridad"}
EVENTS_SAYS = {"flash": "Sobreexpuesta", "motion": "Desenfocada o movida", "dark": "Subexpuesta sin arreglo"}
OUT = {"soft": "Sin nada nítido", "burst": "Repetidas de una ráfaga", "eyes": "Ojos cerrados", "burnt": "Quemadas del todo",
       "black": "Negras: no hay nada"}
REASON = {"soft": "Noche: sin nada nítido", "burst": "Noche: repetida de una ráfaga", "eyes": "Noche: ojos cerrados",
          "burnt": "Noche: quemada del todo", "black": "Noche: no hay nada"}
SIDE = 480
ANISO = 0.35                 # a partir de aquí el rastro va claramente en una dirección
SLOW = 1 / 20                # exposición con la que se arrastra a propósito
BURNT = 0.70                 # por encima no queda foto
SHAPE, SHAPE_MIN = 0.12, 0.05     # contraste de lo que se ve en una foto negra: hay algo / quizá
CACHE = "noche.json"
BACKUP = "noche_antes.json"
_VERSION = 1


# ------------------------------------------------------------------ mirar
def look(gray: np.ndarray) -> dict:
    """Lo que hace falta saber de una foto (gris 0..1, pequeña): si el rastro va en una dirección, cuánto se ve en lo
    negro y cuánto fondo oscuro hay."""
    import cv2
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.2)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    e = gx * gx + gy * gy
    m = e > max(1e-5, float(np.percentile(e, 80)))                    # solo donde hay algo que mirar
    xx, yy, xy = (float((a * b)[m].sum()) for a, b in ((gx, gx), (gy, gy), (gx, gy)))
    aniso = float(np.hypot(xx - yy, 2 * xy) / (xx + yy)) if xx + yy > 0 else 0.0
    soft = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 5)       # el ruido no es una silueta
    hi, mid = float(np.percentile(soft, 99.5)), float(np.median(soft))
    return {"aniso": round(aniso, 3), "shape": round(max(hi - mid, mid - float(np.percentile(soft, 0.5))), 3),
            "dark": round(float((gray < 0.08).mean()), 3)}


def _measure(p: dict) -> dict | None:
    import cv2
    for f in (p["thumb"], p["preview"]):               # la miniatura basta (360 px) y es 20 veces más rápida
        if f:
            try:
                a = cv2.imdecode(np.fromfile(f, np.uint8), cv2.IMREAD_GRAYSCALE)
            except OSError:
                a = None
            if a is not None:
                k = SIDE / max(a.shape)
                if k < 1:
                    a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                return look(a.astype(np.float32) / 255)
    return None


def _work(p: dict) -> str:
    return os.path.join(p["session"]["out"], ".phootflow")


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: str, d: dict) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)


def measure(photos: list[dict], progress=None, cancel=lambda: False) -> dict:
    """{clave: medidas} de las que hacen falta; lo medido se guarda junto al análisis de Events y no se repite."""
    out, by = {}, {}
    for p in photos:
        by.setdefault(_work(p), []).append(p)
    n, total = 0, len(photos)
    for work, ps in by.items():
        path = os.path.join(work, CACHE)
        d = _read(path)
        have = d.get("photos") if d.get("version") == _VERSION and isinstance(d.get("photos"), dict) else {}
        todo = []
        for p in ps:
            try:
                sig = os.stat(p["thumb"] or p["preview"]).st_mtime_ns
            except OSError:
                continue
            old = have.get(p["name"])
            if old and old.get("sig") == sig:
                out[p["key"]] = old
            else:
                todo.append((p, sig))
        n += len(ps) - len(todo)
        if not todo:
            continue
        with ThreadPoolExecutor(3) as ex:
            for (p, sig), m in zip(todo, ex.map(lambda x: None if cancel() else _measure(x[0]), todo)):
                n += 1
                if m:
                    out[p["key"]] = have[p["name"]] = dict(m, sig=sig)
                if progress and n % 20 == 0:
                    progress(n, total)
        try:
            _write(path, {"version": _VERSION, "photos": have})
        except OSError:                              # carpeta de solo lectura: se vuelve a medir otro día
            pass
        if cancel():
            break
    return out


# ------------------------------------------------------------------ proponer
def _photo(p: dict) -> E.Photo:
    ph = E.Photo(p["path"])
    ph.name, ph.when = p["stem"], p["time"]
    for k in ("sharp", "face_sharp", "clipped", "ev_raw", "eyes_open", "dhash", "faces"):
        setattr(ph, k, p[k])
    return ph


def _session_settings(work: str) -> tuple[str, bool]:
    import session_presets as SP
    try:
        d = SP.load_for_session(work) or {}
        d = d.get("values", d) if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 - sin ajustes guardados: los de siempre
        d = {}
    return d.get("sens") if d.get("sens") in E.SENS else "Normal", bool(d.get("eyes"))


def events_says(photos: list[dict]) -> dict:
    """{clave: (código, motivo)} de lo que Events propondría descartar con los ajustes de cada sesión."""
    out, by = {}, {}
    for p in photos:
        by.setdefault(_work(p), []).append(p)
    for work, ps in by.items():
        sens, eyes = _session_settings(work)
        phs = [_photo(p) for p in ps]
        E.cull(phs, E.Settings(sensitivity=sens, cull_eyes=eyes))
        for p, ph in zip(ps, phs):
            if not ph.keep:
                r = ph.reason
                code = ("flash" if r.startswith("Sobre") else "dark" if r.startswith("Sub") else "motion"
                        if r.startswith("Desenf") else "eyes" if r.startswith("Ojos") else "burst")
                out[p["key"]] = (code, r)
    return out


def _judge(p: dict, code: str, m: dict, st: dict) -> tuple[str, str, list]:
    """(«why» se queda por esto | «doubt» | «out», código, razones que se enseñan: [(bien, texto)])."""
    someone = p["faces"] > 0 or p["person"]
    who = (someone, "Se reconoce a alguien." if someone else "No se reconoce a nadie.")
    if code == "flash":
        if p["clipped"] > BURNT:
            return "out", "burnt", [(False, f"El {p['clipped']:.0%} de la foto es blanco: no queda detalle.")]
        dark = m.get("dark", 0) > 0.12
        why = [(True, f"Está quemado el {p['clipped']:.0%}, no toda la foto."), who,
               (dark, "Alrededor es de noche: la luz viene de tu flash." if dark else "No hay fondo oscuro alrededor.")]
        ok = st["flash"] and (someone or dark)
        return ("why" if ok else "doubt" if st["flash"] else "out"), "flash" if st["flash"] else "burnt", why
    if code == "dark":
        s = m.get("shape")
        if s is not None and s < SHAPE_MIN and not someone:
            return "out", "black", [(False, "No se distingue nada, ni una silueta ni una luz.")]
        seen = s is not None and s >= SHAPE
        why = [(seen, "Hay una silueta o una luz que se distingue." if seen else "Apenas se distingue algo."), who]
        ok = st["dark"] and seen
        return ("why" if ok else "doubt" if st["dark"] else "out"), "dark" if st["dark"] else "black", why
    drag, slow = m.get("aniso", 0) >= ANISO, p["exposure"] >= SLOW
    why = [(drag, "El rastro va en una sola dirección: es un arrastre, no un desenfoque." if drag else
            "El rastro no va en ninguna dirección clara."), who]
    if p["exposure"]:
        t = f"1/{round(1 / p['exposure'])} s" if p["exposure"] < 1 else f"{coma(p['exposure']):g} s"
        why.append((slow, f"Exposición larga ({t})." if slow else f"La exposición no fue larga ({t})."))
    if st["kind"] == "press" or not st["motion"]:
        return "out", "soft", why
    if (drag or slow) and someone or drag and slow:
        return "why", "motion", why
    if drag or slow or someone and p["sharp"] >= E.SHARP_ABS_MIN:
        return "doubt", "motion", why
    return "out", "soft", why


def propose(photos: list[dict], measures: dict, st: dict, says: dict | None = None) -> dict:
    """{clave: {state: stay|why|doubt|out|hand, code, why, events}}. No toca nada."""
    says = events_says(photos) if says is None else says
    res = {}
    for p in photos:
        k = p["key"]
        ev = says.get(k)
        r = {"state": "stay", "code": "", "why": [], "events": ev[1] if ev else ""}
        if p["reviewed"]:                                              # lo que decidiste a mano no se discute
            res[k] = dict(r, state="hand", code="" if p["keep"] else "mine")
            continue
        if ev and ev[0] in WHY:
            r["state"], r["code"], r["why"] = _judge(p, ev[0], measures.get(k) or {}, st)
        if r["state"] != "out" and p["faces"] and p["eyes_open"] < E.EYES_CLOSED:
            if st["kind"] in ("concert", "festival"):
                r.update(state="doubt" if r["state"] == "stay" else r["state"], code=r["code"] or "eyes")
                r["why"] = r["why"] + [(False, "Ojos cerrados: en una actuación puede ser que esté cantando.")]
            else:
                r.update(state="out", code="eyes", why=r["why"] + [(False, "Ojos cerrados.")])
        res[k] = r
    # repetidas: entre las que se quedan, la mejor de cada ráfaga (el mismo criterio de Events)
    by: dict = {}
    for p in photos:
        if res[p["key"]]["state"] in ("stay", "why", "doubt"):
            by.setdefault(_work(p), []).append(p)
    for work, ps in by.items():
        phs = [_photo(p) for p in ps]
        E.cull(phs, E.Settings(sensitivity=_session_settings(work)[0], cull_focus=False, cull_exposure=False))
        for p, ph in zip(ps, phs):
            if not ph.keep and res[p["key"]]["state"] == "stay":       # una movida a propósito no es «la peor» de la ráfaga
                res[p["key"]].update(state="out", code="burst", why=[(False, ph.reason + ".")])
    for k, keep in st["mine"].items():                                  # lo que has dicho aquí manda
        if k in res and res[k]["state"] != "hand":
            res[k]["mine"] = keep
    return res


def goes(r: dict) -> bool:
    """¿Se propone descartar? (lo que has decidido tú en esta página manda)."""
    return not r["mine"] if "mine" in r else r["state"] == "out"


def summary(res: dict) -> dict:
    rs = list(res.values())
    out = [r for r in rs if goes(r)]
    codes = {c: sum(1 for r in out if r["code"] == c and r["state"] == "out") for c in OUT}
    hand = sum(r["state"] == "hand" and r["code"] == "mine" for r in rs)
    return {"total": len(rs), "stay": len(rs) - len(out) - hand, "out": len(out), "hand_out": hand,
            "events": sum(bool(r["events"]) for r in rs), "codes": codes,
            "mine": len(out) - sum(codes.values()),
            "why": {c: sum(r["state"] == "why" and r["code"] == c and not goes(r) for r in rs) for c in WHY},
            "doubt": sum(r["state"] == "doubt" and "mine" not in r for r in rs)}


# ------------------------------------------------------------------ aceptar
def changes(photos: list[dict], res: dict) -> dict:
    """{carpeta de trabajo: {foto: (se queda, motivo)}}: lo propuesto fuera y, dentro, lo que Events quitaría por ser de
    noche. Lo demás sigue decidiéndolo Events y lo revisado a mano no cambia."""
    out: dict = {}
    for p in photos:
        r = res.get(p["key"])
        if r is None or r["state"] == "hand":
            continue
        if goes(r):
            out.setdefault(_work(p), {})[p["name"]] = (False, REASON.get(r["code"], "Noche: descartada a mano")
                                                       if r["state"] == "out" else "Noche: descartada a mano")
        elif r["events"]:
            out.setdefault(_work(p), {})[p["name"]] = (True, "")
    return out


def accept(chg: dict) -> int:
    """Lleva la propuesta a la revisión de Events. Guarda antes cómo estaba (`undo_accept`)."""
    n = 0
    for work, rows in chg.items():
        path = os.path.join(work, "revision.json")
        d = _read(path)
        if os.path.exists(path) and not d:
            raise OSError("No se puede leer la revisión de Events de esta sesión; no se ha cambiado nada.")
        rows = {k: v for k, v in rows.items() if not (d.get(k) or {}).get("reviewed")}
        if not rows:
            continue
        before = {k: d.get(k) for k in rows}
        _write(os.path.join(work, BACKUP), {"at": time.time(), "before": before, "after": {k: v[0] for k, v in rows.items()}})
        for k, (keep, reason) in rows.items():
            d[k] = dict(d.get(k) or {}, keep=keep, reason=reason, reviewed=True)
            n += 1
        d["_meta"] = dict(d.get("_meta") or {}, saved_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                          reviewed=sum(1 for k, r in d.items() if k != "_meta" and isinstance(r, dict) and r.get("reviewed")))
        _write(path, d)
    return n


def can_undo(sessions: list[dict]) -> bool:
    return any(os.path.isfile(os.path.join(PS.out_dir(s), ".phootflow", BACKUP)) for s in sessions)


def undo_accept(sessions: list[dict]) -> int:
    """Devuelve la revisión a como estaba antes de aceptar, salvo lo que hayas cambiado después en Events."""
    n = 0
    for s in sessions:
        work = os.path.join(PS.out_dir(s), ".phootflow")
        b = _read(os.path.join(work, BACKUP))
        if not b:
            continue
        path = os.path.join(work, "revision.json")
        d = _read(path)
        for k, old in (b.get("before") or {}).items():
            now = d.get(k)
            if not isinstance(now, dict) or bool(now.get("keep")) != bool((b.get("after") or {}).get(k)):
                continue
            back = {x: v for x, v in now.items() if x not in ("keep", "reason", "reviewed")}
            if old:
                back.update({x: old[x] for x in ("keep", "reason", "reviewed") if x in old})
            else:
                back.update(keep=True, reason="", reviewed=False)
            d[k] = back
            n += 1
        _write(path, d)
        os.remove(os.path.join(work, BACKUP))
    return n
