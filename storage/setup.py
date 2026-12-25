"""Cómo se trabaja y qué se copia (D-428/D-429, sin Qt): lo que eligen la entrada (paso 1) y Ajustes › Almacenamiento
y nube. Solo escribe en `almacenamiento.json` y solo con interruptores que funcionan.

    SU.set_mode(cfg, "hybrid", "drive")     # local · hybrid · cloud (cloud = híbrido; hacer sitio, a mano en Library)
    SU.backups(cfg)                         # {"finished", "projects", "originals", "disk"}
    SU.set_backup(cfg, "projects", False)
    SU.work_folder(cfg) / SU.set_work_folder(cfg, ruta) / SU.free_space(ruta)
    SU.decided(cfg)                         # ¿quedó elegido dónde se trabaja? (lo único obligatorio)

Las reglas que pone este módulo llevan `"by": "setup"` y un id fijo: cambiarlas aquí las sustituye sin tocar las
que el usuario haya hecho a mano. Elegir «Solo en este equipo» cuenta como decidido (D-428).
"""
from __future__ import annotations

import os
import shutil
import time

from storage import config as SC

MODES = ("local", "hybrid", "cloud")
TO_RULE = {"local": "local", "hybrid": "hybrid", "cloud": "cloud_cache"}
NEEDS_ACCOUNT = ("hybrid", "cloud")
GLOBAL_ID = "setup-global"
FINISHED = ("deliveries", "exports", "photos.edited", "production")


def _setup(cfg: dict) -> dict:
    return cfg.setdefault("setup", {})


def _rule(cfg: dict, rid: str) -> dict | None:
    return next((r for r in cfg.get("rules", []) if r.get("id") == rid), None)


def _drop(cfg: dict, rid: str) -> None:
    cfg["rules"] = [r for r in cfg.get("rules", []) if r.get("id") != rid]


def _put(cfg: dict, rid: str, category: str = "*", **fields) -> dict:
    _drop(cfg, rid)
    r = SC.add_rule(cfg, "global", "", category, **fields)
    r["id"], r["by"] = rid, "setup"
    return r


# ------------------------------------------------------------------ dónde se trabaja
def mode(cfg: dict) -> str | None:
    """El modo elegido en la entrada o en Ajustes, o None si nunca se eligió."""
    m = _setup(cfg).get("mode")
    return m if m in MODES else None


def decided(cfg: dict) -> bool:
    return mode(cfg) is not None


def account(cfg: dict) -> str | None:
    r = _rule(cfg, GLOBAL_ID)
    return ((r or {}).get("target") or {}).get("account")


def set_mode(cfg: dict, m: str, account_id: str | None = None) -> None:
    """Dónde se trabaja. Con «hybrid» o «cloud» y una cuenta, las copias de lo terminado y de los proyectos quedan
    encendidas (como en la lámina); sin cuenta todavía, queda elegido y no sube nada hasta conectarla."""
    if m not in MODES:
        raise ValueError(f"Modo desconocido: {m}")
    acc = account_id if m in NEEDS_ACCOUNT else None
    if m in NEEDS_ACCOUNT and acc is None:
        acc = account(cfg)                                 # se conserva la que ya había
    fields = {"mode": TO_RULE[m]}
    if acc:
        fields["account"] = acc
    old_root = ((_rule(cfg, GLOBAL_ID) or {}).get("target") or {}).get("root")
    if old_root and m in NEEDS_ACCOUNT:                    # la carpeta elegida al empezar aparte (D-438) se queda
        fields["root"] = old_root
    _put(cfg, GLOBAL_ID, **fields)
    s = _setup(cfg)
    s.update({"mode": m, "decided": time.time()})
    if m == "local":
        from storage import originals as ORIG
        ORIG.set_cloud(cfg, False)                         # en local nada sale: tampoco los originales


# ------------------------------------------------------------------ qué se copia
def backups(cfg: dict) -> dict:
    """Los interruptores de «Copias de seguridad», leídos de lo que de verdad decide (`resolve`)."""
    import storage.hooks as SH
    from storage import external as EX
    from storage import originals as ORIG
    from storage import status as ST
    fin = SC.resolve(cfg, "deliveries")
    return {"finished": bool(fin["account"] and fin["mode"] in ST.FREE_MODES),
            "projects": any(SH.backs_up(SC.resolve(cfg, c)) for c in SH.PROJECT_CATEGORIES),
            "originals": ORIG.enabled(cfg),
            "disk": any(d.get("folders") for d in EX.disks(cfg))}


def can(cfg: dict, key: str) -> str | None:
    """None si ese interruptor se puede encender ahora; si no, por qué."""
    if key == "disk":
        return None
    if mode(cfg) == "local" or not account(cfg):
        return "Elige Híbrido o En la nube y conecta tu nube"
    return None


def set_backup(cfg: dict, key: str, on: bool) -> None:
    import storage.hooks as SH
    from storage import originals as ORIG
    if key == "finished":
        for c in FINISHED:
            if on:
                _drop(cfg, f"setup-off-{c}")
            else:
                _put(cfg, f"setup-off-{c}", c, mode="share")
    elif key == "projects":
        for c in SH.PROJECT_CATEGORIES:
            if on:
                _drop(cfg, f"setup-off-{c}")
                if not _free(cfg):                          # sin híbrido: la copia de proyectos va con «backup»
                    _put(cfg, f"setup-on-{c}", c, backup=True)
            else:
                _drop(cfg, f"setup-on-{c}")
                _put(cfg, f"setup-off-{c}", c, mode="share")
    elif key == "originals":
        ORIG.set_cloud(cfg, bool(on), account(cfg) if on else None)
    else:
        raise ValueError(f"Copia desconocida: {key}")


def _free(cfg: dict) -> bool:
    return mode(cfg) in NEEDS_ACCOUNT


# ------------------------------------------------------------------ CELEBRATION, SPORTS y PORTRAIT (D-436)
def personal_cloud(cfg: dict) -> bool:
    """¿Suben sus proyectos (y su `privado/`) a la carpeta privada de la nube? De fábrica, sí, como los demás."""
    return bool((cfg.get("personal") or {}).get("cloud", True))


def set_personal_cloud(cfg: dict, on: bool) -> None:
    cfg.setdefault("personal", {})["cloud"] = bool(on)


# ------------------------------------------------------------------ carpeta de trabajo
def default_work_folder() -> str:
    """La carpeta PhootFlow de fábrica (D-439): `C:\\Users\\<usuario>\\PhootFlow`, la misma que `storage.home`."""
    from storage import home as HM
    return HM.default_root()


def work_folder(cfg: dict) -> str:
    return _setup(cfg).get("work_folder") or default_work_folder()


def set_work_folder(cfg: dict, path: str) -> str:
    p = os.path.abspath(path)
    _setup(cfg)["work_folder"] = p
    return p


def free_space(path: str) -> int | None:
    """Bytes libres en el disco de `path` (de la carpeta que exista más cerca), o None."""
    p = os.path.abspath(path)
    while not os.path.isdir(p):
        up = os.path.dirname(p)
        if up == p:
            return None
        p = up
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def warnings(cfg: dict) -> list[str]:
    """Avisos de la lámina: todo en un solo sitio."""
    b = backups(cfg)
    if mode(cfg) == "local" and not b["disk"]:
        return ["Todo está en un solo sitio. Si este disco se rompe, se pierde. Activa la copia en un disco "
                "externo o pásate a Híbrido cuando quieras."]
    return []
