"""Marca de agua en lo que se comparte (C2, sin Qt): perfil por defecto de cada tipo y «quitar la marca».

Requisito de David (17/12/2026): quien comparte (el fotógrafo o diseñador) puede quitar la marca de agua cuando
lo crea necesario, eligiendo **solo esta vez** (esa compartición se publica sin marca y así sigue al republicarla) o
**siempre** (el perfil por defecto de ese tipo pasa a uno sin marca); luego lo cambia en ⚙ › Compartir.

- Tipos con perfil configurable: `KINDS` (galería de revisión y revisión de páginas de Flow). La entrega final de
  Events no está aquí: va siempre sin marca y a tamaño completo (`delivery`, D-125).
- Sin marca = `NO_MARK` («clean»): conserva la reducción de tamaño (2048 px, sin descarga final). Solo `delivery`
  da el tamaño completo, y hay que elegirlo a propósito en ⚙.
- «Máxima» (marca por invitado, `{guest}`) no cambia: no se ofrece «quitar la marca» (`can_turn_off`); para
  dejar de usarla se elige otro perfil.
- Cada cambio queda en la actividad de `colab.db` (quién y cuándo): `protection.mark_off`, `protection.mark_on`,
  `protection.default`.
Valores en `colab.db` (tabla `meta`, clave `share_protection_defaults`).
"""
from __future__ import annotations

import json
import os
import time

from collab.store import Store

KINDS = {"gallery": "Galería de revisión", "review": "Revisión de páginas"}
BUILTIN_DEFAULTS = {"gallery": "medium", "review": "medium"}
NO_MARK = "clean"
SCOPES = {"once": "Solo esta vez", "always": "Siempre"}
_META_KEY = "share_protection_defaults"


def _db_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "colaboracion", "colab.db")


def _profiles(cfg_dir: str | None):
    from protection import profiles as PP
    return PP.profiles(cfg_dir)


def per_guest(profile: dict) -> bool:
    return any("{guest}" in (m.get("text") or "") for m in profile.get("marks") or [])


def marked(profile: dict) -> bool:
    return any(m.get("mode") != "none" and float(m.get("opacity") or 0) > 0 for m in profile.get("marks") or [])


def choices(cfg_dir: str | None = None) -> list[dict]:
    """Perfiles para el selector de ⚙ › Compartir: {id, label, marked, max_px (0 = completo), per_guest}."""
    out = [{"id": p["id"], "label": p["label"], "marked": marked(p), "max_px": p["max_px"], "per_guest": per_guest(p),
            "level": p["level"]} for p in _profiles(cfg_dir).values()]
    return sorted(out, key=lambda x: (-x["level"], x["id"]))


def defaults(cfg_dir: str | None = None) -> dict[str, str]:
    """Perfil por defecto de cada tipo: lo de ⚙ si existe (sin crear nada), si no `BUILTIN_DEFAULTS`."""
    out = dict(BUILTIN_DEFAULTS)
    if cfg_dir and os.path.isfile(_db_path(cfg_dir)):
        st = Store.for_cfg(cfg_dir)
        try:
            row = st.one("select v from meta where k = ?", (_META_KEY,))
        finally:
            st.close()
        if row:
            try:
                known = _profiles(cfg_dir)
                for k, v in json.loads(row["v"]).items():
                    if k in KINDS and v in known:
                        out[k] = v
            except (ValueError, TypeError, AttributeError):
                pass
    return out


def default_for(kind: str, cfg_dir: str | None = None) -> str:
    return defaults(cfg_dir).get(kind, BUILTIN_DEFAULTS.get(kind, "medium"))


def set_default(cfg_dir: str, kind: str, pid: str, by: str = "owner", why: str = "") -> dict[str, str]:
    """⚙ › Compartir: perfil por defecto de un tipo (solo para comparticiones nuevas)."""
    if kind not in KINDS:
        raise ValueError(f"Tipo de compartición desconocido: {kind}")
    if pid not in _profiles(cfg_dir):
        raise ValueError(f"Perfil de protección desconocido: «{pid}».")
    cur = defaults(cfg_dir)
    cur[kind] = pid
    st = Store.for_cfg(cfg_dir)
    try:
        with st.tx() as db:
            db.execute("insert or replace into meta values (?, ?)", (_META_KEY, json.dumps(cur)))
            st.log(db, "protection.default", "", by, kind, f"{pid}" + (f" · {why}" if why else ""))
    finally:
        st.close()
    return cur


def can_turn_off(pid: str, cfg_dir: str | None = None) -> tuple[bool, str]:
    """¿Se ofrece «Quitar la marca» con este perfil? (False, motivo) si no hay marca o es por invitado."""
    p = _profiles(cfg_dir).get(pid or "")
    if not p or not marked(p):
        return False, "Esta compartición ya va sin marca."
    if per_guest(p):
        return False, "«Máxima» marca cada vista con el invitado: para no usarla, elige otro perfil."
    return True, ""


def log(cfg_dir: str | None, action: str, target: str, detail: str, by: str = "owner") -> None:
    if not cfg_dir:
        return
    st = Store.for_cfg(cfg_dir)
    try:
        with st.tx() as db:
            st.log(db, action, "", by, target, detail)
    finally:
        st.close()


def mark_off(cfg_dir: str, kind: str, scope: str, target: str, name: str, by: str = "owner") -> None:
    """Lo que deja «Quitar la marca» tras compartir desde un módulo: con «siempre», el perfil de ese tipo pasa a
    «sin marca»; queda apuntado (en Flow lo hace `flow_compat.turn_off_mark`, que guarda el perfil en su compartición)."""
    if scope == "always" and kind in KINDS:
        set_default(cfg_dir, kind, NO_MARK, by, "quitar la marca: siempre")
    log(cfg_dir, "protection.mark_off", target, f"{name} · {SCOPES[scope]}", by)


def stamp(by: str, scope: str, prev: str) -> dict:
    return {"scope": scope, "by": by, "at": time.time(), "from": prev}
