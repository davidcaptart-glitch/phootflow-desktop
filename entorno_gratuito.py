"""Elegir el entorno de la versión gratuita desde el selector de la ventana (D-484, D-485, D-501, D-503, D-504).

Sin Qt: qué pasa al elegir un entorno en el selector de entornos (`shell_frame.Frame.set_environment`), con los derechos
de la licencia (`entitlements`). Siempre hay un entorno elegido en la ventana (D-504); elegirlo es solo «qué módulos
se ven», salvo en un caso: con la regla de un solo entorno gratuito (`Entitlements.rule`), elegir un entorno que no
se paga y que no es el gratuito de ahora es **cambiar el entorno gratuito**, y eso lo decide el servidor
(`license.choose_environment`): gasta un turno de 30 días. Entonces se pregunta antes.

`decide(ent, code)` → `Choice(kind, text, keep)`:
  «view»    solo cambia lo que se ve (sin la regla, lo pagado o el gratuito de ahora)
  «ask»     cambiar el gratuito: preguntar con `text` y, con el sí, `license.choose_environment(code, keep)`
  «no»      el servidor no lo dejaría (lo dice su estado en el token): `text` dice por qué; se ve el entorno
            igualmente, con sus módulos cerrados
La hora y la decisión de verdad son del servidor: esto solo sirve para preguntar o avisar antes.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import derechos as D

VIEW, ASK, NO = "view", "ask", "no"


@dataclass(frozen=True)
class Choice:
    kind: str
    text: str = ""
    keep: bool = False                     # para quedarse con él (ya probado o toca quedarse)


def _name(code: str) -> str:
    e = D.ENTORNOS_APP.get(code)
    return e["nombre"] if e else code


def _day(t) -> str:
    try:
        return time.strftime("%d/%m/%Y", time.localtime(float(t)))
    except (TypeError, ValueError):
        return ""


def paid(ent, code: str) -> bool:
    """¿Paga este entorno? Lo que dice el servidor (`tiene`, menos el gratuito) o todos sus módulos con su derecho. Un módulo sin
    derecho en el catálogo (Forms, Sculpt y Render) cuenta como no pagado: nunca se da por hecho."""
    e = D.ENTORNOS_APP.get(code)
    if not e:
        return False
    info = ent.free_info() or {}
    if code in (info.get("tiene") or []) and code != info.get("gratuito"):
        return True
    return all(ent.allowed(D.env_grant(m)) for m in e["modulos"])


def decide(ent, code: str) -> Choice:
    if code not in D.ENTORNOS_APP:
        return Choice(NO, "Ese entorno no existe.")
    if ent is None or not getattr(ent, "rule", False) or paid(ent, code):
        return Choice(VIEW)
    info = ent.free_info() or {}
    if [c for c in info.get("tiene") or [] if c != info.get("gratuito")]:   # pagando, ningún gratuito (D-484)
        return Choice(NO, f"{_name(code)} no está en tu licencia: contrátalo para usarlo.")
    t = info.get("turnos") or {}
    actual = info.get("gratuito") or t.get("actual")
    if code == actual:
        return Choice(VIEW)
    name = _name(code)
    if not actual:
        return Choice(ASK, f"¿Empezar con {name} como tu entorno gratuito? Podrás cambiarlo a otro dentro de "
                           f"{_dias(t)} días.")
    why = (t.get("puede") or {}).get(code)
    if t.get("quedarse") or why == "probado":
        return Choice(ASK, f"{name} ya lo probaste: si vuelves a él, te lo quedas como entorno gratuito para "
                           "siempre. ¿Quedarte con él?", keep=True)
    if why == "pronto":
        dia = _day(t.get("desde"))
        return Choice(NO, f"Podrás cambiar tu entorno gratuito a partir del {dia}." if dia else
                      "Aún no puedes cambiar tu entorno gratuito: cada turno dura 30 días.")
    if why == "fijo":
        return Choice(NO, f"Te quedaste con {_name(t.get('fijo') or actual)} como entorno gratuito: para "
                          f"{name}, contrátalo.")
    return Choice(ASK, f"¿Cambiar tu entorno gratuito de {_name(actual)} a {name}? Lo que tienes abierto sigue "
                       f"abierto. Hasta dentro de {_dias(t)} días no podrás volver a cambiar, y a {_name(actual)} "
                       "solo podrás volver para quedártelo.")


def _dias(t: dict) -> int:
    try:
        return int(t.get("dias") or 30)
    except (TypeError, ValueError):
        return 30
