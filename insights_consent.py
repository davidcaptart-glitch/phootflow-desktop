"""Permiso de INSIGHTS en este equipo (sin Qt; FI-13 = D-147, `docs/freemium_insights/
18_CONSENT_AND_PRIVACY_SPECIFICATION.md` §3-§5). Solo guarda la respuesta: todavía no se envía nada.

- Cuatro permisos (`PERMS`), todos apagados al empezar. Se pregunta **una vez**, en la bienvenida de la primera vez;
  no contestar («Saltar» o cerrar) = todo apagado y no se vuelve a preguntar.
- Solo se pregunta otra vez si cambia la **finalidad** (versión mayor de `TEXT_VERSION`), y solo a quien había dicho
  sí a algo.
- `%APPDATA%\\PhootFlow\\insights\\permisos.json` = estado actual; `permisos.jsonl` = cada cambio (solo se añaden
  líneas: cuando, texto_version, permisos, origen ventana|ajustes, version_app)."""
from __future__ import annotations

import json
import os
import time

TEXT_VERSION = "1.1"        # 1.1: «Diagnóstico» = envío de errores (D-148); misma finalidad
PERMS = (("usage", "Uso del producto", "Qué entornos y herramientas usas, cuántas veces y si funcionan. Nos dice qué "
          "mejorar primero."),
         ("diagnostics", "Diagnóstico técnico", "Es también el envío de informes de errores (D-148): el tipo de "
          "error, en qué parte del código, la versión y el módulo que usabas, y tiempos de arranque, exportación e "
          "IA. Nunca archivos, nombres ni lo que escribes. Hoy no se envía nada: se guarda en este equipo."),
         ("journeys", "Recorridos", "En qué orden pasas de una herramienta a otra (por ejemplo, de EDITS a GRAPHICS), "
          "sin el contenido. Nos dice qué pasos se pueden simplificar."),
         ("research", "Investigación", "Qué espacios o funciones te interesan cuando pulsas «Me interesa» o respondes "
          "una pregunta de un clic. Nos ayuda a decidir qué hacer después."))
KEYS = tuple(k for k, _t, _d in PERMS)
TITLE = "Ayúdanos a mejorar PhootFlow"
LEAD = ("Si quieres, PhootFlow puede enviarnos cada día un resumen de cómo se usa el programa: qué herramientas, "
        "cuánto tardan y dónde fallan. Nunca tus fotos, diseños, documentos, nombres de archivos, clientes ni lo que "
        "escribes. Puedes cambiarlo cuando quieras en Ajustes › Privacidad. PhootFlow funciona igual digas lo que "
        "digas.")
ORIGINS = ("ventana", "ajustes", "web", "migracion")


def folder(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "insights")


def _state_path(cfg_dir: str) -> str:
    return os.path.join(folder(cfg_dir), "permisos.json")


def _log_path(cfg_dir: str) -> str:
    return os.path.join(folder(cfg_dir), "permisos.jsonl")


def none() -> dict:
    return {k: False for k in KEYS}


def load(cfg_dir: str) -> dict | None:
    """El estado guardado {texto_version, permisos, cuando, origen} o None si nunca se contestó."""
    try:
        with open(_state_path(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    p = d.get("permisos") if isinstance(d.get("permisos"), dict) else {}
    d["permisos"] = {k: bool(p.get(k, False)) for k in KEYS}
    return d


def perms(cfg_dir: str) -> dict:
    """Los cuatro permisos (apagados si nunca se contestó)."""
    d = load(cfg_dir)
    return dict(d["permisos"]) if d else none()


def _major(v) -> int:
    try:
        return int(str(v).split(".", 1)[0])
    except Exception:
        return 0


def needs_asking(cfg_dir: str) -> bool:
    """¿Hay que preguntar en la bienvenida? Nunca contestado, o la finalidad cambió y había dicho sí a algo."""
    d = load(cfg_dir)
    if d is None:
        return True
    return _major(d.get("texto_version")) < _major(TEXT_VERSION) and any(d["permisos"].values())


def save(cfg_dir: str, permisos: dict, origin: str = "ventana", app_version: str = "") -> dict:
    """Guarda la respuesta (también «todo no») y añade una línea al registro. Devuelve el estado guardado."""
    p = {k: bool((permisos or {}).get(k, False)) for k in KEYS}
    st = {"texto_version": TEXT_VERSION, "permisos": p, "cuando": time.strftime("%Y-%m-%dT%H:%M:%S"),
          "origen": origin if origin in ORIGINS else "ventana", "version_app": app_version}
    os.makedirs(folder(cfg_dir), exist_ok=True)
    tmp = _state_path(cfg_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _state_path(cfg_dir))
    with open(_log_path(cfg_dir), "a", encoding="utf-8") as f:
        f.write(json.dumps(st, ensure_ascii=False) + "\n")
    return st


def set_one(cfg_dir: str, key: str, on: bool, origin: str = "ajustes", app_version: str = "") -> dict:
    """Cambia un permiso conservando los demás (y deja su línea en el registro)."""
    p = perms(cfg_dir)
    p[key] = bool(on)
    return save(cfg_dir, p, origin, app_version)


def all_on() -> dict:
    return {k: True for k in KEYS}


def history(cfg_dir: str) -> list[dict]:
    """Cada cambio guardado, del más antiguo al más nuevo (las líneas dañadas se saltan)."""
    out = []
    try:
        with open(_log_path(cfg_dir), encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return out
