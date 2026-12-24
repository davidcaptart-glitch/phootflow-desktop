"""`flow_share` con COLLABORATION (C2, sin Qt): mismo API, mismo `doc["shares"]`.

flow.py lo importa como `SH` en lugar de `flow_share`. Todo lo de `flow_share` sigue igual (las comparticiones que
ya existen funcionan sin migrar nada: mismos enlaces, carpetas y comentarios); además:

- `publish` anota el enlace en `collab.transport.drive` (caducidad) y, en las comparticiones con perfil de
  protección (`s["protection"]`), sube la vista protegida (`protection.renditions`, reducida y con marca) en lugar
  del JPG. Las galerías y revisiones de páginas **nuevas** llevan `protection.profiles.DEFAULT` («medium»; David,
  17/12/2026). Las de antes, sin esa clave, siguen sin marca aunque se republiquen, hasta que el usuario les ponga
  un perfil (`set_protection`); entonces, al publicar, cada archivo se sustituye en su sitio (mismo enlace y mismos
  comentarios). La entrega final no se comparte por aquí: va sin marca (`delivery`).
- Perfil por defecto de cada tipo en ⚙ (`protection_prefs`) y «Quitar la marca» (`turn_off_mark`: solo esta vez o
  siempre; `restore_mark` la vuelve a poner), con su apunte en la actividad.
- `sync` refleja en la compartición un enlace que caducó (`shared` False, sin `link`): publicar lo vuelve a dar.
- `stop` lo apunta como quitado.
Si COLLABORATION falla, Flow sigue como antes.
"""
from __future__ import annotations

import os
import tempfile

import flow_share as _FS
from flow_share import *  # noqa: F401,F403 - mismo API que flow_share
from collab.transport import drive as LD
from collab.transport import protection_prefs as PPF

ORIGIN = "flow"
NO_PROTECTION = "delivery"
cfg_dir: str | None = None          # None = el de Drive (`drive.Drive.cfg`); las pruebas lo cambian


def _cfg(drive=None) -> str | None:
    """Carpeta de datos: la de este módulo o la del objeto Drive. Sin ninguna (un Drive simulado), no se anota
    nada: nunca se escribe en el %APPDATA% real por suposición."""
    return cfg_dir or getattr(drive, "cfg", None)


def _prefs_cfg(drive=None) -> str:
    """Para leer los ajustes de ⚙ basta con la carpeta de datos de siempre (leer no crea nada)."""
    return _cfg(drive) or LD.default_cfg()


def _links(drive=None):
    cfg = _cfg(drive)
    if not cfg:
        return None
    try:
        return LD.Links.for_cfg(cfg)
    except Exception:  # noqa: BLE001
        return None


def new_share(doc: dict, kind: str, name: str) -> dict:
    s = _FS.new_share(doc, kind, name)
    s["protection"] = PPF.default_for(kind, _prefs_cfg())
    return s


def set_protection(s: dict, pid: str, drive=None) -> None:
    """Perfil de una compartición («delivery» = sin marca). Se aplica al publicar la próxima vez."""
    from protection import profiles as PP
    if pid != NO_PROTECTION:
        PP.get(pid, _cfg(drive))            # valida, también los perfiles propios (lanza si no existe)
    s["protection"] = pid


def turn_off_mark(s: dict, scope: str, by: str = "owner", drive=None) -> dict:
    """«Quitar la marca de agua» (David, 17/12/2026). `scope` «once» = solo esta compartición (sigue sin marca al
    republicarla); «always» = además, el perfil por defecto de su tipo pasa a «sin marca» (⚙ lo cambia luego).
    Mantiene la reducción de tamaño (`PPF.NO_MARK`). Apunta en la actividad quién y cuándo. Devuelve el apunte."""
    if scope not in PPF.SCOPES:
        raise ValueError(f"Alcance desconocido: {scope}")
    cfg = _prefs_cfg(drive)
    prev = s.get("protection") or NO_PROTECTION
    ok, why = PPF.can_turn_off(prev, cfg)
    if not ok:
        raise ValueError(why)
    s["protection"] = PPF.NO_MARK
    s["mark_off"] = PPF.stamp(by, scope, prev)
    if scope == "always" and s.get("kind") in PPF.KINDS:
        PPF.set_default(cfg, s["kind"], PPF.NO_MARK, by, "quitar la marca: siempre")
    PPF.log(cfg, "protection.mark_off", s.get("id", ""), f"{s.get('name', '')} · {PPF.SCOPES[scope]} · {prev}", by)
    return s["mark_off"]


def restore_mark(s: dict, by: str = "owner", drive=None) -> str:
    """Vuelve a poner la marca que tenía antes de quitarla (o la de ⚙ de su tipo). Devuelve el perfil."""
    cfg = _prefs_cfg(drive)
    prev = (s.get("mark_off") or {}).get("from") or ""
    if not PPF.can_turn_off(prev, cfg)[0] and prev not in PPF.BUILTIN_DEFAULTS.values():
        prev = PPF.default_for(s.get("kind", ""), cfg)          # lo de ⚙ si lleva marca…
        if not PPF.can_turn_off(prev, cfg)[0]:
            prev = PPF.BUILTIN_DEFAULTS.get(s.get("kind", ""), "medium")   # …si no, el de fábrica
    s["protection"] = prev
    s.pop("mark_off", None)
    PPF.log(cfg, "protection.mark_on", s.get("id", ""), f"{s.get('name', '')} · {prev}", by)
    return prev


def protection_of(s: dict) -> str:
    """Perfil que se aplica al subir; sin perfil (las de antes) o «delivery» = sin marca."""
    p = s.get("protection") or ""
    return p if p and p != NO_PROTECTION else ""


def _protected_render(s: dict, render, drive):
    pid = protection_of(s)
    if not pid:
        return render
    from protection import profiles as PP
    from protection import renditions as RN
    cfg = _cfg(drive)
    prof = PP.get(pid, cfg)
    cache = RN.default_dir(cfg) if cfg else os.path.join(tempfile.gettempdir(), "phootflow_vistas")
    fields = {"project": s.get("name", "")}

    def r(it):
        src = render(it)
        if os.path.splitext(src)[1].lower() not in RN.READABLE:
            return src
        return RN.render(src, prof, cache, None, fields)["path"]
    return r


def publish(drive, s: dict, items: list[dict], render, parent: str = "root", progress=None) -> dict:
    stats = _FS.publish(drive, s, items, _protected_render(s, render, drive), parent, progress)
    ln = _links(drive)
    if ln is not None:
        try:
            rec = ln.record(ORIGIN, s["id"], "gallery" if s.get("kind") == "gallery" else "review", s.get("name", ""),
                            s.get("folder_id", ""), s.get("link", ""), ROLE, protection_of(s) or NO_PROTECTION)
            from collab.transport import drive_inbox as DI     # qué foto es cada archivo: para sacarla si pasa a «no»
            DI._ready(ln.st)
            with ln.st.tx() as db:
                db.execute("delete from drive_file where link_id = ?", (rec["id"],))
            DI.record_files(ln.st, rec["id"], [(it["file_id"], it["src"]) for it in s.get("items", [])
                                               if it.get("file_id") and it.get("src")])
        except Exception:  # noqa: BLE001
            pass
        finally:
            ln.close()
    return stats


def reflect(s: dict, drive=None) -> bool:
    """Si su enlace caducó o se quitó fuera de Flow, lo dice en la compartición. True si cambió algo."""
    ln = _links(drive)
    if ln is None:
        return False
    try:
        rec = ln.find(ORIGIN, s.get("id", ""))
    except Exception:  # noqa: BLE001
        rec = None
    finally:
        ln.close()
    if rec and rec["revoked_at"] is not None and s.get("shared"):
        s["shared"] = False
        s["link"] = ""
        return True
    return False


def sync(drive, s: dict, progress=None) -> dict:
    out = _FS.sync(drive, s, progress)
    reflect(s, drive)
    return out


def stop(drive, s: dict) -> int:
    n = _FS.stop(drive, s)
    ln = _links(drive)
    if ln is not None:
        try:
            rec = ln.find(ORIGIN, s.get("id", ""))
            if rec and rec["revoked_at"] is None:
                ln.mark_revoked(rec["id"], "dejar de compartir")
        except Exception:  # noqa: BLE001
            pass
        finally:
            ln.close()
    return n
