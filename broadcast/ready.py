"""La comprobación de antes de grabar, sin Qt: cada cosa, si está bien y qué hacer si no. Avisa; solo impide grabar lo que haría perder el trabajo."""
from __future__ import annotations

import broadcast.plato as P

HEARD = -50.0                                   # dB: por debajo, ese micrófono no ha oído a nadie


def _long(hours: float) -> str:
    if hours >= 10:
        return f"{round(hours)} horas"
    m = round(hours * 60)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def left(p: dict, free: float) -> str:
    """Lo que cabe grabado en ese sitio."""
    return _long(max(0.0, free - 3e9) / P.per_hour(p))


def look(p: dict, st: dict, top: dict, screens: int) -> list[dict]:
    """[{key, kind: ok|warn|error, text, more}]. `st` = lo que dice la mesa; `top` = lo más alto que ha oído cada micrófono; `screens` = pantallas además de esta."""
    out = []

    def add(key, kind, text, more=""):
        out.append({"key": key, "kind": kind, "text": text, "more": more})
    if not p["cams"]:
        add("cams", "error", "No hay ninguna cámara", "Añade al menos una.")
    seen = [c for c in p["cams"] if st.get("cams", {}).get(c["id"], {}).get("ok")]
    for c in p["cams"]:
        s = st.get("cams", {}).get(c["id"], {})
        if c in seen:
            add("cam:" + c["id"], "ok", c["name"], "Se ve bien")
        else:
            add("cam:" + c["id"], "warn" if seen else "error", c["name"], (s.get("why") or "no da imagen").capitalize() + ".")
    if not p["mics"]:
        add("mics", "warn", "No hay ningún micrófono", "Se grabará sin sonido.")
    for m in p["mics"]:
        s, name = st.get("mics", {}).get(m["id"], {}), f"Micrófono de {m['person'] or 'todos'}"
        if not s.get("ok"):
            add("mic:" + m["id"], "error", name, s.get("why") or "No da señal.")
        elif m["mute"]:
            add("mic:" + m["id"], "warn", name, "Está en silencio: se graba aparte, pero no se oye en el programa.")
        elif top.get(m["id"], -99.0) < HEARD:
            add("mic:" + m["id"], "warn", name, "Aún no ha oído a nadie: di algo.")
        else:
            add("mic:" + m["id"], "ok", name, "Se oye bien")
    if p["mode"] != "hand":
        why = P.can_auto(p)
        add("auto", "warn" if why else "ok", "Cambio automático", why or "Listo")
    free = float(st.get("free") or 0)
    if free:
        h = max(0.0, free - 3e9) / P.per_hour(p)
        add("disk", "error" if free < 3e9 else "warn" if h < 1.5 else "ok", "Sitio en el disco", f"Caben {_long(h)}")
    if st.get("late", 0) > 50 or st.get("ms", 0) > 800 / p["fps"]:
        add("pace", "warn", "El equipo va muy justo", "Cierra otros programas, o graba a 720.")
    if p["tv"]:
        add("tv", "ok" if screens else "warn", "La otra pantalla", "Conectada" if screens else "No está conectada.")
    return out


def can(rows: list[dict]) -> bool:
    return not any(r["kind"] == "error" for r in rows)
