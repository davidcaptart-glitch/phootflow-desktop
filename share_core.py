"""Compartir (propuesta aprobada: ventana C para compartir + pantalla B «Enlaces compartidos»), sin Qt.

Lo que las dos pantallas necesitan de COLLABORATION (`collab.transport.drive`, `protection_prefs`) y de CONTENT
PROTECTION (`protection`), sin repetir su lógica:
- `cards(kind, cfg)`: los perfiles que se ofrecen al compartir, con su frase («Marca en el centro · 2048 px · sin
  descarga»). La entrega de Events solo tiene `delivery` (sin marca, tamaño completo, D-125): no se elige.
- `expiry_choices`/`default_days`: caducidad de un enlace nuevo (lo de Ajustes › Compartir o `EXPIRY_DAYS`).
- `apply_expiry`: tras publicar, la caducidad elegida en la ventana para ese enlace (`Links.extend`).
- `preview(rgb, perfil)`: cómo lo verá el cliente (reducida y con la marca quemada; nunca toca el original).
- `rows`/`counts`: la tabla de «Enlaces compartidos» con su estado (`LD.status`), filtros y orden.
Todo lo que lee `colab.db` lo hace solo si existe: mirar no crea nada.
"""
from __future__ import annotations

import os
import time

from collab.transport import drive as LD
from collab.transport import protection_prefs as PPF

DAY = LD.DAY
DELIVERY = "delivery"
EXPIRY_STEPS = (7, 30, 90, None)          # None = sin caducidad
FILTERS = (("all", "Todos"), ("active", "Activos"), ("expiring", "Caducan pronto"), ("expired", "Caducados"),
           ("revoked", "Acceso quitado"))
ORIGIN_NAMES = {"events": "Events", "flow": "Flow", "history": "Propuestas", "studio": "Studio", "edits": "Edits",
                "graphics": "Graphics", "vector": "Vector", "fashion": "Fashion", "render": "Render",
                "forms": "Forms", "sculpt": "Sculpt", "portrait": "Portrait Studio",
                "celebration": "Celebration Studio", "live": "En directo"}


def _has_db(cfg: str | None) -> bool:
    return bool(cfg) and os.path.isfile(os.path.join(cfg, "colaboracion", "colab.db"))


# ------------------------------------------------------------------ perfiles
def _profiles(cfg: str | None) -> dict:
    from protection import profiles as PP
    return PP.profiles(cfg)


def describe(p: dict) -> str:
    """Frase corta de un perfil: dónde va la marca, tamaño y descarga."""
    modes = [m.get("mode") for m in p.get("marks") or [] if float(m.get("opacity") or 0) > 0]
    if PPF.per_guest(p):
        mark = "Nombre de cada invitado en la marca"
    elif "tiled" in modes:
        mark = "Marca en mosaico"
    elif "center" in modes:
        mark = "Marca en el centro"
    elif "corner" in modes:
        mark = "Marca pequeña en la esquina"
    else:
        mark = "Sin marca"
    size = f"{p['max_px']} px" if p.get("max_px") else "tamaño completo"
    dl = p.get("download") or {}
    down = "se puede descargar" if dl.get("final") or dl.get("preview") else "sin descarga"
    return f"{mark} · {size} · {down}"


def cards(kind: str, cfg: str | None = None, current: str = "") -> list[dict]:
    """Perfiles para elegir al compartir: {id, label, text, marked, per_guest, default}. Entrega = solo `delivery`.
    Galería y revisión: los que llevan marca (de menos a más) y, si la compartición ya va sin marca, ese también."""
    profs = _profiles(cfg)
    if kind == DELIVERY:
        p = profs.get(DELIVERY)
        return [{"id": DELIVERY, "label": "Entrega", "text": describe(p) if p else "Sin marca · tamaño completo",
                 "marked": False, "per_guest": False, "default": True}]
    dflt = PPF.default_for(kind, cfg if _has_db(cfg) else None)
    out = []
    for p in sorted(profs.values(), key=lambda x: (x.get("level", 0), x["id"])):
        if p["id"] == DELIVERY:
            continue
        if not PPF.marked(p) and p["id"] not in (current, dflt):
            continue
        out.append({"id": p["id"], "label": p["label"], "text": describe(p), "marked": PPF.marked(p),
                    "per_guest": PPF.per_guest(p), "default": p["id"] == dflt})
    return out


def default_profile(kind: str, cfg: str | None = None) -> str:
    return DELIVERY if kind == DELIVERY else PPF.default_for(kind, cfg if _has_db(cfg) else None)


def can_turn_off(pid: str, cfg: str | None = None) -> tuple[bool, str]:
    return PPF.can_turn_off(pid, cfg)


def mark_off_text(s: dict) -> str:
    """«Sin marca desde 17/12 (David)» de una compartición a la que se le quitó; vacío si no."""
    m = s.get("mark_off") or {}
    if not m:
        return ""
    when = time.strftime("%d/%m", time.localtime(m.get("at") or time.time()))
    who = m.get("by") or ""
    return f"Sin marca desde {when}" + (f" ({who})" if who and who != "owner" else "")


# ------------------------------------------------------------------ caducidad
def default_days(kind: str, cfg: str | None = None) -> int | None:
    if _has_db(cfg):
        ln = LD.Links.for_cfg(cfg)
        try:
            return ln.defaults().get(kind, LD.EXPIRY_DAYS.get(kind))
        finally:
            ln.close()
    return LD.EXPIRY_DAYS.get(kind)


def days_label(d: int | None) -> str:
    return "Sin caducidad" if d is None else f"{d} días"


def expiry_choices(kind: str, cfg: str | None = None) -> list[tuple[int | None, str]]:
    """[(días, texto)] con el de Ajustes incluido aunque no sea uno de los pasos."""
    steps = list(EXPIRY_STEPS)
    d = default_days(kind, cfg)
    if d not in steps:
        steps.insert(-1, d)
        steps[:-1] = sorted(steps[:-1])
    return [(x, days_label(x) + (" (por defecto)" if x == d else "")) for x in steps]


def until_text(days: int | None, now: float | None = None) -> str:
    if days is None:
        return "no caduca"
    t = (time.time() if now is None else now) + days * DAY
    return "hasta el " + time.strftime("%d/%m/%Y", time.localtime(t))


def apply_expiry(cfg: str | None, origin: str, ref: str, days, now: float | None = None) -> dict | None:
    """Tras publicar: pone al enlace de (origen, ref) la caducidad elegida en la ventana («default» = la que ya
    tiene). Devuelve el registro o None (sin `colab.db` o sin enlace no hace nada)."""
    if days == "default" or not _has_db(cfg):
        return None
    ln = LD.Links.for_cfg(cfg)
    try:
        rec = ln.find(origin, ref)
        if rec is None or rec["revoked_at"] is not None:
            return None
        start = time.time() if now is None else now      # desde ahora: al compartir o al cambiarla después
        return ln.extend(rec["id"], None if days is None else start + int(days) * DAY)
    finally:
        ln.close()


# ------------------------------------------------------------------ vista del cliente
def preview(rgb, pid: str, cfg: str | None = None, fields: dict | None = None, max_px: int = 520):
    """La imagen como la verá el cliente con ese perfil: reducida (como mucho `max_px` para la vista) y con la marca
    quemada a la escala del tamaño final. `rgb` = uint8 H×W×3; devuelve otra imagen."""
    import cv2
    import numpy as np

    from protection import watermark as WM
    p = _profiles(cfg).get(pid) or {}
    h, w = rgb.shape[:2]
    lim = min(max_px, p.get("max_px") or max_px)
    s = min(1.0, lim / max(h, w))
    small = cv2.resize(rgb, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 \
        else np.ascontiguousarray(rgb)
    f = {"studio": "PhootFlow", "guest": "Invitado", "code": "A7K2", "project": "", "date": time.strftime("%d/%m")}
    f.update(fields or {})
    return WM.apply(small, p.get("marks") or [], f)


# ------------------------------------------------------------------ «Enlaces compartidos»
def _state(rec, now):
    return LD.status(rec, now)["state"]


def _in(filt: str, st: str) -> bool:
    return (filt == "all" or (filt == "active" and st in ("ok", "none", "expiring"))
            or (filt == "expiring" and st == "expiring") or (filt == "expired" and st in ("expired", "pending"))
            or (filt == "revoked" and st == "revoked"))


def protection_text(rec: dict, cfg: str | None = None) -> str:
    pid = rec.get("protection") or DELIVERY
    if pid == DELIVERY:
        return "Sin marca · completa"
    p = _profiles(cfg).get(pid)
    return p["label"] if p else pid


def rows(cfg: str | None, filt: str = "all", origin: str = "", query: str = "", now: float | None = None,
         links=None) -> list[dict]:
    """Filas de la tabla: el registro + `status` + `origin_name`, `kind_name`, `prot`. Lo urgente primero."""
    now = time.time() if now is None else now
    own = links is None
    if own:
        if not _has_db(cfg):
            return []
        links = LD.Links.for_cfg(cfg)
    try:
        recs = links.all()
    finally:
        if own:
            links.close()
    q = query.strip().lower()
    out = []
    for r in recs:
        st = LD.status(r, now)
        if not _in(filt, st["state"]) or (origin and r["origin"] != origin):
            continue
        if q and q not in (r.get("title") or "").lower():
            continue
        out.append(dict(r, status=st, origin_name=ORIGIN_NAMES.get(r["origin"], r["origin"]),
                        kind_name=LD.KINDS.get(r["kind"], r["kind"]), prot=protection_text(r, cfg)))
    order = {"pending": 0, "expiring": 0, "ok": 1, "none": 2, "expired": 3, "revoked": 4}
    out.sort(key=lambda r: (order.get(r["status"]["state"], 5), -(r.get("created") or 0)))
    return out


def counts(cfg: str | None, now: float | None = None, links=None) -> dict:
    """{filtro: n} y {"origin:<o>": n} para la columna de la izquierda."""
    all_rows = rows(cfg, now=now, links=links)
    out = {k: sum(1 for r in all_rows if _in(k, r["status"]["state"])) for k, _ in FILTERS}
    for o in ORIGIN_NAMES:
        out["origin:" + o] = sum(1 for r in all_rows if r["origin"] == o)
    return out


def delivery_of(cfg: str | None, out: str, now: float | None = None) -> dict | None:
    """El enlace de la entrega de una sesión de Events (por su carpeta de salida) con su estado, o None."""
    if not out or not _has_db(cfg):
        return None
    ln = LD.Links.for_cfg(cfg)
    try:
        rec = ln.find("events", os.path.normcase(os.path.abspath(out)))
    finally:
        ln.close()
    return dict(rec, status=LD.status(rec, now)) if rec else None


def delivery_text(rec: dict) -> str:
    st = rec["status"]
    left = f" · quedan {st['days_left']} días" if st["days_left"] is not None and st["state"] in ("ok", "expiring") \
        else ""
    return f"Entrega compartida por Drive · {st['label']}{left}"
