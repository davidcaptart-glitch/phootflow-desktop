"""La puerta única del Shell (sin Qt): ¿se puede entrar en este entorno o workspace? Y si no, por qué.

Lo usa `Shell.switch`, por donde pasan los botones de entorno, Ctrl+Tab, Ctrl+K, «Abrir carpeta», los archivos
abiertos con doble clic (.phootflow y los de cada workspace) y los saltos entre módulos. La respuesta sale siempre de
los derechos (`entitlements`, el token firmado de la licencia), nunca del producto contratado, y es la misma `Access`
que la de los workspaces (`registry.access`). Con token v1 (`Entitlements(None)`) todo está abierto.

Nunca se usa en los motores compartidos, al importar archivos ni al leer lo exportado por otro entorno
(docs/modelo_comercial.md §3.4).
"""
from __future__ import annotations

import os

import derechos as D
from workspaces import registry as R

ENV_LABEL = {e: e.upper() for e in D.APP_ENVIRONMENTS}


def _cat(catalogo: dict | None) -> dict:
    return catalogo or getattr(D, "catalog", D.catalog_v1)()


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " y " + names[-1]


def products_with(code: str, catalogo: dict | None = None) -> list[str]:
    """Códigos de los productos que se venden y dan `code`, en el orden del catálogo."""
    cat = _cat(catalogo)
    out = []
    for info in sorted(cat["productos"].values(), key=lambda p: p.get("orden", 0)):
        if not info.get("vendible", True):
            continue
        if code in D.current_composition(cat, info["codigo"])["derechos"]:
            out.append(info["codigo"])
    return out


def env_access(env: str, ent, catalogo: dict | None = None, ahora: float | None = None) -> R.Access:
    """¿Se puede entrar en el entorno `env` («events», «vector»…)?

    Es la pregunta «¿tiene derecho?». «¿Está a la vista?» (lo que quien paga elige ver) es otra y nunca da permiso."""
    if getattr(ent, "rule", False):
        return _rule_access(env, ent, catalogo, ahora)
    if env in D.FREE_ENVIRONMENTS:
        return R.Access(True, [], "", {})
    if env not in D.ENVIRONMENTS:
        return R.Access(False, [], f"No existe el entorno «{env}».", {})
    grant = D.env_grant(env)
    if ent.allowed(grant, ahora):
        return R.Access(True, [], "", {})
    if getattr(ent, "mode", None) is not None and ent.mode(env, ahora) == "gratuita":
        return R.Access(True, [], "", {})          # versión gratuita: se abre; exporta con límites (free_export)
    cat = _cat(catalogo)
    codes = products_with(grant, cat)
    offer = {c: "incluido" for c in codes}
    names = [cat["productos"][c]["nombre"] for c in codes]
    msg = f"{ENV_LABEL[env]} no está en tu licencia" + (f": viene incluido en {_join(names)}." if names else ".")
    return R.Access(False, [grant], msg, offer)


def _rule_access(env: str, ent, catalogo: dict | None, ahora: float | None) -> R.Access:
    """D-484: abierto si es de un entorno que se tiene (pagado, o el gratuito elegido); si no, cerrado con su motivo."""
    if env not in D.APP_ENVIRONMENTS:
        return R.Access(False, [], f"No existe el entorno «{env}».", {})
    if ent.state(env, ahora) != "cerrado":
        return R.Access(True, [], "", {})
    grant = D.env_grant(env)
    owners = [D.ENTORNOS_APP[c]["nombre"] for c in D.entornos_de(env)]
    de = f"{ENV_LABEL[env]} es de {_join(owners)}." if owners else f"{ENV_LABEL[env]} no está en tu licencia."
    paga = not ent.uso.get("gratuita", True)
    how = " Puedes añadirlo a tu licencia." if paga else " Puedes contratarlo o cambiar tu entorno gratuito."
    offer = {c: ("añadir" if paga else "contratar") for c in D.entornos_de(env)}
    return R.Access(False, [grant], de + how, offer)


def target_access(target: str, ent, catalogo: dict | None = None, ahora: float | None = None) -> R.Access:
    """Para un entorno («vector») o un workspace («ws:tattoo»)."""
    if target.startswith("ws:"):
        ws = R.get(target)
        if ws is None:
            return R.Access(False, [], f"No existe el espacio «{target[3:]}».", {})
        return R.access(ws, ent, catalogo, ahora)
    return env_access(target, ent, catalogo, ahora)


def short_offer(acc: R.Access, catalogo: dict | None = None) -> str:
    """«Incluido en PHOOTFLOW CREATIVE y PHOOTFLOW COMPLETE» para el botón en gris. Un complemento no viene incluido en el
    producto del que es opcional: «Se añade a PHOOTFLOW DESIGN; incluido en PHOOTFLOW COMPLETE» (lo dice el catálogo,
    `acc.offer` = {producto: "incluido" | "opcional"}). Sin oferta: «No está en tu licencia»."""
    cat = _cat(catalogo)
    offer = acc.offer if isinstance(acc.offer, dict) else {c: "incluido" for c in acc.offer}
    name = lambda c: cat["productos"][c]["nombre"]  # noqa: E731
    inc = [name(c) for c, how in offer.items() if c in cat["productos"] and how != "opcional"]
    opt = [name(c) for c, how in offer.items() if c in cat["productos"] and how == "opcional"]
    either = (opt[0] if len(opt) == 1 else ", ".join(opt[:-1]) + " o " + opt[-1]) if opt else ""
    parts = ([f"Se añade a {either}"] if opt else []) + \
        ([("incluido en " if opt else "Incluido en ") + _join(inc)] if inc else [])
    return "; ".join(parts) if parts else "No está en tu licencia"


def _either(xs: list) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " o " + xs[-1]


def _has(code: str, ent) -> bool:
    """¿Tiene ya ese entorno (todo lo que da su producto del catálogo)? Para no ofrecerle lo que ya tiene."""
    if ent is None:
        return False
    try:
        cat = _cat(None)
        if code not in cat["productos"]:
            return False
        return all(ent.allowed(g) for g in D.current_composition(cat, code)["derechos"])
    except Exception:  # noqa: BLE001
        return False


def offer_for(target: str, ent=None) -> str:
    """Lo que se le dice a la persona de dónde sale lo que no tiene, con los nombres de los entornos (D-473), no los
    del catálogo: «Viene con Photography, Graphic Design o Completo», «Se añade a Photography; Completo lo trae»; con `ent`, un
    módulo no se ofrece en un entorno que ya tiene (el catálogo de hoy no siempre trae todo lo de D-473); un espacio sí,
    porque se añade aparte. Un solo sitio
    para el nombre visible (`derechos.ENTORNOS_APP`); el catálogo no cambia. Sin precios."""
    if target.startswith("ws:"):
        wid = target[3:]
        envs = [e["nombre"] for e in D.ENTORNOS_APP.values() if wid in e["espacios"]]      # se añade también al que ya tiene
        return f"Se añade a {_either(envs)}; Completo lo trae" if envs else "Completo lo trae"
    envs = [D.ENTORNOS_APP[c]["nombre"] for c in D.entornos_de(target) if not _has(c, ent)]
    return f"Viene con {_either(envs + ['Completo'])}" if envs else "No está en tu licencia"


def locked_text(target: str, acc: R.Access, ent=None) -> str:
    """El texto de lo que está en gris, de cara a la persona: los entornos de D-473 (`offer_for`), nunca los productos
    del catálogo. Con la regla de D-484 (versión gratuita), su propio mensaje, que ya habla de entornos."""
    if acc.ok:
        return ""
    if getattr(ent, "rule", False) and acc.message:
        return acc.message
    name = ENV_LABEL.get(target) or (R.get(target).name if target.startswith("ws:") and R.get(target) else target)
    return f"{name} no está en tu licencia. {offer_for(target, ent)}."


def open_names(ent, catalogo: dict | None = None, ahora: float | None = None) -> list[str]:
    """Lo que la persona tiene abierto, por su nombre: los módulos y luego los espacios que funcionan (para decírselo a
    la IA; el acceso lo sigue decidiendo `target_access`). Sin precios ni nada de la persona."""
    import module_cards as MC
    R.load_builtin()
    mods = [c["name"] for m, c in MC.cards().items() if c.get("kind") == "module" and env_access(m, ent, catalogo, ahora).ok]
    sps = []
    for ws in R.all_workspaces():
        try:
            if R.access(ws, ent, catalogo, ahora).ok:
                sps.append(ws.name)
        except Exception:  # noqa: BLE001 — ante la duda, no se dice que está abierto
            pass
    return mods + sps


def allowed_envs(order, ent, ahora: float | None = None) -> list[str]:
    return [e for e in order if env_access(e, ent, ahora=ahora).ok]


def first_allowed(order, ent, prefer: str | None = None, ahora: float | None = None) -> str | None:
    """El entorno con que arrancar: `prefer` si se puede, si no el primero permitido; None si ninguno."""
    ok = allowed_envs(order, ent, ahora)
    if prefer in ok:
        return prefer
    return ok[0] if ok else None


def next_allowed(order, current: str, ent, ahora: float | None = None) -> str | None:
    """Ctrl+Tab: el siguiente entorno permitido después de `current` (dando la vuelta)."""
    order = list(order)
    ok = set(allowed_envs(order, ent, ahora))
    if not ok:
        return None
    start = order.index(current) if current in order else -1
    for k in range(1, len(order) + 1):
        e = order[(start + k) % len(order)]
        if e in ok:
            return e
    return None


def workspace_for_file(path: str):
    """El workspace cuyos documentos tienen la extensión de `path` (doble clic en un .pftattoo), o None."""
    ext = os.path.splitext(path or "")[1].lower()
    if not ext:
        return None
    for ws in R.all_workspaces():
        if ws.file_ext and ws.file_ext.lower() == ext:
            who = ws.extra.get("owner")                # dos espacios con el mismo proyecto: el archivo dice de cuál es
            if who and os.path.isfile(path):
                import importlib
                mod, _, fn = who.partition(":")
                return R.get(getattr(importlib.import_module(mod), fn)(path)) or ws
            return ws
    return None
