"""La entrada de PhootFlow (D-428/D-429, lámina EntradaPhootFlow, aprobada el 25/12/2026; sin Qt). Sustituye a la
bienvenida de tres pasos (`first_run`) sin perder lo que ya eligió quien actualiza.

Siete pasos (`STEPS`). Solo el 1 (dónde trabajas, `storage.setup`) es obligatorio. «Lo demás, como recomiendas» pone lo
recomendado en lo que no se ha tocado y lleva al 7. Si el paso 1 queda sin decidir, la entrada vuelve a salir al abrir
(`at_open`) y avisa al cerrar (`warn_at_close`), sin impedir cerrar. Quien ya usaba PhootFlow (`first_run/done`) ve
solo «Hemos ordenado la entrada» y el paso 1: lo demás se queda como lo tenía.

Nada se descarga hasta pulsar (`entrada_descargas`). Las caras empiezan encendidas (D-345/D-348)."""
from __future__ import annotations

STEPS = (("where", "Dónde trabajas"), ("look", "Cómo se ve"), ("work", "Cómo trabajas"),
         ("deliver", "Lo que entregas"), ("ai", "Asistente e IA"), ("privacy", "Privacidad"), ("done", "Todo listo"))
KEYS = tuple(k for k, _t in STEPS)
ACCOUNT_STEP = ("account", "Tu cuenta")         # D-440: primero, solo si hay servidor de cuentas configurado


def account_on(cfg_dir: str) -> bool:
    """¿Hay servidor de la cuenta PhootFlow? (Sin él, la licencia se pide como siempre y este paso no sale.)"""
    try:
        import cuenta_phootflow as CP
        return CP.Account(cfg_dir).enabled()
    except Exception:  # noqa: BLE001
        return False


def steps(cfg_dir: str) -> tuple:
    return ((ACCOUNT_STEP,) if account_on(cfg_dir) else ()) + STEPS
DONE_KEY = "entrada/done"
VERSION = "1"
OLD_KEY = "first_run/done"                      # la bienvenida de tres pasos
FACES_KEY = "privacy/faces"

# lo recomendado de cada ajuste (clave de QSettings → valor); solo se pone donde no hay nada
RECOMMENDED = {"welcome_style": "cards", "input_mode": "auto", "cam_prof": "auto", "ai/mode": "hybrid",
               "ai/mascot": "pula", FACES_KEY: True}


def _get(settings, key, default=None):
    try:
        return settings.value(key, default)
    except Exception:
        return default


def _has(settings, key) -> bool:
    try:
        return bool(settings.contains(key))
    except Exception:
        return False


def _storage(cfg_dir: str) -> dict:
    from storage import config as SC
    return SC.load(cfg_dir)


def decided(cfg_dir: str) -> bool:
    """¿Está elegido dónde se trabaja? (lo único obligatorio)."""
    from storage import setup as SU
    try:
        return SU.decided(_storage(cfg_dir))
    except Exception:
        return True                              # sin poder leerlo, no se molesta a nadie


def finished(settings) -> bool:
    return str(_get(settings, DONE_KEY, "") or "") >= VERSION


def returning(settings) -> bool:
    """Ya usaba PhootFlow: eligió en la bienvenida de tres pasos o terminó una entrada anterior."""
    return str(_get(settings, OLD_KEY, "") or "") != "" or finished(settings)


def at_open(settings, cfg_dir: str) -> str | None:
    """Qué enseñar al abrir: «new» (la entrada entera), «returning» (el aviso y el paso 1) o None."""
    if decided(cfg_dir):
        return None if finished(settings) or returning(settings) else "new"
    return "returning" if returning(settings) else "new"


def warn_at_close(cfg_dir: str) -> bool:
    return not decided(cfg_dir)


def apply_recommended(settings) -> list[str]:
    """Pone lo recomendado solo donde no hay nada elegido. Devuelve las claves que ha puesto."""
    put = []
    for k, v in RECOMMENDED.items():
        if not _has(settings, k):
            settings.setValue(k, v)
            put.append(k)
    return put


def finish(settings, cfg_dir: str) -> None:
    """Fin de la entrada. Sin contestar al permiso de INSIGHTS, todo apagado, como antes."""
    import insights_consent as IC
    try:
        if IC.needs_asking(cfg_dir):
            IC.save(cfg_dir, IC.none(), "entrada")
    except Exception:
        pass
    settings.setValue(DONE_KEY, VERSION)
    settings.setValue(OLD_KEY, VERSION)          # la de tres pasos no vuelve a salir


# ------------------------------------------------------------------ el resumen del paso 7
def _mode_text(cfg: dict) -> str:
    from storage import setup as SU
    names = {"local": "Solo en este equipo", "hybrid": "Híbrido", "cloud": "En la nube"}
    m = SU.mode(cfg)
    if m is None:
        return "Sin elegir"
    acc = None
    a = SU.account(cfg)
    if a:
        acc = next((x.get("label") for x in cfg.get("accounts", []) if x.get("id") == a), None)
    bits = [names[m], SU.work_folder(cfg)]
    if acc:
        bits.append(f"y tu {acc}")
    return " · ".join(bits[:2]) + (f" {bits[2]}" if len(bits) > 2 else "")


def _copies_text(cfg: dict) -> str:
    from storage import setup as SU
    b = SU.backups(cfg)
    if not any(b.values()):
        return "Ninguna: todo está solo en este equipo"
    cloud = [t for k, t in (("finished", "lo terminado"), ("projects", "tus proyectos"),
                            ("originals", "los originales")) if b[k]]
    out = []
    if cloud:
        out.append(", ".join(cloud) + " a tu nube")
    if not b["originals"]:
        out.append("originales, solo aquí")
    if b["disk"]:
        out.append("y al disco externo")
    return " · ".join(out)


def summary(settings, cfg_dir: str) -> list[tuple[str, str, str]]:
    """[(paso, qué, lo elegido)] del paso 7, leído de donde vive cada ajuste."""
    import ai_mode as AM
    import mascots as MS
    import shell_welcome as W
    cfg = _storage(cfg_dir)
    style = dict((k, n) for k, n, _d in W.STYLES).get(W.style_of(_get(settings, W.STYLE_KEY, W.DEFAULT_STYLE)),
                                                       "Tarjetas")
    inp = {"auto": "Automático", "mouse": "Ratón", "pen": "Lápiz", "touch": "Táctil"}.get(
        str(_get(settings, "input_mode", "auto") or "auto"), "Automático")
    prof = "color como en la cámara" if str(_get(settings, "cam_prof", "auto")) != "none" else "color neutro"
    name = str(_get(settings, "user_name", "") or "").strip()
    try:
        from collab.transport import protection_prefs as PPF
        mark = next((c["label"] for c in PPF.choices(cfg_dir) if c["id"] == PPF.defaults(cfg_dir).get("gallery")),
                    "media")
    except Exception:
        mark = "media"
    mode = dict((k, n) for k, n, _d in AM.MODES).get(AM.get(settings), "Híbrido")
    masc = MS.chosen(settings).capitalize()
    faces = _get(settings, FACES_KEY, True)
    faces_on = str(faces).lower() in ("true", "1")
    import insights_consent as IC
    perms = IC.perms(cfg_dir) if not IC.needs_asking(cfg_dir) else {}
    shares = "compartes algo con nosotros" if any(perms.values()) else "no compartes nada con nosotros"
    return [("where", "Dónde trabajas", _mode_text(cfg)),
            ("where", "Copias de seguridad", _copies_text(cfg)),
            ("look", "Cómo se ve", style),
            ("work", "Cómo trabajas", f"{inp} · {prof}"),
            ("deliver", "Lo que entregas", (f"{name} · marca de agua " if name else "Marca de agua ") + mark.lower()),
            ("ai", "Asistente e IA", f"{mode}" + (f", con {masc}" if AM.get(settings) == "hybrid" else "")),
            ("privacy", "Privacidad", ("Caras encendidas, solo en este equipo" if faces_on else "Caras apagadas")
             + " · " + shares)]

